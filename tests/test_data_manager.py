import unittest
from pathlib import Path

from backend.data_manager import DataManager, normalize
from backend.excel_reader import ExcelReader

WORKBOOK = Path(__file__).resolve().parent.parent / "data" / "product_dataset.xlsx"


class DataManagerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dm = DataManager(ExcelReader(WORKBOOK).read())

    def test_roles_detected(self):
        self.assertEqual(self.dm.roles["founder"], "Founder_Name")
        self.assertEqual(self.dm.roles["phone"], "Phone.no")
        self.assertTrue(all(self.dm.roles.values()))

    def test_categories_group_spacing_and_case(self):
        cats = {c["name"]: c["count"] for c in self.dm.categories()}
        self.assertEqual(cats["Marketing"], 62)  # 42 + 19 + 1 spacing variants
        self.assertEqual(cats["Linkedinpost"], 23)
        self.assertEqual(sum(cats.values()), 142)
        self.assertEqual(len(cats), 8)

    def test_subcategories_filtered_by_category(self):
        subs = {s["name"]: s["count"] for s in self.dm.subcategories("marketing")}
        self.assertEqual(subs["SEO & Analytics"], 20)
        self.assertEqual(sum(subs.values()), 62)

    def test_products_exclude_blank_names(self):
        products = self.dm.products()
        self.assertEqual(sum(p["count"] for p in products), 142 - 23)
        self.assertTrue(all(p["record_ids"] for p in products))

    def test_founders_unique_and_trimmed(self):
        names = [f["name"] for f in self.dm.founders()]
        self.assertIn("Patrik Kruntorad", names)
        self.assertEqual(len(names), len({normalize(n) for n in names}))

    def test_get_record(self):
        self.assertEqual(self.dm.get_record(2)["fields"]["Product_name"], "WPGraft")
        self.assertIsNone(self.dm.get_record(9999))


if __name__ == "__main__":
    unittest.main()
