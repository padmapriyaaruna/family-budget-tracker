"""
Isolated Telegram Bot handler for SplitEx.
Handles incomplete trips, Payment Entry (Date -> Reason -> Amount -> Paid By), and Settle Expenses.
"""
from datetime import datetime, timedelta
import html
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

from splitex.db import SplitExDB
from splitex.engine import simplify_debts, split_equally


def _kbd(items: List[Tuple[str, str]], columns: int = 2, back_cb: Optional[str] = None, include_cancel: bool = True) -> Dict[str, Any]:
    rows: List[List[Dict[str, str]]] = []
    cur: List[Dict[str, str]] = []
    for label, cb in items:
        cur.append({"text": label, "callback_data": cb})
        if len(cur) >= columns:
            rows.append(cur)
            cur = []
    if cur:
        rows.append(cur)
    nav: List[Dict[str, str]] = []
    if back_cb:
        nav.append({"text": "⬅️ Back", "callback_data": back_cb})
    if include_cancel:
        nav.append({"text": "❌ Cancel", "callback_data": "splitex_nav:cancel"})
    if nav:
        rows.append(nav)
    return {"inline_keyboard": rows}


def _normalize_date(raw: str) -> Optional[str]:
    val = (raw or "").strip()
    low = val.lower()
    if low == "today":
        return datetime.now().strftime("%Y-%m-%d")
    if low == "yesterday":
        return (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d", "%d-%m-%y", "%d/%m/%y"):
        try:
            return datetime.strptime(val, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def show_incomplete_trips(
    base_db: Any,
    chat_id: int,
    budget_user: Dict[str, Any],
    send_fn: Callable[..., None],
) -> None:
    """Display unsettled/incomplete SplitEx trips for the user."""
    sdb = SplitExDB(base_db)
    suser = sdb.get_or_create_user_by_email(budget_user.get("email", ""), budget_user.get("full_name"))
    if not suser:
        send_fn(chat_id, "⚠️ Unable to resolve your SplitEx account.")
        return

    sdb.upsert_telegram_state(chat_id=chat_id, active_mode="splitex")
    groups = sdb.get_accessible_groups(suser["id"])

    incomplete: List[Dict[str, Any]] = []
    for g in groups:
        members = sdb.get_members(g["id"])
        expenses = sdb.get_group_expenses(g["id"])
        transfers = simplify_debts(members, expenses)
        if transfers or len(expenses) == 0:
            incomplete.append({"group": g, "transfers": transfers})

    if not incomplete:
        send_fn(
            chat_id,
            "🎉 All your SplitEx trips are settled (or you haven't created any yet)!\n"
            "Create a new trip in the web app under <b>SplitEx</b>.",
            reply_markup=_kbd([("💰 Switch to Budget", "mode:budget")], columns=1, include_cancel=False),
        )
        return

    buttons = [(f"📁 {item['group']['title']}", f"splitex_grp:{item['group']['id']}") for item in incomplete[:20]]
    buttons.append(("💰 Switch to Budget", "mode:budget"))
    send_fn(
        chat_id,
        "🤝 <b>SplitEx — Incomplete Trips</b>\nSelect a trip:",
        reply_markup=_kbd(buttons, columns=1, include_cancel=False),
    )


def _prompt_trip_actions(chat_id: int, group: Dict[str, Any], send_fn: Callable[..., None]) -> None:
    buttons = [
        ("💸 Payment Entry", "splitex_act:pay"),
        ("⚖️ Settle Expenses", "splitex_act:settle"),
        ("💰 Switch to Budget", "mode:budget"),
    ]
    send_fn(
        chat_id,
        f"📁 <b>{html.escape(group['title'])}</b>\nWhat would you like to do?",
        reply_markup=_kbd(buttons, columns=2, back_cb="splitex_nav:trips", include_cancel=False),
    )


def _prompt_payment_step(
    sdb: SplitExDB,
    chat_id: int,
    state: Dict[str, Any],
    send_fn: Callable[..., None],
) -> None:
    group_id = state.get("group_id")
    if not group_id:
        return
    if not state.get("draft_date"):
        sdb.upsert_telegram_state(
            chat_id=chat_id, active_mode="splitex", group_id=group_id, awaiting_field="date"
        )
        send_fn(
            chat_id,
            "📅 Select the <b>Date</b> (or type <code>DD-MM-YYYY</code>):",
            reply_markup=_kbd([("Today", "splitex_date:today"), ("Yesterday", "splitex_date:yesterday")], columns=2, back_cb="splitex_nav:trip"),
        )
        return

    if not state.get("draft_reason"):
        sdb.upsert_telegram_state(
            chat_id=chat_id,
            active_mode="splitex",
            group_id=group_id,
            awaiting_field="reason",
            draft_date=state["draft_date"],
        )
        send_fn(
            chat_id,
            "📝 Enter the <b>Reason</b> (e.g., <code>Hotel booking</code>):",
            reply_markup=_kbd([], columns=1, back_cb="splitex_nav:back_date"),
        )
        return

    if state.get("draft_amount") is None:
        sdb.upsert_telegram_state(
            chat_id=chat_id,
            active_mode="splitex",
            group_id=group_id,
            awaiting_field="amount",
            draft_date=state["draft_date"],
            draft_reason=state["draft_reason"],
        )
        send_fn(
            chat_id,
            "💵 Enter the <b>Amount</b> (e.g., <code>1200</code>):",
            reply_markup=_kbd([], columns=1, back_cb="splitex_nav:back_reason"),
        )
        return

    members = sdb.get_members(group_id)
    if state.get("draft_paid_by_member_id") is None:
        sdb.upsert_telegram_state(
            chat_id=chat_id,
            active_mode="splitex",
            group_id=group_id,
            awaiting_field="paid_by",
            draft_date=state["draft_date"],
            draft_reason=state["draft_reason"],
            draft_amount=state["draft_amount"],
        )
        buttons = [(m["name"], f"splitex_paid:{m['id']}") for m in members]
        send_fn(
            chat_id,
            "💳 <b>Paid By</b> (who paid?):",
            reply_markup=_kbd(buttons, columns=2, back_cb="splitex_nav:back_amount"),
        )
        return

    # Ask Equal Split vs Custom Split
    sdb.upsert_telegram_state(
        chat_id=chat_id,
        active_mode="splitex",
        group_id=group_id,
        awaiting_field="split_type",
        draft_date=state["draft_date"],
        draft_reason=state["draft_reason"],
        draft_amount=state["draft_amount"],
        draft_paid_by_member_id=state["draft_paid_by_member_id"],
    )
    send_fn(
        chat_id,
        "⚖️ How should this expense be split?",
        reply_markup=_kbd(
            [("⚖️ Equal Split", "splitex_split:equal"), ("👥 Custom Split", "splitex_split:custom")],
            columns=2,
            back_cb="splitex_nav:back_paid",
        ),
    )


def _save_splitex_telegram_expense(
    sdb: SplitExDB,
    chat_id: int,
    group_id: int,
    state: Dict[str, Any],
    members: List[Dict[str, Any]],
    split_member_ids: List[int],
    split_type: str,
    send_fn: Callable[..., None],
) -> None:
    amount_val = float(state["draft_amount"])
    shares = split_equally(amount_val, split_member_ids)
    ok, msg = sdb.add_expense(
        group_id=group_id,
        expense_date=state["draft_date"],
        reason=state["draft_reason"],
        amount=amount_val,
        paid_by_member_id=int(state["draft_paid_by_member_id"]),
        split_type=split_type,
        splits=shares,
    )
    sdb.upsert_telegram_state(chat_id=chat_id, active_mode="splitex", group_id=group_id)
    if not ok:
        send_fn(chat_id, f"⚠️ {html.escape(msg)}")
        return

    payer_name = next((m["name"] for m in members if m["id"] == int(state["draft_paid_by_member_id"])), "Member")
    split_names = ", ".join(m["name"] for m in members if m["id"] in split_member_ids)
    send_fn(
        chat_id,
        "✅ <b>SplitEx Expense Saved!</b>\n\n"
        f"• <b>Date:</b> {html.escape(state['draft_date'])}\n"
        f"• <b>Reason:</b> {html.escape(state['draft_reason'])}\n"
        f"• <b>Amount:</b> ₹{amount_val:,.2f}\n"
        f"• <b>Paid By:</b> {html.escape(payer_name)}\n"
        f"• <b>Split ({split_type}):</b> {html.escape(split_names)}",
        reply_markup=_kbd(
            [
                ("💸 Add Another", "splitex_act:pay"),
                ("⚖️ Settle Expenses", "splitex_act:settle"),
                ("📁 Other Trips", "splitex_nav:trips"),
                ("💰 Budget", "mode:budget"),
            ],
            columns=2,
            include_cancel=False,
        ),
    )


def _send_custom_split_selector(
    chat_id: int,
    members: List[Dict[str, Any]],
    selected_ids: List[int],
    send_fn: Callable[..., None],
) -> None:
    buttons = [
        (f"{'✅' if m['id'] in selected_ids else '⬜'} {m['name']}", f"splitex_toggle:{m['id']}")
        for m in members
    ]
    buttons.append((f"➕ Add Expense ({len(selected_ids)} selected)", "splitex_split:confirm"))
    send_fn(
        chat_id,
        "👥 <b>Custom Split</b> — Tap people to select/deselect, then tap <b>Add Expense</b>:",
        reply_markup=_kbd(buttons, columns=2, back_cb="splitex_nav:back_split"),
    )


def handle_splitex_callback(
    base_db: Any,
    chat_id: int,
    budget_user: Dict[str, Any],
    data: str,
    send_fn: Callable[..., None],
) -> None:
    sdb = SplitExDB(base_db)
    suser = sdb.get_or_create_user_by_email(budget_user.get("email", ""), budget_user.get("full_name"))
    if not suser:
        send_fn(chat_id, "⚠️ Unable to resolve your SplitEx account.")
        return
    state = sdb.get_telegram_state(chat_id) or {"active_mode": "splitex"}

    if data == "splitex_nav:trips":
        show_incomplete_trips(base_db, chat_id, budget_user, send_fn)
        return

    if data == "splitex_nav:cancel":
        sdb.upsert_telegram_state(chat_id=chat_id, active_mode="splitex", group_id=state.get("group_id"))
        send_fn(
            chat_id,
            "🗑️ Cancelled SplitEx entry.",
            reply_markup=_kbd([("📁 Trips", "splitex_nav:trips"), ("💰 Budget", "mode:budget")], columns=2, include_cancel=False),
        )
        return

    if data.startswith("splitex_grp:"):
        gid = int(data.split(":", 1)[1])
        grp = sdb.get_group(gid, user_id=suser["id"])
        if not grp:
            send_fn(chat_id, "⚠️ Trip not found.")
            return
        sdb.upsert_telegram_state(chat_id=chat_id, active_mode="splitex", group_id=gid)
        _prompt_trip_actions(chat_id, grp, send_fn)
        return

    gid = state.get("group_id")
    grp = sdb.get_group(gid, user_id=suser["id"]) if gid else None
    if not grp:
        show_incomplete_trips(base_db, chat_id, budget_user, send_fn)
        return

    if data == "splitex_nav:trip":
        sdb.upsert_telegram_state(chat_id=chat_id, active_mode="splitex", group_id=gid)
        _prompt_trip_actions(chat_id, grp, send_fn)
        return

    if data == "splitex_act:pay":
        perms = sdb.get_user_permissions(gid, suser["id"])
        if not perms["can_add_expense"]:
            msg = (
                "❄️ <b>Expenses Frozen:</b> Only the Group Owner/Co-Host can add expenses until unfrozen."
                if perms["is_frozen"]
                else "👁️ <b>View-Only Access:</b> You do not have permission to add expenses in this group."
            )
            send_fn(chat_id, msg, reply_markup=_kbd([], columns=1, back_cb="splitex_nav:trip", include_cancel=False))
            return
        members = sdb.get_members(gid)
        if len(members) < 2:
            send_fn(chat_id, "⚠️ Add at least 2 people to this trip in the web app before adding expenses.")
            return
        _prompt_payment_step(sdb, chat_id, {"group_id": gid}, send_fn)
        return

    if data == "splitex_act:settle":
        members = sdb.get_members(gid)
        expenses = sdb.get_group_expenses(gid)
        transfers = simplify_debts(members, expenses)
        if not transfers:
            send_fn(
                chat_id,
                f"🎉 <b>{html.escape(grp['title'])}</b> is all settled up!",
                reply_markup=_kbd([("📁 Trips", "splitex_nav:trips"), ("💰 Budget", "mode:budget")], columns=2, include_cancel=False),
            )
            return
        perms = sdb.get_user_permissions(gid, suser["id"])
        user_member_ids = sdb.get_user_member_ids(gid, suser["id"])
        req_map = sdb.get_group_settlement_requests(gid)
        lines = [f"⚖️ <b>Settle Expenses — {html.escape(grp['title'])}</b>\n"]
        buttons = []
        for idx, t in enumerate(transfers):
            from_id = int(t["from_id"])
            to_id = int(t["to_id"])
            owed_amt = float(t["amount"])
            is_payer = from_id in user_member_ids
            is_recipient = to_id in user_member_ids
            sreq = req_map.get((from_id, to_id))
            req_status = sreq["status"] if sreq else None
            lines.append(f"• <b>{html.escape(t['from_name'])}</b> owes <b>{html.escape(t['to_name'])}</b> ₹{owed_amt:,.2f}")
            if is_recipient or ((perms["is_owner"] or perms["is_co_owner"]) and not is_payer):
                if req_status == "pending_verification":
                    paid_amt = float(sreq["paid_amount"])
                    lines.append(f"  📩 Pending verification: ₹{paid_amt:,.2f} ({sreq['payment_method']})")
                    buttons.append((f"✅ Full: {t['from_name']} → {t['to_name']}", f"splitex_vfull:{idx}"))
                    buttons.append((f"➗ Partial ₹{paid_amt:,.0f}: {t['from_name']}", f"splitex_vpart:{idx}"))
                else:
                    lines.append(f"  ⏳ Waiting for {html.escape(t['from_name'])} to initiate Settle Up")
            elif is_payer:
                if req_status == "pending_verification":
                    lines.append(f"  ⏳ Awaiting verification from {html.escape(t['to_name'])}")
                else:
                    buttons.append((f"💵 Offline Settle Up: {t['to_name']} (₹{owed_amt:,.0f})", f"splitex_payoff:{idx}"))
        send_fn(
            chat_id,
            "\n".join(lines),
            reply_markup=_kbd(buttons, columns=1, back_cb="splitex_nav:trip", include_cancel=False),
        )
        return

    if data.startswith("splitex_payoff:"):
        idx = int(data.split(":", 1)[1])
        members = sdb.get_members(gid)
        expenses = sdb.get_group_expenses(gid)
        transfers = simplify_debts(members, expenses)
        user_member_ids = sdb.get_user_member_ids(gid, suser["id"])
        if 0 <= idx < len(transfers):
            t = transfers[idx]
            if int(t["from_id"]) in user_member_ids:
                ok, msg = sdb.initiate_settlement_request(
                    gid, int(t["from_id"]), int(t["to_id"]), float(t["amount"]), float(t["amount"]), "offline", created_by_user_id=suser["id"]
                )
                send_fn(chat_id, f"✅ {html.escape(msg)}" if ok else f"⚠️ {html.escape(msg)}")
            else:
                send_fn(chat_id, "⚠️ Only the owing member can initiate Settle Up.")
        handle_splitex_callback(base_db, chat_id, budget_user, "splitex_act:settle", send_fn)
        return

    if data.startswith("splitex_vfull:") or data.startswith("splitex_vpart:"):
        is_full = data.startswith("splitex_vfull:")
        idx = int(data.split(":", 1)[1])
        members = sdb.get_members(gid)
        expenses = sdb.get_group_expenses(gid)
        transfers = simplify_debts(members, expenses)
        perms = sdb.get_user_permissions(gid, suser["id"])
        user_member_ids = sdb.get_user_member_ids(gid, suser["id"])
        if 0 <= idx < len(transfers):
            t = transfers[idx]
            if int(t["to_id"]) in user_member_ids or perms["is_owner"] or perms["is_co_owner"]:
                ok, msg = sdb.verify_and_settle_request(
                    gid,
                    int(t["from_id"]),
                    int(t["to_id"]),
                    settlement_type="full" if is_full else "partial",
                    verified_by_user_id=suser["id"],
                )
                send_fn(chat_id, f"✅ {html.escape(msg)}" if ok else f"⚠️ {html.escape(msg)}")
            else:
                send_fn(chat_id, "⚠️ Only the recipient or Owner/Co-Host can verify receipt.")
        handle_splitex_callback(base_db, chat_id, budget_user, "splitex_act:settle", send_fn)
        return

    if data == "splitex_nav:back_date":
        _prompt_payment_step(sdb, chat_id, {"group_id": gid}, send_fn)
        return
    if data == "splitex_nav:back_reason":
        _prompt_payment_step(sdb, chat_id, {"group_id": gid, "draft_date": state.get("draft_date")}, send_fn)
        return
    if data == "splitex_nav:back_amount":
        _prompt_payment_step(
            sdb, chat_id, {"group_id": gid, "draft_date": state.get("draft_date"), "draft_reason": state.get("draft_reason")}, send_fn
        )
        return
    if data in ("splitex_nav:back_paid", "splitex_nav:back_split"):
        _prompt_payment_step(
            sdb,
            chat_id,
            {
                "group_id": gid,
                "draft_date": state.get("draft_date"),
                "draft_reason": state.get("draft_reason"),
                "draft_amount": state.get("draft_amount"),
                "draft_paid_by_member_id": state.get("draft_paid_by_member_id") if data == "splitex_nav:back_split" else None,
            },
            send_fn,
        )
        return

    if data == "splitex_date:today":
        state["draft_date"] = datetime.now().strftime("%Y-%m-%d")
        _prompt_payment_step(sdb, chat_id, state, send_fn)
        return
    if data == "splitex_date:yesterday":
        state["draft_date"] = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
        _prompt_payment_step(sdb, chat_id, state, send_fn)
        return
    if data.startswith("splitex_paid:"):
        state["draft_paid_by_member_id"] = int(data.split(":", 1)[1])
        _prompt_payment_step(sdb, chat_id, state, send_fn)
        return

    if data == "splitex_split:equal":
        members = sdb.get_members(gid)
        _save_splitex_telegram_expense(sdb, chat_id, gid, state, members, [m["id"] for m in members], "equal", send_fn)
        return
    if data == "splitex_split:custom":
        members = sdb.get_members(gid)
        sdb.upsert_telegram_state(
            chat_id=chat_id,
            active_mode="splitex",
            group_id=gid,
            awaiting_field="split_members",
            draft_date=state.get("draft_date"),
            draft_reason=state.get("draft_reason"),
            draft_amount=state.get("draft_amount"),
            draft_paid_by_member_id=state.get("draft_paid_by_member_id"),
            draft_split_member_ids="",
        )
        _send_custom_split_selector(chat_id, members, [], send_fn)
        return
    if data.startswith("splitex_toggle:"):
        mid = int(data.split(":", 1)[1])
        raw_ids = (state.get("draft_split_member_ids") or "").strip()
        sel = [int(x) for x in raw_ids.split(",") if x.strip()]
        if mid in sel:
            sel.remove(mid)
        else:
            sel.append(mid)
        sdb.upsert_telegram_state(
            chat_id=chat_id,
            active_mode="splitex",
            group_id=gid,
            awaiting_field="split_members",
            draft_date=state.get("draft_date"),
            draft_reason=state.get("draft_reason"),
            draft_amount=state.get("draft_amount"),
            draft_paid_by_member_id=state.get("draft_paid_by_member_id"),
            draft_split_member_ids=",".join(str(x) for x in sel),
        )
        members = sdb.get_members(gid)
        _send_custom_split_selector(chat_id, members, sel, send_fn)
        return
    if data == "splitex_split:confirm":
        raw_ids = (state.get("draft_split_member_ids") or "").strip()
        sel = [int(x) for x in raw_ids.split(",") if x.strip()]
        if not sel:
            send_fn(chat_id, "⚠️ Please select at least 1 person first.")
            return
        members = sdb.get_members(gid)
        _save_splitex_telegram_expense(sdb, chat_id, gid, state, members, sel, "custom", send_fn)
        return


def handle_splitex_text(
    base_db: Any,
    chat_id: int,
    budget_user: Dict[str, Any],
    text: str,
    send_fn: Callable[..., None],
) -> None:
    sdb = SplitExDB(base_db)
    state = sdb.get_telegram_state(chat_id)
    if not state or not state.get("awaiting_field") or not state.get("group_id"):
        show_incomplete_trips(base_db, chat_id, budget_user, send_fn)
        return

    awaiting = state["awaiting_field"]
    if awaiting == "date":
        norm = _normalize_date(text)
        if not norm:
            send_fn(chat_id, "⚠️ Invalid date. Tap Today/Yesterday or enter <code>DD-MM-YYYY</code>:")
            return
        state["draft_date"] = norm
    elif awaiting == "reason":
        if not text.strip():
            send_fn(chat_id, "⚠️ Please enter a valid reason:")
            return
        state["draft_reason"] = text.strip()
    elif awaiting == "amount":
        m = re.search(r"^\s*(\d+(?:\.\d{1,2})?)\s*$", text)
        if not m or float(m.group(1)) <= 0:
            send_fn(chat_id, "⚠️ Please enter a positive number (e.g., <code>1200</code>):")
            return
        state["draft_amount"] = float(m.group(1))
    else:
        show_incomplete_trips(base_db, chat_id, budget_user, send_fn)
        return

    _prompt_payment_step(sdb, chat_id, state, send_fn)
