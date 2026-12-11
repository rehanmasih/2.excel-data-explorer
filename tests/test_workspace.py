import unittest

from backend.errors import NotFoundError, PermissionDenied, ValidationError
from tests.helpers import new_context

ADMIN = {"username": "admin", "full_name": "Admin", "role": "admin"}
EDITOR = {"username": "ed", "full_name": "Ed", "role": "editor"}
OTHER = {"username": "zed", "full_name": "Zed", "role": "editor"}


class EditTests(unittest.TestCase):
    def setUp(self):
        self.ws = new_context().workspace

    def fields(self, rid=2):
        return self.ws.service().manager.get_record(rid)["fields"]

    def test_edit_overlay_and_original_preserved(self):
        original = self.fields()["Product_name"]
        detail = self.ws.edit_record(2, {"Product_name": "  Renamed   Product "}, "ed")
        self.assertEqual(detail["record"]["fields"]["Product_name"], "Renamed Product")
        meta = detail["record"]["meta"]
        self.assertEqual((meta["edited"], meta["updated_by"]), (True, "ed"))
        self.assertEqual(meta["changed"], {"Product_name": original})
        self.assertEqual(self.ws.base.records[0]["fields"]["Product_name"], original)  # Excel data untouched

    def test_search_and_stats_see_edits(self):
        self.ws.edit_record(2, {"Founder_Name": "Zebulon Quasar"}, "ed")
        svc = self.ws.service()
        self.assertEqual([r["id"] for r in svc.engine.search("zebulon")], [2])
        self.assertEqual(svc.stats()["cards"]["total_records"], 129)

    def test_revert_to_original_removes_override(self):
        original = self.fields()["Product_name"]
        self.ws.edit_record(2, {"Product_name": "Temp"}, "ed")
        detail = self.ws.edit_record(2, {"Product_name": original}, "ed")
        self.assertFalse(detail["record"]["meta"]["edited"])
        self.assertIsNone(self.ws.store.hget("edits", "2"))

    def test_stage_update_and_clear(self):
        self.assertIsNone(self.fields()["Stage"])
        self.ws.edit_record(2, {"Stage": "Contacted"}, "ed")
        self.assertEqual(self.fields()["Stage"], "Contacted")
        self.assertEqual(len(self.ws.service().engine.search("contacted")), 1)
        self.ws.edit_record(2, {"Stage": ""}, "ed")
        self.assertIsNone(self.fields()["Stage"])

    def test_blank_allowed_and_multiple_fields(self):
        self.ws.edit_record(2, {"Phone.no": "", "Stage": "Lead"}, "ed")
        f = self.fields()
        self.assertEqual((f["Phone.no"], f["Stage"]), (None, "Lead"))

    def test_validation(self):
        bad = [({"Email": "not-an-email"}, "email"), ({"Link": "javascript:alert(1)"}, "link"),
               ({"Link": "linkedin.com/in/x"}, "link"), ({"Phone.no": "abc"}, "phone"),
               ({"Nope": "x"}, "unknown"), ({"Stage": "x" * 400}, "long"), ({}, "empty"),
               ({"Stage": ["list"]}, "type")]
        for changes, label in bad:
            with self.assertRaises(ValidationError, msg=label):
                self.ws.edit_record(2, changes, "ed")
        with self.assertRaises(ValidationError):  # nothing actually changes
            self.ws.edit_record(2, {"Category": self.fields()["Category"]}, "ed")
        with self.assertRaises(NotFoundError):
            self.ws.edit_record(99999, {"Stage": "x"}, "ed")

    def test_valid_email_link_phone_accepted(self):
        self.ws.edit_record(2, {"Email": "a.b@example.com", "Link": "https://example.com/p?x=1",
                                "Phone.no": "+1 (555) 010-9999"}, "ed")
        self.assertEqual(self.fields()["Email"], "a.b@example.com")

    def test_untouched_invalid_legacy_value_does_not_block_other_edits(self):
        # a record whose Email cell says "No contact details available." must still be editable
        rid = next(r["id"] for r in self.ws.base.records if "No contact" in (r["fields"]["Email"] or ""))
        self.ws.edit_record(rid, {"Stage": "Review"}, "ed")
        self.assertEqual(self.fields(rid)["Email"], "No contact details available.")


class CommentTests(unittest.TestCase):
    def setUp(self):
        self.ws = new_context().workspace

    def test_add_list_count_delete(self):
        c1 = self.ws.add_comment(2, None, "  First note  ", EDITOR)
        c2 = self.ws.add_comment(2, "Stage", "Stage looks wrong", ADMIN)
        self.assertEqual(c2["field"], "Stage")
        self.assertEqual(self.ws.service().manager.get_record(2)["meta"]["comments"], 2)
        self.assertEqual(self.ws.list_comments(2)[0]["id"], c2["id"])  # newest first
        self.ws.delete_comment(2, c1["id"], EDITOR)
        self.assertEqual(self.ws.service().manager.get_record(2)["meta"]["comments"], 1)
        self.ws.delete_comment(2, c2["id"], ADMIN)
        self.assertEqual(self.ws.list_comments(2), [])
        self.assertEqual(self.ws.service().manager.get_record(2)["meta"]["comments"], 0)

    def test_permissions_and_validation(self):
        c = self.ws.add_comment(3, None, "mine", EDITOR)
        with self.assertRaises(PermissionDenied):
            self.ws.delete_comment(3, c["id"], OTHER)
        self.ws.delete_comment(3, c["id"], ADMIN)  # admin may moderate
        for text in ("", "   ", None, "x" * 1001):
            with self.assertRaises(ValidationError):
                self.ws.add_comment(3, None, text, EDITOR)
        with self.assertRaises(ValidationError):
            self.ws.add_comment(3, "Bogus", "hi", EDITOR)
        with self.assertRaises(NotFoundError):
            self.ws.add_comment(99999, None, "hi", EDITOR)
        with self.assertRaises(NotFoundError):
            self.ws.delete_comment(3, "missing", ADMIN)

    def test_comment_text_is_stored_verbatim_not_html(self):
        c = self.ws.add_comment(2, None, "<script>alert(1)</script>", EDITOR)
        self.assertEqual(self.ws.list_comments(2)[0]["text"], "<script>alert(1)</script>")  # escaped by the UI
        self.assertTrue(c["id"])


if __name__ == "__main__":
    unittest.main()
