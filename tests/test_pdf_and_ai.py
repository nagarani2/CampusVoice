"""Tests for PDF checks, text extraction and the Gemini service."""

import json
import os
import unittest
from unittest.mock import patch

from google.genai import errors

from app import ai_service, pdf_service
from app.ai_service import AIExtractionError, extract_circular_details
from app.pdf_service import (
    InvalidUploadError,
    PdfExtractionError,
    check_upload,
    extract_pdf_text,
)
from tests.m3_helpers import FakeClient, ai_details, hide_real_api_key, make_pdf


class PdfTests(unittest.TestCase):
    def test_reads_text(self):
        result = extract_pdf_text(make_pdf())
        self.assertIn("4 December 2026", result.text)
        self.assertEqual(result.empty_pages, [])

    def test_valid_upload_is_accepted(self):
        check_upload("Notice.PDF", make_pdf())

    def test_bad_uploads_are_rejected(self):
        cases = [
            ("notes.txt", make_pdf()),
            ("fake.pdf", b"just some text"),
            ("empty.pdf", b""),
            ("huge.pdf", b"%PDF-" + b"0" * pdf_service.MAX_PDF_BYTES),
        ]
        for name, data in cases:
            with self.subTest(name=name), self.assertRaises(InvalidUploadError):
                check_upload(name, data)

    def test_unusable_pdfs_raise(self):
        cases = {
            "damaged": b"%PDF-1.7\nthis is broken",
            "scanned or blank": make_pdf(text=""),
            "password": make_pdf(password="secret-for-test"),
            "too many pages": make_pdf(pages=pdf_service.MAX_PAGES + 1),
        }
        for name, data in cases.items():
            with self.subTest(case=name), self.assertRaises(PdfExtractionError):
                extract_pdf_text(data)

    def test_too_much_text(self):
        with patch.object(pdf_service, "MAX_TEXT_CHARS", 40):
            with self.assertRaises(PdfExtractionError):
                extract_pdf_text(make_pdf())


class AIServiceTests(unittest.TestCase):
    def setUp(self):
        hide_real_api_key(self)
        os.environ["GEMINI_API_KEY"] = "fake-key-for-tests"
        # Do not really wait between retries.
        patcher = patch.object(ai_service, "sleep")
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_with(self, client):
        with patch.object(ai_service, "_create_client", return_value=client):
            return extract_circular_details("Circular text")

    def test_successful_extraction(self):
        client = FakeClient(reply=ai_details().model_dump_json())
        self.assertEqual(self.run_with(client), ai_details())

        request = client.requests[0]
        self.assertEqual(request["model"], ai_service.DEFAULT_MODEL)
        self.assertIn("Circular text", request["contents"])
        self.assertEqual(request["config"].response_mime_type, "application/json")
        self.assertIn(
            "summary_te", request["config"].response_json_schema["properties"]
        )

    def test_client_settings(self):
        with ai_service._create_client("fake-key-for-tests") as client:
            options = client._api_client._http_options
        self.assertEqual(options.api_version, "v1beta")
        self.assertEqual(options.timeout, ai_service.TIMEOUT_MILLISECONDS)

    def test_model_can_be_changed(self):
        os.environ["GEMINI_MODEL"] = "another-model"
        client = FakeClient(reply=ai_details().model_dump_json())
        self.run_with(client)
        self.assertEqual(client.requests[0]["model"], "another-model")

    def test_missing_key_does_not_call_gemini(self):
        del os.environ["GEMINI_API_KEY"]
        with patch.object(ai_service, "_create_client") as create:
            with self.assertRaisesRegex(AIExtractionError, "not set"):
                extract_circular_details("text")
        create.assert_not_called()

    def test_api_errors_become_friendly_messages(self):
        cases = {400: "API key", 403: "API key", 404: "model", 429: "limit",
                 503: "temporarily"}
        for code, words in cases.items():
            error = errors.APIError(code, {"error": {"message": "test"}})
            with self.subTest(code=code), self.assertLogs("app.ai_service"):
                with self.assertRaisesRegex(AIExtractionError, words):
                    self.run_with(FakeClient(error=error))

    def test_network_error(self):
        with self.assertLogs("app.ai_service"):
            with self.assertRaisesRegex(AIExtractionError, "internet"):
                self.run_with(FakeClient(error=TimeoutError()))

    def test_bad_replies(self):
        incomplete = json.dumps({"title": "Only a title"})
        for reply in (None, "", "not json", incomplete):
            with self.subTest(reply=reply), self.assertRaises(AIExtractionError):
                self.run_with(FakeClient(reply=reply))


if __name__ == "__main__":
    unittest.main()
