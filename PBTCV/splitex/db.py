"""
Isolated database layer for SplitEx (all tables prefixed with splitex_).
Reuses the existing MultiUserDB connection cleanly without altering Budget Tracker tables.
"""
from datetime import datetime, timedelta
import hashlib
import hmac
import re
import secrets
from typing import Any, Dict, List, Optional, Tuple

from splitex.engine import simplify_debts


EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MOBILE_10_REGEX = re.compile(r"^\d{10}$")


def strip_email_domain(email: str) -> str:
    """Return URL-safe prefix before @ from an email address."""
    local_part = (email or "").strip().split("@")[0]
    return re.sub(r"[^a-zA-Z0-9._-]", "", local_part).lower()


def _hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000).hex()
    return f"pbkdf2_sha256${salt}${digest}"


def _verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, salt, expected = stored_hash.split("$", 2)
        if scheme != "pbkdf2_sha256":
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000).hex()
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


class SplitExDB:
    """Manages isolated splitex_* tables on top of MultiUserDB."""

    def __init__(self, base_db: Any):
        self.base_db = base_db
        self.use_postgres = bool(getattr(base_db, "use_postgres", False))
        self._init_tables()

    def _row_to_dict(self, row: Any, keys: List[str]) -> Dict[str, Any]:
        if isinstance(row, dict):
            return dict(row)
        return {k: row[idx] for idx, k in enumerate(keys)}

    def _init_tables(self) -> None:
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            if self.use_postgres:
                stmts = [
                    """
                    CREATE TABLE IF NOT EXISTS public.splitex_users (
                        id SERIAL PRIMARY KEY,
                        name TEXT,
                        email TEXT UNIQUE NOT NULL,
                        password_hash TEXT NOT NULL,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """,
                    """
                    CREATE TABLE IF NOT EXISTS public.splitex_groups (
                        id SERIAL PRIMARY KEY,
                        user_id INTEGER NOT NULL REFERENCES public.splitex_users(id) ON DELETE CASCADE,
                        title TEXT NOT NULL,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """,
                    """
                    CREATE TABLE IF NOT EXISTS public.splitex_members (
                        id SERIAL PRIMARY KEY,
                        group_id INTEGER NOT NULL REFERENCES public.splitex_groups(id) ON DELETE CASCADE,
                        name TEXT NOT NULL,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """,
                    """
                    CREATE TABLE IF NOT EXISTS public.splitex_expenses (
                        id SERIAL PRIMARY KEY,
                        group_id INTEGER NOT NULL REFERENCES public.splitex_groups(id) ON DELETE CASCADE,
                        expense_date TEXT NOT NULL,
                        reason TEXT NOT NULL,
                        amount NUMERIC NOT NULL,
                        paid_by_member_id INTEGER NOT NULL REFERENCES public.splitex_members(id),
                        split_type TEXT DEFAULT 'equal',
                        is_settlement BOOLEAN DEFAULT FALSE,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """,
                    """
                    CREATE TABLE IF NOT EXISTS public.splitex_expense_splits (
                        id SERIAL PRIMARY KEY,
                        expense_id INTEGER NOT NULL REFERENCES public.splitex_expenses(id) ON DELETE CASCADE,
                        member_id INTEGER NOT NULL REFERENCES public.splitex_members(id),
                        share_amount NUMERIC NOT NULL
                    )
                    """,
                    """
                    CREATE TABLE IF NOT EXISTS public.splitex_telegram_states (
                        chat_id BIGINT PRIMARY KEY,
                        active_mode TEXT DEFAULT 'budget',
                        group_id INTEGER,
                        awaiting_field TEXT,
                        draft_date TEXT,
                        draft_reason TEXT,
                        draft_amount NUMERIC,
                        draft_paid_by_member_id INTEGER,
                        draft_split_member_ids TEXT,
                        last_update_id BIGINT,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """,
                    """
                    CREATE TABLE IF NOT EXISTS public.splitex_password_resets (
                        id SERIAL PRIMARY KEY,
                        user_id INTEGER NOT NULL REFERENCES public.splitex_users(id) ON DELETE CASCADE,
                        token TEXT UNIQUE NOT NULL,
                        expires_at TIMESTAMP NOT NULL,
                        is_used BOOLEAN DEFAULT FALSE,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """,
                    "ALTER TABLE public.splitex_groups ADD COLUMN IF NOT EXISTS invite_token TEXT UNIQUE",
                    "ALTER TABLE public.splitex_groups ADD COLUMN IF NOT EXISTS is_settled BOOLEAN DEFAULT FALSE",
                    "ALTER TABLE public.splitex_groups ADD COLUMN IF NOT EXISTS settled_at TIMESTAMP NULL",
                    "ALTER TABLE public.splitex_members ADD COLUMN IF NOT EXISTS email TEXT NULL",
                    "ALTER TABLE public.splitex_members ADD COLUMN IF NOT EXISTS email_prefix TEXT NULL",
                    "ALTER TABLE public.splitex_members ADD COLUMN IF NOT EXISTS mobile_number TEXT NULL",
                    "ALTER TABLE public.splitex_members ADD COLUMN IF NOT EXISTS linked_user_id INTEGER REFERENCES public.splitex_users(id) NULL",
                    "ALTER TABLE public.splitex_members ADD COLUMN IF NOT EXISTS has_full_access BOOLEAN DEFAULT FALSE",
                    "ALTER TABLE public.splitex_members ADD COLUMN IF NOT EXISTS access_level TEXT DEFAULT 'none'",
                    "ALTER TABLE public.splitex_members ADD COLUMN IF NOT EXISTS invite_link TEXT NULL",
                    "ALTER TABLE public.splitex_members ADD COLUMN IF NOT EXISTS upi_id TEXT NULL",
                    "ALTER TABLE public.splitex_telegram_states ADD COLUMN IF NOT EXISTS draft_split_member_ids TEXT",
                    """
                    CREATE TABLE IF NOT EXISTS public.splitex_settlement_requests (
                        id SERIAL PRIMARY KEY,
                        group_id INTEGER NOT NULL REFERENCES public.splitex_groups(id) ON DELETE CASCADE,
                        from_member_id INTEGER NOT NULL REFERENCES public.splitex_members(id) ON DELETE CASCADE,
                        to_member_id INTEGER NOT NULL REFERENCES public.splitex_members(id) ON DELETE CASCADE,
                        amount NUMERIC NOT NULL,
                        payment_method TEXT NOT NULL,
                        upi_id TEXT,
                        status TEXT NOT NULL DEFAULT 'pending_verification',
                        created_by_user_id INTEGER,
                        verified_by_user_id INTEGER,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        verified_at TIMESTAMP
                    )
                    """,
                ]
            else:
                stmts = [
                    """
                    CREATE TABLE IF NOT EXISTS splitex_users (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name TEXT,
                        email TEXT UNIQUE NOT NULL,
                        password_hash TEXT NOT NULL,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """,
                    """
                    CREATE TABLE IF NOT EXISTS splitex_groups (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER NOT NULL REFERENCES splitex_users(id) ON DELETE CASCADE,
                        title TEXT NOT NULL,
                        invite_token TEXT,
                        is_settled INTEGER DEFAULT 0,
                        settled_at TIMESTAMP,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """,
                    """
                    CREATE TABLE IF NOT EXISTS splitex_members (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        group_id INTEGER NOT NULL REFERENCES splitex_groups(id) ON DELETE CASCADE,
                        name TEXT NOT NULL,
                        email TEXT,
                        email_prefix TEXT,
                        mobile_number TEXT,
                        linked_user_id INTEGER REFERENCES splitex_users(id),
                        has_full_access INTEGER DEFAULT 0,
                        access_level TEXT DEFAULT 'none',
                        invite_link TEXT,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """,
                    """
                    CREATE TABLE IF NOT EXISTS splitex_expenses (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        group_id INTEGER NOT NULL REFERENCES splitex_groups(id) ON DELETE CASCADE,
                        expense_date TEXT NOT NULL,
                        reason TEXT NOT NULL,
                        amount REAL NOT NULL,
                        paid_by_member_id INTEGER NOT NULL REFERENCES splitex_members(id),
                        split_type TEXT DEFAULT 'equal',
                        is_settlement INTEGER DEFAULT 0,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """,
                    """
                    CREATE TABLE IF NOT EXISTS splitex_expense_splits (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        expense_id INTEGER NOT NULL REFERENCES splitex_expenses(id) ON DELETE CASCADE,
                        member_id INTEGER NOT NULL REFERENCES splitex_members(id),
                        share_amount REAL NOT NULL
                    )
                    """,
                    """
                    CREATE TABLE IF NOT EXISTS splitex_telegram_states (
                        chat_id INTEGER PRIMARY KEY,
                        active_mode TEXT DEFAULT 'budget',
                        group_id INTEGER,
                        awaiting_field TEXT,
                        draft_date TEXT,
                        draft_reason TEXT,
                        draft_amount REAL,
                        draft_paid_by_member_id INTEGER,
                        draft_split_member_ids TEXT,
                        last_update_id INTEGER,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """,
                    """
                    CREATE TABLE IF NOT EXISTS splitex_password_resets (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER NOT NULL REFERENCES splitex_users(id) ON DELETE CASCADE,
                        token TEXT UNIQUE NOT NULL,
                        expires_at TIMESTAMP NOT NULL,
                        is_used INTEGER DEFAULT 0,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """,
                ]
            for stmt in stmts:
                self.base_db._execute(cursor, stmt)
            if not self.use_postgres:
                cursor.execute("PRAGMA table_info(splitex_telegram_states)")
                cols = [c[1] for c in cursor.fetchall()]
                if "draft_split_member_ids" not in cols:
                    cursor.execute("ALTER TABLE splitex_telegram_states ADD COLUMN draft_split_member_ids TEXT")
                cursor.execute("PRAGMA table_info(splitex_groups)")
                gcols = [c[1] for c in cursor.fetchall()]
                if "invite_token" not in gcols:
                    cursor.execute("ALTER TABLE splitex_groups ADD COLUMN invite_token TEXT")
                if "is_settled" not in gcols:
                    cursor.execute("ALTER TABLE splitex_groups ADD COLUMN is_settled INTEGER DEFAULT 0")
                if "settled_at" not in gcols:
                    cursor.execute("ALTER TABLE splitex_groups ADD COLUMN settled_at TIMESTAMP")
                cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_splitex_groups_invite_token ON splitex_groups(invite_token)")
                cursor.execute("PRAGMA table_info(splitex_members)")
                mcols = [c[1] for c in cursor.fetchall()]
                for col_def in (
                    ("email", "TEXT"),
                    ("email_prefix", "TEXT"),
                    ("mobile_number", "TEXT"),
                    ("linked_user_id", "INTEGER"),
                    ("has_full_access", "INTEGER DEFAULT 0"),
                    ("access_level", "TEXT DEFAULT 'none'"),
                    ("invite_link", "TEXT"),
                    ("upi_id", "TEXT"),
                ):
                    if col_def[0] not in mcols:
                        cursor.execute(f"ALTER TABLE splitex_members ADD COLUMN {col_def[0]} {col_def[1]}")
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS splitex_settlement_requests (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        group_id INTEGER NOT NULL REFERENCES splitex_groups(id) ON DELETE CASCADE,
                        from_member_id INTEGER NOT NULL REFERENCES splitex_members(id) ON DELETE CASCADE,
                        to_member_id INTEGER NOT NULL REFERENCES splitex_members(id) ON DELETE CASCADE,
                        amount REAL NOT NULL,
                        payment_method TEXT NOT NULL,
                        upi_id TEXT,
                        status TEXT NOT NULL DEFAULT 'pending_verification',
                        created_by_user_id INTEGER,
                        verified_by_user_id INTEGER,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        verified_at TIMESTAMP
                    )
                """)

            # Backfill missing invite_token on existing groups
            self.base_db._execute(cursor, "SELECT id FROM splitex_groups WHERE invite_token IS NULL OR TRIM(invite_token) = ''")
            for row in cursor.fetchall():
                gid = row["id"] if isinstance(row, dict) else row[0]
                self.base_db._execute(cursor, "UPDATE splitex_groups SET invite_token = ? WHERE id = ?", (secrets.token_urlsafe(12), gid))
            self.base_db.conn.commit()
        except Exception as e:
            print(f"⚠️ SplitEx table migration error: {e}")
            self.base_db.conn.rollback()

    # ==================== Auth ====================

    def register_user(self, email: str, password: str, name: Optional[str] = None) -> Tuple[bool, Any]:
        clean_email = (email or "").strip().lower()
        clean_name = (name or "").strip() or clean_email.split("@")[0]
        if not EMAIL_REGEX.match(clean_email):
            return False, "Please enter a valid Email ID."
        if len(password or "") < 6:
            return False, "Password must be at least 6 characters."
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            self.base_db._execute(cursor, "SELECT id FROM splitex_users WHERE LOWER(email) = ?", (clean_email,))
            if cursor.fetchone():
                return False, "An account with this Email ID already exists."
            pw_hash = _hash_password(password)
            if self.use_postgres:
                self.base_db._execute(
                    cursor,
                    "INSERT INTO splitex_users (name, email, password_hash) VALUES (?, ?, ?) RETURNING id, name, email",
                    (clean_name, clean_email, pw_hash),
                )
                row = cursor.fetchone()
                user = self._row_to_dict(row, ["id", "name", "email"])
            else:
                self.base_db._execute(
                    cursor,
                    "INSERT INTO splitex_users (name, email, password_hash) VALUES (?, ?, ?)",
                    (clean_name, clean_email, pw_hash),
                )
                user = {"id": cursor.lastrowid, "name": clean_name, "email": clean_email}
            self.base_db.conn.commit()
            return True, user
        except Exception as e:
            self.base_db.conn.rollback()
            return False, f"Registration failed: {e}"

    def authenticate_user(self, email: str, password: str) -> Tuple[bool, Any]:
        clean_email = (email or "").strip().lower()
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            self.base_db._execute(
                cursor,
                "SELECT id, name, email, password_hash FROM splitex_users WHERE LOWER(email) = ?",
                (clean_email,),
            )
            row = cursor.fetchone()
            if not row:
                return False, "Invalid Email ID or password."
            data = self._row_to_dict(row, ["id", "name", "email", "password_hash"])
            if not _verify_password(password or "", data["password_hash"]):
                return False, "Invalid Email ID or password."
            return True, {"id": data["id"], "name": data["name"], "email": data["email"]}
        except Exception as e:
            return False, f"Sign in failed: {e}"

    def get_or_create_user_by_email(self, email: str, name: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Map a Budget Tracker email to its SplitEx user record (auto-creating if needed)."""
        clean_email = (email or "").strip().lower()
        if not clean_email:
            return None
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            self.base_db._execute(
                cursor,
                "SELECT id, name, email FROM splitex_users WHERE LOWER(email) = ?",
                (clean_email,),
            )
            row = cursor.fetchone()
            if row:
                return self._row_to_dict(row, ["id", "name", "email"])
            clean_name = (name or "").strip() or clean_email.split("@")[0]
            pw_hash = _hash_password(secrets.token_urlsafe(24))
            if self.use_postgres:
                self.base_db._execute(
                    cursor,
                    "INSERT INTO splitex_users (name, email, password_hash) VALUES (?, ?, ?) RETURNING id, name, email",
                    (clean_name, clean_email, pw_hash),
                )
                user = self._row_to_dict(cursor.fetchone(), ["id", "name", "email"])
            else:
                self.base_db._execute(
                    cursor,
                    "INSERT INTO splitex_users (name, email, password_hash) VALUES (?, ?, ?)",
                    (clean_name, clean_email, pw_hash),
                )
                user = {"id": cursor.lastrowid, "name": clean_name, "email": clean_email}
            self.base_db.conn.commit()
            return user
        except Exception as e:
            self.base_db.conn.rollback()
            print(f"⚠️ get_or_create_user_by_email error: {e}")
            return None

    # ==================== Groups ====================

    def create_group(self, user_id: int, title: str) -> Tuple[bool, Any]:
        clean_title = (title or "").strip()
        if not clean_title:
            return False, "Please enter a Title."
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            inv_token = secrets.token_urlsafe(12)
            if self.use_postgres:
                self.base_db._execute(
                    cursor,
                    "INSERT INTO splitex_groups (user_id, title, invite_token) VALUES (?, ?, ?) RETURNING id, user_id, title, invite_token, is_settled, settled_at, created_at",
                    (user_id, clean_title, inv_token),
                )
                grp = self._row_to_dict(cursor.fetchone(), ["id", "user_id", "title", "invite_token", "is_settled", "settled_at", "created_at"])
            else:
                self.base_db._execute(
                    cursor,
                    "INSERT INTO splitex_groups (user_id, title, invite_token) VALUES (?, ?, ?)",
                    (user_id, clean_title, inv_token),
                )
                grp = {"id": cursor.lastrowid, "user_id": user_id, "title": clean_title, "invite_token": inv_token, "is_settled": 0, "settled_at": None}
            self.base_db.conn.commit()
            return True, grp
        except Exception as e:
            self.base_db.conn.rollback()
            return False, f"Failed to create group: {e}"

    def get_user_groups(self, user_id: int) -> List[Dict[str, Any]]:
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            self.base_db._execute(
                cursor,
                "SELECT id, user_id, title, invite_token, is_settled, settled_at, created_at FROM splitex_groups WHERE user_id = ? ORDER BY id DESC",
                (user_id,),
            )
            return [self._row_to_dict(r, ["id", "user_id", "title", "invite_token", "is_settled", "settled_at", "created_at"]) for r in cursor.fetchall()]
        except Exception as e:
            print(f"⚠️ get_user_groups error: {e}")
            return []

    def get_accessible_groups(self, user_id: int) -> List[Dict[str, Any]]:
        """Return groups created by user_id plus groups shared with user_id via invite link."""
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            self.base_db._execute(
                cursor,
                """SELECT DISTINCT g.id, g.user_id, g.title, g.invite_token, g.is_settled, g.settled_at, g.created_at
                   FROM splitex_groups g
                   LEFT JOIN splitex_members m ON m.group_id = g.id AND m.linked_user_id = ?
                   WHERE g.user_id = ? OR m.linked_user_id = ?
                   ORDER BY g.id DESC""",
                (user_id, user_id, user_id),
            )
            return [self._row_to_dict(r, ["id", "user_id", "title", "invite_token", "is_settled", "settled_at", "created_at"]) for r in cursor.fetchall()]
        except Exception as e:
            print(f"⚠️ get_accessible_groups error: {e}")
            return []

    def get_all_groups_superadmin(self) -> List[Dict[str, Any]]:
        """Return all SplitEx groups across all users with creator info."""
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            self.base_db._execute(
                cursor,
                """SELECT g.id, g.user_id, g.title, g.invite_token, g.is_settled, g.settled_at, g.created_at,
                          u.name AS creator_name, u.email AS creator_email
                   FROM splitex_groups g
                   LEFT JOIN splitex_users u ON g.user_id = u.id
                   ORDER BY g.id DESC""",
            )
            return [
                self._row_to_dict(r, ["id", "user_id", "title", "invite_token", "is_settled", "settled_at", "created_at", "creator_name", "creator_email"])
                for r in cursor.fetchall()
            ]
        except Exception as e:
            print(f"⚠️ get_all_groups_superadmin error: {e}")
            return []

    def get_group(self, group_id: int, user_id: Optional[int] = None) -> Optional[Dict[str, Any]]:
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            if user_id is not None:
                self.base_db._execute(
                    cursor,
                    """SELECT DISTINCT g.id, g.user_id, g.title, g.invite_token, g.is_settled, g.settled_at, g.created_at
                       FROM splitex_groups g
                       LEFT JOIN splitex_members m ON m.group_id = g.id AND m.linked_user_id = ?
                       WHERE g.id = ? AND (g.user_id = ? OR m.linked_user_id = ?)""",
                    (user_id, group_id, user_id, user_id),
                )
            else:
                self.base_db._execute(
                    cursor,
                    "SELECT id, user_id, title, invite_token, is_settled, settled_at, created_at FROM splitex_groups WHERE id = ?",
                    (group_id,),
                )
            row = cursor.fetchone()
            return self._row_to_dict(row, ["id", "user_id", "title", "invite_token", "is_settled", "settled_at", "created_at"]) if row else None
        except Exception:
            return None

    def get_group_by_invite_token(self, invite_token: str) -> Optional[Dict[str, Any]]:
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            self.base_db._execute(
                cursor,
                "SELECT id, user_id, title, invite_token, is_settled, settled_at, created_at FROM splitex_groups WHERE invite_token = ?",
                ((invite_token or "").strip(),),
            )
            row = cursor.fetchone()
            return self._row_to_dict(row, ["id", "user_id", "title", "invite_token", "is_settled", "settled_at", "created_at"]) if row else None
        except Exception:
            return None

    def mark_group_settled(self, group_id: int) -> bool:
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            settled_val: Any = True if self.use_postgres else 1
            self.base_db._execute(
                cursor,
                "UPDATE splitex_groups SET is_settled = ?, settled_at = CURRENT_TIMESTAMP WHERE id = ?",
                (settled_val, group_id),
            )
            self.base_db.conn.commit()
            return True
        except Exception:
            self.base_db.conn.rollback()
            return False

    def check_and_auto_settle_group(self, group_id: int) -> bool:
        """Auto-mark group settled if it has >=1 expense and all net balances are zero."""
        members = self.get_members(group_id)
        expenses = self.get_group_expenses(group_id)
        if not expenses:
            return False
        transfers = simplify_debts(members, expenses)
        if not transfers:
            return self.mark_group_settled(group_id)
        return False

    # ==================== Members ====================

    def add_member(self, group_id: int, name: str) -> Tuple[bool, str]:
        clean_name = (name or "").strip()
        if not clean_name:
            return False, "Please enter a person's name."
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            self.base_db._execute(
                cursor,
                "SELECT id FROM splitex_members WHERE group_id = ? AND LOWER(name) = ?",
                (group_id, clean_name.lower()),
            )
            if cursor.fetchone():
                return False, f"'{clean_name}' is already added to this group."
            self.base_db._execute(
                cursor,
                "INSERT INTO splitex_members (group_id, name) VALUES (?, ?)",
                (group_id, clean_name),
            )
            self.base_db.conn.commit()
            return True, f"Added {clean_name}."
        except Exception as e:
            self.base_db.conn.rollback()
            return False, f"Failed to add person: {e}"

    def get_members(self, group_id: int) -> List[Dict[str, Any]]:
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            self.base_db._execute(
                cursor,
                """SELECT id, group_id, name, email, email_prefix, mobile_number, linked_user_id, has_full_access, access_level, invite_link, upi_id, created_at
                   FROM splitex_members WHERE group_id = ? ORDER BY id ASC""",
                (group_id,),
            )
            return [
                self._row_to_dict(r, ["id", "group_id", "name", "email", "email_prefix", "mobile_number", "linked_user_id", "has_full_access", "access_level", "invite_link", "upi_id", "created_at"])
                for r in cursor.fetchall()
            ]
        except Exception:
            return []

    def save_member_invite_contact(
        self,
        member_id: int,
        group_id: int,
        email: str,
        mobile_number: str,
        app_base_url: str = "https://family-budget-tracker.onrender.com",
    ) -> Tuple[bool, Any]:
        clean_email = (email or "").strip().lower()
        clean_mobile = re.sub(r"\D", "", (mobile_number or "").strip())
        if not EMAIL_REGEX.match(clean_email):
            return False, "Please enter a valid Email ID."
        if not MOBILE_10_REGEX.match(clean_mobile):
            return False, "Please enter a valid 10-digit mobile number."
        email_prefix = strip_email_domain(clean_email)
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            grp = self.get_group(group_id)
            if not grp:
                return False, "Group not found."
            inv_token = grp.get("invite_token") or secrets.token_urlsafe(12)
            if not grp.get("invite_token"):
                self.base_db._execute(cursor, "UPDATE splitex_groups SET invite_token = ? WHERE id = ?", (inv_token, group_id))
            invite_link = f"{app_base_url.rstrip('/')}/?splitex_invite={inv_token}&user={email_prefix}"
            self.base_db._execute(
                cursor,
                "UPDATE splitex_members SET email = ?, email_prefix = ?, mobile_number = ?, invite_link = ? WHERE id = ? AND group_id = ?",
                (clean_email, email_prefix, clean_mobile, invite_link, member_id, group_id),
            )
            self.base_db.conn.commit()
            return True, {
                "invite_token": inv_token,
                "invite_link": invite_link,
                "email": clean_email,
                "email_prefix": email_prefix,
                "mobile_number": clean_mobile,
            }
        except Exception as e:
            self.base_db.conn.rollback()
            return False, f"Failed to save invite details: {e}"

    def get_member_by_invite_prefix(self, group_id: int, email_prefix: str) -> Optional[Dict[str, Any]]:
        clean_prefix = (email_prefix or "").strip().lower()
        if not clean_prefix:
            return None
        for m in self.get_members(group_id):
            if (m.get("email_prefix") or "").lower() == clean_prefix:
                return m
        return None

    def link_user_to_member(self, group_id: int, user_id: int, email: str, email_prefix: Optional[str] = None) -> None:
        clean_email = (email or "").strip().lower()
        clean_prefix = (email_prefix or strip_email_domain(clean_email)).lower()
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            members = self.get_members(group_id)
            target = None
            for m in members:
                if m.get("linked_user_id") == user_id:
                    return
                if (m.get("email") or "").lower() == clean_email:
                    target = m
                    break
            if not target and clean_prefix:
                for m in members:
                    if (m.get("email_prefix") or "").lower() == clean_prefix:
                        target = m
                        break
            if target:
                self.base_db._execute(
                    cursor,
                    "UPDATE splitex_members SET linked_user_id = ?, email = COALESCE(email, ?), email_prefix = COALESCE(email_prefix, ?) WHERE id = ?",
                    (user_id, clean_email, clean_prefix, target["id"]),
                )
                self.base_db.conn.commit()
        except Exception as e:
            self.base_db.conn.rollback()
            print(f"⚠️ link_user_to_member error: {e}")

    def set_member_access_level(self, member_id: int, group_id: int, level: str) -> bool:
        """Set member access level to 'none', 'add', or 'full'."""
        clean_level = level if level in ("none", "add", "full") else "none"
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            full_val: Any = (clean_level == "full") if self.use_postgres else (1 if clean_level == "full" else 0)
            self.base_db._execute(
                cursor,
                "UPDATE splitex_members SET access_level = ?, has_full_access = ? WHERE id = ? AND group_id = ?",
                (clean_level, full_val, member_id, group_id),
            )
            self.base_db.conn.commit()
            return True
        except Exception:
            self.base_db.conn.rollback()
            return False

    def set_member_access(self, member_id: int, group_id: int, grant: bool) -> bool:
        return self.set_member_access_level(member_id, group_id, "full" if grant else "none")

    def get_user_access_level(self, group_id: int, user_id: int, is_superadmin: bool = False) -> str:
        """Return 'full', 'add', or 'none' for user_id in group_id."""
        if is_superadmin:
            return "full"
        grp = self.get_group(group_id)
        if not grp:
            return "none"
        if grp["user_id"] == user_id:
            return "full"
        for m in self.get_members(group_id):
            if m.get("linked_user_id") == user_id:
                lvl = (m.get("access_level") or "none").lower()
                if lvl == "full" or bool(m.get("has_full_access")):
                    return "full"
                if lvl == "add":
                    return "add"
        return "none"

    def user_has_full_access(self, group_id: int, user_id: int, is_superadmin: bool = False) -> bool:
        return self.get_user_access_level(group_id, user_id, is_superadmin=is_superadmin) == "full"

    # ==================== Password Reset ====================

    def create_password_reset_token(self, email: str) -> Tuple[bool, str]:
        clean_email = (email or "").strip().lower()
        if not EMAIL_REGEX.match(clean_email):
            return False, "Please enter a valid registered Email ID."
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            self.base_db._execute(cursor, "SELECT id FROM splitex_users WHERE LOWER(email) = ?", (clean_email,))
            row = cursor.fetchone()
            if not row:
                return False, "No SplitEx account found with this Email ID."
            user_id = row["id"] if isinstance(row, dict) else row[0]
            token = secrets.token_urlsafe(12)
            expires_at = (datetime.utcnow() + timedelta(minutes=15)).strftime("%Y-%m-%d %H:%M:%S")
            self.base_db._execute(
                cursor,
                "INSERT INTO splitex_password_resets (user_id, token, expires_at) VALUES (?, ?, ?)",
                (user_id, token, expires_at),
            )
            self.base_db.conn.commit()
            return True, token
        except Exception as e:
            self.base_db.conn.rollback()
            return False, f"Failed to generate reset token: {e}"

    def reset_password_with_token(self, token: str, new_password: str) -> Tuple[bool, str]:
        clean_tok = (token or "").strip()
        if not clean_tok:
            return False, "Please paste your Reset Token."
        if len(new_password or "") < 6:
            return False, "New password must be at least 6 characters."
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            self.base_db._execute(
                cursor,
                "SELECT id, user_id, expires_at, is_used FROM splitex_password_resets WHERE token = ?",
                (clean_tok,),
            )
            row = cursor.fetchone()
            if not row:
                return False, "Invalid reset token."
            rec = self._row_to_dict(row, ["id", "user_id", "expires_at", "is_used"])
            if bool(rec["is_used"]):
                return False, "This reset token has already been used."
            exp = rec["expires_at"]
            exp_dt = datetime.fromisoformat(str(exp)) if not isinstance(exp, datetime) else exp
            if exp_dt < datetime.utcnow():
                return False, "This reset token has expired. Please generate a new one."

            pw_hash = _hash_password(new_password)
            used_val: Any = True if self.use_postgres else 1
            self.base_db._execute(cursor, "UPDATE splitex_users SET password_hash = ? WHERE id = ?", (pw_hash, rec["user_id"]))
            self.base_db._execute(cursor, "UPDATE splitex_password_resets SET is_used = ? WHERE id = ?", (used_val, rec["id"]))
            self.base_db.conn.commit()
            return True, "Password reset successfully! You can now Sign In."
        except Exception as e:
            self.base_db.conn.rollback()
            return False, f"Failed to reset password: {e}"

    def delete_member(self, member_id: int, group_id: int) -> Tuple[bool, str]:
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            self.base_db._execute(
                cursor,
                "SELECT id FROM splitex_expenses WHERE group_id = ? AND paid_by_member_id = ? LIMIT 1",
                (group_id, member_id),
            )
            if cursor.fetchone():
                return False, "Cannot remove this person because they paid for an existing expense."
            self.base_db._execute(
                cursor,
                "SELECT id FROM splitex_expense_splits WHERE member_id = ? LIMIT 1",
                (member_id,),
            )
            if cursor.fetchone():
                return False, "Cannot remove this person because they are part of an existing expense split."
            self.base_db._execute(
                cursor,
                "DELETE FROM splitex_members WHERE id = ? AND group_id = ?",
                (member_id, group_id),
            )
            self.base_db.conn.commit()
            return True, "Person removed."
        except Exception as e:
            self.base_db.conn.rollback()
            return False, f"Failed to remove person: {e}"

    # ==================== Expenses & Splits ====================

    def add_expense(
        self,
        group_id: int,
        expense_date: str,
        reason: str,
        amount: float,
        paid_by_member_id: int,
        split_type: str,
        splits: Dict[int, float],
        is_settlement: bool = False,
    ) -> Tuple[bool, str]:
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            settlement_val: Any = bool(is_settlement) if self.use_postgres else (1 if is_settlement else 0)
            if self.use_postgres:
                self.base_db._execute(
                    cursor,
                    """INSERT INTO splitex_expenses
                       (group_id, expense_date, reason, amount, paid_by_member_id, split_type, is_settlement)
                       VALUES (?, ?, ?, ?, ?, ?, ?) RETURNING id""",
                    (group_id, expense_date, reason.strip(), float(amount), paid_by_member_id, split_type, settlement_val),
                )
                row = cursor.fetchone()
                expense_id = row["id"] if isinstance(row, dict) else row[0]
            else:
                self.base_db._execute(
                    cursor,
                    """INSERT INTO splitex_expenses
                       (group_id, expense_date, reason, amount, paid_by_member_id, split_type, is_settlement)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (group_id, expense_date, reason.strip(), float(amount), paid_by_member_id, split_type, settlement_val),
                )
                expense_id = cursor.lastrowid

            for mid, share_amt in splits.items():
                self.base_db._execute(
                    cursor,
                    "INSERT INTO splitex_expense_splits (expense_id, member_id, share_amount) VALUES (?, ?, ?)",
                    (expense_id, int(mid), float(share_amt)),
                )
            self.base_db.conn.commit()
            return True, "Expense saved."
        except Exception as e:
            self.base_db.conn.rollback()
            return False, f"Failed to save expense: {e}"

    def update_expense(
        self,
        expense_id: int,
        group_id: int,
        expense_date: str,
        reason: str,
        amount: float,
        paid_by_member_id: int,
        split_type: str,
        splits: Dict[int, float],
    ) -> Tuple[bool, str]:
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            self.base_db._execute(
                cursor,
                """UPDATE splitex_expenses
                   SET expense_date = ?, reason = ?, amount = ?, paid_by_member_id = ?, split_type = ?
                   WHERE id = ? AND group_id = ?""",
                (expense_date, reason.strip(), float(amount), paid_by_member_id, split_type, expense_id, group_id),
            )
            self.base_db._execute(cursor, "DELETE FROM splitex_expense_splits WHERE expense_id = ?", (expense_id,))
            for mid, share_amt in splits.items():
                self.base_db._execute(
                    cursor,
                    "INSERT INTO splitex_expense_splits (expense_id, member_id, share_amount) VALUES (?, ?, ?)",
                    (expense_id, int(mid), float(share_amt)),
                )
            self.base_db.conn.commit()
            return True, "Expense updated."
        except Exception as e:
            self.base_db.conn.rollback()
            return False, f"Failed to update expense: {e}"

    def delete_expense(self, expense_id: int, group_id: int) -> bool:
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            self.base_db._execute(cursor, "DELETE FROM splitex_expense_splits WHERE expense_id = ?", (expense_id,))
            self.base_db._execute(
                cursor,
                "DELETE FROM splitex_expenses WHERE id = ? AND group_id = ?",
                (expense_id, group_id),
            )
            self.base_db.conn.commit()
            return True
        except Exception:
            self.base_db.conn.rollback()
            return False

    def get_group_expenses(self, group_id: int) -> List[Dict[str, Any]]:
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            self.base_db._execute(
                cursor,
                """SELECT e.id, e.group_id, e.expense_date, e.reason, e.amount,
                          e.paid_by_member_id, m.name AS paid_by_name, e.split_type, e.is_settlement, e.created_at
                   FROM splitex_expenses e
                   JOIN splitex_members m ON e.paid_by_member_id = m.id
                   WHERE e.group_id = ?
                   ORDER BY e.expense_date DESC, e.id DESC""",
                (group_id,),
            )
            expenses = [
                self._row_to_dict(
                    r,
                    ["id", "group_id", "expense_date", "reason", "amount", "paid_by_member_id", "paid_by_name", "split_type", "is_settlement", "created_at"],
                )
                for r in cursor.fetchall()
            ]
            if not expenses:
                return []

            exp_ids = [e["id"] for e in expenses]
            placeholders = ", ".join(["?"] * len(exp_ids))
            self.base_db._execute(
                cursor,
                f"""SELECT s.expense_id, s.member_id, m.name AS member_name, s.share_amount
                    FROM splitex_expense_splits s
                    JOIN splitex_members m ON s.member_id = m.id
                    WHERE s.expense_id IN ({placeholders})""",
                tuple(exp_ids),
            )
            splits_by_exp: Dict[int, List[Dict[str, Any]]] = {eid: [] for eid in exp_ids}
            for sr in cursor.fetchall():
                sd = self._row_to_dict(sr, ["expense_id", "member_id", "member_name", "share_amount"])
                splits_by_exp[sd["expense_id"]].append(sd)

            for exp in expenses:
                exp["splits"] = splits_by_exp.get(exp["id"], [])
            return expenses
        except Exception as e:
            print(f"⚠️ get_group_expenses error: {e}")
            return []

    # ==================== Telegram State ====================

    def get_telegram_state(self, chat_id: int) -> Optional[Dict[str, Any]]:
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            self.base_db._execute(
                cursor,
                """SELECT chat_id, active_mode, group_id, awaiting_field, draft_date, draft_reason,
                          draft_amount, draft_paid_by_member_id, draft_split_member_ids, last_update_id
                   FROM splitex_telegram_states WHERE chat_id = ?""",
                (chat_id,),
            )
            row = cursor.fetchone()
            return (
                self._row_to_dict(
                    row,
                    ["chat_id", "active_mode", "group_id", "awaiting_field", "draft_date", "draft_reason", "draft_amount", "draft_paid_by_member_id", "draft_split_member_ids", "last_update_id"],
                )
                if row
                else None
            )
        except Exception:
            return None

    def upsert_telegram_state(
        self,
        chat_id: int,
        active_mode: str = "budget",
        group_id: Optional[int] = None,
        awaiting_field: Optional[str] = None,
        draft_date: Optional[str] = None,
        draft_reason: Optional[str] = None,
        draft_amount: Optional[float] = None,
        draft_paid_by_member_id: Optional[int] = None,
        draft_split_member_ids: Optional[str] = None,
        last_update_id: Optional[int] = None,
    ) -> bool:
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            sql = (
                """
                INSERT INTO public.splitex_telegram_states
                    (chat_id, active_mode, group_id, awaiting_field, draft_date, draft_reason, draft_amount, draft_paid_by_member_id, draft_split_member_ids, last_update_id, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP)
                ON CONFLICT (chat_id) DO UPDATE SET
                    active_mode = EXCLUDED.active_mode,
                    group_id = EXCLUDED.group_id,
                    awaiting_field = EXCLUDED.awaiting_field,
                    draft_date = EXCLUDED.draft_date,
                    draft_reason = EXCLUDED.draft_reason,
                    draft_amount = EXCLUDED.draft_amount,
                    draft_paid_by_member_id = EXCLUDED.draft_paid_by_member_id,
                    draft_split_member_ids = EXCLUDED.draft_split_member_ids,
                    last_update_id = EXCLUDED.last_update_id,
                    updated_at = CURRENT_TIMESTAMP
                """
                if self.use_postgres
                else """
                INSERT INTO splitex_telegram_states
                    (chat_id, active_mode, group_id, awaiting_field, draft_date, draft_reason, draft_amount, draft_paid_by_member_id, draft_split_member_ids, last_update_id, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(chat_id) DO UPDATE SET
                    active_mode = excluded.active_mode,
                    group_id = excluded.group_id,
                    awaiting_field = excluded.awaiting_field,
                    draft_date = excluded.draft_date,
                    draft_reason = excluded.draft_reason,
                    draft_amount = excluded.draft_amount,
                    draft_paid_by_member_id = excluded.draft_paid_by_member_id,
                    draft_split_member_ids = excluded.draft_split_member_ids,
                    last_update_id = excluded.last_update_id,
                    updated_at = CURRENT_TIMESTAMP
                """
            )
            self.base_db._execute(
                cursor,
                sql,
                (chat_id, active_mode, group_id, awaiting_field, draft_date, draft_reason, draft_amount, draft_paid_by_member_id, draft_split_member_ids, last_update_id),
            )
            self.base_db.conn.commit()
            return True
        except Exception as e:
            self.base_db.conn.rollback()
            print(f"⚠️ upsert_telegram_state error: {e}")
            return False

    # ==================== Settlement Verification Workflow ====================

    def get_user_member_ids(self, group_id: int, user_id: int) -> List[int]:
        """Return all splitex_members.id in group_id linked to user_id."""
        members = self.get_members(group_id)
        return [int(m["id"]) for m in members if m.get("linked_user_id") == user_id]

    def get_group_settlement_requests(self, group_id: int) -> Dict[Tuple[int, int], Dict[str, Any]]:
        """Return active settlement requests keyed by (from_member_id, to_member_id)."""
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            self.base_db._execute(
                cursor,
                """SELECT id, group_id, from_member_id, to_member_id, amount, payment_method, upi_id, status, created_by_user_id, verified_by_user_id, created_at, verified_at
                   FROM splitex_settlement_requests
                   WHERE group_id = ? AND status IN ('pending_verification', 'verified')
                   ORDER BY id DESC""",
                (group_id,),
            )
            keys = [
                "id", "group_id", "from_member_id", "to_member_id", "amount",
                "payment_method", "upi_id", "status", "created_by_user_id",
                "verified_by_user_id", "created_at", "verified_at",
            ]
            out: Dict[Tuple[int, int], Dict[str, Any]] = {}
            for r in cursor.fetchall():
                d = self._row_to_dict(r, keys)
                pair = (int(d["from_member_id"]), int(d["to_member_id"]))
                if pair not in out:
                    out[pair] = d
            return out
        except Exception as e:
            print(f"⚠️ get_group_settlement_requests error: {e}")
            return {}

    def initiate_settlement_request(
        self,
        group_id: int,
        from_member_id: int,
        to_member_id: int,
        amount: float,
        payment_method: str,
        upi_id: Optional[str] = None,
        created_by_user_id: Optional[int] = None,
    ) -> Tuple[bool, str]:
        """Record an offline or online settlement payment awaiting recipient verification."""
        method = (payment_method or "offline").strip().lower()
        if method not in ("offline", "online"):
            return False, "Invalid payment method"
        clean_upi = (upi_id or "").strip() or None
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            # Supersede any prior open request for this pair
            self.base_db._execute(
                cursor,
                """UPDATE splitex_settlement_requests
                   SET status = 'superseded'
                   WHERE group_id = ? AND from_member_id = ? AND to_member_id = ? AND status IN ('pending_verification', 'verified')""",
                (group_id, from_member_id, to_member_id),
            )
            self.base_db._execute(
                cursor,
                """INSERT INTO splitex_settlement_requests
                   (group_id, from_member_id, to_member_id, amount, payment_method, upi_id, status, created_by_user_id)
                   VALUES (?, ?, ?, ?, ?, ?, 'pending_verification', ?)""",
                (group_id, from_member_id, to_member_id, float(amount), method, clean_upi, created_by_user_id),
            )
            if clean_upi:
                self.base_db._execute(
                    cursor,
                    "UPDATE splitex_members SET upi_id = ? WHERE id = ? AND group_id = ?",
                    (clean_upi, to_member_id, group_id),
                )
            self.base_db.conn.commit()
            return True, f"{method.capitalize()} payment submitted for recipient verification."
        except Exception as e:
            self.base_db.conn.rollback()
            return False, f"Failed to initiate settlement: {e}"

    def verify_settlement_request(
        self,
        group_id: int,
        from_member_id: int,
        to_member_id: int,
        verified_by_user_id: Optional[int] = None,
    ) -> Tuple[bool, str]:
        """Mark an open settlement request as verified by the recipient."""
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            self.base_db._execute(
                cursor,
                """UPDATE splitex_settlement_requests
                   SET status = 'verified', verified_by_user_id = ?, verified_at = CURRENT_TIMESTAMP
                   WHERE group_id = ? AND from_member_id = ? AND to_member_id = ? AND status = 'pending_verification'""",
                (verified_by_user_id, group_id, from_member_id, to_member_id),
            )
            self.base_db.conn.commit()
            return True, "Payment receipt verified!"
        except Exception as e:
            self.base_db.conn.rollback()
            return False, f"Failed to verify settlement: {e}"

    def complete_settlement_request(self, group_id: int, from_member_id: int, to_member_id: int) -> None:
        """Mark open settlement requests for (from_member_id, to_member_id) as settled."""
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            self.base_db._execute(
                cursor,
                """UPDATE splitex_settlement_requests
                   SET status = 'settled'
                   WHERE group_id = ? AND from_member_id = ? AND to_member_id = ? AND status IN ('pending_verification', 'verified')""",
                (group_id, from_member_id, to_member_id),
            )
            self.base_db.conn.commit()
        except Exception as e:
            self.base_db.conn.rollback()
            print(f"⚠️ complete_settlement_request error: {e}")
