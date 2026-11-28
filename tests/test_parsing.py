import datetime as dt
import unittest

from attendance_alarm.parsing import find_first_entry, gregorian_to_jalali, parse_time


class T(unittest.TestCase):
    def test_jalali(self):
        self.assertEqual(gregorian_to_jalali(2026, 11, 24), (1405, 9, 3))
        self.assertEqual(gregorian_to_jalali(2026, 3, 21), (1405, 1, 1))
        self.assertEqual(gregorian_to_jalali(2024, 3, 20), (1403, 1, 1))
        self.assertEqual(gregorian_to_jalali(2025, 3, 20), (1403, 12, 30))

    def test_rows(self):
        rows = [
            ["۱۴۰۵/۰۹/۰۲", "دوشنبه", "۱۱:۱۲", "۱۸:۲۵", "۱۴۰۵/۰۹/۰۲", "۰۷:۱۳"],
            ["۱۴۰۵/۰۹/۰۳", "سه شنبه", "۱۳:۱۰", "", "", "۰۰:۰۰"],
            ["۱۴۰۵/۰۹/۰۳", "سه شنبه", "۰۹:۰۴", "۱۲:۰۰", "۱۴۰۵/۰۹/۰۳", "۰۲:۵۶"],
        ]
        self.assertEqual(find_first_entry(rows, (1405, 9, 3)), dt.time(9, 4))
        self.assertIsNone(find_first_entry(rows, (1405, 9, 4)))
        self.assertIsNone(find_first_entry([["هیچ داده‌ای"]], (1405, 9, 3)))
        self.assertIsNone(parse_time("     "))


if __name__ == "__main__":
    unittest.main()
