import unittest
from pathlib import Path

from backend.data_manager import DataManager
from backend.excel_reader import ExcelReader
from backend.search_engine import SearchEngine

WORKBOOK = Path(__file__).resolve().parent.parent / "data" / "product_dataset.xlsx"


class SearchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dm = DataManager(ExcelReader(WORKBOOK).read())
        cls.se = SearchEngine(cls.dm)

    def names(self, results):
        return [r["fields"]["Product_name"] for r in results]

    def test_empty_query_returns_everything(self):
        self.assertEqual(len(self.se.search()), 135)

    def test_product_partial_case_insensitive(self):
        self.assertIn("WPGraft", self.names(self.se.search("wpgr")))

    def test_founder_search(self):
        found = self.se.search("noah kagan")
        self.assertTrue(found)
        self.assertTrue(all("Noah Kagan" in r["fields"]["Founder_Name"] for r in found))

    def test_email_search(self):
        found = self.se.search("sasagugunovic@gmail")
        self.assertEqual([r["id"] for r in found], [2])

    def test_phone_search_ignores_formatting(self):
        self.assertTrue(any(r["id"] == 2 for r in self.se.search("+387 66 154")))
        self.assertTrue(any(r["id"] == 2 for r in self.se.search("38766154457")))

    def test_category_and_subcategory_search(self):
        self.assertEqual(len(self.se.search("seo & analytics")), 16)
        self.assertEqual(len(self.se.search("linkedinpost")), 23)

    def test_link_search(self):
        self.assertTrue(self.se.search("linkedin.com/in/noahkagan"))

    def test_all_words_must_match(self):
        self.assertEqual(self.se.search("wpgraft zzzzzz"), [])

    def test_category_filter_combined_with_subcategory(self):
        found = self.se.search(category="Marketing", subcategory="seo & analytics")
        self.assertEqual(len(found), 16)
        self.assertEqual(self.se.search(category="Operations", subcategory="SEO & Analytics"), [])

    def test_founder_and_product_filters(self):
        self.assertEqual(len(self.se.search(product="wpgraft")), 1)
        self.assertGreaterEqual(len(self.se.search(founder="Noah Kagan")), 1)

    def test_sorting_ascending_descending_blanks_last(self):
        asc = self.se.search(sort_by="Product_name")
        desc = self.se.search(sort_by="Product_name", descending=True)
        filled_asc = [r["fields"]["Product_name"] for r in asc if r["fields"]["Product_name"]]
        self.assertEqual(filled_asc, sorted(filled_asc, key=str.casefold))
        self.assertIsNone(asc[-1]["fields"]["Product_name"])
        self.assertIsNone(desc[-1]["fields"]["Product_name"])
        self.assertEqual(desc[0]["fields"]["Product_name"].casefold(), max(filled_asc, key=str.casefold).casefold())

    def test_phone_sorted_numerically(self):
        phones = [r["fields"]["Phone.no"] for r in self.se.search(sort_by="Phone.no") if r["fields"]["Phone.no"]]
        self.assertEqual([int(p) for p in phones], sorted(int(p) for p in phones))

    def test_unknown_sort_column(self):
        with self.assertRaises(ValueError):
            self.se.search(sort_by="Nope")

    def test_pagination(self):
        allr = self.se.search()
        page, pages = self.se.paginate(allr, 6, 25)
        self.assertEqual((len(page), pages), (10, 6))
        page, _ = self.se.paginate(allr, 99, 25)
        self.assertEqual(page, [])


if __name__ == "__main__":
    unittest.main()
