import unittest

from backend.security import (TokenSigner, fingerprint, hash_password, normalize_username,
                              password_problem, verify_password)


class SecurityTests(unittest.TestCase):
    def test_password_hash_roundtrip_and_salt(self):
        h1, h2 = hash_password("S3cret!pw"), hash_password("S3cret!pw")
        self.assertNotEqual(h1, h2)
        self.assertNotIn("S3cret", h1)
        self.assertTrue(verify_password("S3cret!pw", h1))
        self.assertFalse(verify_password("wrong", h1))

    def test_malformed_hash_is_rejected_not_crashing(self):
        for bad in ("", "x", "a$b$c$d", "pbkdf2_sha256$x$zz$yy"):
            self.assertFalse(verify_password("pw", bad))

    def test_password_policy(self):
        self.assertIsNone(password_problem("longenough1", "bob"))
        self.assertIsNotNone(password_problem("short", "bob"))
        self.assertIsNotNone(password_problem("        ", "bob"))
        self.assertIsNotNone(password_problem("BOBBOBBOB"[:3] + "bobbob", "bobbobbob"))
        self.assertIsNotNone(password_problem(None))

    def test_username_rules(self):
        self.assertEqual(normalize_username("  Rehan.M "), "rehan.m")
        for bad in ("ab", "has space", "x" * 40, "-lead", None, 5, "semi;colon"):
            self.assertIsNone(normalize_username(bad))

    def test_token_roundtrip_tamper_expiry(self):
        signer = TokenSigner("k1")
        token = signer.sign({"u": "bob"}, 60)
        self.assertEqual(signer.verify(token)["u"], "bob")
        body, mac = token.split(".")
        self.assertIsNone(signer.verify(body + "." + mac[:-2] + "AA"))
        self.assertIsNone(TokenSigner("other-key").verify(token))
        self.assertIsNone(signer.verify(signer.sign({"u": "bob"}, -5)))
        for junk in ("", "abc", "a.b.c", "....", "\u00e9.\u00e9"):
            self.assertIsNone(signer.verify(junk))

    def test_fingerprint_changes_with_password(self):
        self.assertNotEqual(fingerprint(hash_password("aaaaaaaa")), fingerprint(hash_password("aaaaaaaa")))


if __name__ == "__main__":
    unittest.main()
