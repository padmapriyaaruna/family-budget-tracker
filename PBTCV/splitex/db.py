"""
Isolated database layer for SplitEx (all tables prefixed with splitex_).
Reuses the existing MultiUserDB connection cleanly without altering Budget Tracker tables.
"""
from datetime import datetime
import hashlib
import hmac
import re
import secrets
from typing import Any, Dict, List, Optional, Tuple


EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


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
                    "ALTER TABLE public.splitex_telegram_states ADD COLUMN IF NOT EXISTS draft_split_member_ids TEXT",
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
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """,
                    """
                    CREATE TABLE IF NOT EXISTS splitex_members (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        group_id INTEGER NOT NULL REFERENCES splitex_groups(id) ON DELETE CASCADE,
                        name TEXT NOT NULL,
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
                ]
            for stmt in stmts:
                self.base_db._execute(cursor, stmt)
            if not self.use_postgres:
                cursor.execute("PRAGMA table_info(splitex_telegram_states)")
                cols = [c[1] for c in cursor.fetchall()]
                if "draft_split_member_ids" not in cols:
                    cursor.execute("ALTER TABLE splitex_telegram_states ADD COLUMN draft_split_member_ids TEXT")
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
            if self.use_postgres:
                self.base_db._execute(
                    cursor,
                    "INSERT INTO splitex_groups (user_id, title) VALUES (?, ?) RETURNING id, user_id, title, created_at",
                    (user_id, clean_title),
                )
                grp = self._row_to_dict(cursor.fetchone(), ["id", "user_id", "title", "created_at"])
            else:
                self.base_db._execute(
                    cursor,
                    "INSERT INTO splitex_groups (user_id, title) VALUES (?, ?)",
                    (user_id, clean_title),
                )
                grp = {"id": cursor.lastrowid, "user_id": user_id, "title": clean_title}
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
                "SELECT id, user_id, title, created_at FROM splitex_groups WHERE user_id = ? ORDER BY id DESC",
                (user_id,),
            )
            return [self._row_to_dict(r, ["id", "user_id", "title", "created_at"]) for r in cursor.fetchall()]
        except Exception as e:
            print(f"⚠️ get_user_groups error: {e}")
            return []

    def get_group(self, group_id: int, user_id: Optional[int] = None) -> Optional[Dict[str, Any]]:
        try:
            self.base_db._ensure_connection()
            cursor = self.base_db.conn.cursor()
            if user_id is not None:
                self.base_db._execute(
                    cursor,
                    "SELECT id, user_id, title, created_at FROM splitex_groups WHERE id = ? AND user_id = ?",
                    (group_id, user_id),
                )
            else:
                self.base_db._execute(
                    cursor,
                    "SELECT id, user_id, title, created_at FROM splitex_groups WHERE id = ?",
                    (group_id,),
                )
            row = cursor.fetchone()
            return self._row_to_dict(row, ["id", "user_id", "title", "created_at"]) if row else None
        except Exception:
            return None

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
                "SELECT id, group_id, name, created_at FROM splitex_members WHERE group_id = ? ORDER BY id ASC",
                (group_id,),
            )
            return [self._row_to_dict(r, ["id", "group_id", "name", "created_at"]) for r in cursor.fetchall()]
        except Exception:
            return []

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
