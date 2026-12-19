import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
import jwt
from fastapi.testclient import TestClient

from rag import config
from rag.api import AUDIENCE, ISSUER, app
from tests import files

SECRET = "test-secret-that-is-at-least-32-characters"

GIFT = b"Employees who get married receive a wedding gift of 15,000 rupees from the company."


def token(secret=SECRET, **changes) -> str:
    claims = {"iss": ISSUER, "aud": AUDIENCE, "sub": "u", "role": "hr", "exp": time.time() + 60}
    claims.update(changes)
    return jwt.encode({k: v for k, v in claims.items() if v is not None}, secret, "HS256")


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        config.GEMINI_API_KEY = ""
        config.UPLOADS = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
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

    def upload(self, role="hr", title="Gift Policy", roles=("hr",), data=GIFT):
        return self.client.post(
            "/documents",
            data={"title": title, "roles": list(roles)},
            files={"file": ("../../evil.md", data)},
            headers={"Authorization": f"Bearer {token(role=role)}"},
        )

    def sources(self, role, question="How much is the wedding gift?"):
        return self.ask(token(role=role), question).json()["sources"]

    def test_uploaded_document_follows_its_roles(self):
        response = self.upload(title="Wedding Gift", roles=["hr", "finance"])
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["roles"], ["finance", "hr"])
        self.assertEqual(self.sources("hr"), ["uploads/wedding-gift.md"])
        self.assertEqual(self.sources("finance"), ["uploads/wedding-gift.md"])
        for role in ("employee", "engineering"):
            self.assertNotIn("uploads/wedding-gift.md", self.sources(role))

        # Uploading again with fewer roles takes access away at once.
        self.assertTrue(self.upload(title="Wedding Gift", roles=["hr"]).json()["replaced"])
        self.assertEqual(self.sources("hr"), ["uploads/wedding-gift.md"])
        self.assertNotIn("uploads/wedding-gift.md", self.sources("finance"))

    def test_only_hr_can_upload(self):
        for role in ("employee", "finance", "engineering"):
            with self.subTest(role):
                self.assertEqual(self.upload(role=role, title="Not allowed").status_code, 403)
        self.assertFalse((config.UPLOADS / "not-allowed.md").exists())

    def test_upload_needs_a_token(self):
        response = self.client.post(
            "/documents", data={"title": "Gift", "roles": ["hr"]}, files={"file": ("a.md", GIFT)}
        )
        self.assertEqual(response.status_code, 401)

    def test_upload_problems_are_explained(self):
        for name, change in {
            "unknown role": {"roles": ["hr", "admin"]},
            "short title": {"title": "a"},
            "no text": {"data": b"  "},
        }.items():
            with self.subTest(name):
                response = self.upload(**change)
                self.assertEqual(response.status_code, 422)
                self.assertIsInstance(response.json()["detail"], str)

    def test_picture_in_a_word_file_follows_the_roles(self):
        data = files.word(files.picture(), files.photo())
        body = self.upload(title="Parking", roles=["finance"], data=data).json()
        self.assertEqual((body["pictures"], body["unread_pictures"]), (1, 1))
        question = "How much does a parking permit cost?"
        answer = self.ask(token(role="finance"), question).json()
        self.assertEqual(answer["sources"], ["uploads/parking.md"])
        self.assertIn(files.IN_PICTURE, answer["answer"])
        for role in ("employee", "hr", "engineering"):
            self.assertNotIn("uploads/parking.md", self.sources(role, question))

    def test_failed_embedding_saves_nothing(self):
        index = app.state.assistant.index
        with patch.object(index, "embed", side_effect=httpx.ConnectError("down")):
            self.assertEqual(self.upload(title="Never saved").status_code, 503)
        self.assertFalse((config.UPLOADS / "never-saved.md").exists())

    def test_service_will_not_start_with_a_weak_secret(self):
        with patch.dict(os.environ, JWT_SECRET="short"), self.assertRaises(RuntimeError):
            with TestClient(app):
                pass


if __name__ == "__main__":
    unittest.main()
