"""Accounts and check-in history.

Data goes to the database named by DATABASE_URL (Streamlit secrets or an
environment variable). Without one, it goes to a local SQLite file, which suits
development but does not survive a restart on most hosting.
"""
import hashlib
import hmac
import json
import os
import secrets
import time
import uuid
from datetime import datetime, timedelta
from functools import lru_cache
from typing import Dict, List, Optional

import sqlalchemy as sa
import streamlit as st

LOCAL_DATABASE_URL = "sqlite:///dass_data.db"
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128
MAX_USERNAME_LENGTH = 40
MAX_FAILED_SIGN_INS = 5
LOCKOUT_SECONDS = 15 * 60

metadata = sa.MetaData()

accounts = sa.Table(
    "accounts",
    metadata,
    sa.Column("id", sa.String(32), primary_key=True),
    sa.Column("username", sa.String(MAX_USERNAME_LENGTH), nullable=False, unique=True),
    sa.Column("password_hash", sa.Text, nullable=False),
    sa.Column("failed_sign_ins", sa.Integer, nullable=False, default=0),
    sa.Column("locked_until", sa.Float, nullable=False, default=0.0),
)

check_ins = sa.Table(
    "check_ins",
    metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("account_id", sa.ForeignKey("accounts.id"), nullable=False, index=True),
    sa.Column("created_at", sa.String(16), nullable=False),
    sa.Column("depression", sa.Integer, nullable=False),
    sa.Column("anxiety", sa.Integer, nullable=False),
    sa.Column("stress", sa.Integer, nullable=False),
    sa.Column("reflection_note", sa.Text, nullable=False),
    sa.Column("hesitation_json", sa.Text, nullable=False),
)


class AccountError(Exception):
    """A sign-in or sign-up problem whose message can be shown to the person."""


# --- CONNECTION ---
def database_url() -> str:
    url = os.environ.get("DATABASE_URL", "")
    if not url:
        try:
            url = st.secrets.get("DATABASE_URL", "")
        except FileNotFoundError:  # no secrets file, as in local development
            url = ""
    url = url.strip()
    # Hosts hand out postgres:// or postgresql://; SQLAlchemy needs the driver named.
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg2://" + url[len(prefix):]
    return url or LOCAL_DATABASE_URL


def is_temporary() -> bool:
    return database_url() == LOCAL_DATABASE_URL


@lru_cache(maxsize=4)
def _engine_for(url: str) -> sa.Engine:
    # pool_pre_ping replaces connections the database closed while idle.
    options = {} if url.startswith("sqlite") else {
        "pool_pre_ping": True,
        "connect_args": {"connect_timeout": 15},
    }
    engine = sa.create_engine(url, hide_parameters=True, **options)
    metadata.create_all(engine)
    return engine


def get_engine() -> sa.Engine:
    return _engine_for(database_url())


# --- ACCOUNTS ---
def _hash_password(password: str, salt: Optional[bytes] = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=5)
    return f"{salt.hex()}${digest.hex()}"


def _password_matches(password: str, stored: str) -> bool:
    salt = bytes.fromhex(stored.split("$")[0])
    return hmac.compare_digest(_hash_password(password, salt), stored)


# Checked when a nickname does not exist, so that sign-in takes equally long.
_DUMMY_HASH = _hash_password(secrets.token_hex(16))


def _clean_username(username: str) -> str:
    return username.replace("\x00", "").strip().lower()  # Postgres rejects NUL


def create_account(username: str, password: str) -> Dict[str, str]:
    name = _clean_username(username)
    if not name or len(name) > MAX_USERNAME_LENGTH:
        raise AccountError(f"Choose a nickname of 1 to {MAX_USERNAME_LENGTH} characters.")
    if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        raise AccountError(
            f"Choose a password of {MIN_PASSWORD_LENGTH} to {MAX_PASSWORD_LENGTH} characters."
        )
    account = {"id": uuid.uuid4().hex, "username": name}
    password_hash = _hash_password(password)
    try:
        with get_engine().begin() as conn:
            conn.execute(accounts.insert().values(**account, password_hash=password_hash))
    except sa.exc.IntegrityError:
        raise AccountError("That nickname is taken. Try another one.") from None
    return account


def sign_in(username: str, password: str) -> Dict[str, str]:
    wrong = AccountError("That nickname and password don't match.")
    if len(password) > MAX_PASSWORD_LENGTH:
        raise wrong
    with get_engine().connect() as conn:
        row = conn.execute(
            accounts.select().where(accounts.c.username == _clean_username(username))
        ).first()
    if row is None:
        _password_matches(password, _DUMMY_HASH)
        raise wrong

    now = time.time()
    # Count the attempt before checking it, so parallel guesses can't dodge the limit.
    # An expired lock starts a fresh count.
    expired = sa.and_(accounts.c.locked_until > 0, accounts.c.locked_until <= now)
    attempts = sa.case((expired, 1), else_=accounts.c.failed_sign_ins + 1)
    with get_engine().begin() as conn:
        counted = conn.execute(
            accounts.update()
            .where(accounts.c.id == row.id, accounts.c.locked_until <= now)
            .values(
                failed_sign_ins=attempts,
                locked_until=sa.case(
                    (attempts >= MAX_FAILED_SIGN_INS, now + LOCKOUT_SECONDS), else_=0.0
                ),
            )
        ).rowcount
    if not counted:
        raise AccountError("Too many wrong passwords. Wait 15 minutes, then try again.")
    if not _password_matches(password, row.password_hash):
        raise wrong

    with get_engine().begin() as conn:
        conn.execute(
            accounts.update()
            .where(accounts.c.id == row.id)
            .values(failed_sign_ins=0, locked_until=0.0)
        )
    return {"id": row.id, "username": row.username}


# --- CHECK-INS ---
def make_check_in(
    scores: Dict[str, int],
    reflection_note: str = "",
    hesitation_items: Optional[List[Dict]] = None,
    created_at: Optional[datetime] = None,
) -> Dict:
    return {
        "date": (created_at or datetime.now()).strftime("%Y-%m-%d %H:%M"),
        "Depression": scores["Depression"],
        "Anxiety": scores["Anxiety"],
        "Stress": scores["Stress"],
        "reflection_note": reflection_note.replace("\x00", ""),
        "hesitations": hesitation_items or [],
    }


def save_check_in(account_id: str, check_in: Dict) -> None:
    with get_engine().begin() as conn:
        conn.execute(
            check_ins.insert().values(
                account_id=account_id,
                created_at=check_in["date"],
                depression=check_in["Depression"],
                anxiety=check_in["Anxiety"],
                stress=check_in["Stress"],
                reflection_note=check_in["reflection_note"],
                hesitation_json=json.dumps(check_in["hesitations"]),
            )
        )


def get_history(account_id: str) -> List[Dict]:
    """All check-ins for one account, oldest first."""
    with get_engine().connect() as conn:
        rows = conn.execute(
            check_ins.select()
            .where(check_ins.c.account_id == account_id)
            .order_by(check_ins.c.created_at, check_ins.c.id)
        ).all()
    return [
        {
            "date": row.created_at,
            "Depression": row.depression,
            "Anxiety": row.anxiety,
            "Stress": row.stress,
            "reflection_note": row.reflection_note,
            "hesitations": json.loads(row.hesitation_json),
        }
        for row in rows
    ]


def demo_history() -> List[Dict]:
    """Four sample weekly check-ins. They are never written to the database."""
    samples = [
        (28, (16, 14, 24), "Midterm deadlines piling up and not sleeping well."),
        (21, (18, 16, 26), "Feeling burned out and overwhelmed with exams."),
        (14, (12, 10, 18), "Finished exams, catching up on sleep."),
        (7, (8, 6, 12), "Feeling much calmer and more hopeful this week."),
    ]
    now = datetime.now()
    return [
        make_check_in(
            dict(zip(("Depression", "Anxiety", "Stress"), scores)),
            note,
            created_at=now - timedelta(days=days),
        )
        for days, scores, note in samples
    ]
