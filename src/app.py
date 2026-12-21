"""
High School Management System API

A FastAPI application for viewing and managing extracurricular activities.
"""

import base64
import copy
import hashlib
import hmac
import json
import os
import re
import secrets
import tempfile
import time
from pathlib import Path
from typing import Literal
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

app = FastAPI(
    title="Mergington High School API",
    description="API for viewing and managing extracurricular activities",
)

APP_DIRECTORY = Path(__file__).parent
ACTIVITIES_FILE = APP_DIRECTORY / "activities.json"
SESSION_COOKIE_NAME = "teacher_session"
SESSION_LIFETIME_SECONDS = 8 * 60 * 60
PASSWORD_HASH_ITERATIONS = 600_000
ACTIVITY_CATEGORIES = {"Academic", "Arts", "Sports", "Technology"}

app.mount(
    "/static",
    StaticFiles(directory=APP_DIRECTORY / "static"),
    name="static",
)


class TeacherCredentials(BaseModel):
    username: str
    password: str


class TeacherProfileUpdate(BaseModel):
    display_name: str = Field(min_length=1, max_length=80)


class TeacherAccountCreate(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    display_name: str = Field(min_length=1, max_length=80)
    role: Literal["admin", "teacher"]
    password: str = Field(min_length=12, max_length=256)


class TeacherAccountUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=80)
    role: Literal["admin", "teacher"] | None = None
    password: str | None = Field(default=None, min_length=12, max_length=256)


class ActivityPayload(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    description: str = Field(min_length=1, max_length=500)
    schedule: str = Field(min_length=1, max_length=160)
    start_time: str
    category: str
    max_participants: int = Field(gt=0, le=500)


class ShortLinkRequest(BaseModel):
    target: Literal["activity", "registration"]


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    password_digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PASSWORD_HASH_ITERATIONS
    )
    return (
        f"pbkdf2_sha256${PASSWORD_HASH_ITERATIONS}"
        f"${salt.hex()}${password_digest.hex()}"
    )


def password_hash_is_valid(password_hash: str) -> bool:
    if not isinstance(password_hash, str):
        return False
    try:
        algorithm, iterations, salt_hex, digest_hex = password_hash.split("$")
        iteration_count = int(iterations)
        salt = bytes.fromhex(salt_hex)
        digest = bytes.fromhex(digest_hex)
    except (ValueError, TypeError):
        return False
    return (
        algorithm == "pbkdf2_sha256"
        and iteration_count == PASSWORD_HASH_ITERATIONS
        and len(salt) == 16
        and len(digest) == 32
    )


def verify_password(password: str, password_hash: str) -> bool:
    if not password_hash_is_valid(password_hash):
        return False

    _, _, salt_hex, digest_hex = password_hash.split("$")
    salt = bytes.fromhex(salt_hex)
    expected_digest = bytes.fromhex(digest_hex)
    actual_digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PASSWORD_HASH_ITERATIONS
    )
    return hmac.compare_digest(actual_digest, expected_digest)


def teacher_accounts_path() -> Path | None:
    value = os.environ.get("TEACHER_ACCOUNTS_FILE")
    return Path(value).expanduser() if value else None


def get_teacher_accounts() -> list[dict]:
    path = teacher_accounts_path()
    if path and path.exists():
        try:
            with path.open(encoding="utf-8") as account_file:
                accounts = json.load(account_file)
        except (OSError, json.JSONDecodeError) as error:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Teacher account file could not be read.",
            ) from error
        if not isinstance(accounts, list):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Teacher account file must contain a list of accounts.",
            )
        usernames = set()
        for account in accounts:
            if not isinstance(account, dict):
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Teacher account file contains an invalid account.",
                )
            username = account.get("username")
            if (
                not isinstance(username, str)
                or not username
                or username in usernames
                or not isinstance(account.get("display_name"), str)
                or not isinstance(account.get("role"), str)
                or account.get("role") not in {"admin", "teacher"}
                or not password_hash_is_valid(account.get("password_hash", ""))
            ):
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Teacher account file contains an invalid account.",
                )
            usernames.add(username)
        return accounts

    username = os.environ.get("TEACHER_USERNAME", "")
    password_hash = os.environ.get("TEACHER_PASSWORD_HASH", "")
    if username and password_hash_is_valid(password_hash):
        return [
            {
                "username": username,
                "display_name": username,
                "role": "admin",
                "password_hash": password_hash,
            }
        ]
    return []


def persist_teacher_accounts(accounts: list[dict]) -> None:
    path = teacher_accounts_path()
    if path is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Set TEACHER_ACCOUNTS_FILE to an external writable JSON file "
                "to manage teacher accounts."
            ),
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as account_file:
            temporary_path = Path(account_file.name)
            json.dump(accounts, account_file, indent=2)
            account_file.write("\n")
            account_file.flush()
            os.fsync(account_file.fileno())
        os.chmod(temporary_path, 0o600)
        os.replace(temporary_path, path)
        temporary_path = None
    finally:
        if temporary_path and temporary_path.exists():
            temporary_path.unlink()


def public_teacher(account: dict) -> dict:
    return {
        "username": account["username"],
        "display_name": account["display_name"],
        "role": account["role"],
    }


def auth_is_configured() -> bool:
    return bool(
        len(os.environ.get("SESSION_SECRET", "")) >= 32
        and get_teacher_accounts()
    )


def create_session_token(username: str) -> str:
    account = next(
        (item for item in get_teacher_accounts() if item["username"] == username),
        None,
    )
    if account is None:
        raise ValueError("Cannot create a session for an unknown teacher.")
    expires_at = int(time.time()) + SESSION_LIFETIME_SECONDS
    session_version = hashlib.sha256(
        account["password_hash"].encode("utf-8")
    ).hexdigest()
    payload = base64.urlsafe_b64encode(
        f"{username}:{expires_at}:{session_version}".encode("utf-8")
    ).decode("ascii").rstrip("=")
    signature = hmac.new(
        os.environ["SESSION_SECRET"].encode("utf-8"),
        payload.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()
    return f"{payload}.{signature}"


def get_authenticated_teacher(request: Request) -> dict | None:
    if len(os.environ.get("SESSION_SECRET", "")) < 32:
        return None

    token = request.cookies.get(SESSION_COOKIE_NAME, "")
    try:
        payload, signature = token.rsplit(".", 1)
        payload_bytes = payload.encode("ascii")
        signature_bytes = bytes.fromhex(signature)
        if len(signature_bytes) != hashlib.sha256().digest_size:
            return None
        expected_signature = hmac.new(
            os.environ["SESSION_SECRET"].encode("utf-8"),
            payload_bytes,
            hashlib.sha256,
        ).digest()
        if not hmac.compare_digest(signature_bytes, expected_signature):
            return None

        payload += "=" * (-len(payload) % 4)
        username, expires_at, session_version = (
            base64.urlsafe_b64decode(payload)
            .decode("utf-8")
            .rsplit(":", 2)
        )
        if int(expires_at) <= int(time.time()):
            return None
    except (ValueError, UnicodeDecodeError, UnicodeEncodeError):
        return None

    account = next(
        (
            account
            for account in get_teacher_accounts()
            if hmac.compare_digest(
                account["username"].encode("utf-8"),
                username.encode("utf-8"),
            )
        ),
        None,
    )
    if account is None:
        return None
    expected_version = hashlib.sha256(
        account["password_hash"].encode("utf-8")
    ).hexdigest()
    return account if hmac.compare_digest(session_version, expected_version) else None


def is_teacher_authenticated(request: Request) -> bool:
    return get_authenticated_teacher(request) is not None


def require_teacher(request: Request) -> dict:
    if not auth_is_configured():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Teacher authentication is not configured.",
        )
    teacher = get_authenticated_teacher(request)
    if teacher is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Teacher login required.",
        )
    return teacher


def require_role(request: Request, role: str) -> dict:
    teacher = require_teacher(request)
    if teacher["role"] != role and teacher["role"] != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator access required.",
        )
    return teacher


def load_activities() -> dict:
    try:
        with ACTIVITIES_FILE.open(encoding="utf-8") as activity_file:
            records = json.load(activity_file)
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(
            f"Unable to load activity records from {ACTIVITIES_FILE}."
        ) from error
    if not isinstance(records, dict):
        raise RuntimeError("The activity file must contain an object.")
    for name, record in records.items():
        if (
            not isinstance(name, str)
            or not name.strip()
            or not isinstance(record, dict)
            or not isinstance(record.get("description"), str)
            or not record["description"].strip()
            or not isinstance(record.get("schedule"), str)
            or not record["schedule"].strip()
            or not isinstance(record.get("start_time"), str)
            or not re.fullmatch(
                r"(?:[01]\d|2[0-3]):[0-5]\d", record["start_time"]
            )
            or not isinstance(record.get("category"), str)
            or record.get("category") not in ACTIVITY_CATEGORIES
            or not isinstance(record.get("max_participants"), int)
            or isinstance(record.get("max_participants"), bool)
            or record["max_participants"] < 1
            or record["max_participants"] > 500
            or not isinstance(record.get("participants"), list)
            or not all(
                isinstance(email, str) for email in record["participants"]
            )
        ):
            raise RuntimeError(f"Invalid activity record: {name!r}.")
    return records


def persist_activities(records: dict) -> None:
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=ACTIVITIES_FILE.parent,
            prefix=f".{ACTIVITIES_FILE.name}.",
            suffix=".tmp",
            delete=False,
        ) as activity_file:
            temporary_path = Path(activity_file.name)
            json.dump(records, activity_file, ensure_ascii=False, indent=2)
            activity_file.write("\n")
            activity_file.flush()
            os.fsync(activity_file.fileno())
        os.replace(temporary_path, ACTIVITIES_FILE)
        temporary_path = None
    finally:
        if temporary_path and temporary_path.exists():
            temporary_path.unlink()


def save_activity_records(records: dict) -> None:
    persist_activities(records)
    activities.clear()
    activities.update(records)


activities = load_activities()


def validate_activity_payload(payload: ActivityPayload) -> None:
    if payload.category not in ACTIVITY_CATEGORIES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Unsupported activity category.",
        )
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", payload.start_time):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="start_time must use 24-hour HH:MM format.",
        )


def activity_slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def activity_name_for_slug(slug: str) -> str:
    matches = [
        name for name in activities if activity_slug(name) == slug
    ]
    if len(matches) != 1:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Activity short link not found.",
        )
    return matches[0]


@app.get("/")
def root(request: Request):
    url = "/static/index.html"
    if request.url.query:
        url = f"{url}?{request.url.query}"
    return RedirectResponse(url=url)


@app.get("/activities")
def get_activities():
    return activities


@app.get("/auth/status")
def get_auth_status(request: Request):
    teacher = get_authenticated_teacher(request)
    return {
        "authenticated": teacher is not None,
        "user": public_teacher(teacher) if teacher else None,
        "account_management_enabled": teacher_accounts_path() is not None,
    }


@app.post("/auth/login")
def teacher_login(credentials: TeacherCredentials, response: Response):
    if not auth_is_configured():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Teacher authentication is not configured.",
        )

    account = next(
        (
            item
            for item in get_teacher_accounts()
            if hmac.compare_digest(
                item["username"].encode("utf-8"),
                credentials.username.encode("utf-8"),
            )
        ),
        None,
    )
    if account is None or not verify_password(
        credentials.password, account["password_hash"]
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )

    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=create_session_token(credentials.username),
        max_age=SESSION_LIFETIME_SECONDS,
        httponly=True,
        secure=os.environ.get("COOKIE_SECURE", "true").lower() == "true",
        samesite="strict",
        path="/",
    )
    return {"authenticated": True, "user": public_teacher(account)}


@app.post("/auth/logout")
def teacher_logout(response: Response):
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        httponly=True,
        secure=os.environ.get("COOKIE_SECURE", "true").lower() == "true",
        samesite="strict",
        path="/",
    )
    return {"authenticated": False}


@app.get("/profile")
def get_profile(request: Request):
    return public_teacher(require_teacher(request))


@app.put("/profile")
def update_profile(profile: TeacherProfileUpdate, request: Request):
    teacher = require_teacher(request)
    accounts = get_teacher_accounts()
    account = next(
        item for item in accounts if item["username"] == teacher["username"]
    )
    account["display_name"] = profile.display_name.strip()
    if not account["display_name"]:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Display name cannot be empty.",
        )
    persist_teacher_accounts(accounts)
    return public_teacher(account)


@app.get("/admin/teachers")
def list_teachers(request: Request):
    require_role(request, "admin")
    return [public_teacher(account) for account in get_teacher_accounts()]


@app.post("/admin/teachers", status_code=status.HTTP_201_CREATED)
def create_teacher(account: TeacherAccountCreate, request: Request):
    require_role(request, "admin")
    username = account.username.strip()
    if not re.fullmatch(r"[A-Za-z0-9._-]{3,64}", username):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Username may contain letters, numbers, dots, underscores, and hyphens.",
        )

    accounts = get_teacher_accounts()
    if any(item["username"] == username for item in accounts):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A teacher with that username already exists.",
        )
    created = {
        "username": username,
        "display_name": account.display_name.strip(),
        "role": account.role,
        "password_hash": hash_password(account.password),
    }
    if not created["display_name"]:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Display name cannot be empty.",
        )
    accounts.append(created)
    persist_teacher_accounts(accounts)
    return public_teacher(created)


@app.put("/admin/teachers/{username}")
def update_teacher(
    username: str, update: TeacherAccountUpdate, request: Request
):
    require_role(request, "admin")
    accounts = get_teacher_accounts()
    account = next(
        (item for item in accounts if item["username"] == username), None
    )
    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Teacher account not found.",
        )

    if update.display_name is not None:
        account["display_name"] = update.display_name.strip()
        if not account["display_name"]:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Display name cannot be empty.",
            )
    if update.role is not None:
        account["role"] = update.role
    if update.password is not None:
        account["password_hash"] = hash_password(update.password)
    if not any(item["role"] == "admin" for item in accounts):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="At least one administrator account must remain.",
        )
    persist_teacher_accounts(accounts)
    return public_teacher(account)


@app.delete("/admin/teachers/{username}")
def delete_teacher(username: str, request: Request):
    current_teacher = require_role(request, "admin")
    if current_teacher["username"] == username:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot remove your own account.",
        )
    accounts = get_teacher_accounts()
    account = next(
        (item for item in accounts if item["username"] == username), None
    )
    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Teacher account not found.",
        )
    remaining = [item for item in accounts if item["username"] != username]
    if account["role"] == "admin" and not any(
        item["role"] == "admin" for item in remaining
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="At least one administrator account must remain.",
        )
    persist_teacher_accounts(remaining)
    return {"message": f"Removed teacher {username}."}


@app.post("/activities/{activity_name}/signup")
def signup_for_activity(activity_name: str, email: str, request: Request):
    require_teacher(request)
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Enter a valid student email address.",
        )
    if activity_name not in activities:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Activity not found",
        )

    updated_activities = copy.deepcopy(activities)
    activity = updated_activities[activity_name]
    if email in activity["participants"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Student is already signed up",
        )
    activity["participants"].append(email)
    save_activity_records(updated_activities)
    return {"message": f"Signed up {email} for {activity_name}"}


@app.delete("/activities/{activity_name}/unregister")
def unregister_from_activity(activity_name: str, email: str, request: Request):
    require_teacher(request)
    if activity_name not in activities:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Activity not found",
        )

    updated_activities = copy.deepcopy(activities)
    activity = updated_activities[activity_name]
    if email not in activity["participants"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Student is not signed up for this activity",
        )
    activity["participants"].remove(email)
    save_activity_records(updated_activities)
    return {"message": f"Unregistered {email} from {activity_name}"}


@app.get("/admin/activities")
def list_managed_activities(request: Request):
    require_role(request, "admin")
    return activities


@app.post("/admin/activities", status_code=status.HTTP_201_CREATED)
def create_activity(payload: ActivityPayload, request: Request):
    require_role(request, "admin")
    validate_activity_payload(payload)
    name = payload.name.strip()
    if not name:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Activity name cannot be empty.",
        )
    if name in activities:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An activity with that name already exists.",
        )
    updated_activities = copy.deepcopy(activities)
    updated_activities[name] = {
        "description": payload.description.strip(),
        "schedule": payload.schedule.strip(),
        "start_time": payload.start_time,
        "category": payload.category,
        "max_participants": payload.max_participants,
        "participants": [],
    }
    save_activity_records(updated_activities)
    return {"message": f"Added {name}.", "activity": activities[name]}


@app.put("/admin/activities/{activity_name}")
def update_activity(
    activity_name: str, payload: ActivityPayload, request: Request
):
    require_role(request, "admin")
    validate_activity_payload(payload)
    if activity_name not in activities:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Activity not found.",
        )
    name = payload.name.strip()
    if not name:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Activity name cannot be empty.",
        )
    if name != activity_name and name in activities:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An activity with that name already exists.",
        )
    updated_activities = copy.deepcopy(activities)
    participants = updated_activities[activity_name]["participants"]
    if payload.max_participants < len(participants):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Capacity cannot be lower than the current participant count.",
        )
    updated = {
        "description": payload.description.strip(),
        "schedule": payload.schedule.strip(),
        "start_time": payload.start_time,
        "category": payload.category,
        "max_participants": payload.max_participants,
        "participants": participants,
    }
    if name != activity_name:
        del updated_activities[activity_name]
    updated_activities[name] = updated
    save_activity_records(updated_activities)
    return {"message": f"Updated {name}.", "activity": updated}


@app.delete("/admin/activities/{activity_name}")
def delete_activity(activity_name: str, request: Request):
    require_role(request, "admin")
    if activity_name not in activities:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Activity not found.",
        )
    updated_activities = copy.deepcopy(activities)
    del updated_activities[activity_name]
    save_activity_records(updated_activities)
    return {"message": f"Removed {activity_name}."}


@app.post("/activities/{activity_name}/short-links")
def create_short_link(
    activity_name: str,
    short_link: ShortLinkRequest,
    request: Request,
):
    require_teacher(request)
    if activity_name not in activities:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Activity not found.",
        )
    slug = activity_slug(activity_name)
    if not slug or sum(activity_slug(name) == slug for name in activities) != 1:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This activity cannot have a unique short link.",
        )
    prefix = "r" if short_link.target == "registration" else "s"
    return {"path": f"/{prefix}/{slug}"}


@app.get("/s/{slug}")
def activity_short_link(slug: str):
    name = activity_name_for_slug(slug)
    return RedirectResponse(url=f"/?activity={quote(name, safe='')}")


@app.get("/r/{slug}")
def registration_short_link(slug: str):
    name = activity_name_for_slug(slug)
    return RedirectResponse(
        url=f"/?activity={quote(name, safe='')}&register=1"
    )
