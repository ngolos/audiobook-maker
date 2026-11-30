import unittest
from native.cleaning import clean_page_markers

class CleaningTests(unittest.TestCase):
    def test_both_marker_orders_and_header_numbers(self):
        cases=[
            ('Text\n26\n---\nNext page','Text\n\nNext page\n'),
            ('Text\n---\n\n26\nNext page','Text\n\nNext page\n'),
            ('Text\n---\n\n6 НЕОБХОДИМОСТЬ\nИСПОЛЬЗОВАНИЯ ДАННЫХ И\nИИ\nBody',
             'Text\n\nНЕОБХОДИМОСТЬ\nИСПОЛЬЗОВАНИЯ ДАННЫХ И\nИИ\nBody\n'),
            ('Text\n---\nНазвание главы 27\nBody','Text\n\nНазвание главы\nBody\n'),
            ('Text\r\n\r\n\\---\r\n\r\n26\r\nNext page','Text\n\nNext page\n')]
        for source,expected in cases:
            with self.subTest(source=source): self.assertEqual(clean_page_markers(source),expected)

    def test_without_markers_text_and_numbers_are_unchanged(self):
        source='2026\nГЛАВА 2\nRevenue rose 26 percent.\n26\n'
        self.assertEqual(clean_page_markers(source),source)

    def test_body_numbers_and_headings_survive(self):
        source='Text\n---\nChapter 2\nIn 2026 there were 165 readers.\n26 examples\nEnd'
        result=clean_page_markers(source)
        self.assertIn('Chapter 2',result)
        self.assertIn('2026',result)
        self.assertIn('26 examples',result)
