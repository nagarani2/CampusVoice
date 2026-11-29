import os
import unittest
from unittest.mock import patch

from app import ai_service, voice_service
from app.auth import PermissionDeniedError
from app.ai_service import AIExtractionError, SpeechTranscript, transcribe_voice_question, synthesize_speech
from tests.m3_helpers import FakeClient, hide_real_api_key
from tests.m4_helpers import InboxTestCase


class VoiceAIServiceTests(unittest.TestCase):
    def setUp(self):
        hide_real_api_key(self)
        os.environ["GEMINI_API_KEY"] = "test-key"

    def test_english_and_telugu_speech_transcription_contracts(self):
        cases = [
            ("English", "When is the exam fee due?", "When is the exam fee due?"),
            ("Telugu", "పరీక్ష ఫీజు ఎప్పుడు?", "When is the exam fee?"),
        ]
        for language, transcript, translated in cases:
            with self.subTest(language=language):
                client = FakeClient(reply=SpeechTranscript(
                    transcript=transcript, english_search_query=translated
                ).model_dump_json())
                with patch.object(ai_service, "_create_client", return_value=client):
                    result = transcribe_voice_question(b"RIFF-test-audio", language)
                self.assertEqual(result.transcript, transcript)
                self.assertEqual(result.english_search_query, translated)
                prompt, audio_part = client.requests[0]["contents"]
                self.assertIn(language, prompt)
                self.assertEqual(audio_part.inline_data.mime_type, "audio/wav")

    def test_empty_audio_and_speech_recognition_failures_are_friendly(self):
        with self.assertRaisesRegex(AIExtractionError, "No audio"):
            transcribe_voice_question(b"", "English")
        with patch.object(ai_service, "_create_client", return_value=FakeClient(error=TimeoutError())):
            with self.assertLogs("app.ai_service"):
                with self.assertRaisesRegex(AIExtractionError, "timed out"):
                    transcribe_voice_question(b"audio", "Telugu")

    def test_tts_output_and_failure(self):
        inline = type("Inline", (), {"data": b"RIFF-WAVE"})()
        part = type("Part", (), {"inline_data": inline})()
        client = FakeClient()
        client.generate_content = lambda **request: (
            client.requests.append(request) or type("Response", (), {"parts": [part]})()
        )
        with patch.object(ai_service, "_create_client", return_value=client):
            self.assertEqual(synthesize_speech("పరీక్ష ఫీజు చెల్లించండి."), b"RIFF-WAVE")
        self.assertEqual(client.requests[0]["model"], "gemini-3.8-flash-tts")
        self.assertEqual(client.requests[0]["config"].response_modalities, ["AUDIO"])
        with patch.object(ai_service, "_create_client", return_value=FakeClient(error=TimeoutError())):
            with self.assertLogs("app.ai_service"):
                with self.assertRaisesRegex(AIExtractionError, "timed out"):
                    synthesize_speech("Short answer")


class VoiceGroundedIntegrationTests(InboxTestCase):
    def test_voice_transcript_flows_through_m7_and_keeps_sources(self):
        transcript = SpeechTranscript(
            transcript="పరీక్ష ఫీజు ఎప్పుడు?",
            english_search_query="When is the exam fee due?",
        )
        answer = {
            "id": 18,
            "question": transcript.transcript,
            "answer": "Pay by 4 December.",
            "sources": [{"title": "Fee Circular", "page_number": 2, "excerpt": "Pay by 2026-12-04."}],
            "status": "answered",
        }
        with patch.object(voice_service, "transcribe_voice_question", return_value=transcript), patch.object(
            voice_service, "submit_question", return_value=answer
        ) as grounded_service:
            actual_transcript, result = voice_service.ask_by_voice(
                self.session, self.current(self.student), b"audio", "Telugu", "voice-token"
            )
        self.assertEqual(actual_transcript, transcript.transcript)
        self.assertEqual(result["sources"][0]["page_number"], 2)
        self.assertEqual(grounded_service.call_args.kwargs["retrieval_question"], transcript.english_search_query)
        self.assertEqual(grounded_service.call_args.args[2], transcript.transcript)

    def test_non_student_is_rejected_before_audio_is_sent_to_gemini(self):
        with patch.object(voice_service, "transcribe_voice_question") as transcribe:
            with self.assertRaises(PermissionDeniedError):
                voice_service.ask_by_voice(
                    self.session, self.current(self.faculty), b"audio", "English", "not-student"
                )
        transcribe.assert_not_called()


if __name__ == "__main__":
    unittest.main()
