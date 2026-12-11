import unittest

from tests.helpers import ADMIN_ENV, Client, admin_client, user_client


class PublicAndAuthTests(unittest.TestCase):
    def test_health_and_index_are_public(self):
        c = Client(env=ADMIN_ENV)
        status, body = c.get("/api/health")
        self.assertEqual((status, body["status"], body["records"]), (200, "ok", 129))
        self.assertIn("storage", body)
        self.assertEqual(c.get("/api")[0], 200)

    def test_data_endpoints_require_login(self):
        c = Client(env=ADMIN_ENV)
        for url in ("/api/stats", "/api/records", "/api/record?id=2", "/api/search?q=a", "/api/categories",
                    "/api/subcategories", "/api/products", "/api/founders", "/api/comments?record_id=2",
                    "/api/users", "/api/auth/me"):
            self.assertEqual(c.get(url)[0], 401, url)
        self.assertEqual(c.patch("/api/record?id=2", {"fields": {"Stage": "x"}})[0], 401)

    def test_login_logout_cookie_flags(self):
        c = Client(env=ADMIN_ENV)
        self.assertEqual(c.login("boss", "bad")[0], 401)
        self.assertEqual(c.login("boss", "Str0ng!Pass")[0], 200)
        cookie = dict(c.last_headers)["Set-Cookie"]
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Lax", cookie)
        self.assertEqual(c.get("/api/auth/me")[1]["user"]["username"], "boss")
        self.assertEqual(c.get("/api/stats")[0], 200)
        c.post("/api/auth/logout")
        self.assertEqual(c.get("/api/stats")[0], 401)

    def test_secure_cookie_over_https(self):
        c = Client(env=ADMIN_ENV)
        c.router._context_factory  # noqa: B018
        from backend.api_router import Request
        resp = c.router.handle(Request("POST", "/api/auth/login", {}, {"username": "boss", "password": "Str0ng!Pass"},
                                       True, headers={"content-type": "application/json"}, secure=True))
        self.assertIn("Secure", dict(resp.headers)["Set-Cookie"])

    def test_forged_and_stale_sessions_rejected(self):
        c = Client(env=ADMIN_ENV)
        c.cookies["session"] = "garbage.token"
        self.assertEqual(c.get("/api/stats")[0], 401)
        a = admin_client()
        a.post("/api/auth/password", {"current_password": "Str0ng!Pass", "new_password": "N3w!Password"})
        old = Client(ctx=a.ctx)
        old.login("boss", "N3w!Password")
        stale = dict(old.cookies)
        old.post("/api/auth/password", {"current_password": "N3w!Password", "new_password": "N3wer!Password"})
        old.cookies = stale  # token issued before the password change
        self.assertEqual(old.get("/api/stats")[0], 401)

    def test_default_admin_must_change_password_first(self):
        c = Client(env={})  # no ADMIN_* variables: default admin / Admin@12345
        self.assertEqual(c.login("admin", "Admin@12345")[0], 200)
        self.assertTrue(c.get("/api/auth/me")[1]["user"]["must_change_password"])
        status, body = c.get("/api/records")
        self.assertEqual((status, body["code"]), (403, "password_change_required"))
        self.assertEqual(c.post("/api/auth/password", {"current_password": "Admin@12345", "new_password": "weak"})[0], 400)
        self.assertEqual(c.post("/api/auth/password", {"current_password": "Admin@12345", "new_password": "Better#Pass1"})[0], 200)
        self.assertEqual(c.get("/api/records")[0], 200)  # new cookie issued automatically

    def test_cross_site_and_bad_requests_blocked(self):
        a = admin_client()
        self.assertEqual(a.patch("/api/record?id=2", {"fields": {"Stage": "x"}},
                                 headers={"origin": "https://evil.example"})[0], 403)
        self.assertEqual(a.request("POST", "/api/comments", {"record_id": 2, "text": "hi"},
                                   headers={"content-type": "text/plain"})[0], 400)
        self.assertEqual(a.patch("/api/record?id=2", {"fields": {"Stage": "ok"}},
                                 headers={"origin": "http://testserver"})[0], 200)


class RecordAndCommentFlowTests(unittest.TestCase):
    def test_read_endpoints_as_admin(self):
        a = admin_client()
        self.assertEqual(a.get("/api/stats")[1]["cards"]["total_records"], 129)
        self.assertEqual(a.get("/api/records?page=2&page_size=10&sort=Category&dir=desc")[1]["total"], 129)
        self.assertEqual(a.get("/api/record?id=99999")[0], 404)
        self.assertEqual(a.get("/api/records?page=0")[0], 400)
        self.assertEqual(a.get("/api/search")[0], 400)
        self.assertEqual(a.get("/api/nope")[0], 404)
        self.assertEqual(a.request("DELETE", "/api/records")[0], 405)

    def test_edit_stage_comment_flow(self):
        ed = user_client(admin_client(), "editor1", "editor")
        status, body = ed.patch("/api/record?id=2", {"fields": {"Stage": "Contacted", "Product_name": "WPGraft Pro"}})
        self.assertEqual(status, 200)
        self.assertEqual(body["record"]["meta"]["updated_by"], "editor1")
        self.assertEqual(ed.get("/api/search?q=contacted")[1]["total"], 1)
        status, body = ed.post("/api/comments", {"record_id": 2, "field": "Stage", "text": "Waiting for reply"})
        self.assertEqual(status, 201)
        cid = body["comment"]["id"]
        self.assertEqual(ed.get("/api/comments?record_id=2")[1]["comments"][0]["author"], "editor1")
        self.assertEqual(ed.get("/api/record?id=2")[1]["record"]["meta"]["comments"], 1)
        self.assertEqual(ed.delete(f"/api/comments?record_id=2&id={cid}")[0], 200)

    def test_edits_are_shared_between_users(self):
        a = admin_client()
        ed = user_client(a, "editor1", "editor")
        ed.patch("/api/record?id=2", {"fields": {"Stage": "Won"}})
        self.assertEqual(a.get("/api/record?id=2")[1]["record"]["fields"]["Stage"], "Won")


class AccessControlTests(unittest.TestCase):
    def setUp(self):
        self.admin = admin_client()
        self.viewer = user_client(self.admin, "viewer1", "viewer")
        self.editor = user_client(self.admin, "editor1", "editor")

    def test_viewer_is_read_only(self):
        self.assertEqual(self.viewer.get("/api/records")[0], 200)
        self.assertEqual(self.viewer.get("/api/comments?record_id=2")[0], 200)
        self.assertEqual(self.viewer.patch("/api/record?id=2", {"fields": {"Stage": "x"}})[0], 403)
        self.assertEqual(self.viewer.post("/api/comments", {"record_id": 2, "text": "hi"})[0], 403)
        self.assertEqual(self.viewer.get("/api/users")[0], 403)

    def test_editor_cannot_manage_users(self):
        self.assertEqual(self.editor.get("/api/users")[0], 403)
        self.assertEqual(self.editor.post("/api/users", {"username": "x1x", "password": "Temp#Pass1", "role": "admin"})[0], 403)
        self.assertEqual(self.editor.patch("/api/users?username=viewer1", {"role": "admin"})[0], 403)

    def test_comment_deletion_rules(self):
        cid = self.editor.post("/api/comments", {"record_id": 5, "text": "mine"})[1]["comment"]["id"]
        other = user_client(self.admin, "editor2", "editor")
        self.assertEqual(other.delete(f"/api/comments?record_id=5&id={cid}")[0], 403)
        self.assertEqual(self.admin.delete(f"/api/comments?record_id=5&id={cid}")[0], 200)

    def test_admin_user_management(self):
        users = self.admin.get("/api/users")[1]["users"]
        self.assertEqual({u["username"] for u in users}, {"boss", "viewer1", "editor1"})
        self.assertTrue(all("password_hash" not in u for u in users))
        self.assertEqual(self.admin.post("/api/users", {"username": "editor1", "password": "Temp#Pass1", "role": "viewer"})[0], 409)
        self.assertEqual(self.admin.post("/api/users", {"username": "n", "password": "Temp#Pass1", "role": "viewer"})[0], 400)
        self.assertEqual(self.admin.patch("/api/users?username=viewer1", {"role": "editor"})[1]["user"]["role"], "editor")
        self.assertEqual(self.viewer.patch("/api/record?id=2", {"fields": {"Stage": "now allowed"}})[0], 200)  # role applies immediately
        self.assertEqual(self.admin.patch("/api/users?username=boss", {"active": False})[0], 409)
        self.assertEqual(self.admin.patch("/api/users?username=ghost", {"role": "viewer"})[0], 404)

    def test_deactivated_user_is_logged_out_immediately(self):
        self.admin.patch("/api/users?username=editor1", {"active": False})
        self.assertEqual(self.editor.get("/api/records")[0], 401)
        self.assertEqual(Client(ctx=self.admin.ctx).login("editor1", "Passw0rd!x")[0], 401)

    def test_password_reset_by_admin_forces_change(self):
        self.admin.patch("/api/users?username=editor1", {"password": "Reset#Pass9"})
        self.assertEqual(self.editor.get("/api/records")[0], 401)  # old session invalid
        fresh = Client(ctx=self.admin.ctx)
        self.assertEqual(fresh.login("editor1", "Reset#Pass9")[0], 200)
        self.assertEqual(fresh.get("/api/records")[0], 403)


if __name__ == "__main__":
    unittest.main()
