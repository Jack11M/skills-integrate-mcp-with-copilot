# Mergington High School Activities API

A super simple FastAPI application that allows students to view and sign up for extracurricular activities.

## Features

- View all available extracurricular activities
- Teacher login to register or unregister students

## Getting Started

1. Install the dependencies:

   ```
   pip install fastapi uvicorn
   ```

2. Run the application:

   ```
   cd src
   uvicorn app:app --reload
   ```

3. Open your browser and go to:
   - API documentation: http://localhost:8000/docs
   - Alternative documentation: http://localhost:8000/redoc

## Teacher login configuration

Teacher credentials and the session signing secret must be configured outside
source control. Generate a PBKDF2-SHA256 password hash with:

```
python -c 'import getpass, hashlib, secrets; password=getpass.getpass(); salt=secrets.token_bytes(16); digest=hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600000); print(f"pbkdf2_sha256$600000${salt.hex()}${digest.hex()}")'
```

Set `TEACHER_USERNAME`, `TEACHER_PASSWORD_HASH` to the generated value, and
`SESSION_SECRET` to a random secret of at least 32 characters in the server's
environment. For example, generate a session secret with
`python -c 'import secrets; print(secrets.token_hex(32))'`. The session cookie
uses `Secure`, `HttpOnly`, and `SameSite=Strict` by default. For local HTTP
development only, set `COOKIE_SECURE=false`; use HTTPS and leave it enabled in
production. Without valid configuration, registration and unregistration stay
disabled and the API reports that teacher authentication is not configured.

## API Endpoints

| Method | Endpoint                                                          | Description                                                         |
| ------ | ----------------------------------------------------------------- | ------------------------------------------------------------------- |
| GET    | `/activities`                                                     | Get all activities with their details and current participant count |
| GET    | `/auth/status`                                                     | Check whether the current browser has a teacher session              |
| POST   | `/auth/login`                                                      | Log in with the configured teacher username and password             |
| POST   | `/auth/logout`                                                     | Clear the current teacher session                                     |
| POST   | `/activities/{activity_name}/signup?email=student@mergington.edu` | Teacher-only student registration                                    |
| DELETE | `/activities/{activity_name}/unregister?email=student@mergington.edu` | Teacher-only student unregistration                                 |

## Data Model

The application uses a simple data model with meaningful identifiers:

1. **Activities** - Uses activity name as identifier:

   - Description
   - Schedule
   - Maximum number of participants allowed
   - List of student emails who are signed up

2. **Students** - Uses email as identifier:
   - Name
   - Grade level

All data is stored in memory, which means data will be reset when the server restarts.
