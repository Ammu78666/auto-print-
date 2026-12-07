import io, os, sys, time, unittest, tempfile
os.environ.update(AGENT_TOKEN="tok", ADMIN_PIN="1234", HISTORY_FILE=os.path.join(tempfile.mkdtemp(), "h.json"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import fitz
import app as A


def pdf(blank_middle=False):
    d = fitz.open()
    d.new_page().insert_text((50, 50), "one")
    if blank_middle: d.new_page()                       # intentionally blank page
    d.new_page().insert_text((50, 50), "last")
    return d.tobytes()


class OrderTests(unittest.TestCase):
    def setUp(self):
        A.jobs.clear(); A.attempts.clear(); A.history.clear()
        self.c = A.app.test_client(); self.h = {"X-CSRF-Token": self.c.get("/api/csrf").json["csrf"]}

    def order(self, data, **extra):
        return self.c.post("/api/orders", data={**data, **extra}, headers=self.h)

    def test_pdf_with_blank_page_is_accepted_and_keeps_page_count(self):
        r = self.order({"file": (io.BytesIO(pdf(True)), "a.pdf")}, copies="1")
        self.assertEqual(r.status_code, 200, r.json); self.assertEqual(r.json["pages"], 3)

    def test_options_validated_and_stored(self):
        r = self.order({"file": (io.BytesIO(pdf()), "a.pdf")}, copies="2", sides="two", color="bw")
        self.assertEqual((r.status_code, r.json["sides"], r.json["color"], r.json["pages"], r.json["amount"]), (200, "two", "bw", 2, 8.0))
        self.assertEqual(self.order({"file": (io.BytesIO(pdf()), "a.pdf")}, sides="x").status_code, 400)
        self.assertEqual(self.order({"file": (io.BytesIO(pdf()), "a.pdf")}, color="x").status_code, 400)

    def test_paid_orders_outlive_unpaid_ttl(self):
        now = time.time()
        paid = {"created": now - A.JOB_TTL - 5, "payment": "VERIFIED_BY_OWNER"}
        unpaid = {"created": now - A.JOB_TTL - 5, "payment": "UNVERIFIED"}
        self.assertFalse(A.expired(paid, now)); self.assertTrue(A.expired(unpaid, now))

    def test_status_endpoint_never_leaks_details(self):
        oid = self.order({"file": (io.BytesIO(pdf()), "a.pdf")}, copies="1").json["order_id"]
        self.assertEqual(self.c.get(f"/api/orders/{oid}/status").json, {"status": "WAITING_PAYMENT"})
        self.assertEqual(self.c.get("/api/orders/NOPE/status").json, {"status": "EXPIRED"})

    def test_admin_and_agent_need_auth(self):
        self.assertEqual(self.c.get("/api/admin/orders").status_code, 401)
        self.assertEqual(self.c.get("/agent/next").status_code, 401)
        self.assertEqual(self.c.get("/agent/next", headers={"Authorization": "Bearer t\u00f6k"}).status_code, 401)


if __name__ == "__main__": unittest.main()
