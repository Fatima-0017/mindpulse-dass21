"""Accounts and check-in history.

Data goes to the database named by DATABASE_URL (Streamlit secrets or an
environment variable). Without one, it goes to a local SQLite file, which suits
development but does not survive a restart on most hosting.
"""
import hashlib
import hmac
import json
import re
import secrets
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Dict, List, Optional

import sqlalchemy as sa

import mailer
from settings import setting

LOCAL_DATABASE_URL = "sqlite:///dass_data.db"
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128
MAX_USERNAME_LENGTH = 40
MAX_EMAIL_LENGTH = 254
MAX_FAILED_SIGN_INS = 5
LOCKOUT_SECONDS = 15 * 60
RESET_CODE_DIGITS = 8
RESET_CODE_SECONDS = 15 * 60
RESET_RESEND_SECONDS = 5 * 60
MAX_RESET_GUESSES = 5

metadata = sa.MetaData()

accounts = sa.Table(
    "accounts",
    metadata,
    sa.Column("id", sa.String(32), primary_key=True),
    # A nickname on accounts made before email sign-in; a copy of the id on newer ones.
    sa.Column("username", sa.String(MAX_USERNAME_LENGTH), nullable=False, unique=True),
    sa.Column("password_hash", sa.Text, nullable=False),
    sa.Column("failed_sign_ins", sa.Integer, nullable=False, default=0),
    sa.Column("locked_until", sa.Float, nullable=False, default=0.0),
    # Added after the first release, so _add_missing_columns must be able to add them.
    sa.Column("email", sa.String(MAX_EMAIL_LENGTH)),
    sa.Column("reset_code_hash", sa.Text),
    sa.Column("reset_sent_at", sa.Float),
    sa.Column("reset_guesses", sa.Integer),
)
email_index = sa.Index("ix_accounts_email", accounts.c.email, unique=True)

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
    url = setting("DATABASE_URL")
    # Hosts hand out postgres:// or postgresql://; SQLAlchemy needs the driver named.
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg2://" + url[len(prefix):]
    return url or LOCAL_DATABASE_URL


def is_temporary() -> bool:
    return database_url() == LOCAL_DATABASE_URL


def _add_missing_columns(engine: sa.Engine) -> None:
    """Brings an accounts table made by an earlier version up to date."""
    existing = {column["name"] for column in sa.inspect(engine).get_columns("accounts")}
    with engine.begin() as conn:
        for column in accounts.columns:
            if column.name not in existing:
                kind = column.type.compile(engine.dialect)
                conn.execute(sa.text(f"ALTER TABLE accounts ADD COLUMN {column.name} {kind}"))
    email_index.create(engine, checkfirst=True)


_setup_lock = threading.Lock()


@lru_cache(maxsize=4)
def _engine_for(url: str) -> sa.Engine:
    # pool_pre_ping replaces connections the database closed while idle.
    options = {} if url.startswith("sqlite") else {
        "pool_pre_ping": True,
        "connect_args": {"connect_timeout": 15},
    }
    engine = sa.create_engine(url, hide_parameters=True, **options)
    metadata.create_all(engine)
    _add_missing_columns(engine)
    return engine


def get_engine() -> sa.Engine:
    with _setup_lock:  # so that two first visitors do not both create the tables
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


def _clean(text: str) -> str:
    return text.replace("\x00", "").strip().lower()  # Postgres rejects NUL


def _check_email(email: str) -> str:
    email = _clean(email)
    if len(email) > MAX_EMAIL_LENGTH or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise AccountError("Enter a full email address, such as name@example.com.")
    return email


def _check_new_password(password: str) -> None:
    if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        raise AccountError(
            f"Choose a password of {MIN_PASSWORD_LENGTH} to {MAX_PASSWORD_LENGTH} characters."
        )


def _find_account(login: str) -> Optional[sa.Row]:
    """Looks up an email address or, for older accounts, a nickname."""
    with get_engine().connect() as conn:
        for column in (accounts.c.email, accounts.c.username):
            row = conn.execute(accounts.select().where(column == _clean(login))).first()
            if row is not None:
                return row
    return None


def _public(row: sa.Row) -> Dict[str, Optional[str]]:
    return {"id": row.id, "name": row.email or row.username, "email": row.email}


def create_account(email: str, password: str) -> Dict[str, Optional[str]]:
    email = _check_email(email)
    _check_new_password(password)
    account_id = uuid.uuid4().hex
    password_hash = _hash_password(password)
    try:
        with get_engine().begin() as conn:
            conn.execute(
                accounts.insert().values(
                    id=account_id, username=account_id, email=email, password_hash=password_hash
                )
            )
    except sa.exc.IntegrityError:
        raise AccountError("There is already an account with that email. Sign in instead.") from None
    return {"id": account_id, "name": email, "email": email}


def add_email(account_id: str, email: str) -> Dict[str, Optional[str]]:
    """Gives an older, nickname-only account an email address."""
    email = _check_email(email)
    try:
        with get_engine().begin() as conn:
            conn.execute(accounts.update().where(accounts.c.id == account_id).values(email=email))
    except sa.exc.IntegrityError:
        raise AccountError("Another account already uses that email.") from None
    return {"id": account_id, "name": email, "email": email}


def sign_in(login: str, password: str) -> Dict[str, Optional[str]]:
    wrong = AccountError("That email and password don't match.")
    if len(password) > MAX_PASSWORD_LENGTH:
        raise wrong
    row = _find_account(login)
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
    return _public(row)


def request_password_reset(email: str) -> None:
    """Emails a reset code if the address has an account. Says nothing either way."""
    email = _check_email(email)
    now = time.time()
    code = f"{secrets.randbelow(10 ** RESET_CODE_DIGITS):0{RESET_CODE_DIGITS}d}"
    code_hash = _hash_password(code)
    with get_engine().begin() as conn:
        # The time limit keeps anyone from flooding an inbox.
        may_send = conn.execute(
            accounts.update()
            .where(
                accounts.c.email == email,
                sa.func.coalesce(accounts.c.reset_sent_at, 0.0) <= now - RESET_RESEND_SECONDS,
            )
            .values(reset_code_hash=code_hash, reset_sent_at=now, reset_guesses=0)
        ).rowcount
    if not may_send:
        return
    try:
        mailer.send(
            email,
            "Your MindPulse code",
            f"Your code to choose a new MindPulse password is {code}\n\n"
            f"It works for {RESET_CODE_SECONDS // 60} minutes. "
            "If you didn't ask for it, you can ignore this email.",
        )
    except mailer.MailError:
        # Let them try again straight away.
        with get_engine().begin() as conn:
            conn.execute(
                accounts.update()
                .where(accounts.c.email == email, accounts.c.reset_code_hash == code_hash)
                .values(reset_code_hash=None, reset_sent_at=None)
            )
        raise


def reset_password(email: str, code: str, new_password: str) -> Dict[str, Optional[str]]:
    """Sets a new password if the emailed code is right, and signs the person in."""
    _check_new_password(new_password)
    wrong = AccountError("That code is wrong or has expired. Check it, or ask for a new one.")
    email = _clean(email)
    code = re.sub(r"\s", "", code)[:RESET_CODE_DIGITS + 1]
    with get_engine().begin() as conn:
        # Count the guess before checking it, as in sign_in.
        counted = conn.execute(
            accounts.update()
            .where(
                accounts.c.email == email,
                accounts.c.reset_code_hash.is_not(None),
                accounts.c.reset_sent_at > time.time() - RESET_CODE_SECONDS,
                accounts.c.reset_guesses < MAX_RESET_GUESSES,
            )
            .values(reset_guesses=accounts.c.reset_guesses + 1)
        ).rowcount
        row = conn.execute(accounts.select().where(accounts.c.email == email)).first()
    if not counted or not _password_matches(code, row.reset_code_hash):
        raise wrong
    with get_engine().begin() as conn:
        used = conn.execute(
            accounts.update()
            .where(accounts.c.id == row.id, accounts.c.reset_code_hash == row.reset_code_hash)
            .values(
                password_hash=_hash_password(new_password),
                reset_code_hash=None,
                failed_sign_ins=0,
                locked_until=0.0,
            )
        ).rowcount
    if not used:
        raise wrong
    return _public(row)


def delete_account(account_id: str) -> None:
    """Removes the account and every check-in saved under it."""
    with get_engine().begin() as conn:
        conn.execute(check_ins.delete().where(check_ins.c.account_id == account_id))
        conn.execute(accounts.delete().where(accounts.c.id == account_id))


# --- CHECK-INS ---
def make_check_in(
    scores: Dict[str, int],
    reflection_note: str = "",
    hesitation_items: Optional[List[Dict]] = None,
    created_at: Optional[datetime] = None,
) -> Dict:
    return {
        # UTC; the app shows it in the person's own time zone.
        "date": (created_at or datetime.now(timezone.utc)).strftime("%Y-%m-%d %H:%M"),
        "Depression": scores["Depression"],
        "Anxiety": scores["Anxiety"],
        "Stress": scores["Stress"],
        "reflection_note": reflection_note.replace("\x00", ""),
        "hesitations": hesitation_items or [],
    }


def save_check_in(account_id: str, check_in: Dict, replaces: Optional[int] = None) -> int:
    """Saves a check-in and returns its id. A retake removes the one it replaces."""
    with get_engine().begin() as conn:
        if replaces is not None:
            conn.execute(
                check_ins.delete().where(check_ins.c.id == replaces, check_ins.c.account_id == account_id)
            )
        result = conn.execute(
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
    return result.inserted_primary_key[0]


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
            "id": row.id,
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
