import os
import time
import unittest
from unittest.mock import patch

import httpx
import jwt
from fastapi.testclient import TestClient

from rag import config
from rag.api import AUDIENCE, ISSUER, app

SECRET = "test-secret-that-is-at-least-32-characters"


def token(secret=SECRET, **changes) -> str:
    claims = {"iss": ISSUER, "aud": AUDIENCE, "sub": "u", "role": "hr", "exp": time.time() + 60}
    claims.update(changes)
    return jwt.encode({k: v for k, v in claims.items() if v is not None}, secret, "HS256")


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        config.GEMINI_API_KEY = ""
        with patch.dict(os.environ, JWT_SECRET=SECRET):
            cls.client = cls.enterClassContext(TestClient(app))

    def ask(self, bearer=None, question="What is the pay range for a Senior Engineer?", **extra):
        headers = {"Authorization": f"Bearer {bearer}"} if bearer else {}
        return self.client.post("/ask", json={"question": question, **extra}, headers=headers)

    def test_role_comes_from_the_token(self):
        self.assertEqual(self.ask(token()).json()["sources"], ["hr/salary-bands.md"])
        self.assertTrue(self.ask(token(role="employee")).json()["refused"])

    def test_role_in_the_body_is_ignored(self):
        self.assertTrue(self.ask(token(role="employee"), role="hr").json()["refused"])

    def test_bad_tokens_are_rejected(self):
        bad = {
            "missing": None,
            "garbage": "abc",
            "wrong secret": token(secret="another-secret-of-at-least-32-characters"),
            "expired": token(exp=time.time() - 5),
            "no expiry": token(exp=None),
            "wrong issuer": token(iss="someone-else"),
            "wrong audience": token(aud="another-service"),
            "no role": token(role=None),
            "unsigned": jwt.encode({"sub": "u", "role": "hr"}, None, "none"),
        }
        for name, value in bad.items():
            with self.subTest(name):
                self.assertEqual(self.ask(value).status_code, 401)

    def test_unknown_role_is_forbidden(self):
        self.assertEqual(self.ask(token(role="admin")).status_code, 403)

    def test_question_length_is_checked(self):
        self.assertEqual(self.ask(token(), question="a").status_code, 422)
        self.assertEqual(self.ask(token(), question="a" * 501).status_code, 422)

    def test_model_failure_returns_503_without_details(self):
        assistant = app.state.assistant
        with patch.object(assistant, "ask", side_effect=httpx.ConnectError("secret detail")):
            response = self.ask(token())
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("secret detail", response.text)

    def test_service_will_not_start_with_a_weak_secret(self):
        with patch.dict(os.environ, JWT_SECRET="short"), self.assertRaises(RuntimeError):
            with TestClient(app):
                pass


if __name__ == "__main__":
    unittest.main()
