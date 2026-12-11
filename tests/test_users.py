import tempfile
import time
import unittest

from backend.errors import AuthError, ConflictError, NotFoundError, RateLimited, ValidationError
from backend.storage import FileStore
from backend.users import DEFAULT_ADMIN_PASSWORD, UserService


def service(env=None):
    return UserService(FileStore(tempfile.mkdtemp()), env if env is not None else {})


class UserServiceTests(unittest.TestCase):
    def test_bootstrap_default_admin_must_change_password(self):
        s = service()
        user = s.authenticate("admin", DEFAULT_ADMIN_PASSWORD)
        self.assertEqual(user["role"], "admin")
        self.assertTrue(user["must_change_password"])

    def test_bootstrap_from_environment(self):
        s = service({"ADMIN_USERNAME": "Chief", "ADMIN_PASSWORD": "Another#Pass9"})
        user = s.authenticate("chief", "Another#Pass9")
        self.assertFalse(user["must_change_password"])
        with self.assertRaises(AuthError):
            s.authenticate("chief", DEFAULT_ADMIN_PASSWORD)

    def test_weak_env_password_falls_back_to_default_with_forced_change(self):
        s = service({"ADMIN_PASSWORD": "short"})
        self.assertTrue(s.authenticate("admin", DEFAULT_ADMIN_PASSWORD)["must_change_password"])

    def test_wrong_password_and_unknown_user_same_message(self):
        s = service()
        msgs = set()
        for u, p in (("admin", "nope"), ("ghost", "nope"), (None, None), (5, [])):
            with self.assertRaises(AuthError) as cm:
                s.authenticate(u, p)
            msgs.add(str(cm.exception))
        self.assertEqual(len(msgs), 1)

    def test_lockout_after_repeated_failures(self):
        s = service()
        for _ in range(5):
            with self.assertRaises(AuthError):
                s.authenticate("admin", "bad")
        with self.assertRaises(RateLimited):
            s.authenticate("admin", DEFAULT_ADMIN_PASSWORD)  # even the right password is refused while locked

    def test_create_validates_and_prevents_duplicates(self):
        s = service(); s.ensure_bootstrap()
        user = s.create("admin", "Sara", "Temp#Pass1", "editor", "Sara K")
        self.assertEqual((user["username"], user["role"], user["must_change_password"]), ("sara", "editor", True))
        self.assertNotIn("password_hash", user)
        for args in (("sara", "Temp#Pass1", "editor"), ("x", "Temp#Pass1", "editor"),
                     ("bob", "short", "editor"), ("bob", "Temp#Pass1", "root")):
            with self.assertRaises((ValidationError, ConflictError)):
                s.create("admin", *args)

    def test_last_admin_and_self_protection(self):
        s = service(); s.ensure_bootstrap()
        with self.assertRaises(ConflictError):
            s.update("admin", "admin", active=False)
        with self.assertRaises(ConflictError):
            s.update("admin", "admin", role="viewer")
        s.create("admin", "second", "Temp#Pass1", "admin")
        s.update("admin", "second", role="viewer")  # allowed: another admin remains
        with self.assertRaises(ConflictError):      # now "admin" is the only admin again
            s.update("second", "admin", active=False)

    def test_disable_blocks_login_and_reset_password_forces_change(self):
        s = service(); s.ensure_bootstrap()
        s.create("admin", "sara", "Temp#Pass1", "editor")
        s.update("admin", "sara", active=False)
        with self.assertRaises(AuthError):
            s.authenticate("sara", "Temp#Pass1")
        s.update("admin", "sara", active=True, password="Reset#Pass2")
        self.assertTrue(s.authenticate("sara", "Reset#Pass2")["must_change_password"])

    def test_change_password(self):
        s = service(); s.ensure_bootstrap()
        with self.assertRaises(ValidationError):
            s.change_password("admin", "wrong", "Brand#New123")
        with self.assertRaises(ValidationError):
            s.change_password("admin", DEFAULT_ADMIN_PASSWORD, DEFAULT_ADMIN_PASSWORD)
        user = s.change_password("admin", DEFAULT_ADMIN_PASSWORD, "Brand#New123")
        self.assertFalse(user["must_change_password"])
        self.assertEqual(s.authenticate("admin", "Brand#New123")["username"], "admin")

    def test_update_unknown_user(self):
        s = service()
        with self.assertRaises(NotFoundError):
            s.update("admin", "ghost", role="viewer")


if __name__ == "__main__":
    unittest.main()
