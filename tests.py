import os, tempfile, unittest
os.environ["MYSQL_DB"] = "campuscare_test"
from app import app
from database import query

class CampusCareTests(unittest.TestCase):
    def setUp(self):
        query("DELETE FROM complaints"); query("DELETE FROM students")

    def post(self, c, url, **data):
        with c.session_transaction() as s:
            s["csrf"] = "t"
        return c.post(url, data={**data, "csrf": "t"}, follow_redirects=True)

    def student(self, reg):
        c = app.test_client()
        self.post(c, "/signup", full_name="Test", registration_no=reg, email=f"{reg}@x.edu",
                  department="CS", password="password1", confirm="password1")
        self.post(c, "/login", registration_no=reg, password="password1")
        return c

    def test_flow(self):
        a = self.student("A1")
        self.assertEqual(len(query("SELECT * FROM students WHERE registration_no='A1'")), 1)  # TC1 signup
        data = dict(title="Fan", category="Electricity", location="Library")
        self.post(a, "/student/submit", description="", **data)                               # TC2 invalid
        self.assertEqual(len(query("SELECT * FROM complaints")), 0)
        self.post(a, "/student/submit", description="Broken", **data)
        cid = query("SELECT id FROM complaints")[0][0]
        admin = app.test_client()
        self.post(admin, "/admin/login", username="admin", password="admin123")
        self.post(admin, f"/admin/complaints/{cid}", status="Resolved", response="Fixed")      # TC3 update
        self.assertIn(b"Resolved", a.get(f"/student/complaints/{cid}").data)
        for url in ["/admin", "/admin/complaints", f"/admin/complaints/{cid}"]:
            self.assertEqual(admin.get(url).status_code, 200)
        for url in ["/", "/student", "/student/profile", "/student/complaints"]:
            self.assertEqual(a.get(url).status_code, 200)
        self.assertIn(b"CC-", admin.get("/admin/export.csv").data)
        self.assertEqual(a.get("/admin").status_code, 302)                                    # no admin access
        b = self.student("B2")
        self.assertEqual(b.get(f"/student/complaints/{cid}").status_code, 404)                # not yours
        self.student("A1")
        self.assertEqual(len(query("SELECT * FROM students")), 2)                             # duplicate
        r = self.post(app.test_client(), "/login", registration_no="A1", password="wrong")
        self.assertIn(b"Incorrect", r.data)
        self.post(admin, f"/admin/complaints/{cid}/delete")
        self.assertEqual(len(query("SELECT * FROM complaints")), 0)

if __name__ == "__main__":
    unittest.main()
