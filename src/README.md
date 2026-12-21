# Mergington High School Activities

The FastAPI application supports public activity browsing and teacher-only
registration, administration, profiles, and account management.

## Features

- Browse activities and participants, search by name or description, filter by
  category, and sort by name or start time.
- Teacher sessions are signed, expire after eight hours, and use secure,
  HttpOnly, SameSite cookies.
- Teachers can register and unregister students and create short links for
  activity pages or registration dialogs.
- Administrators can add, edit, and remove activity records, and manage teacher
  profiles, roles, and password resets.
- Light/dark theme preference persists in the browser.

## Getting started

Install dependencies:

```
pip install fastapi uvicorn
```

Configure a teacher login outside source control. Generate a PBKDF2-SHA256
password hash with:

```
python -c 'import getpass, hashlib, secrets; password=getpass.getpass(); salt=secrets.token_bytes(16); digest=hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600000); print(f"pbkdf2_sha256$600000${salt.hex()}${digest.hex()}")'
```

Set `TEACHER_USERNAME`, `TEACHER_PASSWORD_HASH` to the generated value, and
`SESSION_SECRET` to a random secret of at least 32 characters. Generate the
session secret with `python -c 'import secrets; print(secrets.token_hex(32))'`.
For account profile edits, account creation, and password resets, also set
`TEACHER_ACCOUNTS_FILE` to a writable JSON file outside the repository. If the
file does not exist, the configured teacher is used as the initial
administrator and the file is initialized on the first account change.

The `Secure` cookie flag is enabled by default. For local HTTP development
only, set `COOKIE_SECURE=false`; use HTTPS and leave it enabled in production.
Without valid credentials and a session secret, staff actions are disabled.

Start the app from this directory:

```
cd src
uvicorn app:app --reload
```

The website is at http://localhost:8000, with API documentation at
http://localhost:8000/docs.

## Activity data

Initial records live in `activities.json`, including a category and a 24-hour
`start_time` used for filtering and sorting. The textual `schedule` remains
the user-facing schedule. Administrator changes and student registrations are
written back to this file.

The app only supports activity records in the admin editor; it does not expose
a raw database editor. Activity deletion requires confirmation in the UI.

## Short links

Teachers can copy `/s/<activity-slug>` links to an activity or
`/r/<activity-slug>` links that open its registration dialog. These are local,
deterministic routes handled by this app; they require no external short-link
service or credentials and remain valid while the activity exists.

## API endpoints

| Method | Endpoint | Description |
| --- | --- | --- |
| GET | `/activities` | Public activity and participant list |
| GET | `/auth/status` | Check current teacher session |
| POST | `/auth/login` | Log in with configured teacher credentials |
| POST | `/auth/logout` | Clear the current session |
| GET / PUT | `/profile` | Read or update the signed-in teacher's display name |
| POST | `/activities/{name}/signup?email=...` | Teacher-only student registration |
| DELETE | `/activities/{name}/unregister?email=...` | Teacher-only student unregistration |
| POST | `/activities/{name}/short-links` | Teacher-only short-link creation (`target`: `activity` or `registration`) |
| GET / POST / PUT / DELETE | `/admin/activities` | Admin-only supported activity record operations |
| GET / POST / PUT / DELETE | `/admin/teachers` | Admin-only teacher account and role management |

## Tests

Run the focused API tests from the repository root:

```
python -m unittest discover -s tests -v
```
