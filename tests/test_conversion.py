import asyncio
import unittest
from unittest.mock import patch, AsyncMock

import streamlit_app as app


class Progress:
    def progress(self, *args, **kwargs):
        pass


class ConversionTests(unittest.TestCase):
    def test_chapter_progress_stays_within_its_overall_range(self):
        values = []
        class Bar:
            def progress(self, value, **kwargs):
                values.append(value)
        class Speech:
            def __init__(self, *args, **kwargs):
                pass
            async def stream(self):
                yield {"type": "audio", "data": b"audio"}
        with patch.object(app.edge_tts, "Communicate", Speech):
            asyncio.run(app.text_to_mp3("A chapter.", "voice", Bar(), offset=40, end=60))
        self.assertEqual(values, [40, 60])

    def test_timeout_is_retried(self):
        attempts = []

        class Speech:
            def __init__(self, text, voice, **kwargs):
                attempts.append(text)
                self.attempt = len(attempts)

            async def stream(self):
                if self.attempt == 1:
                    raise asyncio.TimeoutError("speech timed out")
                yield {"type": "audio", "data": b"complete"}

        with patch.object(app.edge_tts, "Communicate", Speech), patch.object(app.asyncio, "sleep", new=AsyncMock()):
            result = asyncio.run(app.text_to_mp3("Hello.", "en-US-EmmaNeural", Progress()))
        self.assertEqual(result, b"complete")

    def test_retry_does_not_duplicate_partial_audio(self):
        attempts = []

        class Speech:
            def __init__(self, text, voice, **kwargs):
                attempts.append(text)
                self.attempt = len(attempts)

            async def stream(self):
                if self.attempt == 1:
                    yield {"type": "audio", "data": b"incomplete"}
                    raise ConnectionError("connection dropped")
                yield {"type": "audio", "data": b"complete"}

        with patch.object(app.edge_tts, "Communicate", Speech):
            result = asyncio.run(app.text_to_mp3("Привет, мир.", "ru-RU-SvetlanaNeural", Progress()))
        self.assertEqual(result, b"complete")

    def test_chunks_preserve_words(self):
        requested = []

        class Speech:
            def __init__(self, text, voice, **kwargs):
                requested.append(text)
                self.text = text

            async def stream(self):
                yield {"type": "audio", "data": (self.text + " ").encode("utf-8")}

        with patch.object(app, "CHUNK_SIZE", 15), patch.object(app.edge_tts, "Communicate", Speech):
            result = asyncio.run(app.text_to_mp3("Первое предложение. Второе предложение.", "ru-RU-SvetlanaNeural", Progress()))
        self.assertEqual(result.decode("utf-8").strip(), "Первое предложение. Второе предложение.")
        self.assertTrue(all(word in {"Первое", "предложение.", "Второе"}
                            for part in requested for word in part.split()))

    def test_empty_text_is_rejected(self):
        with patch.object(app.edge_tts, "Communicate", side_effect=AssertionError("Empty text reached speech service")), self.assertRaises(ValueError):
            asyncio.run(app.text_to_mp3(" \n\t", "ru-RU-SvetlanaNeural", Progress()))

    def test_resume_keeps_completed_segments_and_separates_voices(self):
        cache = {}
        failure = [True]
        requests = []

        class Speech:
            def __init__(self, text, voice, **kwargs):
                self.text, self.voice = text, voice
                requests.append((text, voice))

            async def stream(self):
                if self.text == "World." and failure[0]:
                    yield {"type": "audio", "data": b"truncated"}
                    raise ConnectionError("offline")
                yield {"type": "audio", "data": (self.voice + ":" + self.text).encode()}

        with patch.object(app, "CHUNK_SIZE", 6), patch.object(app.edge_tts, "Communicate", Speech), patch.object(app.asyncio, "sleep", new=AsyncMock()):
            with self.assertRaises(ConnectionError):
                asyncio.run(app.text_to_mp3("Hello. World.", "voice-a", Progress(), chunk_cache=cache))
            failure[0] = False
            result = asyncio.run(app.text_to_mp3("Hello. World.", "voice-a", Progress(), chunk_cache=cache))
            self.assertEqual(result, b"voice-a:Hello.voice-a:World.")
            self.assertEqual(requests.count(("Hello.", "voice-a")), 1)
            other = asyncio.run(app.text_to_mp3("Hello. World.", "voice-b", Progress(), chunk_cache=cache))
            self.assertEqual(other, b"voice-b:Hello.voice-b:World.")


if __name__ == "__main__":
    unittest.main()
