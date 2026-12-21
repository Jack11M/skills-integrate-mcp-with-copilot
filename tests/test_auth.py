import os
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from starlette.requests import Request
from starlette.responses import Response

from src.app import (
    TeacherCredentials,
    activities,
    create_session_token,
    hash_password,
    is_teacher_authenticated,
    password_hash_is_valid,
    signup_for_activity,
    teacher_login,
    unregister_from_activity,
    verify_password,
)


class TeacherAuthTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.password = "local-test-password"
        cls.password_hash = hash_password(cls.password)

    def setUp(self):
        self.environment = patch.dict(
            os.environ,
            {
                "TEACHER_USERNAME": "teacher",
                "TEACHER_PASSWORD_HASH": self.password_hash,
                "SESSION_SECRET": "test-secret-with-at-least-32-characters",
                "COOKIE_SECURE": "false",
            },
        )
        self.environment.start()

    def tearDown(self):
        self.environment.stop()

    @staticmethod
    def request_with_cookie(cookie=None):
        headers = []
        if cookie is not None:
            headers.append((b"cookie", f"teacher_session={cookie}".encode()))
        scope = {
            "type": "http",
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": "/",
            "raw_path": b"/",
            "query_string": b"",
            "headers": headers,
            "server": ("testserver", 80),
            "client": ("testclient", 123),
        }
        return Request(scope)

    def test_password_hash_verification(self):
        self.assertTrue(password_hash_is_valid(self.password_hash))
        self.assertTrue(verify_password(self.password, self.password_hash))
        self.assertFalse(verify_password("incorrect", self.password_hash))
        self.assertFalse(password_hash_is_valid("not-a-hash"))

    def test_session_requires_valid_signature_and_expiry(self):
        token = create_session_token("teacher")
        self.assertTrue(is_teacher_authenticated(self.request_with_cookie(token)))
        self.assertFalse(
            is_teacher_authenticated(self.request_with_cookie(token + "tampered"))
        )
        self.assertFalse(is_teacher_authenticated(self.request_with_cookie()))
        self.assertFalse(is_teacher_authenticated(self.request_with_cookie("☃.x")))
        with patch("src.app.time.time", return_value=9_999_999_999):
            self.assertFalse(
                is_teacher_authenticated(self.request_with_cookie(token))
            )

    def test_login_sets_http_only_strict_cookie(self):
        response = Response()
        teacher_login(
            TeacherCredentials(username="teacher", password=self.password),
            response,
        )
        cookie = response.headers["set-cookie"]
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=strict", cookie)
        self.assertIn("teacher_session=", cookie)

    def test_registration_changes_require_teacher_session(self):
        with self.assertRaises(HTTPException) as signup_error:
            signup_for_activity(
                "Chess Club", "new-student@mergington.edu", self.request_with_cookie()
            )
        self.assertEqual(signup_error.exception.status_code, 401)

        with self.assertRaises(HTTPException) as unregister_error:
            unregister_from_activity(
                "Chess Club", "michael@mergington.edu", self.request_with_cookie()
            )
        self.assertEqual(unregister_error.exception.status_code, 401)

        teacher_request = self.request_with_cookie(create_session_token("teacher"))
        signup_for_activity(
            "Chess Club", "new-student@mergington.edu", teacher_request
        )
        self.assertIn(
            "new-student@mergington.edu",
            activities["Chess Club"]["participants"],
        )
        unregister_from_activity(
            "Chess Club", "new-student@mergington.edu", teacher_request
        )


if __name__ == "__main__":
    unittest.main()
