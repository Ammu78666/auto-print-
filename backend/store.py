"""Small durable store for settings, printers and print history.

* SQLite file by default (fine on a PC / VPS / Render disk).
* PostgreSQL when DATABASE_URL is set (needed on Render's free plan, whose disk is wiped on every
  restart or redeploy; a free Neon / Supabase database keeps history and settings forever).

Writes of history rows go through a background thread so a slow database never blocks printing.
"""
import json, os, queue, sqlite3, threading, time


class Store:
    def __init__(self, sqlite_path, database_url=""):
        self.kind, self.error, self.path = "sqlite", "", sqlite_path
        self._lock = threading.RLock()
        self._q = queue.Queue()
        self._url = database_url.strip()
        self._db = None
        if self._url:
            try:
                self._pg_connect().close()          # fail fast if the URL is wrong
                self.kind = "postgres"
            except Exception as e:
                self.error = "Could not connect to DATABASE_URL (%s). Using a local file instead." % str(e)[:120]
                self._url = ""
        if self.kind == "sqlite":
            os.makedirs(os.path.dirname(sqlite_path), exist_ok=True)
            self._db = sqlite3.connect(sqlite_path, check_same_thread=False)
        self._ph = "%s" if self.kind == "postgres" else "?"
        self._init_schema()
        # Durable = survives a restart. A local SQLite file is NOT durable on Render's free plan.
        self.durable = self.kind == "postgres" or os.environ.get("DURABLE_DISK") == "1" or not os.environ.get("RENDER")
        threading.Thread(target=self._writer, daemon=True, name="store-writer").start()

    # ---- connections ----
    def _pg_connect(self):
        import psycopg2
        return psycopg2.connect(self._url, connect_timeout=6)

    def _exec(self, sql, params=(), fetch=False):
        sql = sql.replace("?", self._ph)
        with self._lock:
            if self.kind == "postgres":
                conn = self._pg_connect()
                try:
                    with conn:
                        with conn.cursor() as cur:
                            cur.execute(sql, params)
                            return cur.fetchall() if fetch else None
                finally:
                    conn.close()
            cur = self._db.cursor()
            cur.execute(sql, params)
            rows = cur.fetchall() if fetch else None
            self._db.commit()
            return rows

    def _init_schema(self):
        self._exec("CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT NOT NULL)")
        self._exec("CREATE TABLE IF NOT EXISTS history (oid TEXT PRIMARY KEY, at DOUBLE PRECISION NOT NULL, data TEXT NOT NULL)")
        self._exec("CREATE INDEX IF NOT EXISTS history_at ON history (at)")

    # ---- key/value (settings, printers): synchronous so the admin sees real errors ----
    def kv_get(self, key, default=None):
        try:
            rows = self._exec("SELECT v FROM kv WHERE k = ?", (key,), fetch=True)
            return json.loads(rows[0][0]) if rows else default
        except Exception as e:
            self.error = "Read failed: %s" % str(e)[:120]
            return default

    def kv_set(self, key, value):
        self._exec("INSERT INTO kv (k, v) VALUES (?, ?) ON CONFLICT (k) DO UPDATE SET v = excluded.v", (key, json.dumps(value)))

    # ---- history ----
    def history_load(self, limit=50000):
        try:
            rows = self._exec("SELECT data FROM history ORDER BY at DESC LIMIT %d" % int(limit), fetch=True)
            return [json.loads(r[0]) for r in rows]
        except Exception as e:
            self.error = "History load failed: %s" % str(e)[:120]
            return []

    def history_add(self, entry):
        """Queue a row for the background writer (never blocks the caller)."""
        self._q.put((entry, 0))

    def _writer(self):
        while True:
            entry, tries = self._q.get()
            try:
                self._exec("INSERT INTO history (oid, at, data) VALUES (?, ?, ?) ON CONFLICT (oid) DO NOTHING",
                           (entry["id"], entry["at"], json.dumps(entry)))
            except Exception as e:
                self.error = "History save failed: %s" % str(e)[:120]
                if tries < 5:
                    time.sleep(2 * (tries + 1))
                    self._q.put((entry, tries + 1))

    def flush(self, timeout=5):
        """Wait until queued history writes finish (used by tests / shutdown)."""
        end = time.time() + timeout
        while not self._q.empty() and time.time() < end:
            time.sleep(0.05)
        time.sleep(0.1)
