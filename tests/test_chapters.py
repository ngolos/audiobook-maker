import unittest
from io import BytesIO
from zipfile import ZipFile
from unittest.mock import patch
import streamlit_app as app


class ChapterTests(unittest.TestCase):
    def test_blank_bookmarked_cover_does_not_block_readable_chapters(self):
        with patch.object(app, "_pdf_pages", return_value=(
            ["\n\n", "First readable chapter.\n", "Second readable chapter.\n"],
            [(0, "Cover", 0), (0, "Chapter one", 1), (0, "Chapter two", 2)], None,
        )):
            sections, _ = app.pdf_to_chapters(b"fixture")
        self.assertEqual([title for title, _ in sections], ["Chapter one", "Chapter two"])
        self.assertEqual("".join(text for _, text in sections), "First readable chapter.\nSecond readable chapter.\n")

    def test_russian_headings_preserve_every_section(self):
        text = "Книга\nПредисловие\nНачало.\nЧасть первая: Мир\nГЛАВА 1\nЗаголовок\nТекст первой главы.\nГЛАВА 2\nДалее\nТекст второй главы.\nЗаключение\nКонец.\n"
        sections = app.split_chapters(text)
        self.assertEqual(len(sections), 4)
        self.assertEqual("".join(content for _, content in sections), text)
        self.assertIn("ГЛАВА 1", sections[1][0])
        self.assertTrue(sections[1][1].startswith("Часть первая"))
        self.assertEqual(sections[-1][0], "Заключение")

    def test_body_references_and_contents_entries_are_not_chapters(self):
        text = "Chapter 1: First .... 3\nChapter 2: Second .... 8\nChapter 1: First\nReal text.\nChapter 2 explains why this matters.\nMore text.\nChapter 2: Second\nThe end.\n"
        sections = app.split_chapters(text)
        self.assertEqual(len(sections), 3)
        self.assertIn("Chapter 2 explains", sections[1][1])
        self.assertEqual("".join(content for _, content in sections), text)

    def test_text_without_headings_stays_in_one_file(self):
        self.assertEqual(app.split_chapters("One uninterrupted book."), [("Audiobook", "One uninterrupted book.")])

    def test_leading_whitespace_does_not_create_an_empty_audio_section(self):
        text = "\n\nChapter 1: Beginning\nContent."
        sections = app.split_chapters(text)
        self.assertEqual(len(sections), 1)
        self.assertEqual(sections[0][1], text)

    def test_pdf_bookmarks_split_pages_without_printed_chapter_headings(self):
        objects = [
            b"<< /Type /Catalog /Pages 2 0 R /Outlines 9 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R 5 0 R 7 0 R] /Count 3 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Resources << /Font << /F1 11 0 R >> >> /Contents 4 0 R >>",
            None,
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Resources << /Font << /F1 11 0 R >> >> /Contents 6 0 R >>",
            None,
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Resources << /Font << /F1 11 0 R >> >> /Contents 8 0 R >>",
            None,
            b"<< /Type /Outlines /First 10 0 R /Last 12 0 R /Count 2 >>",
            b"<< /Title (First bookmark) /Parent 9 0 R /Next 12 0 R /Dest [5 0 R /Fit] >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
            b"<< /Title (Second bookmark) /Parent 9 0 R /Prev 10 0 R /Dest [7 0 R /Fit] >>",
        ]
        for index, content in [(3, b"Opening text."), (5, b"First content."), (7, b"Second content.")]:
            stream = b"BT /F1 12 Tf 10 100 Td (" + content + b") Tj ET"
            objects[index] = b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream"
        pdf = b"%PDF-1.4\n"
        offsets = [0]
        for number, obj in enumerate(objects, 1):
            offsets.append(len(pdf))
            pdf += str(number).encode() + b" 0 obj\n" + obj + b"\nendobj\n"
        xref = len(pdf)
        pdf += b"xref\n0 13\n0000000000 65535 f \n"
        pdf += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets[1:])
        pdf += f"trailer\n<< /Size 13 /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
        sections, _ = app.pdf_to_chapters(pdf)
        self.assertEqual([title for title, _ in sections], ["Opening pages", "First bookmark", "Second bookmark"])
        self.assertIn("Opening text.", sections[0][1])
        self.assertIn("First content.", sections[1][1])
        self.assertIn("Second content.", sections[2][1])

    def test_zip_contains_separate_audio_with_safe_unique_names(self):
        outputs = [("Глава 1: Начало/введение", b"first-mp3"), ("Глава 1: Начало/введение", b"second-mp3")]
        archive = app.chapters_zip(outputs)
        with ZipFile(BytesIO(archive)) as z:
            self.assertEqual(len(z.namelist()), 2)
            self.assertTrue(all("/" not in n and n.endswith(".mp3") for n in z.namelist()))
            self.assertEqual([z.read(n) for n in z.namelist()], [b"first-mp3", b"second-mp3"])


if __name__ == "__main__":
    unittest.main()
