"""
Isolated Streamlit UI for SplitEx (Splitwise-style expense splitting).
All session_state keys and CSS classes are prefixed with splitex_ / splitex-.
"""
from datetime import date, datetime
from typing import Any, Dict, List
import pandas as pd
import streamlit as st

from splitex.db import SplitExDB
from splitex.engine import compute_member_balances, simplify_debts, split_equally


def _init_splitex_state() -> None:
    defaults = {
        "splitex_user": None,
        "splitex_auth_mode": None,
        "splitex_group_id": None,
        "splitex_edit_expense_id": None,
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def _get_splitex_db(base_db: Any) -> SplitExDB:
    if "splitex_db_instance" not in st.session_state:
        st.session_state.splitex_db_instance = SplitExDB(base_db)
    return st.session_state.splitex_db_instance


def _render_header(show_logout: bool = False) -> None:
    st.markdown(
        """
        <style>
        .splitex-banner {
            background: linear-gradient(135deg, #0f766e 0%, #0d9488 100%);
            padding: 1.25rem 1.5rem;
            border-radius: 12px;
            color: white;
            margin-bottom: 1.25rem;
        }
        .splitex-banner-title {
            font-size: 1.8rem;
            font-weight: 700;
            margin: 0;
        }
        .splitex-banner-sub {
            font-size: 0.95rem;
            opacity: 0.92;
            margin-top: 0.25rem;
        }
        .splitex-chip {
            display: inline-block;
            background: #f0fdfa;
            border: 1px solid #99f6e4;
            color: #115e59;
            padding: 0.25rem 0.65rem;
            border-radius: 999px;
            font-size: 0.88rem;
            margin: 0.15rem 0.25rem 0.15rem 0;
        }
        </style>
        <div class="splitex-banner">
            <div class="splitex-banner-title">🤝 SplitEx</div>
            <div class="splitex-banner-sub">Split bills with friends or on a trip — track shares and settle up effortlessly</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    nav_cols = st.columns([2, 6, 2])
    with nav_cols[0]:
        if st.button("← Back to Main Page", key="splitex_back_main", use_container_width=True):
            st.session_state.splitex_active = False
            st.rerun()
    if show_logout and st.session_state.get("splitex_user"):
        with nav_cols[1]:
            u = st.session_state.splitex_user
            st.caption(f"Signed in to SplitEx as **{u.get('name') or u['email']}** ({u['email']})")
        with nav_cols[2]:
            if st.button("🚪 Logout", key="splitex_logout", use_container_width=True):
                st.session_state.splitex_user = None
                st.session_state.splitex_auth_mode = None
                st.session_state.splitex_group_id = None
                st.session_state.splitex_edit_expense_id = None
                st.rerun()


def _render_auth(sdb: SplitExDB) -> None:
    _render_header(show_logout=False)
    _, mid, _ = st.columns([1, 2, 1])
    with mid:
        c1, c2 = st.columns(2)
        with c1:
            if st.button("Sign In", key="splitex_btn_signin", use_container_width=True, type="primary"):
                st.session_state.splitex_auth_mode = "signin"
                st.rerun()
        with c2:
            if st.button("New User", key="splitex_btn_newuser", use_container_width=True):
                st.session_state.splitex_auth_mode = "signup"
                st.rerun()

        mode = st.session_state.get("splitex_auth_mode") or "signin"
        st.markdown("---")

        if mode == "signin":
            st.subheader("Sign In to SplitEx")
            with st.form("splitex_signin_form"):
                email = st.text_input("Email ID", placeholder="you@example.com", key="splitex_login_email")
                password = st.text_input("Password", type="password", key="splitex_login_pwd")
                submitted = st.form_submit_button("Sign In", use_container_width=True)
                if submitted:
                    ok, res = sdb.authenticate_user(email, password)
                    if ok:
                        st.session_state.splitex_user = res
                        st.session_state.splitex_group_id = None
                        st.rerun()
                    else:
                        st.error(res)
        else:
            st.subheader("Create SplitEx Account")
            with st.form("splitex_signup_form"):
                name = st.text_input("Name (optional)", placeholder="e.g. Karthik", key="splitex_reg_name")
                email = st.text_input("Email ID", placeholder="you@example.com", key="splitex_reg_email")
                password = st.text_input("Password", type="password", key="splitex_reg_pwd")
                confirm = st.text_input("Confirm Password", type="password", key="splitex_reg_confirm")
                submitted = st.form_submit_button("Create Account", use_container_width=True)
                if submitted:
                    if password != confirm:
                        st.error("Passwords do not match.")
                    else:
                        ok, res = sdb.register_user(email, password, name)
                        if ok:
                            st.session_state.splitex_user = res
                            st.session_state.splitex_group_id = None
                            st.success("Account created! Welcome to SplitEx.")
                            st.rerun()
                        else:
                            st.error(res)


def _render_group_selector(sdb: SplitExDB, user_id: int) -> None:
    st.subheader("Step 1: Enter Title (Group / Event / Trip)")
    col_new, col_existing = st.columns(2)

    with col_new:
        with st.form("splitex_create_group_form", clear_on_submit=True):
            title = st.text_input(
                "New Group / Trip Title",
                placeholder="e.g., Goa Trip, Team Lunch, Flatmates Dec",
                key="splitex_new_title",
            )
            if st.form_submit_button("Create / Continue", use_container_width=True, type="primary"):
                ok, res = sdb.create_group(user_id, title)
                if ok:
                    st.session_state.splitex_group_id = res["id"]
                    st.session_state.splitex_edit_expense_id = None
                    st.rerun()
                else:
                    st.error(res)

    with col_existing:
        groups = sdb.get_user_groups(user_id)
        if groups:
            options = {f"{g['title']} (#{g['id']})": g["id"] for g in groups}
            cur_id = st.session_state.get("splitex_group_id")
            labels = list(options.keys())
            default_idx = 0
            for idx, lbl in enumerate(labels):
                if options[lbl] == cur_id:
                    default_idx = idx
                    break
            selected_lbl = st.selectbox("Or Open Saved Title", options=labels, index=default_idx, key="splitex_saved_titles")
            if st.button("Open Selected Group", key="splitex_open_group", use_container_width=True):
                st.session_state.splitex_group_id = options[selected_lbl]
                st.session_state.splitex_edit_expense_id = None
                st.rerun()
        else:
            st.info("No saved groups yet. Create your first Title on the left!")


def _render_people_section(sdb: SplitExDB, group_id: int) -> List[Dict[str, Any]]:
    st.subheader("Step 2: Add People (Participants)")
    members = sdb.get_members(group_id)

    with st.form("splitex_add_person_form", clear_on_submit=True):
        c1, c2 = st.columns([3, 1])
        with c1:
            person_name = st.text_input("Person Name", placeholder="e.g., Ravi, Karthik, Priya", key="splitex_person_input")
        with c2:
            st.write("")
            st.write("")
            added = st.form_submit_button("Add Person", use_container_width=True)
        if added:
            ok, msg = sdb.add_member(group_id, person_name)
            if ok:
                st.rerun()
            else:
                st.warning(msg)

    if members:
        chips_html = "".join(f'<span class="splitex-chip">👤 {m["name"]}</span>' for m in members)
        st.markdown(chips_html, unsafe_allow_html=True)
        with st.expander("Manage / Remove Participants", expanded=False):
            for m in members:
                mc1, mc2 = st.columns([4, 1])
                mc1.write(f"👤 **{m['name']}**")
                if mc2.button("Remove", key=f"splitex_rm_m_{m['id']}"):
                    ok, msg = sdb.delete_member(m["id"], group_id)
                    if ok:
                        st.rerun()
                    else:
                        st.warning(msg)
    else:
        st.info("Add at least 2 people to start splitting expenses.")

    return members


def _render_add_expense(sdb: SplitExDB, group_id: int, members: List[Dict[str, Any]]) -> None:
    st.subheader("Step 3: Add Expense")
    member_map = {m["name"]: m["id"] for m in members}
    member_names = list(member_map.keys())

    pending = st.session_state.get("splitex_pending_expense")
    if pending and pending.get("group_id") != group_id:
        pending = None
        st.session_state.splitex_pending_expense = None

    if not pending:
        with st.form(f"splitex_add_exp_form_{group_id}", clear_on_submit=True):
            c1, c2, c3 = st.columns(3)
            with c1:
                exp_date = st.date_input("Date", value=date.today(), key=f"splitex_exp_date_{group_id}")
            with c2:
                reason = st.text_input("Reason / Description", placeholder="e.g., Hotel booking, Fuel, Dinner", key=f"splitex_exp_reason_{group_id}")
            with c3:
                amount = st.number_input("Amount (₹)", min_value=0.0, step=10.0, format="%.2f", key=f"splitex_exp_amt_{group_id}")

            paid_by_name = st.selectbox("Paid By ('By Whom')", options=member_names, key=f"splitex_paid_by_{group_id}")

            submitted = st.form_submit_button("➕ Add Expense", use_container_width=True, type="primary")
            if submitted:
                if not reason.strip():
                    st.error("Please enter a Reason / Description.")
                elif amount <= 0:
                    st.error("Amount must be greater than 0.")
                else:
                    st.session_state.splitex_pending_expense = {
                        "group_id": group_id,
                        "date": exp_date.strftime("%Y-%m-%d"),
                        "reason": reason.strip(),
                        "amount": float(amount),
                        "paid_by_id": member_map[paid_by_name],
                        "paid_by_name": paid_by_name,
                        "split_choice": None,
                    }
                    st.rerun()
        return

    with st.container(border=True):
        st.info(
            f"**Pending Expense:** `{pending['reason']}` — `₹{pending['amount']:,.2f}` | "
            f"📅 {pending['date']} | 💳 Paid by **{pending['paid_by_name']}**"
        )
        st.markdown("**How would you like to split this expense?**")
        b1, b2, b3 = st.columns([2, 2, 1])
        with b1:
            if st.button("⚖️ Equal Split", key=f"splitex_btn_eq_{group_id}", use_container_width=True, type="primary"):
                shares = split_equally(pending["amount"], [m["id"] for m in members])
                ok, msg = sdb.add_expense(
                    group_id, pending["date"], pending["reason"], pending["amount"], pending["paid_by_id"], "equal", shares
                )
                if ok:
                    st.session_state.splitex_pending_expense = None
                    st.success("Expense added and split equally among all members!")
                    st.rerun()
                else:
                    st.error(msg)
        with b2:
            if st.button("👥 Custom Split", key=f"splitex_btn_cust_{group_id}", use_container_width=True):
                pending["split_choice"] = "custom"
                st.session_state.splitex_pending_expense = pending
                st.rerun()
        with b3:
            if st.button("❌ Cancel", key=f"splitex_btn_cancel_{group_id}", use_container_width=True):
                st.session_state.splitex_pending_expense = None
                st.rerun()

        if pending.get("split_choice") == "custom":
            st.markdown("---")
            st.markdown("**Select the people sharing this expense:**")
            selected_ids: List[int] = []
            chk_cols = st.columns(min(4, len(members)))
            for idx, m in enumerate(members):
                with chk_cols[idx % len(chk_cols)]:
                    if st.checkbox(m["name"], value=False, key=f"splitex_cust_chk_{group_id}_{m['id']}"):
                        selected_ids.append(m["id"])

            if st.button("✅ Add Expense", key=f"splitex_confirm_cust_{group_id}", use_container_width=True, type="primary"):
                if not selected_ids:
                    st.error("Please select at least 1 person to split this expense.")
                else:
                    shares = split_equally(pending["amount"], selected_ids)
                    ok, msg = sdb.add_expense(
                        group_id, pending["date"], pending["reason"], pending["amount"], pending["paid_by_id"], "custom", shares
                    )
                    if ok:
                        st.session_state.splitex_pending_expense = None
                        st.success(f"Expense split equally among {len(selected_ids)} selected people!")
                        st.rerun()
                    else:
                        st.error(msg)


def _render_dashboard(sdb: SplitExDB, group_id: int, members: List[Dict[str, Any]]) -> None:
    expenses = sdb.get_group_expenses(group_id)
    summary = compute_member_balances(members, expenses)
    transfers = simplify_debts(members, expenses)

    st.markdown("---")
    st.subheader("📊 Group Summary & Balances")
    m1, m2, m3 = st.columns(3)
    m1.metric("Total Group Spend", f"₹{summary['total_spend']:,.2f}")
    m2.metric("Total Expenses", summary["expense_count"])
    m3.metric("Pending Settlements", len(transfers))

    col_left, col_right = st.columns(2)
    with col_left:
        st.markdown("**Per-Person Paid vs. Share**")
        stats_df = pd.DataFrame(summary["member_stats"])
        if not stats_df.empty:
            display_stats = stats_df[["name", "paid", "share", "net"]].rename(
                columns={"name": "Person", "paid": "Paid (₹)", "share": "Share (₹)", "net": "Net (₹)"}
            )
            st.dataframe(display_stats, use_container_width=True, hide_index=True)

    with col_right:
        st.markdown("**⚖️ Who Owes Whom (Simplified)**")
        if not transfers:
            st.success("🎉 All settled up! Everyone's balance is ₹0.00.")
        else:
            for idx, t in enumerate(transfers):
                tc1, tc2 = st.columns([3, 1])
                tc1.info(f"**{t['from_name']}** owes **{t['to_name']}** `₹{t['amount']:,.2f}`")
                if tc2.button("Settle Up", key=f"splitex_settle_{group_id}_{idx}", use_container_width=True):
                    ok, msg = sdb.add_expense(
                        group_id=group_id,
                        expense_date=date.today().strftime("%Y-%m-%d"),
                        reason=f"Settlement: {t['from_name']} -> {t['to_name']}",
                        amount=t["amount"],
                        paid_by_member_id=t["from_id"],
                        split_type="exact",
                        splits={t["to_id"]: t["amount"]},
                        is_settlement=True,
                    )
                    if ok:
                        st.success(f"Recorded settlement of ₹{t['amount']:,.2f}!")
                        st.rerun()
                    else:
                        st.error(msg)

    st.markdown("---")
    st.subheader("🧾 Expense History")
    if not expenses:
        st.info("No expenses recorded in this group yet.")
        return

    member_map = {m["name"]: m["id"] for m in members}
    member_names = list(member_map.keys())

    for exp in expenses:
        is_settle = bool(exp.get("is_settlement"))
        badge = "🤝 [Settlement] " if is_settle else ""
        split_desc = ", ".join(f"{s['member_name']}: ₹{float(s['share_amount']):,.2f}" for s in exp.get("splits", []))
        with st.container(border=True):
            ec1, ec2, ec3 = st.columns([4, 1, 1])
            with ec1:
                st.markdown(
                    f"**{badge}{exp['reason']}** — `₹{float(exp['amount']):,.2f}`  \n"
                    f"📅 {exp['expense_date']} | 💳 Paid by **{exp['paid_by_name']}** | Split ({exp['split_type']}): {split_desc}"
                )
            with ec2:
                if not is_settle and st.button("✏️ Edit", key=f"splitex_edit_btn_{exp['id']}", use_container_width=True):
                    st.session_state.splitex_edit_expense_id = exp["id"]
                    st.rerun()
            with ec3:
                if st.button("🗑️ Delete", key=f"splitex_del_btn_{exp['id']}", use_container_width=True):
                    if sdb.delete_expense(exp["id"], group_id):
                        st.session_state.splitex_edit_expense_id = None
                        st.rerun()

            if st.session_state.get("splitex_edit_expense_id") == exp["id"]:
                with st.form(f"splitex_edit_form_{exp['id']}"):
                    try:
                        cur_dt = datetime.strptime(str(exp["expense_date"]), "%Y-%m-%d").date()
                    except Exception:
                        cur_dt = date.today()
                    new_date = st.date_input("Date", value=cur_dt, key=f"splitex_ed_dt_{exp['id']}")
                    new_reason = st.text_input("Reason", value=exp["reason"], key=f"splitex_ed_rs_{exp['id']}")
                    new_amt = st.number_input("Amount (₹)", value=float(exp["amount"]), min_value=0.0, step=10.0, key=f"splitex_ed_am_{exp['id']}")
                    p_idx = member_names.index(exp["paid_by_name"]) if exp["paid_by_name"] in member_names else 0
                    new_payer = st.selectbox("Paid By", options=member_names, index=p_idx, key=f"splitex_ed_py_{exp['id']}")

                    existing_split_ids = [s["member_id"] for s in exp.get("splits", [])]
                    ed_selected = []
                    chk_c = st.columns(min(4, len(members)))
                    for idx, m in enumerate(members):
                        with chk_c[idx % len(chk_c)]:
                            checked = m["id"] in existing_split_ids if existing_split_ids else True
                            if st.checkbox(m["name"], value=checked, key=f"splitex_ed_chk_{exp['id']}_{m['id']}"):
                                ed_selected.append(m["id"])

                    sc1, sc2 = st.columns(2)
                    if sc1.form_submit_button("💾 Save", use_container_width=True):
                        if not new_reason.strip() or new_amt <= 0 or not ed_selected:
                            st.error("Enter valid reason, positive amount, and at least 1 participant.")
                        else:
                            shares = split_equally(new_amt, ed_selected)
                            ok, msg = sdb.update_expense(
                                exp["id"], group_id, new_date.strftime("%Y-%m-%d"), new_reason, new_amt, member_map[new_payer], "equal", shares
                            )
                            if ok:
                                st.session_state.splitex_edit_expense_id = None
                                st.rerun()
                            else:
                                st.error(msg)
                    if sc2.form_submit_button("Cancel", use_container_width=True):
                        st.session_state.splitex_edit_expense_id = None
                        st.rerun()


def render_splitex_app(base_db: Any) -> None:
    """Entry point for the isolated SplitEx Streamlit module."""
    _init_splitex_state()
    sdb = _get_splitex_db(base_db)

    if not st.session_state.get("splitex_user"):
        _render_auth(sdb)
        return

    _render_header(show_logout=True)
    user = st.session_state.splitex_user
    _render_group_selector(sdb, user["id"])

    group_id = st.session_state.get("splitex_group_id")
    if group_id:
        grp = sdb.get_group(group_id, user_id=user["id"])
        if grp:
            st.markdown("---")
            st.markdown(f"### 📁 Active Group: **{grp['title']}**")
            members = _render_people_section(sdb, group_id)
            if len(members) >= 2:
                st.markdown("---")
                _render_add_expense(sdb, group_id, members)
                _render_dashboard(sdb, group_id, members)
