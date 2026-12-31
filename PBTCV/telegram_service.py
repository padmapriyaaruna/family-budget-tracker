"""
Telegram Bot Service & Gemini AI Expense Parser for Family Budget Tracker
"""
from collections import deque
from datetime import datetime, timedelta
import html
import json
import os
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

import httpx
from pydantic import BaseModel, Field

try:
    from google import genai
    from google.genai import types
except ImportError:
    genai = None
    types = None


DEFAULT_CATEGORIES = [
    "Utility",
    "Internet Bill",
    "Groceries",
    "Fuel",
    "Food & Dining",
    "Shopping",
    "Medical",
    "Other",
]

SUBCATEGORY_OPTIONS = [
    "Investment",
    "Food - Online",
    "Food - Hotel",
    "Grocery - Online",
    "Grocery - Offline",
    "School Fee",
    "Extra-Curricular",
    "Co-Curricular",
    "House Rent",
    "Maintenance",
    "Vehicle",
    "Gadgets",
    "Others",
]

PAYMENT_MODE_OPTIONS = [
    "UPI",
    "Credit Card",
    "Debit Card",
    "Netbanking",
    "Cash",
]

SPEND_TYPE_OPTIONS = ["Necessary", "Unnecessary"]

FIELD_ORDER = [
    "amount",
    "category",
    "subcategory",
    "payment_mode",
    "payment_details",
    "spend_type",
    "date",
    "comment",
]

WEB_APP_URL = "https://family-budget-tracker.onrender.com"

_cached_bot_username: Optional[str] = None
_recent_update_ids: deque = deque(maxlen=1000)
_chatbot_engine: Any = None


def _get_chatbot_engine() -> Any:
    """Lazily initialize ChatbotEngine so startup stays fast."""
    global _chatbot_engine
    if _chatbot_engine is None:
        from chatbot_engine import ChatbotEngine
        _chatbot_engine = ChatbotEngine(docs_directory=os.path.dirname(os.path.abspath(__file__)))
    return _chatbot_engine


def _is_insight_query(text: str) -> bool:
    """Return True when a message is clearly a data/insight question rather than an expense entry."""
    cleaned = text.strip()
    if not cleaned:
        return False
    lower = cleaned.lower()

    # Messages starting with an amount/currency (e.g. "878 for eb bill", "₹500 lunch") are expense entries
    if re.match(r"^(?:₹|rs\.?|inr)?\s*\d+(?:\.\d{1,2})?\b", lower):
        return False

    if lower.endswith("?"):
        return True

    insight_prefixes = (
        "how ",
        "what ",
        "which ",
        "who ",
        "when ",
        "where ",
        "why ",
        "show ",
        "list ",
        "tell ",
        "give ",
        "summarize ",
        "summary",
        "compare ",
        "total ",
        "check ",
        "remaining ",
        "balance",
        "top ",
        "highest ",
        "lowest ",
        "average ",
        "insights",
    )
    return lower.startswith(insight_prefixes)


def _answer_insight_query(db: Any, chat_id: int, user: Dict[str, Any], question: str) -> None:
    """Query ChatbotEngine scoped to the linked user and reply in Telegram."""
    try:
        engine = _get_chatbot_engine()
        answer = engine.process_query(
            query=question,
            user_id=user["id"],
            family_id=user.get("household_id") or 0,
            role=user.get("role") or "member",
            full_name=user.get("full_name") or user.get("email") or "User",
            db_connection=db,
        )
        safe_answer = html.escape(str(answer or "No data found."))
        if len(safe_answer) > 3900:
            safe_answer = safe_answer[:3900] + "\n..."
        send_message(chat_id, f"📊 <b>Budget Insights</b>\n\n{safe_answer}")
    except Exception as e:
        print(f"⚠️ Telegram insight query error: {e}")
        send_message(chat_id, "⚠️ Unable to fetch insights right now. Please try again shortly.")


class ParsedExpense(BaseModel):
    amount: Optional[float] = Field(default=None, description="Numeric expense amount if present")
    comment: Optional[str] = Field(default=None, description="Short description/note for the expense")
    date: Optional[str] = Field(default=None, description="Date in YYYY-MM-DD format if mentioned")
    payment_mode: Optional[str] = Field(
        default=None,
        description="Payment mode if mentioned: UPI, Credit Card, Debit Card, Netbanking, or Cash",
    )
    payment_details: Optional[str] = Field(default=None, description="Bank, card, or UPI details if mentioned")


def _get_bot_token() -> str:
    return os.getenv("TELEGRAM_BOT_TOKEN", "").strip()


def _telegram_api_url(method: str) -> str:
    token = _get_bot_token()
    if not token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not configured")
    return f"https://api.telegram.org/bot{token}/{method}"


def get_bot_username() -> str:
    """Fetch and cache the bot's username from Telegram getMe API."""
    global _cached_bot_username
    if _cached_bot_username:
        return _cached_bot_username

    with httpx.Client(timeout=10.0) as client:
        resp = client.get(_telegram_api_url("getMe"))
        resp.raise_for_status()
        data = resp.json()
        if not data.get("ok") or not data.get("result", {}).get("username"):
            raise RuntimeError(f"Failed to fetch bot username: {data}")
        _cached_bot_username = data["result"]["username"]
        return _cached_bot_username


def send_message(
    chat_id: int,
    text: str,
    reply_markup: Optional[Dict[str, Any]] = None,
    parse_mode: str = "HTML",
) -> None:
    """Send a Telegram message (optionally with an inline keyboard)."""
    payload: Dict[str, Any] = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": parse_mode,
    }
    if reply_markup is not None:
        payload["reply_markup"] = reply_markup

    try:
        with httpx.Client(timeout=10.0) as client:
            resp = client.post(_telegram_api_url("sendMessage"), json=payload)
            if resp.status_code >= 400:
                print(f"⚠️ Telegram sendMessage error ({resp.status_code}): {resp.text}")
    except Exception as e:
        print(f"⚠️ Telegram sendMessage exception: {e}")


def answer_callback_query(callback_query_id: str, text: Optional[str] = None) -> None:
    """Acknowledge a Telegram callback_query so the loading spinner stops."""
    payload: Dict[str, Any] = {"callback_query_id": callback_query_id}
    if text:
        payload["text"] = text
    try:
        with httpx.Client(timeout=10.0) as client:
            client.post(_telegram_api_url("answerCallbackQuery"), json=payload)
    except Exception as e:
        print(f"⚠️ Telegram answerCallbackQuery exception: {e}")


def _normalize_payment_mode(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    val = raw.strip().lower()
    for mode in PAYMENT_MODE_OPTIONS:
        if mode.lower() == val:
            return mode
    return None


def parse_expense_with_gemini(text: str) -> Dict[str, Any]:
    """Use Gemini 2.5 Flash structured JSON output to extract expense fields."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    today_str = datetime.now().strftime("%Y-%m-%d")

    if api_key and genai is not None and types is not None:
        try:
            client = genai.Client(api_key=api_key)
            prompt = (
                f"Today's date is {today_str}. "
                "Extract expense details from the user's message into JSON.\n"
                "Rules:\n"
                "- amount: numeric value if clearly stated, else null.\n"
                "- comment: concise description of what the expense was for (e.g. 'eb bill', 'coffee'), or null.\n"
                "- date: YYYY-MM-DD if the message mentions a date or relative day (e.g. today, yesterday), else null.\n"
                "- payment_mode: one of 'UPI', 'Credit Card', 'Debit Card', 'Netbanking', 'Cash' ONLY if explicitly mentioned, else null.\n"
                "- payment_details: bank/card/UPI name if mentioned (e.g. 'HDFC', 'ICICI'), else null.\n\n"
                f"User message: {text}"
            )
            response = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=ParsedExpense,
                    temperature=0.1,
                ),
            )
            parsed = json.loads(response.text)
            return {
                "amount": float(parsed["amount"]) if parsed.get("amount") is not None else None,
                "comment": (parsed.get("comment") or "").strip() or None,
                "date": _normalize_date(parsed.get("date")),
                "payment_mode": _normalize_payment_mode(parsed.get("payment_mode")),
                "payment_details": (parsed.get("payment_details") or "").strip() or None,
            }
        except Exception as e:
            print(f"⚠️ Gemini parsing failed, falling back to regex: {e}")

    # Fallback heuristic if Gemini key/package is unavailable or errors out
    amount_match = re.search(r"(?<!\d)(\d+(?:\.\d{1,2})?)(?!\d)", text)
    amount_val = float(amount_match.group(1)) if amount_match else None
    cleaned_comment = re.sub(r"\b(for|rs|inr|₹)\b", " ", text, flags=re.IGNORECASE)
    if amount_match:
        cleaned_comment = cleaned_comment.replace(amount_match.group(0), " ", 1)
    cleaned_comment = " ".join(cleaned_comment.split()).strip() or None
    return {
        "amount": amount_val,
        "comment": cleaned_comment,
        "date": None,
        "payment_mode": None,
        "payment_details": None,
    }


def _normalize_date(raw: Optional[str]) -> Optional[str]:
    """Normalize a date string to YYYY-MM-DD, supporting DD-MM-YYYY, DD/MM/YYYY, YYYY-MM-DD, today, yesterday."""
    if not raw:
        return None
    val = raw.strip()
    lower = val.lower()
    if lower == "today":
        return datetime.now().strftime("%Y-%m-%d")
    if lower == "yesterday":
        return (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")

    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d", "%d-%m-%y", "%d/%m/%y"):
        try:
            return datetime.strptime(val, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def _get_allocation_period(draft: Optional[Dict[str, Any]] = None) -> Tuple[int, int]:
    """Return (year, month) from draft date if set, else the current month."""
    if draft and draft.get("date"):
        normalized = _normalize_date(str(draft["date"]))
        if normalized:
            dt = datetime.strptime(normalized, "%Y-%m-%d")
            return dt.year, dt.month
    now = datetime.now()
    return now.year, now.month


def _build_category_options(db: Any, user_id: int, draft: Optional[Dict[str, Any]] = None) -> List[str]:
    """Fetch only the current/target month's allocation categories for the user."""
    year, month = _get_allocation_period(draft)
    return db.get_categories(user_id, year, month) or []


def _build_subcategory_options(db: Any, user_id: int) -> List[str]:
    """Merge default subcategories with any custom subcategories previously used by the user."""
    custom = db.get_user_distinct_subcategories(user_id) or []
    seen = set()
    merged: List[str] = []
    for sub in SUBCATEGORY_OPTIONS + list(custom):
        cleaned = (sub or "").strip()
        if cleaned and cleaned.lower() not in seen:
            seen.add(cleaned.lower())
            merged.append(cleaned)
    return merged


def _build_inline_keyboard(
    items: List[Tuple[str, str]],
    columns: int = 2,
    include_nav: bool = True,
    show_back: bool = True,
) -> Dict[str, Any]:
    rows: List[List[Dict[str, str]]] = []
    current_row: List[Dict[str, str]] = []
    for label, callback_data in items:
        current_row.append({"text": label, "callback_data": callback_data})
        if len(current_row) >= columns:
            rows.append(current_row)
            current_row = []
    if current_row:
        rows.append(current_row)
    if include_nav:
        nav_row: List[Dict[str, str]] = []
        if show_back:
            nav_row.append({"text": "⬅️ Back", "callback_data": "nav:back"})
        nav_row.append({"text": "❌ Cancel", "callback_data": "nav:cancel"})
        rows.append(nav_row)
    return {"inline_keyboard": rows}


def _step_back(
    db: Any,
    chat_id: int,
    user_id: int,
    draft: Dict[str, Any],
    recalculate_cb: Optional[Callable[[int, str, int, int], None]] = None,
) -> None:
    """Clear the previous field in FIELD_ORDER and re-prompt it."""
    awaiting = draft.get("awaiting_field")
    if awaiting in FIELD_ORDER:
        idx = FIELD_ORDER.index(awaiting)
        if idx > 0:
            draft[FIELD_ORDER[idx]] = None
            draft[FIELD_ORDER[idx - 1]] = None
            draft["awaiting_field"] = FIELD_ORDER[idx - 1]
    _prompt_next_missing_field(db, chat_id, user_id, draft, recalculate_cb)


def _get_payment_detail_options(db: Any, user_id: int, limit: int = 10) -> List[str]:
    """Merge user's saved payment details with master banks list (case-insensitive dedup)."""
    saved = db.get_user_distinct_payment_details(user_id, limit=limit) or []
    master_banks = [b["name"] for b in (db.get_banks() or [])] if hasattr(db, "get_banks") else []
    merged: List[str] = []
    seen = set()
    for item in list(saved) + master_banks:
        clean = str(item or "").strip()
        if clean and clean.lower() not in seen:
            seen.add(clean.lower())
            merged.append(clean)
        if len(merged) >= limit:
            break
    return merged


def _prompt_next_missing_field(
    db: Any,
    chat_id: int,
    user_id: int,
    draft: Dict[str, Any],
    recalculate_cb: Optional[Callable[[int, str, int, int], None]] = None,
) -> None:
    """Prompt missing expense columns in order: amount -> category -> subcategory -> payment_mode -> payment_details -> date -> comment."""
    if draft.get("amount") is None:
        draft["awaiting_field"] = "amount"
        db.upsert_pending_expense(chat_id=chat_id, user_id=user_id, **draft)
        send_message(
            chat_id,
            "💵 Please enter the <b>amount</b> (e.g., <code>878</code>):",
            reply_markup=_build_inline_keyboard([], columns=1, show_back=False),
        )
        return

    if not draft.get("category"):
        categories = _build_category_options(db, user_id, draft)
        if not categories:
            year, month = _get_allocation_period(draft)
            month_name = datetime(year, month, 1).strftime("%B")
            db.delete_pending_expense(chat_id)
            send_message(
                chat_id,
                f"⚠️ No allocation categories found for <b>{month_name} {year}</b>.\n"
                f"Please create allocation categories first in the <b>Allocations</b> tab at {WEB_APP_URL}.",
            )
            return
        draft["awaiting_field"] = "category"
        db.upsert_pending_expense(chat_id=chat_id, user_id=user_id, **draft)
        buttons = [(cat, f"cat_i:{idx}") for idx, cat in enumerate(categories[:24])]
        send_message(
            chat_id,
            "📂 Select a <b>Category</b>:",
            reply_markup=_build_inline_keyboard(buttons, columns=2),
        )
        return

    if not draft.get("subcategory"):
        draft["awaiting_field"] = "subcategory"
        db.upsert_pending_expense(chat_id=chat_id, user_id=user_id, **draft)
        subcategories = _build_subcategory_options(db, user_id)
        buttons = [(sub, f"sub_i:{idx}") for idx, sub in enumerate(subcategories[:23])]
        buttons.append(("✏️ Type Custom", "sub:__other__"))
        send_message(
            chat_id,
            "🏷️ Select a <b>Subcategory</b> (or tap <i>Type Custom</i>):",
            reply_markup=_build_inline_keyboard(buttons, columns=2),
        )
        return

    if not draft.get("payment_mode"):
        draft["awaiting_field"] = "payment_mode"
        db.upsert_pending_expense(chat_id=chat_id, user_id=user_id, **draft)
        buttons = [(mode, f"pmode_i:{idx}") for idx, mode in enumerate(PAYMENT_MODE_OPTIONS)]
        send_message(
            chat_id,
            "💳 Select <b>Payment Mode</b>:",
            reply_markup=_build_inline_keyboard(buttons, columns=2),
        )
        return

    if not draft.get("payment_details"):
        draft["awaiting_field"] = "payment_details"
        db.upsert_pending_expense(chat_id=chat_id, user_id=user_id, **draft)
        banks = _get_payment_detail_options(db, user_id, limit=10)
        buttons = [(bank, f"bank_i:{idx}") for idx, bank in enumerate(banks)]
        buttons.append(("✏️ Type Other", "bank:__other__"))
        send_message(
            chat_id,
            "🏦 Select <b>Payment Details</b> (Bank / Card / UPI ID) or tap <i>Type Other</i>:",
            reply_markup=_build_inline_keyboard(buttons, columns=2),
        )
        return

    if not draft.get("spend_type"):
        draft["awaiting_field"] = "spend_type"
        db.upsert_pending_expense(chat_id=chat_id, user_id=user_id, **draft)
        buttons = [(opt, f"stype_i:{idx}") for idx, opt in enumerate(SPEND_TYPE_OPTIONS)]
        send_message(
            chat_id,
            "📌 Select <b>Spend Type</b>:",
            reply_markup=_build_inline_keyboard(buttons, columns=2),
        )
        return

    if not draft.get("date"):
        draft["awaiting_field"] = "date"
        db.upsert_pending_expense(chat_id=chat_id, user_id=user_id, **draft)
        buttons = [
            ("Today", "date:today"),
            ("Yesterday", "date:yesterday"),
        ]
        send_message(
            chat_id,
            "📅 Select the <b>Date</b> (or type one like <code>DD-MM-YYYY</code>):",
            reply_markup=_build_inline_keyboard(buttons, columns=2),
        )
        return

    # Comment: required if subcategory == "Others", optional (with Skip) otherwise
    comment_val = draft.get("comment")
    is_others = (draft.get("subcategory") == "Others")
    if comment_val is None or (is_others and str(comment_val).strip() == ""):
        draft["awaiting_field"] = "comment"
        db.upsert_pending_expense(chat_id=chat_id, user_id=user_id, **draft)
        if is_others:
            send_message(
                chat_id,
                "📝 Please enter a <b>Comment</b> (required for <i>Others</i>):",
                reply_markup=_build_inline_keyboard([], columns=1),
            )
        else:
            send_message(
                chat_id,
                "📝 Enter a <b>Comment</b> (or tap <i>Skip</i>):",
                reply_markup=_build_inline_keyboard([("⏭️ Skip", "comment:__skip__")], columns=1),
            )
        return

    # All fields present -> save to public.expenses
    date_str = _normalize_date(str(draft["date"])) or datetime.now().strftime("%Y-%m-%d")
    amount_val = float(draft["amount"])
    category_val = str(draft["category"])
    subcategory_val = str(draft["subcategory"])
    payment_mode_val = str(draft["payment_mode"])
    payment_details_val = str(draft["payment_details"])
    spend_type_val = str(draft["spend_type"])
    final_comment = str(comment_val).strip() or None

    saved = db.add_telegram_expense(
        user_id=user_id,
        date_str=date_str,
        category=category_val,
        amount=amount_val,
        comment=final_comment,
        payment_details=payment_details_val,
        subcategory=subcategory_val,
        payment_mode=payment_mode_val,
        spend_type=spend_type_val,
    )
    if not saved:
        send_message(chat_id, "⚠️ Failed to save the expense. Please try again or use /cancel.")
        return

    if recalculate_cb is not None:
        try:
            dt = datetime.strptime(date_str, "%Y-%m-%d")
            recalculate_cb(user_id, category_val, dt.year, dt.month)
        except Exception as e:
            print(f"⚠️ Allocation recalculation warning: {e}")

    remaining_balance = None
    try:
        dt = datetime.strptime(date_str, "%Y-%m-%d")
        if hasattr(db, "get_category_allocation_balance"):
            remaining_balance = db.get_category_allocation_balance(user_id, category_val, dt.year, dt.month)
    except Exception as e:
        print(f"⚠️ Remaining balance lookup warning: {e}")

    db.delete_pending_expense(chat_id)

    comment_display = html.escape(final_comment) if final_comment else "—"
    balance_line = ""
    if remaining_balance is not None:
        bal_str = (
            f"-₹{abs(remaining_balance):,.2f}"
            if remaining_balance < 0
            else f"₹{remaining_balance:,.2f}"
        )
        balance_line = f"\n• <b>Remaining Balance ({html.escape(category_val)}):</b> {bal_str}"

    summary = (
        "✅ <b>Expense Saved!</b>\n\n"
        f"• <b>Amount:</b> ₹{amount_val:,.2f}\n"
        f"• <b>Category:</b> {html.escape(category_val)}\n"
        f"• <b>Subcategory:</b> {html.escape(subcategory_val)}\n"
        f"• <b>Payment Mode:</b> {html.escape(payment_mode_val)}\n"
        f"• <b>Payment Details:</b> {html.escape(payment_details_val)}\n"
        f"• <b>Spend Type:</b> {html.escape(spend_type_val)}\n"
        f"• <b>Date:</b> {html.escape(date_str)}\n"
        f"• <b>Comment:</b> {comment_display}"
        f"{balance_line}"
    )
    send_message(chat_id, summary)


def process_telegram_update(
    db: Any,
    update: Dict[str, Any],
    recalculate_cb: Optional[Callable[[int, str, int, int], None]] = None,
) -> None:
    """Process an incoming Telegram webhook update idempotently."""
    update_id = update.get("update_id")
    if update_id is not None:
        if update_id in _recent_update_ids:
            return
        _recent_update_ids.append(update_id)

    callback_query = update.get("callback_query")
    if callback_query:
        _handle_callback_query(db, callback_query, update_id, recalculate_cb)
        return

    message = update.get("message") or update.get("edited_message")
    if not message:
        return

    chat_id = message.get("chat", {}).get("id")
    text = (message.get("text") or "").strip()
    if not chat_id or not text:
        return

    # Commands
    if text.startswith("/menu"):
        user = db.get_user_by_telegram_chat_id(chat_id)
        if not user:
            send_message(
                chat_id,
                f"🔒 Your Telegram account is not linked.\n"
                f"Please log into {WEB_APP_URL} and click <b>Connect Telegram</b>.",
            )
            return
        send_message(
            chat_id,
            "📋 <b>Main Menu</b>\nChoose a mode:",
            reply_markup=_build_inline_keyboard(
                [("💰 Budget", "mode:budget"), ("🤝 SplitEx", "mode:splitex")],
                columns=2,
                include_nav=False,
            ),
        )
        return

    if text.startswith("/start"):
        parts = text.split(maxsplit=1)
        if len(parts) < 2 or not parts[1].strip():
            user = db.get_user_by_telegram_chat_id(chat_id)
            if user:
                name = html.escape(str(user.get("full_name") or user.get("email") or "User"))
                send_message(
                    chat_id,
                    f"👋 Welcome back, <b>{name}</b>!\nChoose a mode:",
                    reply_markup=_build_inline_keyboard(
                        [("💰 Budget", "mode:budget"), ("🤝 SplitEx", "mode:splitex")],
                        columns=2,
                        include_nav=False,
                    ),
                )
            else:
                send_message(
                    chat_id,
                    f"👋 Welcome to <b>Family Budget Tracker</b>!\n"
                    f"Please log in at {WEB_APP_URL} and click <b>Connect Telegram</b> to link your account.",
                )
            return
        token = parts[1].strip()
        ok, result = db.consume_telegram_link_token(token, chat_id)
        if ok:
            name = html.escape(str(result.get("full_name") or result.get("email") or "User"))
            send_message(
                chat_id,
                f"✅ Your Telegram account is now linked to <b>{name}</b>!\nChoose a mode:",
                reply_markup=_build_inline_keyboard(
                    [("💰 Budget", "mode:budget"), ("🤝 SplitEx", "mode:splitex")],
                    columns=2,
                    include_nav=False,
                ),
            )
        else:
            send_message(chat_id, f"❌ {html.escape(str(result))}")
        return

    if text.startswith("/whoami"):
        user = db.get_user_by_telegram_chat_id(chat_id)
        if user:
            name = html.escape(str(user.get("full_name") or ""))
            email = html.escape(str(user.get("email") or ""))
            send_message(chat_id, f"👤 Linked account: <b>{name}</b> ({email})")
        else:
            send_message(
                chat_id,
                f"🔗 This Telegram account is not linked yet.\n"
                f"Log in at {WEB_APP_URL} and click <b>Connect Telegram</b>.",
            )
        return

    if text.startswith("/cancel") or text.startswith("/reset"):
        db.delete_pending_expense(chat_id)
        send_message(chat_id, "🗑️ Cancelled. Send a new expense anytime (e.g., <code>878 for eb bill</code>).")
        return

    if text.startswith("/ask"):
        user = db.get_user_by_telegram_chat_id(chat_id)
        if not user:
            send_message(
                chat_id,
                f"🔒 Your Telegram account is not linked.\n"
                f"Please log into {WEB_APP_URL} and click <b>Connect Telegram</b>.",
            )
            return
        parts = text.split(maxsplit=1)
        if len(parts) < 2 or not parts[1].strip():
            send_message(
                chat_id,
                "💡 Ask any question about your budget! Examples:\n"
                "• <code>/ask how much did I spend this month?</code>\n"
                "• <code>/ask total food expenses</code>\n"
                "• <code>/ask remaining budget</code>",
            )
            return
        _answer_insight_query(db, chat_id, user, parts[1].strip())
        return

    # Authorization check for all other messages
    user = db.get_user_by_telegram_chat_id(chat_id)
    if not user:
        send_message(
            chat_id,
            f"🔒 Your Telegram account is not linked.\n"
            f"Please log into {WEB_APP_URL} and click <b>Connect Telegram</b>.",
        )
        return

    # Route to SplitEx if user switched Telegram mode to SplitEx
    from splitex.db import SplitExDB
    from splitex.telegram import handle_splitex_text

    sx_state = SplitExDB(db).get_telegram_state(chat_id)
    if sx_state and sx_state.get("active_mode") == "splitex":
        handle_splitex_text(db, chat_id, user, text, send_message)
        return

    user_id = user["id"]
    pending = db.get_pending_expense(chat_id)
    if pending and update_id is not None and pending.get("last_update_id") == update_id:
        return

    if pending and pending.get("awaiting_field"):
        awaiting = pending["awaiting_field"]
        draft = {
            "last_update_id": update_id,
            "amount": float(pending["amount"]) if pending.get("amount") is not None else None,
            "date": pending.get("date"),
            "category": pending.get("category"),
            "subcategory": pending.get("subcategory"),
            "payment_mode": pending.get("payment_mode"),
            "payment_details": pending.get("payment_details"),
            "spend_type": pending.get("spend_type"),
            "comment": pending.get("comment"),
            "awaiting_field": awaiting,
        }

        lower_text = text.lower()
        if lower_text in ("cancel", "reset"):
            db.delete_pending_expense(chat_id)
            send_message(chat_id, "🗑️ Cancelled. Send a new expense anytime (e.g., <code>878 for eb bill</code>).")
            return
        if lower_text in ("back", "/back"):
            _step_back(db, chat_id, user_id, draft, recalculate_cb)
            return

        if awaiting == "amount":
            num_match = re.search(r"^\s*(\d+(?:\.\d{1,2})?)\s*$", text)
            if not num_match or float(num_match.group(1)) <= 0:
                send_message(chat_id, "⚠️ Please enter a valid positive number (e.g., <code>878</code>):")
                return
            draft["amount"] = float(num_match.group(1))
        elif awaiting == "payment_details":
            draft["payment_details"] = text
        elif awaiting == "spend_type":
            norm_st = text.strip().lower()
            if norm_st in ("necessary", "neccesary"):
                draft["spend_type"] = "Necessary"
            elif norm_st in ("unnecessary", "unneccesary"):
                draft["spend_type"] = "Unnecessary"
            else:
                send_message(chat_id, "⚠️ Please tap <b>Necessary</b> or <b>Unnecessary</b>.")
                return
        elif awaiting == "date":
            normalized = _normalize_date(text)
            if not normalized:
                send_message(chat_id, "⚠️ Invalid date. Please tap Today/Yesterday or type <code>DD-MM-YYYY</code>:")
                return
            draft["date"] = normalized
        elif awaiting == "category":
            draft["category"] = text
        elif awaiting == "subcategory":
            draft["subcategory"] = text
        elif awaiting == "payment_mode":
            draft["payment_mode"] = _normalize_payment_mode(text) or text
        elif awaiting == "comment":
            draft["comment"] = text

        _prompt_next_missing_field(db, chat_id, user_id, draft, recalculate_cb)
        return

    # Route natural-language questions to Budget Insights without touching expense entry
    if _is_insight_query(text):
        _answer_insight_query(db, chat_id, user, text)
        return

    # New expense text -> parse with Gemini
    parsed = parse_expense_with_gemini(text)
    draft = {
        "last_update_id": update_id,
        "amount": parsed.get("amount"),
        "date": parsed.get("date"),
        "category": None,
        "subcategory": None,
        "payment_mode": parsed.get("payment_mode"),
        "payment_details": parsed.get("payment_details"),
        "spend_type": None,
        "comment": parsed.get("comment"),
        "awaiting_field": None,
    }
    _prompt_next_missing_field(db, chat_id, user_id, draft, recalculate_cb)


def _handle_callback_query(
    db: Any,
    callback_query: Dict[str, Any],
    update_id: Optional[int],
    recalculate_cb: Optional[Callable[[int, str, int, int], None]] = None,
) -> None:
    cb_id = callback_query.get("id", "")
    data = callback_query.get("data", "")
    message = callback_query.get("message") or {}
    chat_id = message.get("chat", {}).get("id")

    if cb_id:
        answer_callback_query(cb_id)
    if not chat_id:
        return

    user = db.get_user_by_telegram_chat_id(chat_id)
    if not user:
        send_message(
            chat_id,
            f"🔒 Your Telegram account is not linked.\n"
            f"Please log into {WEB_APP_URL} and click <b>Connect Telegram</b>.",
        )
        return

    # Mode switcher & SplitEx callbacks
    if data == "mode:budget":
        from splitex.db import SplitExDB

        SplitExDB(db).upsert_telegram_state(chat_id=chat_id, active_mode="budget")
        send_message(
            chat_id,
            "💰 Switched to <b>Budget Tracker</b> mode!\n"
            "Send an expense (e.g., <code>878 for eb bill</code>) or ask a question (e.g., <code>/ask total expenses this month</code>).",
        )
        return
    if data == "mode:splitex":
        from splitex.telegram import show_incomplete_trips

        show_incomplete_trips(db, chat_id, user, send_message)
        return
    if data.startswith("splitex_"):
        from splitex.telegram import handle_splitex_callback

        handle_splitex_callback(db, chat_id, user, data, send_message)
        return

    user_id = user["id"]
    pending = db.get_pending_expense(chat_id)
    if not pending:
        send_message(chat_id, "ℹ️ No active expense draft. Send a new expense message to start.")
        return

    if update_id is not None and pending.get("last_update_id") == update_id:
        return

    draft = {
        "last_update_id": update_id,
        "amount": float(pending["amount"]) if pending.get("amount") is not None else None,
        "date": pending.get("date"),
        "category": pending.get("category"),
        "subcategory": pending.get("subcategory"),
        "payment_mode": pending.get("payment_mode"),
        "payment_details": pending.get("payment_details"),
        "spend_type": pending.get("spend_type"),
        "comment": pending.get("comment"),
        "awaiting_field": pending.get("awaiting_field"),
    }

    if data == "nav:cancel":
        db.delete_pending_expense(chat_id)
        send_message(chat_id, "🗑️ Cancelled. Send a new expense anytime (e.g., <code>878 for eb bill</code>).")
        return
    elif data == "nav:back":
        _step_back(db, chat_id, user_id, draft, recalculate_cb)
        return
    elif data.startswith("cat_i:"):
        try:
            idx = int(data.split(":", 1)[1])
            categories = _build_category_options(db, user_id, draft)
            if 0 <= idx < len(categories):
                draft["category"] = categories[idx]
        except (ValueError, IndexError):
            pass
    elif data == "sub:__other__":
        draft["awaiting_field"] = "subcategory"
        db.upsert_pending_expense(chat_id=chat_id, user_id=user_id, **draft)
        send_message(
            chat_id,
            "✏️ Please type the <b>Subcategory</b> name:",
            reply_markup=_build_inline_keyboard([], columns=1),
        )
        return
    elif data.startswith("sub_i:"):
        try:
            idx = int(data.split(":", 1)[1])
            subcategories = _build_subcategory_options(db, user_id)
            if 0 <= idx < len(subcategories):
                draft["subcategory"] = subcategories[idx]
        except (ValueError, IndexError):
            pass
    elif data.startswith("pmode_i:"):
        try:
            idx = int(data.split(":", 1)[1])
            if 0 <= idx < len(PAYMENT_MODE_OPTIONS):
                draft["payment_mode"] = PAYMENT_MODE_OPTIONS[idx]
        except (ValueError, IndexError):
            pass
    elif data == "bank:__other__":
        draft["awaiting_field"] = "payment_details"
        db.upsert_pending_expense(chat_id=chat_id, user_id=user_id, **draft)
        send_message(
            chat_id,
            "✏️ Please type the <b>Payment Details</b> (Bank / Card / UPI ID):",
            reply_markup=_build_inline_keyboard([], columns=1),
        )
        return
    elif data.startswith("bank_i:"):
        try:
            idx = int(data.split(":", 1)[1])
            banks = _get_payment_detail_options(db, user_id, limit=10)
            if 0 <= idx < len(banks):
                draft["payment_details"] = banks[idx]
        except (ValueError, IndexError):
            pass
    elif data.startswith("stype_i:"):
        try:
            idx = int(data.split(":", 1)[1])
            if 0 <= idx < len(SPEND_TYPE_OPTIONS):
                draft["spend_type"] = SPEND_TYPE_OPTIONS[idx]
        except (ValueError, IndexError):
            pass
    elif data == "date:today":
        draft["date"] = datetime.now().strftime("%Y-%m-%d")
    elif data == "date:yesterday":
        draft["date"] = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
    elif data == "comment:__skip__":
        draft["comment"] = ""

    _prompt_next_missing_field(db, chat_id, user_id, draft, recalculate_cb)
