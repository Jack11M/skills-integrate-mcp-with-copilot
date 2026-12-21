import copy
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException
from starlette.requests import Request

from src import app as app_module


class ManagementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.admin_hash = app_module.hash_password("admin-test-password")
        cls.teacher_hash = app_module.hash_password("teacher-test-password")

    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.accounts_path = Path(self.temporary_directory.name) / "teachers.json"
        self.accounts_path.write_text(
            json.dumps(
                [
                    {
                        "username": "admin-user",
                        "display_name": "School Admin",
                        "role": "admin",
                        "password_hash": self.admin_hash,
                    },
                    {
                        "username": "teacher-user",
                        "display_name": "Class Teacher",
                        "role": "teacher",
                        "password_hash": self.teacher_hash,
                    },
                ]
            ),
            encoding="utf-8",
        )
        self.environment = patch.dict(
            os.environ,
            {
                "TEACHER_ACCOUNTS_FILE": str(self.accounts_path),
                "SESSION_SECRET": "management-test-secret-longer-than-32",
                "COOKIE_SECURE": "false",
            },
        )
        self.environment.start()

    def tearDown(self):
        self.environment.stop()
        self.temporary_directory.cleanup()

    @staticmethod
    def request_for(username):
        token = app_module.create_session_token(username)
        scope = {
            "type": "http",
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": "/",
            "raw_path": b"/",
            "query_string": b"",
            "headers": [
                (b"cookie", f"teacher_session={token}".encode("ascii"))
            ],
            "server": ("testserver", 80),
            "client": ("testclient", 123),
        }
        return Request(scope)

    @staticmethod
    def activity_payload(name="Study Group", category="Academic"):
        return app_module.ActivityPayload(
            name=name,
            description="Prepare for exams together",
            schedule="Mondays, 4:00 PM - 5:00 PM",
            start_time="16:00",
            category=category,
            max_participants=12,
        )

    def test_activity_file_includes_github_skills_and_categories(self):
        records = app_module.load_activities()
        self.assertIn("GitHub Skills", records)
        self.assertEqual(records["GitHub Skills"]["category"], "Technology")
        self.assertEqual(records["GitHub Skills"]["start_time"], "15:30")
        self.assertTrue(all("category" in record for record in records.values()))

    def test_activity_file_rejects_invalid_record_fields(self):
        invalid_file = Path(self.temporary_directory.name) / "invalid.json"
        invalid_file.write_text(
            json.dumps({"Bad Club": {"category": []}}),
            encoding="utf-8",
        )
        with patch.object(app_module, "ACTIVITIES_FILE", invalid_file):
            with self.assertRaises(RuntimeError):
                app_module.load_activities()

    def test_only_admins_can_create_activity_records(self):
        teacher_request = self.request_for("teacher-user")
        with self.assertRaises(HTTPException) as error:
            app_module.create_activity(
                self.activity_payload(), teacher_request
            )
        self.assertEqual(error.exception.status_code, 403)

        original_activities = app_module.activities
        test_activities = copy.deepcopy(original_activities)
        temporary_file = Path(self.temporary_directory.name) / "activities.json"
        try:
            with (
                patch.object(app_module, "activities", test_activities),
                patch.object(app_module, "ACTIVITIES_FILE", temporary_file),
            ):
                admin_request = self.request_for("admin-user")
                created = app_module.create_activity(
                    self.activity_payload(), admin_request
                )
                self.assertIn("Study Group", app_module.activities)
                self.assertEqual(created["activity"]["participants"], [])

                updated_payload = self.activity_payload(name="Exam Prep")
                app_module.update_activity(
                    "Study Group", updated_payload, admin_request
                )
                self.assertNotIn("Study Group", app_module.activities)
                self.assertIn("Exam Prep", app_module.activities)
                self.assertIn(
                    "Exam Prep",
                    json.loads(temporary_file.read_text(encoding="utf-8")),
                )

                app_module.delete_activity("Exam Prep", admin_request)
                self.assertNotIn("Exam Prep", app_module.activities)
        finally:
            app_module.activities = original_activities

    def test_teacher_cannot_manage_admin_records(self):
        with self.assertRaises(HTTPException) as error:
            app_module.list_managed_activities(self.request_for("teacher-user"))
        self.assertEqual(error.exception.status_code, 403)

    def test_failed_activity_write_does_not_change_live_records(self):
        test_activities = copy.deepcopy(app_module.activities)
        invalid_file = Path(self.temporary_directory.name) / "missing" / "data.json"
        with (
            patch.object(app_module, "activities", test_activities),
            patch.object(app_module, "ACTIVITIES_FILE", invalid_file),
        ):
            before = copy.deepcopy(app_module.activities)
            with self.assertRaises(OSError):
                app_module.create_activity(
                    self.activity_payload(),
                    self.request_for("admin-user"),
                )
            self.assertEqual(app_module.activities, before)

    def test_profile_update_and_password_reset_persist(self):
        admin_request = self.request_for("admin-user")
        previous_teacher_session = self.request_for("teacher-user")
        app_module.update_profile(
            app_module.TeacherProfileUpdate(display_name="Principal"),
            admin_request,
        )
        updated = app_module.update_teacher(
            "teacher-user",
            app_module.TeacherAccountUpdate(
                display_name="New Teacher",
                password="a-new-password-123",
            ),
            admin_request,
        )
        self.assertEqual(updated["display_name"], "New Teacher")
        self.assertNotIn("password_hash", updated)

        stored = json.loads(self.accounts_path.read_text(encoding="utf-8"))
        updated_teacher = next(
            account
            for account in stored
            if account["username"] == "teacher-user"
        )
        self.assertTrue(
            app_module.verify_password(
                "a-new-password-123", updated_teacher["password_hash"]
            )
        )
        self.assertFalse(
            app_module.is_teacher_authenticated(previous_teacher_session)
        )

    def test_teacher_can_copy_local_short_links(self):
        request = self.request_for("teacher-user")
        with patch.object(
            app_module,
            "activities",
            {"GitHub Skills": app_module.load_activities()["GitHub Skills"]},
        ):
            activity_link = app_module.create_short_link(
                "GitHub Skills",
                app_module.ShortLinkRequest(target="activity"),
                request,
            )
            registration_link = app_module.create_short_link(
                "GitHub Skills",
                app_module.ShortLinkRequest(target="registration"),
                request,
            )
            self.assertEqual(activity_link["path"], "/s/github-skills")
            self.assertEqual(registration_link["path"], "/r/github-skills")
            self.assertIn(
                "register=1",
                app_module.registration_short_link("github-skills").headers[
                    "location"
                ],
            )


if __name__ == "__main__":
    unittest.main()
