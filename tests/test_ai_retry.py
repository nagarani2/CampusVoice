"""Tests for Gemini timeouts, retries and safe error messages.

No test calls the real Gemini API or really waits between retries. The
"LocalServer" tests send real HTTP requests to a pretend Gemini that runs on
this computer.
"""

import importlib
import json
import os
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from google.genai import errors

from app import ai_service
from app.ai_service import AIExtractionError, extract_circular_details
from tests.m3_helpers import ai_details, hide_real_api_key

FAKE_KEY = "fake-key-for-tests"


def api_error(code, message="test"):
    return errors.APIError(code, {"error": {"message": message}})


def good_reply():
    return type("Reply", (), {"text": ai_details().model_dump_json()})()


class SequenceClient:
    """A pretend Gemini client that gives the next outcome on each call."""

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls = 0
        self.models = self

    def __enter__(self):
        return self

    def __exit__(self, *details):
        return False

    def generate_content(self, **request):
        self.calls += 1
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class RetryCase(unittest.TestCase):
    def setUp(self):
        hide_real_api_key(self)
        os.environ["GEMINI_API_KEY"] = FAKE_KEY
        self.sleep = self.start_patch(ai_service, "sleep")
        # Remove the random part so the waiting times are exact.
        self.start_patch(ai_service.random, "random", return_value=0.0)

    def start_patch(self, target, name, *new, **options):
        patcher = patch.object(target, name, *new, **options)
        mock = patcher.start()
        self.addCleanup(patcher.stop)
        return mock

    def waits(self):
        return [call.args[0] for call in self.sleep.call_args_list]

    def extract(self, client):
        with patch.object(ai_service, "_create_client", return_value=client):
            return extract_circular_details("Circular text")

    def extract_error(self, client):
        """Run an extraction that must fail. Return (message, log text)."""
        with self.assertLogs("app.ai_service") as logs:
            with self.assertRaises(AIExtractionError) as caught:
                self.extract(client)
        # "from None" keeps the original error out of any traceback.
        self.assertIsNone(caught.exception.__cause__)
        self.assertTrue(caught.exception.__suppress_context__)
        return str(caught.exception), "\n".join(logs.output)


class RetryTests(RetryCase):
    def test_success_needs_one_call_and_no_wait(self):
        client = SequenceClient(good_reply())
        self.assertEqual(self.extract(client), ai_details())
        self.assertEqual(client.calls, 1)
        self.assertEqual(self.waits(), [])

    def test_recovers_after_one_temporary_error(self):
        for code in (503, 504):
            with self.subTest(code=code):
                self.sleep.reset_mock()
                client = SequenceClient(api_error(code), good_reply())
                with self.assertLogs("app.ai_service"):
                    self.assertEqual(self.extract(client), ai_details())
                self.assertEqual(client.calls, 2)
                self.assertEqual(self.waits(), [2])

    def test_wait_doubles_and_third_try_can_succeed(self):
        client = SequenceClient(api_error(504), api_error(503), good_reply())
        with self.assertLogs("app.ai_service"):
            self.assertEqual(self.extract(client), ai_details())
        self.assertEqual(client.calls, 3)
        self.assertEqual(self.waits(), [2, 4])

    def test_random_part_is_added_to_the_wait(self):
        client = SequenceClient(api_error(503), api_error(503), good_reply())
        with patch.object(ai_service.random, "random", return_value=0.5):
            with self.assertLogs("app.ai_service"):
                self.extract(client)
        self.assertEqual(self.waits(), [2.5, 4.5])

    def test_gives_up_after_three_attempts(self):
        for code in (503, 504):
            with self.subTest(code=code):
                self.sleep.reset_mock()
                client = SequenceClient(*[api_error(code)] * 4)
                message, logs = self.extract_error(client)
                self.assertEqual(client.calls, 3)
                self.assertEqual(self.waits(), [2, 4])  # No wait after the last.
                self.assertIn(f"error {code}", message)
                self.assertIn("Tried 3 times", message)
                self.assertIn("attempt 3 of 3", logs)

    def test_other_errors_are_not_retried(self):
        for code in (400, 401, 403, 404, 409, 429, 500, 502):
            with self.subTest(code=code):
                client = SequenceClient(api_error(code), good_reply())
                message, _ = self.extract_error(client)
                self.assertEqual(client.calls, 1)
                self.assertEqual(self.waits(), [])
                self.assertNotIn("Tried", message)

    def test_stops_when_a_permanent_error_follows(self):
        client = SequenceClient(api_error(503), api_error(403), good_reply())
        message, _ = self.extract_error(client)
        self.assertEqual(client.calls, 2)
        self.assertIn("error 403", message)

    def test_bad_reply_after_retry_is_still_checked(self):
        bad = type("Reply", (), {"text": "not json"})()
        with self.assertRaisesRegex(AIExtractionError, "unexpected format"):
            with self.assertLogs("app.ai_service"):
                self.extract(SequenceClient(api_error(504), bad))


class NetworkErrorTests(RetryCase):
    def libraries(self):
        for name in ("httpx", "httpx2"):
            try:
                yield importlib.import_module(name)
            except ImportError:
                continue

    def test_timeouts_have_their_own_message_and_are_not_retried(self):
        cases = [TimeoutError()]
        for library in self.libraries():
            cases += [library.ReadTimeout("slow"), library.ConnectTimeout("slow")]
        self.assertGreater(len(cases), 1)
        for error in cases:
            with self.subTest(error=repr(error)):
                client = SequenceClient(error, good_reply())
                message, _ = self.extract_error(client)
                self.assertIn("did not reply in time", message)
                self.assertEqual(client.calls, 1)
                self.assertEqual(self.waits(), [])

    def test_connection_errors_have_their_own_message(self):
        cases = [ConnectionError()]
        cases += [library.ConnectError("offline") for library in self.libraries()]
        for error in cases:
            with self.subTest(error=repr(error)):
                message, _ = self.extract_error(SequenceClient(error))
                self.assertIn("Could not connect", message)


class SecretTests(RetryCase):
    def test_api_key_is_never_shown_or_logged(self):
        leaky = f"Consumer 'api_key:{FAKE_KEY}' failed. Key {FAKE_KEY} ?key={FAKE_KEY}"
        for error in (
            api_error(403, leaky),
            api_error(503, leaky),
            api_error(504, leaky),
            RuntimeError(leaky),
            TimeoutError(leaky),
            ConnectionError(leaky),
        ):
            with self.subTest(error=type(error).__name__):
                client = SequenceClient(*[error] * 3)
                message, logs = self.extract_error(client)
                self.assertNotIn(FAKE_KEY, message)
                self.assertNotIn(FAKE_KEY, logs)

    def test_a_shortened_key_in_a_google_message_is_hidden(self):
        message = ai_service._hide_key("Consumer 'api_key:abc123' suspended", FAKE_KEY)
        self.assertEqual(message, "Consumer 'api_key:[hidden]' suspended")

    def test_empty_error_message_is_handled(self):
        message, _ = self.extract_error(SequenceClient(api_error(403, None)))
        self.assertIn("error 403", message)


class ClientSettingsTests(unittest.TestCase):
    def test_timeout_and_retry_settings(self):
        with ai_service._create_client(FAKE_KEY) as client:
            options = client._api_client._http_options
        self.assertEqual(options.timeout, 130_000)
        self.assertEqual(options.headers["X-Server-Timeout"], "120")
        self.assertEqual(options.retry_options.attempts, 1)
        self.assertGreater(options.timeout, ai_service.SERVER_DEADLINE_SECONDS * 1000)


class FakeGeminiHandler(BaseHTTPRequestHandler):
    """Replies with the status codes listed on the server, one per request."""

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self.server.deadlines.append(self.headers.get("X-Server-Timeout"))
        time.sleep(self.server.delay)
        status = self.server.statuses.pop(0)
        if status == 200:
            part = {"text": ai_details().model_dump_json()}
            body = {"candidates": [{"content": {"parts": [part], "role": "model"}}]}
        else:
            body = {"error": {"code": status, "message": "Deadline expired"}}
        data = json.dumps(body).encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except OSError:
            pass  # The app stopped waiting, as the timeout test expects.

    def log_message(self, *details):
        pass  # Keep the test output clean.


class LocalServerTests(RetryCase):
    """Use the real Gemini library, so its own timeouts and retries are tested."""

    def start_server(self, statuses, delay=0.0):
        server = ThreadingHTTPServer(("127.0.0.1", 0), FakeGeminiHandler)
        server.statuses = list(statuses)
        server.delay = delay
        server.deadlines = []
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        # hide_real_api_key restores the environment after each test.
        os.environ["GOOGLE_GEMINI_BASE_URL"] = f"http://127.0.0.1:{server.server_port}"
        os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"
        os.environ.pop("GOOGLE_GENAI_USE_VERTEXAI", None)
        os.environ.pop("GOOGLE_GENAI_USE_ENTERPRISE", None)
        return server

    def test_real_504_replies_are_retried(self):
        server = self.start_server([504, 504, 200])
        with self.assertLogs("app.ai_service"):
            result = extract_circular_details("Circular text")
        self.assertEqual(result, ai_details())
        self.assertEqual(server.deadlines, ["120", "120", "120"])
        self.assertEqual(self.waits(), [2, 4])

    def test_exactly_three_requests_are_sent(self):
        server = self.start_server([503] * 6)
        with self.assertLogs("app.ai_service"):
            with self.assertRaisesRegex(AIExtractionError, "error 503"):
                extract_circular_details("Circular text")
        self.assertEqual(len(server.deadlines), 3)

    def test_real_timeout(self):
        server = self.start_server([200], delay=2.0)
        with patch.object(ai_service, "TIMEOUT_MILLISECONDS", 700):
            with self.assertLogs("app.ai_service"):
                with self.assertRaisesRegex(AIExtractionError, "reply in time"):
                    extract_circular_details("Circular text")
        self.assertEqual(len(server.deadlines), 1)


if __name__ == "__main__":
    unittest.main()
