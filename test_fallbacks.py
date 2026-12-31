import unittest
import tempfile

from pathlib import Path
from unittest.mock import patch, call

import app


class TestFallbacks(unittest.TestCase):

    item = {
        "video_id": "abcdefghijk",
        "url": "https://youtu.be/abcdefghijk",
        "manual": None
    }

    transcript = [
        {
            "text": "This is a test transcript.",
            "start": 0.0,
            "duration": 3.0
        }
    ]

    def test_supadata_native(self):

        with patch.object(
            app.pipeline,
            "fetch_original_captions",
            return_value=None
        ), patch.object(
            app.pipeline,
            "get_supadata_transcript",
            return_value=self.transcript
        ), patch.object(
            app.pipeline,
            "get_whisper_transcript"
        ) as whisper:

            transcript, source = app.retrieve(
                self.item, "test-job"
            )

            self.assertEqual(source, "Supadata Native")
            whisper.assert_not_called()


    def test_supadata_ai(self):

        with patch.object(
            app.pipeline,
            "fetch_original_captions",
            return_value=None
        ), patch.object(
            app.pipeline,
            "get_supadata_transcript",
            side_effect=[None, self.transcript]
        ) as supadata, patch.object(
            app.pipeline,
            "get_whisper_transcript"
        ) as whisper:

            transcript, source = app.retrieve(
                self.item, "test-job"
            )

            self.assertEqual(source, "Supadata AI")

            supadata.assert_has_calls([
                call(self.item["url"], mode="native"),
                call(self.item["url"], mode="generate")
            ])

            whisper.assert_not_called()


    def test_local_whisper(self):

        with tempfile.TemporaryDirectory() as folder:

            base = Path(folder)

            audio = base / "audio"
            audio.mkdir()

            (audio / "abcdefghijk.mp3").touch()

            with patch.object(
                app, "BASE", base
            ), patch.object(
                app.pipeline,
                "fetch_original_captions",
                return_value=None
            ), patch.object(
                app.pipeline,
                "get_supadata_transcript",
                return_value=None
            ), patch.object(
                app.pipeline,
                "get_whisper_transcript",
                return_value=self.transcript
            ) as whisper:

                transcript, source = app.retrieve(
                    self.item, "test-job"
                )

                self.assertEqual(source, "Local Whisper")
                whisper.assert_called_once()


if __name__ == "__main__":
    unittest.main()