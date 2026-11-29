import unittest
from io import BytesIO
from unittest.mock import patch
from pathlib import Path

import streamlit
import edge_tts
from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parents[1] / "streamlit_app.py"


class Speech:
    def __init__(self, text, voice, **kwargs):
        pass

    async def stream(self):
        yield {"type": "audio", "data": b"test-mp3"}


def uploader(contents):
    def upload(label, **kwargs):
        if "TXT" not in label:
            return None
        file = BytesIO(contents)
        file.name = "Russian book.txt"
        return file
    return upload


class StreamlitTests(unittest.TestCase):
    def test_download_survives_rerun_and_disappears_for_changed_voice(self):
        with patch.object(streamlit, "file_uploader", side_effect=uploader("\ufeffПривет, мир.".encode("utf-8"))), patch.object(edge_tts, "Communicate", Speech):
            at = AppTest.from_file(str(APP)).run()
            self.assertFalse(at.exception)
            at.radio[0].set_value("Single MP3").run()
            at.button(key="btn_txt").click().run()
            self.assertFalse(at.exception)
            self.assertEqual(len(at.get("download_button")), 1)
            at.run()
            self.assertEqual(len(at.get("download_button")), 1)
            at.selectbox[0].select("Svetlana (RU Female)").run()
            self.assertEqual(len(at.get("download_button")), 0)

    def test_chapter_zip_and_individual_downloads_survive_rerun(self):
        text = "Вступление.\nГЛАВА 1\nПервая глава.\nГЛАВА 2\nВторая глава.\n"
        with patch.object(streamlit, "file_uploader", side_effect=uploader(text.encode("utf-8"))), patch.object(edge_tts, "Communicate", Speech):
            at = AppTest.from_file(str(APP)).run()
            at.button(key="btn_txt").click().run()
            self.assertFalse(at.exception)
            self.assertEqual(len(at.get("download_button")), 4)
            at.run()
            self.assertEqual(len(at.get("download_button")), 4)

    def test_invalid_text_encoding_is_reported_without_crashing(self):
        with patch.object(streamlit, "file_uploader", side_effect=uploader(b"\xff\xfeinvalid")):
            at = AppTest.from_file(str(APP)).run()
            self.assertFalse(at.exception)
            self.assertIn("UTF-8", at.error[0].value)

    def test_malformed_pdf_is_reported_without_crashing(self):
        def upload(label, **kwargs):
            if "PDF" not in label:
                return None
            file = BytesIO(b"not a PDF")
            file.name = "broken.pdf"
            return file

        with patch.object(streamlit, "file_uploader", side_effect=upload):
            at = AppTest.from_file(str(APP)).run()
            at.button(key="btn_pdf").click().run()
            self.assertFalse(at.exception)
            self.assertIn("Conversion stopped", at.error[0].value)
            self.assertEqual(len(at.get("download_button")), 0)


if __name__ == "__main__":
    unittest.main()
