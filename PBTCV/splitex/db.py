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
                try:
                    cursor.execute("""
                        SELECT
                            EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name = 'splitex_settlement_requests' AND column_name = 'owed_amount') AS has_sr,
                            EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name = 'splitex_members' AND column_name = 'member_role') AS has_mr,
                            EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name = 'splitex_groups' AND column_name = 'is_frozen') AS has_fr,
                            EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name = 'splitex_users' AND column_name = 'upi_id') AS has_up
                    """)
                    frow = cursor.fetchone()
                    if frow and frow["has_sr"] and frow["has_mr"] and frow["has_fr"] and frow["has_up"]:
                        return
                except Exception:
                    self.base_db.conn.rollback()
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
                    "ALTER TABLE public.splitex_groups ADD COLUMN IF NOT EXISTS is_frozen BOOLEAN DEFAULT FALSE",
                    "ALTER TABLE public.splitex_groups ADD COLUMN IF NOT EXISTS owner_is_member BOOLEAN DEFAULT TRUE",
                    "ALTER TABLE public.splitex_users ADD COLUMN IF NOT EXISTS upi_id TEXT NULL",
                    "ALTER TABLE public.splitex_members ADD COLUMN IF NOT EXISTS email TEXT NULL",
                    "ALTER TABLE public.splitex_members ADD COLUMN IF NOT EXISTS email_prefix TEXT NULL",
                    "ALTER TABLE public.splitex_members ADD COLUMN IF NOT EXISTS mobile_number TEXT NULL",
                    "ALTER TABLE public.splitex_members ADD COLUMN IF NOT EXISTS linked_user_id INTEGER REFERENCES public.splitex_users(id) NULL",
                    "ALTER TABLE public.splitex_members ADD COLUMN IF NOT EXISTS has_full_access BOOLEAN DEFAULT FALSE",
                    "ALTER TABLE public.splitex_members ADD COLUMN IF NOT EXISTS access_level TEXT DEFAULT 'none'",
                    "ALTER TABLE public.splitex_members ADD COLUMN IF NOT EXISTS invite_link TEXT NULL",
                    "ALTER TABLE public.splitex_members ADD COLUMN IF NOT EXISTS upi_id TEXT NULL",
                    "ALTER TABLE public.splitex_members ADD COLUMN IF NOT EXISTS member_role TEXT DEFAULT 'member'",
                    "ALTER TABLE public.splitex_telegram_states ADD COLUMN IF NOT EXISTS draft_split_member_ids TEXT",
                    """
                    CREATE TABLE IF NOT EXISTS public.splitex_settlement_requests (
                        id SERIAL PRIMARY KEY,
                        group_id INTEGER NOT NULL REFERENCES public.splitex_groups(id) ON DELETE CASCADE,
                        from_member_id INTEGER NOT NULL REFERENCES public.splitex_members(id) ON DELETE CASCADE,
                        to_member_id INTEGER NOT NULL REFERENCES public.splitex_members(id) ON DELETE CASCADE,
                        owed_amount NUMERIC NOT NULL,
                        paid_amount NUMERIC NOT NULL,
                        payment_method TEXT NOT NULL,
                        upi_id TEXT,
                        status TEXT NOT NULL DEFAULT 'pending_verification',
                        settlement_type TEXT,
                        created_by_user_id INTEGER,
                        verified_by_user_id INTEGER,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        verified_at TIMESTAMP
                    )
                    """,
                    "ALTER TABLE public.splitex_settlement_requests ADD COLUMN IF NOT EXISTS owed_amount NUMERIC",
                    "ALTER TABLE public.splitex_settlement_requests ADD COLUMN IF NOT EXISTS paid_amount NUMERIC",
                    "ALTER TABLE public.splitex_settlement_requests ADD COLUMN IF NOT EXISTS settlement_type TEXT",
                    """
                    DO $$
                    BEGIN
                        IF EXISTS (
                            SELECT 1 FROM information_schema.columns
                            WHERE table_name = 'splitex_settlement_requests' AND column_name = 'amount'
                        ) THEN
                            ALTER TABLE public.splitex_settlement_requests ALTER COLUMN amount DROP NOT NULL;
                        END IF;
                    END $$;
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
                cursor.execute("PRAGMA table_info(splitex_users)")
                ucols = [c[1] for c in cursor.fetchall()]
                if "upi_id" not in ucols:
                    cursor.execute("ALTER TABLE splitex_users ADD COLUMN upi_id TEXT")
                cursor.execute("PRAGMA table_info(splitex_groups)")
                gcols = [c[1] for c in cursor.fetchall()]
                if "invite_token" not in gcols:
                    cursor.execute("ALTER TABLE splitex_groups ADD COLUMN invite_token TEXT")
                if "is_settled" not in gcols:
                    cursor.execute("ALTER TABLE splitex_groups ADD COLUMN is_settled INTEGER DEFAULT 0")
                if "settled_at" not in gcols:
                    cursor.execute("ALTER TABLE splitex_groups ADD COLUMN settled_at TIMESTAMP")
                if "is_frozen" not in gcols:
                    cursor.execute("ALTER TABLE splitex_groups ADD COLUMN is_frozen INTEGER DEFAULT 0")
                if "owner_is_member" not in gcols:
                    cursor.execute("ALTER TABLE splitex_groups ADD COLUMN owner_is_member INTEGER DEFAULT 1")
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
                    ("member_role", "TEXT DEFAULT 'member'"),
                ):
                    if col_def[0] not in mcols:
                        cursor.execute(f"ALTER TABLE splitex_members ADD COLUMN {col_def[0]} {col_def[1]}")
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS splitex_settlement_requests (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        group_id INTEGER NOT NULL REFERENCES splitex_groups(id) ON DELETE CASCADE,
                        from_member_id INTEGER NOT NULL REFERENCES splitex_members(id) ON DELETE CASCADE,
                        to_member_id INTEGER NOT NULL REFERENCES splitex_members(id) ON DELETE CASCADE,
                        owed_amount REAL NOT NULL,
                        paid_amount REAL NOT NULL,
                        payment_method TEXT NOT NULL,
                        upi_id TEXT,
                        status TEXT NOT NULL DEFAULT 'pending_verification',
                        settlement_type TEXT,
                        created_by_user_id INTEGER,
                        verified_by_user_id INTEGER,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        verified_at TIMESTAMP
                    )
                """)
                cursor.execute("PRAGMA table_info(splitex_settlement_requests)")
                sr_cols = [c[1] for c in cursor.fetchall()]
                for col_def in (
                    ("owed_amount", "REAL"),
                    ("paid_amount", "REAL"),
                    ("settlement_type", "TEXT"),
                ):
                    if col_def[0] not in sr_cols:
                        cursor.execute(f"ALTER TABLE splitex_settlement_requests ADD COLUMN {col_def[0]} {col_def[1]}")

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

    def register_user(self, email: str, password: str, name: Optional[str] = None, upi_id: Optional[str] = None) -> Tuple[bool, Any]:
        clean_email = (email or "").strip().lower()
        clean_name = (name or "").strip() or clean_email.split("@")[0]
        clean_upi = (upi_id or "").strip() or None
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
                    "INSERT INTO splitex_users (name, email, password_hash, upi_id) VALUES (?, ?, ?, ?) RETURNING id, name, email, upi_id",
                    (clean_name, clean_email, pw_hash, clean_upi),
                )
                row = cursor.fetchone()
                user = self._row_to_dict(row, ["id", "name", "email", "upi_id"])
            else:
                self.base_db._execute(
                    cursor,
                    "INSERT INTO splitex_users (name, email, password_hash, upi_id) VALUES (?, ?, ?, ?)",
                    (clean_name, clean_email, pw_hash, clean_upi),
                )
                user = {"id": cursor.lastrowid, "name": clean_name, "email": clean_email, "upi_id": clean_upi}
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
                "SELECT id, name, email, password_hash, upi_id FROM splitex_users WHERE LOWER(email) = ?",
                (clean_email,),
            )
            row = cursor.fetchone()
            if not row:
                return False, "Invalid Email ID or password."
            data = self._row_to_dict(row, ["id", "name", "email", "password_hash", "upi_id"])
            if not _verify_password(password or "", data["password_hash"]):
                return False, "Invalid Email ID or password."
            return True, {"id": data["id"], "name": data["name"], "email": data["email"], "upi_id": data.get("upi_id")}
        except Exception as e:
            return False, f"Sign in failed: {e}"

    def get_user_by_id(self, user_id: int) -> Optional[Dict[str, Any]]:
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            self.base_db._execute(cursor, "SELECT id, name, email, upi_id FROM splitex_users WHERE id = ?", (user_id,))
            row = cursor.fetchone()
            return self._row_to_dict(row, ["id", "name", "email", "upi_id"]) if row else None
        except Exception:
            return None

    def update_user_upi(self, user_id: int, upi_id: str) -> Tuple[bool, str]:
        clean_upi = (upi_id or "").strip()
        if not clean_upi or "@" not in clean_upi:
            return False, "Please enter a valid UPI ID (e.g., name@okicici)."
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            self.base_db._execute(cursor, "UPDATE splitex_users SET upi_id = ? WHERE id = ?", (clean_upi, user_id))
            self.base_db._execute(cursor, "UPDATE splitex_members SET upi_id = ? WHERE linked_user_id = ?", (clean_upi, user_id))
            self.base_db.conn.commit()
            return True, "UPI ID updated."
        except Exception as e:
            self.base_db.conn.rollback()
            return False, f"Failed to update UPI ID: {e}"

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
                "SELECT id, name, email, upi_id FROM splitex_users WHERE LOWER(email) = ?",
                (clean_email,),
            )
            row = cursor.fetchone()
            if row:
                return self._row_to_dict(row, ["id", "name", "email", "upi_id"])
            clean_name = (name or "").strip() or clean_email.split("@")[0]
            pw_hash = _hash_password(secrets.token_urlsafe(24))
            if self.use_postgres:
                self.base_db._execute(
                    cursor,
                    "INSERT INTO splitex_users (name, email, password_hash) VALUES (?, ?, ?) RETURNING id, name, email, upi_id",
                    (clean_name, clean_email, pw_hash),
                )
                user = self._row_to_dict(cursor.fetchone(), ["id", "name", "email", "upi_id"])
            else:
                self.base_db._execute(
                    cursor,
                    "INSERT INTO splitex_users (name, email, password_hash) VALUES (?, ?, ?)",
                    (clean_name, clean_email, pw_hash),
                )
                user = {"id": cursor.lastrowid, "name": clean_name, "email": clean_email, "upi_id": None}
            self.base_db.conn.commit()
            return user
        except Exception as e:
            self.base_db.conn.rollback()
            print(f"⚠️ get_or_create_user_by_email error: {e}")
            return None

    # ==================== Groups ====================

    def create_group(
        self,
        user_id: int,
        title: str,
        join_as_member: bool = True,
        owner_upi_id: Optional[str] = None,
        owner_name: Optional[str] = None,
    ) -> Tuple[bool, Any]:
        clean_title = (title or "").strip()
        if not clean_title:
            return False, "Please enter a Title."
        clean_upi = (owner_upi_id or "").strip() or None
        if join_as_member and (not clean_upi or "@" not in clean_upi):
            return False, "Please enter a valid UPI ID (e.g., name@okicici) to join as a group member."
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            inv_token = secrets.token_urlsafe(12)
            oim_val: Any = bool(join_as_member) if self.use_postgres else (1 if join_as_member else 0)
            frozen_val: Any = False if self.use_postgres else 0
            if self.use_postgres:
                self.base_db._execute(
                    cursor,
                    """INSERT INTO splitex_groups (user_id, title, invite_token, is_frozen, owner_is_member)
                       VALUES (?, ?, ?, ?, ?)
                       RETURNING id, user_id, title, invite_token, is_settled, settled_at, is_frozen, owner_is_member, created_at""",
                    (user_id, clean_title, inv_token, frozen_val, oim_val),
                )
                grp = self._row_to_dict(
                    cursor.fetchone(),
                    ["id", "user_id", "title", "invite_token", "is_settled", "settled_at", "is_frozen", "owner_is_member", "created_at"],
                )
            else:
                self.base_db._execute(
                    cursor,
                    "INSERT INTO splitex_groups (user_id, title, invite_token, is_frozen, owner_is_member) VALUES (?, ?, ?, ?, ?)",
                    (user_id, clean_title, inv_token, frozen_val, oim_val),
                )
                grp = {
                    "id": cursor.lastrowid,
                    "user_id": user_id,
                    "title": clean_title,
                    "invite_token": inv_token,
                    "is_settled": 0,
                    "settled_at": None,
                    "is_frozen": 0,
                    "owner_is_member": 1 if join_as_member else 0,
                }
            if join_as_member:
                u = self.get_user_by_id(user_id)
                member_name = (owner_name or (u.get("name") if u else None) or (u.get("email", "").split("@")[0] if u else "Owner")).strip() or "Owner"
                member_email = u.get("email") if u else None
                email_prefix = strip_email_domain(member_email or "")
                full_val: Any = True if self.use_postgres else 1
                if clean_upi:
                    self.base_db._execute(cursor, "UPDATE splitex_users SET upi_id = ? WHERE id = ?", (clean_upi, user_id))
                self.base_db._execute(
                    cursor,
                    """INSERT INTO splitex_members
                       (group_id, name, email, email_prefix, linked_user_id, has_full_access, access_level, upi_id, member_role)
                       VALUES (?, ?, ?, ?, ?, ?, 'full', ?, 'owner')""",
                    (grp["id"], member_name, member_email, email_prefix, user_id, full_val, clean_upi),
                )
            self.base_db.conn.commit()
            return True, grp
        except Exception as e:
            self.base_db.conn.rollback()
            return False, f"Failed to create group: {e}"

    def delete_group(self, group_id: int, user_id: int, is_superadmin: bool = False) -> Tuple[bool, str]:
        """Delete a group, its expenses/splits/settlements/members, and non-owner member logins not in any other group."""
        grp = self.get_group(group_id)
        if not grp:
            return False, "Group not found."
        if not is_superadmin and grp["user_id"] != user_id:
            return False, "Only the Group Owner or SuperAdmin can delete a group."
        owner_uid = int(grp["user_id"])
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()

            # Collect linked user IDs of non-owner members in this group before deleting members
            self.base_db._execute(
                cursor,
                "SELECT DISTINCT linked_user_id FROM splitex_members WHERE group_id = ? AND linked_user_id IS NOT NULL",
                (group_id,),
            )
            candidate_uids = []
            for row in cursor.fetchall():
                luid = row["linked_user_id"] if isinstance(row, dict) else row[0]
                if luid is not None and int(luid) != owner_uid:
                    candidate_uids.append(int(luid))

            self.base_db._execute(cursor, "DELETE FROM splitex_settlement_requests WHERE group_id = ?", (group_id,))
            self.base_db._execute(
                cursor,
                "DELETE FROM splitex_expense_splits WHERE expense_id IN (SELECT id FROM splitex_expenses WHERE group_id = ?)",
                (group_id,),
            )
            self.base_db._execute(cursor, "DELETE FROM splitex_expenses WHERE group_id = ?", (group_id,))
            self.base_db._execute(cursor, "DELETE FROM splitex_members WHERE group_id = ?", (group_id,))
            self.base_db._execute(cursor, "DELETE FROM splitex_groups WHERE id = ?", (group_id,))

            # Delete login details for non-owner users who are not part of any other remaining group
            for uid in candidate_uids:
                self.base_db._execute(cursor, "SELECT 1 FROM splitex_groups WHERE user_id = ? LIMIT 1", (uid,))
                owns_other = cursor.fetchone() is not None
                self.base_db._execute(cursor, "SELECT 1 FROM splitex_members WHERE linked_user_id = ? LIMIT 1", (uid,))
                in_other_group = cursor.fetchone() is not None
                if not owns_other and not in_other_group:
                    self.base_db._execute(cursor, "DELETE FROM splitex_password_resets WHERE user_id = ?", (uid,))
                    self.base_db._execute(cursor, "DELETE FROM splitex_users WHERE id = ?", (uid,))

            self.base_db.conn.commit()
            return True, "Group deleted."
        except Exception as e:
            self.base_db.conn.rollback()
            return False, f"Failed to delete group: {e}"

    def set_group_frozen(self, group_id: int, frozen: bool) -> bool:
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            val: Any = bool(frozen) if self.use_postgres else (1 if frozen else 0)
            self.base_db._execute(cursor, "UPDATE splitex_groups SET is_frozen = ? WHERE id = ?", (val, group_id))
            self.base_db.conn.commit()
            return True
        except Exception:
            self.base_db.conn.rollback()
            return False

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
                """SELECT DISTINCT g.id, g.user_id, g.title, g.invite_token, g.is_settled, g.settled_at, g.is_frozen, g.owner_is_member, g.created_at
                   FROM splitex_groups g
                   LEFT JOIN splitex_members m ON m.group_id = g.id AND m.linked_user_id = ?
                   WHERE g.user_id = ? OR m.linked_user_id = ?
                   ORDER BY g.id DESC""",
                (user_id, user_id, user_id),
            )
            return [
                self._row_to_dict(r, ["id", "user_id", "title", "invite_token", "is_settled", "settled_at", "is_frozen", "owner_is_member", "created_at"])
                for r in cursor.fetchall()
            ]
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
                """SELECT g.id, g.user_id, g.title, g.invite_token, g.is_settled, g.settled_at, g.is_frozen, g.owner_is_member, g.created_at,
                          u.name AS creator_name, u.email AS creator_email
                   FROM splitex_groups g
                   LEFT JOIN splitex_users u ON g.user_id = u.id
                   ORDER BY g.id DESC""",
            )
            return [
                self._row_to_dict(r, ["id", "user_id", "title", "invite_token", "is_settled", "settled_at", "is_frozen", "owner_is_member", "created_at", "creator_name", "creator_email"])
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
                    """SELECT DISTINCT g.id, g.user_id, g.title, g.invite_token, g.is_settled, g.settled_at, g.is_frozen, g.owner_is_member, g.created_at
                       FROM splitex_groups g
                       LEFT JOIN splitex_members m ON m.group_id = g.id AND m.linked_user_id = ?
                       WHERE g.id = ? AND (g.user_id = ? OR m.linked_user_id = ?)""",
                    (user_id, group_id, user_id, user_id),
                )
            else:
                self.base_db._execute(
                    cursor,
                    "SELECT id, user_id, title, invite_token, is_settled, settled_at, is_frozen, owner_is_member, created_at FROM splitex_groups WHERE id = ?",
                    (group_id,),
                )
            row = cursor.fetchone()
            return self._row_to_dict(row, ["id", "user_id", "title", "invite_token", "is_settled", "settled_at", "is_frozen", "owner_is_member", "created_at"]) if row else None
        except Exception:
            return None

    def get_group_by_invite_token(self, invite_token: str) -> Optional[Dict[str, Any]]:
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            self.base_db._execute(
                cursor,
                "SELECT id, user_id, title, invite_token, is_settled, settled_at, is_frozen, owner_is_member, created_at FROM splitex_groups WHERE invite_token = ?",
                ((invite_token or "").strip(),),
            )
            row = cursor.fetchone()
            return self._row_to_dict(row, ["id", "user_id", "title", "invite_token", "is_settled", "settled_at", "is_frozen", "owner_is_member", "created_at"]) if row else None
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

    def add_member(self, group_id: int, name: str, upi_id: Optional[str] = None, member_role: str = "member") -> Tuple[bool, str]:
        clean_name = (name or "").strip()
        if not clean_name:
            return False, "Please enter a person's name."
        clean_upi = (upi_id or "").strip() or None
        if clean_upi and "@" not in clean_upi:
            return False, "Please enter a valid UPI ID (e.g., name@okicici) or leave it blank."
        clean_role = (member_role or "member").strip().lower()
        if clean_role not in ("member", "admin", "co_owner"):
            clean_role = "member"
        access_lvl = "full" if clean_role in ("admin", "co_owner") else "none"
        full_val: Any = (access_lvl == "full") if self.use_postgres else (1 if access_lvl == "full" else 0)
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
                "INSERT INTO splitex_members (group_id, name, upi_id, member_role, access_level, has_full_access) VALUES (?, ?, ?, ?, ?, ?)",
                (group_id, clean_name, clean_upi, clean_role, access_lvl, full_val),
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
                """SELECT id, group_id, name, email, email_prefix, mobile_number, linked_user_id, has_full_access, access_level, invite_link, upi_id, member_role, created_at
                   FROM splitex_members WHERE group_id = ? ORDER BY id ASC""",
                (group_id,),
            )
            return [
                self._row_to_dict(r, ["id", "group_id", "name", "email", "email_prefix", "mobile_number", "linked_user_id", "has_full_access", "access_level", "invite_link", "upi_id", "member_role", "created_at"])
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

    def link_user_to_member(self, group_id: int, user_id: int, email: str, email_prefix: Optional[str] = None, upi_id: Optional[str] = None) -> None:
        clean_email = (email or "").strip().lower()
        clean_prefix = (email_prefix or strip_email_domain(clean_email)).lower()
        clean_upi = (upi_id or "").strip() or None
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            if clean_upi:
                self.base_db._execute(cursor, "UPDATE splitex_users SET upi_id = ? WHERE id = ?", (clean_upi, user_id))
            else:
                u = self.get_user_by_id(user_id)
                clean_upi = (u.get("upi_id") if u else None) or None

            members = self.get_members(group_id)
            target = None
            for m in members:
                if m.get("linked_user_id") == user_id:
                    if clean_upi and not m.get("upi_id"):
                        self.base_db._execute(cursor, "UPDATE splitex_members SET upi_id = ? WHERE id = ?", (clean_upi, m["id"]))
                        self.base_db.conn.commit()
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
                    """UPDATE splitex_members
                       SET linked_user_id = ?,
                           email = COALESCE(email, ?),
                           email_prefix = COALESCE(email_prefix, ?),
                           upi_id = COALESCE(?, upi_id)
                       WHERE id = ?""",
                    (user_id, clean_email, clean_prefix, clean_upi, target["id"]),
                )
                self.base_db.conn.commit()
        except Exception as e:
            self.base_db.conn.rollback()
            print(f"⚠️ link_user_to_member error: {e}")

    def set_member_access_level(self, member_id: int, group_id: int, level: str) -> bool:
        """Set member access level to 'none', 'add', 'edit', or 'full'."""
        clean_level = level if level in ("none", "add", "edit", "full") else "none"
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

    def set_member_role(self, member_id: int, group_id: int, role: str) -> bool:
        """Delegate member_role: 'member', 'admin', or 'co_owner'."""
        clean_role = role if role in ("member", "admin", "co_owner") else "member"
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            if clean_role in ("admin", "co_owner"):
                full_val: Any = True if self.use_postgres else 1
                self.base_db._execute(
                    cursor,
                    "UPDATE splitex_members SET member_role = ?, access_level = 'full', has_full_access = ? WHERE id = ? AND group_id = ?",
                    (clean_role, full_val, member_id, group_id),
                )
            else:
                self.base_db._execute(
                    cursor,
                    "UPDATE splitex_members SET member_role = 'member' WHERE id = ? AND group_id = ?",
                    (member_id, group_id),
                )
            self.base_db.conn.commit()
            return True
        except Exception:
            self.base_db.conn.rollback()
            return False

    def get_user_permissions(self, group_id: int, user_id: int, is_superadmin: bool = False) -> Dict[str, Any]:
        """Compute complete role & permission flags for user_id in group_id."""
        grp = self.get_group(group_id)
        if not grp:
            return {
                "role": "none", "is_owner": False, "is_co_owner": False, "is_admin": False,
                "is_frozen": False, "access_level": "none",
                "can_delete_group": False, "can_freeze_expenses": False,
                "can_manage_members": False, "can_delegate_co_owner": False,
                "can_delegate_admin": False, "can_grant_access": False,
                "can_add_expense": False, "can_edit_expense": False, "can_delete_expense": False,
            }
        is_frozen = bool(grp.get("is_frozen"))
        is_owner = bool(is_superadmin or grp["user_id"] == user_id)
        member_role = "none"
        access_level = "none"
        for m in self.get_members(group_id):
            if m.get("linked_user_id") == user_id:
                member_role = (m.get("member_role") or "member").lower()
                lvl = (m.get("access_level") or "none").lower()
                if lvl == "full" or bool(m.get("has_full_access")):
                    access_level = "full"
                elif lvl in ("edit", "add"):
                    access_level = lvl
                break

        is_co_owner = (not is_owner) and (member_role == "co_owner")
        is_admin = (not is_owner) and (not is_co_owner) and (member_role == "admin")
        eff_role = "superadmin" if is_superadmin else ("owner" if is_owner else (member_role if member_role != "none" else "none"))

        can_bypass_freeze = is_owner or is_co_owner
        can_manage_members = is_owner or is_co_owner or is_admin

        if is_frozen and not can_bypass_freeze:
            can_add = False
            can_edit = False
            can_del = False
        else:
            can_add = is_owner or is_co_owner or is_admin or access_level in ("add", "edit", "full")
            can_edit = is_owner or is_co_owner or is_admin or access_level in ("edit", "full")
            can_del = is_owner or is_co_owner or is_admin or access_level == "full"

        return {
            "role": eff_role,
            "is_owner": is_owner,
            "is_co_owner": is_co_owner,
            "is_admin": is_admin,
            "is_frozen": is_frozen,
            "access_level": "full" if (is_owner or is_co_owner or is_admin) else access_level,
            "can_delete_group": is_owner,
            "can_freeze_expenses": is_owner or is_co_owner,
            "can_manage_members": can_manage_members,
            "can_delegate_co_owner": is_owner,
            "can_delegate_admin": is_owner or is_co_owner,
            "can_grant_access": can_manage_members,
            "can_add_expense": can_add,
            "can_edit_expense": can_edit,
            "can_delete_expense": can_del,
        }

    def set_member_access(self, member_id: int, group_id: int, grant: bool) -> bool:
        return self.set_member_access_level(member_id, group_id, "full" if grant else "none")

    def get_user_access_level(self, group_id: int, user_id: int, is_superadmin: bool = False) -> str:
        """Return 'full', 'edit', 'add', or 'none' for user_id in group_id (respecting expense freeze)."""
        perms = self.get_user_permissions(group_id, user_id, is_superadmin=is_superadmin)
        if perms["is_frozen"] and not (perms["is_owner"] or perms["is_co_owner"]):
            return "none"
        return perms["access_level"]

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

    # ==================== Settlement Verification Workflow (Full & Partial) ====================

    def get_user_member_ids(self, group_id: int, user_id: int) -> List[int]:
        """Return all splitex_members.id in group_id linked to user_id."""
        return [int(m["id"]) for m in self.get_members(group_id) if m.get("linked_user_id") == user_id]

    def get_group_settlement_requests(self, group_id: int) -> Dict[Tuple[int, int], Dict[str, Any]]:
        """Return active pending_verification settlement requests keyed by (from_member_id, to_member_id)."""
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            self.base_db._execute(
                cursor,
                """SELECT id, group_id, from_member_id, to_member_id, owed_amount, paid_amount, payment_method, upi_id, status, settlement_type, created_by_user_id, verified_by_user_id, created_at, verified_at
                   FROM splitex_settlement_requests
                   WHERE group_id = ? AND status = 'pending_verification'
                   ORDER BY id DESC""",
                (group_id,),
            )
            keys = [
                "id", "group_id", "from_member_id", "to_member_id", "owed_amount", "paid_amount",
                "payment_method", "upi_id", "status", "settlement_type",
                "created_by_user_id", "verified_by_user_id", "created_at", "verified_at",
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
        owed_amount: float,
        paid_amount: Optional[float] = None,
        payment_method: str = "offline_cash",
        upi_id: Optional[str] = None,
        created_by_user_id: Optional[int] = None,
    ) -> Tuple[bool, str]:
        """Record an offline (UPI or Cash) settlement payment awaiting creditor verification."""
        method = (payment_method or "offline_cash").strip().lower()
        if method == "offline":
            method = "offline_cash"
        if method not in ("offline_upi", "offline_cash"):
            return False, "Online payment is currently disabled. Please choose Offline (UPI or Cash)."
        try:
            owed_val = round(float(owed_amount), 2)
            paid_val = round(float(paid_amount if paid_amount is not None else owed_amount), 2)
        except (TypeError, ValueError):
            return False, "Invalid payment amount"
        if paid_val <= 0 or paid_val > owed_val + 0.01:
            return False, f"Paid amount must be between ₹0.01 and ₹{owed_val:,.2f}."
        existing = self.get_group_settlement_requests(group_id)
        if (int(from_member_id), int(to_member_id)) in existing:
            return False, "A settlement request is already pending verification for this person."
        clean_upi = (upi_id or "").strip() or None
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            self.base_db._execute(
                cursor,
                """INSERT INTO splitex_settlement_requests
                   (group_id, from_member_id, to_member_id, owed_amount, paid_amount, payment_method, upi_id, status, created_by_user_id)
                   VALUES (?, ?, ?, ?, ?, ?, ?, 'pending_verification', ?)""",
                (group_id, from_member_id, to_member_id, owed_val, paid_val, method, clean_upi, created_by_user_id),
            )
            self.base_db.conn.commit()
            label = "Offline (UPI)" if method == "offline_upi" else "Offline (Cash)"
            return True, f"{label} payment of ₹{paid_val:,.2f} submitted for verification."
        except Exception as e:
            self.base_db.conn.rollback()
            return False, f"Failed to initiate settlement: {e}"

    def verify_and_settle_request(
        self,
        group_id: int,
        from_member_id: int,
        to_member_id: int,
        settlement_type: str = "full",
        verified_amount: Optional[float] = None,
        verified_by_user_id: Optional[int] = None,
    ) -> Tuple[bool, str]:
        """Creditor verifies receipt as 'full' or 'partial', recording the settlement and updating balances."""
        stype = (settlement_type or "full").strip().lower()
        if stype not in ("full", "partial"):
            return False, "Invalid settlement type (must be 'full' or 'partial')."
        try:
            req_map = self.get_group_settlement_requests(group_id)
            sreq = req_map.get((int(from_member_id), int(to_member_id)))
            if not sreq:
                return False, "No pending settlement request found for this transfer."

            owed_val = round(float(sreq["owed_amount"]), 2)
            paid_val = round(float(sreq["paid_amount"]), 2)
            if stype == "full":
                settle_amt = owed_val
            else:
                if verified_amount is None:
                    return False, "Please enter the partial amount received."
                settle_amt = round(float(verified_amount), 2)
                if settle_amt <= 0 or settle_amt >= owed_val:
                    return False, f"Partial amount must be greater than ₹0.00 and less than ₹{owed_val:,.2f}."

            members = {int(m["id"]): m["name"] for m in self.get_members(group_id)}
            from_name = members.get(int(from_member_id), str(from_member_id))
            to_name = members.get(int(to_member_id), str(to_member_id))
            tag = "Full" if stype == "full" else "Partial"

            ok, msg = self.add_expense(
                group_id=group_id,
                expense_date=datetime.now().strftime("%Y-%m-%d"),
                reason=f"Settlement ({tag}): {from_name} -> {to_name}",
                amount=settle_amt,
                paid_by_member_id=int(from_member_id),
                split_type="exact",
                splits={int(to_member_id): settle_amt},
                is_settlement=True,
            )
            if not ok:
                return False, msg

            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            self.base_db._execute(
                cursor,
                """UPDATE splitex_settlement_requests
                   SET status = 'settled', settlement_type = ?, paid_amount = ?, verified_by_user_id = ?, verified_at = CURRENT_TIMESTAMP
                   WHERE id = ?""",
                (stype, settle_amt, verified_by_user_id, sreq["id"]),
            )
            self.base_db.conn.commit()
            self.check_and_auto_settle_group(group_id)
            return True, f"Verified & recorded {tag.lower()} settlement of ₹{settle_amt:,.2f}."
        except Exception as e:
            self.base_db.conn.rollback()
            return False, f"Failed to verify settlement: {e}"

    def reject_settlement_request(
        self,
        group_id: int,
        from_member_id: int,
        to_member_id: int,
        rejected_by_user_id: Optional[int] = None,
    ) -> Tuple[bool, str]:
        """Creditor rejects a pending settlement claim without altering balances, re-enabling Settle Up."""
        try:
            req_map = self.get_group_settlement_requests(group_id)
            sreq = req_map.get((int(from_member_id), int(to_member_id)))
            if not sreq:
                return False, "No pending settlement request found to reject."
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            self.base_db._execute(
                cursor,
                """UPDATE splitex_settlement_requests
                   SET status = 'rejected', verified_by_user_id = ?, verified_at = CURRENT_TIMESTAMP
                   WHERE id = ?""",
                (rejected_by_user_id, sreq["id"]),
            )
            self.base_db.conn.commit()
            return True, "Settlement claim rejected. Settle Up is re-enabled for the payer."
        except Exception as e:
            self.base_db.conn.rollback()
            return False, f"Failed to reject settlement: {e}"
