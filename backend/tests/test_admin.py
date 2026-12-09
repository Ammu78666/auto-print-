import io, os, sys, time, unittest, tempfile
os.environ.update(AGENT_TOKEN="tok", ADMIN_PIN="1234", DB_FILE=os.path.join(tempfile.mkdtemp(), "a.db"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import fitz
import app as A


def pdf():
    d = fitz.open(); d.new_page().insert_text((50, 50), "x"); return d.tobytes()


class AdminTests(unittest.TestCase):
    def setUp(self):
        A.jobs.clear(); A.attempts.clear(); A.history.clear(); A.hist_ids.clear()
        self.c = A.app.test_client(); self.h = {"X-CSRF-Token": self.c.get("/api/csrf").json["csrf"]}
        A.settings.update(A.DEFAULT_SETTINGS); A.printers[:] = [dict(A.DEFAULT_PRINTER)]

    def login(self): self.assertEqual(self.c.post("/api/admin/login", json={"pin": "1234"}, headers=self.h).status_code, 200)
    def post(self, url, body): return self.c.post(url, json=body, headers=self.h)
    def hist(self, n, **kw):
        base = dict(pages=2, copies=1, amount=4.0, file_type="PDF", sides="one", color="color", printer_label="Main printer", result="PRINTED", note="")
        for i in range(n): A.log_history({**base, "id": "H%s%d" % (kw.get("tag", ""), i), **{k: v for k, v in kw.items() if k != "tag"}}, kw.get("result", "PRINTED"))

    def test_admin_endpoints_need_login(self):
        for u in ("/api/admin/stats", "/api/admin/history", "/api/admin/settings", "/api/admin/history.csv"):
            self.assertEqual(self.c.get(u).status_code, 401, u)
        self.assertEqual(self.post("/api/admin/settings", {"shop": "x"}).status_code, 401)
        self.assertEqual(self.post("/api/admin/printers", {"label": "x"}).status_code, 401)

    def test_change_name_and_prices_reflect_on_site_and_orders(self):
        self.login()
        r = self.post("/api/admin/settings", {"shop": "Brothers <b>Center", "price_bw": 3, "price_color": 10})
        self.assertEqual(r.status_code, 200, r.json)
        html = self.c.get("/").get_data(as_text=True)
        self.assertIn("Brothers &lt;b&gt;Center", html); self.assertNotIn("<b>Center", html); self.assertNotIn("{{", html)
        o = self.c.post("/api/orders", data={"file": (io.BytesIO(pdf()), "a.pdf"), "copies": "2", "color": "color"}, headers=self.h).json
        self.assertEqual(o["amount"], 20.0)
        self.assertEqual(self.c.get("/api/config").json["shop"], "Brothers <b>Center")

    def test_upi_change_needs_pin_and_valid_format(self):
        self.login()
        self.assertEqual(self.post("/api/admin/settings", {"upi_id": "new@okaxis"}).status_code, 403)
        self.assertEqual(self.post("/api/admin/settings", {"upi_id": "new@okaxis", "pin": "0000"}).status_code, 403)
        self.assertEqual(self.post("/api/admin/settings", {"upi_id": "bad id", "pin": "1234"}).status_code, 400)
        self.assertEqual(self.post("/api/admin/settings", {"upi_id": "new@okaxis", "pin": "1234"}).status_code, 200)
        o = self.c.post("/api/orders", data={"file": (io.BytesIO(pdf()), "a.pdf")}, headers=self.h).json
        self.assertEqual(o["upi_id"], "new@okaxis"); self.assertIn("pa=new%40okaxis", o["pay"]["upi"])

    def test_settings_validation(self):
        self.login()
        for body in ({"shop": ""}, {"shop": "x" * 41}, {"price_bw": "abc"}, {"price_color": 0}):
            self.assertEqual(self.post("/api/admin/settings", body).status_code, 400, body)

    def test_printers_crud_and_job_routing(self):
        self.login()
        r = self.post("/api/admin/printers", {"label": "Colour laser", "windows_name": "EPSON L3250", "color": True, "duplex": False, "price_color": 12})
        self.assertEqual(r.status_code, 200, r.json); pid = r.json["printers"][-1]["id"]
        self.assertEqual(self.post("/api/admin/printers", {"label": "colour LASER"}).status_code, 400)       # duplicate name
        self.assertEqual(len(self.c.get("/api/config").json["printers"]), 2)
        d = {"file": (io.BytesIO(pdf()), "a.pdf"), "printer": pid}
        self.assertEqual(self.c.post("/api/orders", data={**d, "sides": "two"}, headers=self.h).status_code, 400)  # no duplex
        d["file"] = (io.BytesIO(pdf()), "a.pdf")
        o = self.c.post("/api/orders", data=d, headers=self.h).json
        self.assertEqual(o["amount"], 12.0); j = A.jobs[o["order_id"]]; j["payment"] = "VERIFIED_BY_OWNER"; j["status"] = "QUEUED"
        job = self.c.get("/agent/next", headers={"Authorization": "Bearer tok"}).json
        self.assertEqual(job["printer"], "EPSON L3250")
        # b&w-only printer rejects colour jobs
        self.post("/api/admin/printers", {"id": pid, "label": "Colour laser", "color": False, "duplex": False})
        d["file"] = (io.BytesIO(pdf()), "a.pdf")
        self.assertEqual(self.c.post("/api/orders", data={**d, "color": "color"}, headers=self.h).status_code, 400)
        # cannot remove or disable the last printer
        self.assertEqual(self.post("/api/admin/printers/%s/delete" % pid, {}).status_code, 200)
        self.assertEqual(self.post("/api/admin/printers/p1/delete", {}).status_code, 400)
        self.assertEqual(self.post("/api/admin/printers", {"id": "p1", "label": "Main printer", "enabled": False}).status_code, 400)

    def test_stats_history_filters_and_csv(self):
        self.login()
        self.hist(3); self.hist(2, color="bw", tag="b", printer_label="Second"); self.hist(1, result="REJECTED", tag="r")
        old = {"id": "OLD1", "pages": 5, "copies": 2, "amount": 20.0, "file_type": "PDF", "sides": "two", "color": "bw", "printer": "Second", "result": "PRINTED", "note": "", "at": time.time() - 40 * 86400}
        A.history.append(old)
        s = self.c.get("/api/admin/stats").json
        self.assertEqual((s["today"]["printed"], s["today"]["pages"], s["today"]["revenue"], s["today"]["rejected"]), (5, 10, 20.0, 1))
        self.assertEqual(len(s["daily"]), 30); self.assertEqual(len(s["monthly"]), 12)
        self.assertEqual(s["all"]["printed"], 6); self.assertEqual(s["daily"][-1]["printed"], 5)
        self.assertEqual(sum(m["printed"] for m in s["monthly"]), 6)
        self.assertEqual({p["printer"]: p["printed"] for p in s["by_printer"]}, {"Main printer": 3, "Second": 3})
        self.assertEqual(s["by_color"], {"color": 6, "bw": 14})
        h = self.c.get("/api/admin/history?per=5&page=2").json
        self.assertEqual((h["total"], len(h["rows"])), (7, 2))
        self.assertEqual(self.c.get("/api/admin/history?result=REJECTED").json["total"], 1)
        self.assertEqual(self.c.get("/api/admin/history?printer=Second&color=bw").json["total"], 3)
        self.assertEqual(self.c.get("/api/admin/history?q=old").json["total"], 1)
        self.assertEqual(self.c.get("/api/admin/history?from=2999-01-01").json["total"], 0)
        csv_text = self.c.get("/api/admin/history.csv?result=PRINTED").get_data(as_text=True)
        self.assertEqual(len(csv_text.strip().splitlines()), 7); self.assertIn("Sheets printed", csv_text)

    def test_history_survives_restart(self):
        self.hist(2, tag="z"); A.store.flush()
        from store import Store
        again = Store(A.store.path, os.environ.get("DATABASE_URL", "")); ids = {x["id"] for x in again.history_load()}
        self.assertTrue({"Hz0", "Hz1"} <= ids)

    def test_settings_survive_restart(self):
        self.login(); self.post("/api/admin/settings", {"shop": "Persisted"})
        from store import Store
        self.assertEqual(Store(A.store.path, os.environ.get("DATABASE_URL", "")).kv_get("settings")["shop"], "Persisted")

    def test_cash_payment_flow(self):
        o = self.c.post("/api/orders", data={"file": (io.BytesIO(pdf()), "a.pdf")}, headers=self.h).json
        self.assertIn("gpay_android", o["pay"]); self.assertIn("com.google.android.apps.nbu.paisa.user", o["pay"]["gpay_android"])
        self.assertEqual(self.c.post("/api/orders/%s/cash" % o["order_id"], headers=self.h).status_code, 200)
        self.assertEqual(self.c.post("/api/orders/NOPE/cash", headers=self.h).status_code, 404)
        self.login(); r = self.c.get("/api/admin/orders").json
        self.assertEqual((r["cash"], r["claims"]), (1, 1)); self.assertTrue(r["jobs"][0]["cash"])
        self.assertEqual(self.c.post("/api/admin/orders/%s/approve" % o["order_id"], headers=self.h).status_code, 200)
        j = A.jobs[o["order_id"]]; A.log_history(A.jobs.pop(o["order_id"]), "PRINTED")
        self.assertEqual(A.history[0]["method"], "cash")
        self.assertEqual(self.c.get("/api/admin/stats").json["by_method"]["cash"], j["amount"])
        self.assertIn("Cash", self.c.get("/api/admin/history.csv").get_data(as_text=True))

    def test_versioned_assets_are_immutable(self):
        r = self.c.get("/css/theme.css?v=" + A.ASSET_V); self.assertIn("immutable", r.headers["Cache-Control"])
        self.assertNotIn("immutable", self.c.get("/css/theme.css").headers["Cache-Control"])


if __name__ == "__main__":
    unittest.main()
