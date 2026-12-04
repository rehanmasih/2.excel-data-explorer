import hashlib
import unittest
from pathlib import Path

from backend.excel_reader import ExcelReader, ExcelReadError

WORKBOOK = Path(__file__).resolve().parent.parent / "data" / "product_dataset.xlsx"


class ExcelReaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sheet = ExcelReader(WORKBOOK).read()

    def test_record_count(self):
        self.assertEqual(len(self.sheet.records), 129)

    def test_columns_detected_and_trimmed(self):
        self.assertEqual(
            self.sheet.columns,
            ["Category", "Subcategory", "Product_name", "Founder_Name",
             "Email", "Phone.no", "Link", "Stage"],
        )

    def test_blanks_preserved_as_none(self):
        stages = [r["fields"]["Stage"] for r in self.sheet.records]
        self.assertTrue(all(s is None for s in stages))
        self.assertEqual(sum(r["fields"]["Product_name"] is None for r in self.sheet.records), 23)

    def test_phone_numbers_are_text_digits(self):
        first = self.sheet.records[0]["fields"]
        self.assertEqual(first["Phone.no"], "38766154457")

    def test_ids_are_excel_row_numbers(self):
        self.assertEqual(self.sheet.records[0]["id"], 2)
        self.assertEqual(self.sheet.records[-1]["id"], 130)

    def test_reads_cleaned_sheet_not_removed_log(self):
        self.assertEqual(self.sheet.sheet_name, "Sheet1")

    def test_no_exact_duplicate_records(self):
        rows = [tuple((v or "").casefold() for v in r["fields"].values()) for r in self.sheet.records]
        self.assertEqual(len(rows), len(set(rows)))

    def test_no_repeated_founder_names(self):
        from backend.data_manager import normalize
        names = [normalize(r["fields"]["Founder_Name"]) for r in self.sheet.records if r["fields"]["Founder_Name"]]
        self.assertEqual(len(names), len(set(names)))

    def test_missing_file_raises(self):
        with self.assertRaises(ExcelReadError):
            ExcelReader(WORKBOOK.with_name("nope.xlsx")).read()

    def test_clean_helpers(self):
        self.assertEqual(ExcelReader.clean_header("Founder_Name ", 4), "Founder_Name")
        self.assertEqual(ExcelReader.clean_header(None, 3), "Column_3")
        self.assertIsNone(ExcelReader.clean_value("   "))
        self.assertEqual(ExcelReader.clean_value(5.0), "5")

    def test_workbook_not_modified_by_reading(self):
        before = hashlib.sha256(WORKBOOK.read_bytes()).hexdigest()
        ExcelReader(WORKBOOK).read()
        self.assertEqual(before, hashlib.sha256(WORKBOOK.read_bytes()).hexdigest())


if __name__ == "__main__":
    unittest.main()
