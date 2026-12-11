"""
Isolated Streamlit UI for SplitEx (Splitwise-style expense splitting).
All session_state keys and CSS classes are prefixed with splitex_ / splitex-.
"""
from datetime import date, datetime
import os
from typing import Any, Dict, List, Optional
from urllib.parse import quote
import pandas as pd
import streamlit as st

from splitex.db import SplitExDB
from splitex.engine import compute_member_balances, simplify_debts, split_equally


def _get_app_base_url() -> str:
    env_url = os.getenv("APP_BASE_URL") or os.getenv("STREAMLIT_APP_URL")
    if env_url:
        return env_url.rstrip("/")
    try:
        if "APP_BASE_URL" in st.secrets:
            return str(st.secrets["APP_BASE_URL"]).rstrip("/")
    except Exception:
        pass
    return "https://family-budget-tracker.onrender.com"


def _init_splitex_state() -> None:
    defaults = {
        "splitex_user": None,
        "splitex_is_superadmin": False,
        "splitex_auth_mode": None,
        "splitex_group_id": None,
        "splitex_edit_expense_id": None,
        "splitex_pending_expense": None,
        "splitex_invite_token": None,
        "splitex_invite_user_prefix": None,
        "splitex_readonly_mode": False,
        "splitex_show_ro_link_group_id": None,
        "splitex_send_link_member_id": None,
        "splitex_last_wa_info": None,
        "splitex_forgot_mode": None,  # None | 'request' | 'popup' | 'reset'
        "splitex_reset_token_display": None,
        "splitex_copied_token": False,
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


@st.cache_resource(show_spinner=False)
def _get_splitex_db(_base_db: Any) -> SplitExDB:
    return SplitExDB(_base_db)


def _clear_invite_params() -> None:
    st.session_state.splitex_invite_token = None
    st.session_state.splitex_invite_user_prefix = None
    st.session_state.splitex_readonly_mode = False
    try:
        if "splitex_invite" in st.query_params:
            del st.query_params["splitex_invite"]
        if "user" in st.query_params:
            del st.query_params["user"]
    except Exception:
        pass


def _render_header(show_logout: bool = False, readonly: bool = False) -> None:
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
            _clear_invite_params()
            st.rerun()
    if readonly:
        with nav_cols[1]:
            st.caption("👁️ Viewing in **Read-Only Mode**")
        with nav_cols[2]:
            if st.button("🔑 Sign In for Full Access", key="splitex_ro_signin", use_container_width=True, type="primary"):
                st.session_state.splitex_readonly_mode = False
                st.session_state.splitex_auth_mode = "signin"
                st.rerun()
    elif show_logout and st.session_state.get("splitex_user"):
        with nav_cols[1]:
            u = st.session_state.splitex_user
            role_badge = "🔱 SuperAdmin" if st.session_state.get("splitex_is_superadmin") else u.get("email")
            st.caption(f"Signed in to SplitEx as **{u.get('name') or u['email']}** ({role_badge})")
        with nav_cols[2]:
            if st.button("🚪 Logout", key="splitex_logout", use_container_width=True):
                st.session_state.splitex_user = None
                st.session_state.splitex_is_superadmin = False
                st.session_state.splitex_auth_mode = None
                st.session_state.splitex_group_id = None
                st.session_state.splitex_edit_expense_id = None
                st.session_state.splitex_pending_expense = None
                st.rerun()


def _render_forgot_password(sdb: SplitExDB) -> None:
    st.subheader("🔑 Forgot / Reset Password")
    fmode = st.session_state.get("splitex_forgot_mode") or "request"

    if fmode == "request":
        with st.form("splitex_forgot_req_form"):
            email = st.text_input("Registered Email ID", placeholder="you@example.com", key="splitex_forgot_email")
            c1, c2 = st.columns(2)
            gen = c1.form_submit_button("Generate Reset Token", use_container_width=True, type="primary")
            cancel = c2.form_submit_button("← Back to Sign In", use_container_width=True)
            if cancel:
                st.session_state.splitex_forgot_mode = None
                st.rerun()
            if gen:
                ok, res = sdb.create_password_reset_token(email)
                if ok:
                    st.session_state.splitex_reset_token_display = res
                    st.session_state.splitex_forgot_mode = "popup"
                    st.session_state.splitex_copied_token = False
                    st.rerun()
                else:
                    st.error(res)

    elif fmode == "popup":
        token = st.session_state.get("splitex_reset_token_display") or ""
        with st.container(border=True):
            st.success("🎫 **Password Reset Token Generated** (valid for 15 minutes)")
            st.code(token, language="text")
            if st.session_state.get("splitex_copied_token"):
                st.info("✅ Token copied! Click **Reset Password** below and paste it.")
            p1, p2 = st.columns(2)
            with p1:
                if st.button("📋 Copy Token", key="splitex_copy_reset_tok", use_container_width=True):
                    st.session_state.splitex_copied_token = True
                    st.rerun()
            with p2:
                if st.button("🔄 Reset Password", key="splitex_goto_reset_form", use_container_width=True, type="primary"):
                    st.session_state.splitex_forgot_mode = "reset"
                    st.rerun()
            if st.button("← Back to Sign In", key="splitex_popup_back", use_container_width=True):
                st.session_state.splitex_forgot_mode = None
                st.session_state.splitex_reset_token_display = None
                st.rerun()

    elif fmode == "reset":
        with st.form("splitex_do_reset_form"):
            pasted_token = st.text_input("Paste Token", placeholder="Paste your reset token here", key="splitex_paste_tok")
            new_pw = st.text_input("New Password", type="password", key="splitex_new_pw")
            confirm_pw = st.text_input("Confirm New Password", type="password", key="splitex_confirm_new_pw")
            c1, c2 = st.columns(2)
            save = c1.form_submit_button("Update Password", use_container_width=True, type="primary")
            back = c2.form_submit_button("Cancel", use_container_width=True)
            if back:
                st.session_state.splitex_forgot_mode = None
                st.session_state.splitex_reset_token_display = None
                st.rerun()
            if save:
                if new_pw != confirm_pw:
                    st.error("Passwords do not match.")
                else:
                    ok, msg = sdb.reset_password_with_token(pasted_token, new_pw)
                    if ok:
                        st.session_state.splitex_forgot_mode = None
                        st.session_state.splitex_reset_token_display = None
                        st.session_state.splitex_auth_mode = "signin"
                        st.success(msg)
                        st.rerun()
                    else:
                        st.error(msg)


def _render_auth(sdb: SplitExDB, base_db: Any, invite_group: Optional[Dict[str, Any]] = None, prefill_email: str = "") -> None:
    _render_header(show_logout=False)
    _, mid, _ = st.columns([1, 2, 1])
    with mid:
        if st.session_state.get("splitex_forgot_mode"):
            _render_forgot_password(sdb)
            return

        if invite_group is not None:
            c1, c2 = st.columns(2)
            with c1:
                if st.button("Sign In", key="splitex_btn_signin", use_container_width=True, type="primary"):
                    st.session_state.splitex_auth_mode = "signin"
                    st.rerun()
            with c2:
                if st.button("New User", key="splitex_btn_newuser", use_container_width=True):
                    st.session_state.splitex_auth_mode = "signup"
                    st.rerun()
            mode = st.session_state.get("splitex_auth_mode")
            if mode not in ("signin", "signup"):
                mode = "signin"
        else:
            c1, c2, c3 = st.columns(3)
            with c1:
                if st.button("Sign In", key="splitex_btn_signin", use_container_width=True, type="primary"):
                    st.session_state.splitex_auth_mode = "signin"
                    st.rerun()
            with c2:
                if st.button("New User", key="splitex_btn_newuser", use_container_width=True):
                    st.session_state.splitex_auth_mode = "signup"
                    st.rerun()
            with c3:
                if st.button("🔱 SuperAdmin", key="splitex_btn_superadmin", use_container_width=True):
                    st.session_state.splitex_auth_mode = "superadmin"
                    st.rerun()
            mode = st.session_state.get("splitex_auth_mode") or "signin"
        st.markdown("---")

        if mode == "signin":
            st.subheader("Sign In to SplitEx")
            with st.form("splitex_signin_form"):
                email = st.text_input("Email ID", value=prefill_email, placeholder="you@example.com", key="splitex_login_email")
                password = st.text_input("Password", type="password", key="splitex_login_pwd")
                submitted = st.form_submit_button("Sign In", use_container_width=True)
                if submitted:
                    ok, res = sdb.authenticate_user(email, password)
                    if ok:
                        st.session_state.splitex_user = res
                        st.session_state.splitex_is_superadmin = False
                        if invite_group:
                            sdb.link_user_to_member(
                                invite_group["id"],
                                res["id"],
                                res["email"],
                                email_prefix=st.session_state.get("splitex_invite_user_prefix"),
                            )
                            st.session_state.splitex_group_id = invite_group["id"]
                            st.session_state.splitex_readonly_mode = False
                        else:
                            st.session_state.splitex_group_id = None
                        st.rerun()
                    else:
                        st.error(res)

            if st.button("Forgot Password?", key="splitex_forgot_btn", use_container_width=True):
                st.session_state.splitex_forgot_mode = "request"
                st.rerun()

        elif mode == "signup":
            st.subheader("Create SplitEx Account")
            with st.form("splitex_signup_form"):
                name = st.text_input("Name (optional)", placeholder="e.g. Karthik", key="splitex_reg_name")
                email = st.text_input("Email ID", value=prefill_email, placeholder="you@example.com", key="splitex_reg_email")
                upi_label = "UPI ID * (Required to receive/settle payments)" if invite_group else "UPI ID (Optional)"
                upi_id = st.text_input(upi_label, placeholder="e.g. name@okicici", key="splitex_reg_upi")
                password = st.text_input("Password", type="password", key="splitex_reg_pwd")
                confirm = st.text_input("Confirm Password", type="password", key="splitex_reg_confirm")
                submitted = st.form_submit_button("Create Account", use_container_width=True)
                if submitted:
                    clean_upi = (upi_id or "").strip()
                    if password != confirm:
                        st.error("Passwords do not match.")
                    elif invite_group and (not clean_upi or "@" not in clean_upi):
                        st.error("Please enter a valid UPI ID (e.g. name@okicici) to register via invite link.")
                    elif clean_upi and "@" not in clean_upi:
                        st.error("Please enter a valid UPI ID (e.g. name@okicici) or leave it blank.")
                    else:
                        ok, res = sdb.register_user(email, password, name, upi_id=clean_upi or None)
                        if ok:
                            st.session_state.splitex_user = res
                            st.session_state.splitex_is_superadmin = False
                            if invite_group:
                                sdb.link_user_to_member(
                                    invite_group["id"],
                                    res["id"],
                                    res["email"],
                                    email_prefix=st.session_state.get("splitex_invite_user_prefix"),
                                    upi_id=clean_upi,
                                )
                                st.session_state.splitex_group_id = invite_group["id"]
                                st.session_state.splitex_readonly_mode = False
                            else:
                                st.session_state.splitex_group_id = None
                            st.success("Account created! Welcome to SplitEx.")
                            st.rerun()
                        else:
                            st.error(res)

        elif mode == "superadmin":
            st.subheader("🔱 SuperAdmin Login")
            st.info("Uses the exact same Master password as Budget Tracker SuperAdmin.")
            with st.form("splitex_superadmin_form"):
                sa_pwd = st.text_input("Master Password", type="password", key="splitex_sa_pwd")
                submitted = st.form_submit_button("Login as SuperAdmin", use_container_width=True)
                if submitted:
                    if sa_pwd:
                        success, user_data = base_db.authenticate_user("superadmin", sa_pwd)
                        if success and user_data.get("role") == "superadmin":
                            st.session_state.splitex_is_superadmin = True
                            st.session_state.splitex_user = {
                                "id": 0,
                                "name": user_data.get("full_name", "Super Administrator"),
                                "email": "superadmin",
                                "is_superadmin": True,
                            }
                            st.session_state.splitex_group_id = None
                            st.rerun()
                        else:
                            st.error("Invalid master password or SuperAdmin account not found.")
                    else:
                        st.error("Please enter the master password.")


def _render_superadmin_dashboard(sdb: SplitExDB) -> None:
    st.subheader("🔱 SuperAdmin Dashboard — All SplitEx Groups")
    all_groups = sdb.get_all_groups_superadmin()
    if not all_groups:
        st.info("No SplitEx groups exist yet.")
        return

    for g in all_groups:
        members = sdb.get_members(g["id"])
        expenses = sdb.get_group_expenses(g["id"])
        summary = compute_member_balances(members, expenses)
        settled_badge = "🔒 Settled" if bool(g.get("is_settled")) else "🟢 Active"
        creator_label = g.get("creator_name") or g.get("creator_email") or f"User #{g['user_id']}"
        with st.container(border=True):
            c1, c2 = st.columns([4, 1])
            with c1:
                st.markdown(
                    f"**📁 {g['title']}** ({settled_badge})  \n"
                    f"Creator: {creator_label} ({g.get('creator_email') or '—'}) | "
                    f"Members: {len(members)} | Total Spend: `₹{summary['total_spend']:,.2f}`"
                )
            with c2:
                if st.button("Open", key=f"splitex_sa_open_{g['id']}", use_container_width=True):
                    st.session_state.splitex_group_id = g["id"]
                    st.session_state.splitex_edit_expense_id = None
                    st.rerun()


def _render_group_selector(sdb: SplitExDB, user_id: int, is_superadmin: bool = False) -> None:
    if is_superadmin:
        _render_superadmin_dashboard(sdb)
        return

    st.subheader("Step 1: Enter Title (Group / Event / Trip)")
    col_new, col_existing = st.columns(2)

    with col_new:
        with st.form("splitex_create_group_form", clear_on_submit=True):
            title = st.text_input(
                "New Group / Trip Title",
                placeholder="e.g., Goa Trip, Team Lunch, Flatmates Dec",
                key="splitex_new_title",
            )
            owner_mode = st.radio(
                "Owner Participation",
                options=["Also Join as Member", "Manage Group Only"],
                horizontal=True,
                key="splitex_owner_mode",
            )
            cur_user = st.session_state.get("splitex_user") or {}
            owner_upi = st.text_input(
                "Your UPI ID (Required if joining as member)",
                value=cur_user.get("upi_id") or "",
                placeholder="e.g. name@okicici",
                key="splitex_owner_upi",
            )
            if st.form_submit_button("Create / Continue", use_container_width=True, type="primary"):
                join_flag = (owner_mode == "Also Join as Member")
                ok, res = sdb.create_group(
                    user_id,
                    title,
                    join_as_member=join_flag,
                    owner_upi_id=owner_upi,
                    owner_name=cur_user.get("name"),
                )
                if ok:
                    if join_flag and owner_upi:
                        cur_user["upi_id"] = owner_upi.strip()
                        st.session_state.splitex_user = cur_user
                    st.session_state.splitex_group_id = res["id"]
                    st.session_state.splitex_edit_expense_id = None
                    st.rerun()
                else:
                    st.error(res)

    with col_existing:
        groups = sdb.get_accessible_groups(user_id)
        if groups:
            options = {}
            for g in groups:
                tag = "Owner" if g["user_id"] == user_id else "Shared"
                settled = " • Settled" if bool(g.get("is_settled")) else ""
                options[f"{g['title']} ({tag}{settled}) [#{g['id']}]"] = g["id"]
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


def _render_people_section(
    sdb: SplitExDB,
    group: Dict[str, Any],
    perms: Dict[str, Any],
    readonly: bool,
) -> List[Dict[str, Any]]:
    group_id = group["id"]
    st.subheader("Step 2: People (Participants)")
    members = sdb.get_members(group_id)

    if perms["can_manage_members"] and not readonly:
        with st.form("splitex_add_person_form", clear_on_submit=True):
            c1, c2, c3, c4 = st.columns([2, 1.8, 1.4, 1])
            with c1:
                person_name = st.text_input("Person Name", placeholder="e.g., Ravi, Karthik, Priya", key="splitex_person_input")
            with c2:
                person_upi = st.text_input("UPI ID (Optional)", placeholder="e.g., ravi@okicici", key="splitex_person_upi_input")
            with c3:
                add_role_opts = ["member"]
                if perms["can_delegate_admin"]:
                    add_role_opts.append("admin")
                if perms["can_delegate_co_owner"]:
                    add_role_opts.append("co_owner")
                add_role_labels = {"member": "Member Only", "admin": "🛡️ Admin", "co_owner": "🤝 Co-Host"}
                person_role = st.selectbox(
                    "Role",
                    options=add_role_opts,
                    format_func=lambda k: add_role_labels[k],
                    key="splitex_person_role_input",
                )
            with c4:
                st.write("")
                st.write("")
                added = st.form_submit_button("Add Person", use_container_width=True)
            if added:
                ok, msg = sdb.add_member(group_id, person_name, upi_id=person_upi, member_role=person_role)
                if ok:
                    st.rerun()
                else:
                    st.warning(msg)

    if members:
        chips_html = "".join(f'<span class="splitex-chip">👤 {m["name"]}</span>' for m in members)
        st.markdown(chips_html, unsafe_allow_html=True)

        if perms["can_manage_members"] and not readonly:
            st.markdown("")
            for m in members:
                mc1, mc2, mc3, mc4, mc5 = st.columns([2.8, 1.4, 2.0, 2.0, 1.0])
                linked_uid = m.get("linked_user_id")
                m_role = (m.get("member_role") or "member").lower()
                is_owner_row = (linked_uid == group["user_id"] or m_role == "owner")
                cur_lvl = (m.get("access_level") or ("full" if bool(m.get("has_full_access")) else "none")).lower()

                role_badge = ""
                if is_owner_row:
                    role_badge = " — 👑 Owner"
                elif m_role == "co_owner":
                    role_badge = " — 🤝 Co-Host"
                elif m_role == "admin":
                    role_badge = " — 🛡️ Admin"
                else:
                    if cur_lvl == "full":
                        role_badge = " — 🟢 Full Access"
                    elif cur_lvl == "edit":
                        role_badge = " — 🟣 Add & Edit"
                    elif cur_lvl == "add":
                        role_badge = " — 🔵 Add Only"
                    else:
                        role_badge = " — 🟡 View Only"
                    if not linked_uid:
                        role_badge += " (Not Joined)"

                email_txt = f" (`{m['email']}`)" if m.get("email") else ""
                mc1.write(f"👤 **{m['name']}**{email_txt}{role_badge}")

                with mc2:
                    if not is_owner_row:
                        saved_url = m.get("invite_link")
                        if not saved_url and m.get("email_prefix") and group.get("invite_token"):
                            saved_url = f"{_get_app_base_url()}/?splitex_invite={group['invite_token']}&user={m['email_prefix']}"
                        has_saved_link = bool(saved_url)
                        link_btn_label = "🔁 Resend Link" if has_saved_link else "📤 Send Link"
                        if st.button(link_btn_label, key=f"splitex_send_link_btn_{m['id']}", use_container_width=True):
                            st.session_state.splitex_send_link_member_id = m["id"]
                            if has_saved_link and m.get("mobile_number"):
                                msg_text = (
                                    f"Hi {m['name']}, you've been added to '{group['title']}' on SplitEx. "
                                    f"Sign in or register to view/manage shared expenses here: {saved_url}"
                                )
                                st.session_state.splitex_last_wa_info = {
                                    "invite_url": saved_url,
                                    "wa_url": f"https://wa.me/91{m['mobile_number']}?text={quote(msg_text)}",
                                    "member_name": m["name"],
                                }
                            else:
                                st.session_state.splitex_last_wa_info = None
                            st.rerun()

                with mc3:
                    if not is_owner_row and m_role not in ("admin", "co_owner") and perms["can_grant_access"]:
                        lvl_labels = {
                            "none": "View Only",
                            "add": "Add Expense Only",
                            "edit": "Add & Edit Expenses",
                            "full": "Full Access",
                        }
                        lvl_keys = list(lvl_labels.keys())
                        cur_idx = lvl_keys.index(cur_lvl) if cur_lvl in lvl_keys else 0
                        chosen_lvl = st.selectbox(
                            "Access",
                            options=lvl_keys,
                            index=cur_idx,
                            format_func=lambda k: lvl_labels[k],
                            key=f"splitex_acc_sel_{m['id']}",
                            label_visibility="collapsed",
                        )
                        if chosen_lvl != cur_lvl:
                            sdb.set_member_access_level(m["id"], group_id, chosen_lvl)
                            st.rerun()

                with mc4:
                    if not is_owner_row:
                        if perms["can_delegate_co_owner"]:
                            role_opts = ["member", "admin", "co_owner"]
                            role_names = {"member": "Member Only", "admin": "🛡️ Admin", "co_owner": "🤝 Co-Host"}
                        elif perms["can_delegate_admin"] and m_role != "co_owner":
                            role_opts = ["member", "admin"]
                            role_names = {"member": "Member Only", "admin": "🛡️ Admin"}
                        else:
                            role_opts = []
                            role_names = {}

                        if role_opts:
                            r_idx = role_opts.index(m_role) if m_role in role_opts else 0
                            chosen_role = st.selectbox(
                                "Role",
                                options=role_opts,
                                index=r_idx,
                                format_func=lambda k: role_names[k],
                                key=f"splitex_role_sel_{m['id']}",
                                label_visibility="collapsed",
                            )
                            if chosen_role != m_role:
                                sdb.set_member_role(m["id"], group_id, chosen_role)
                                st.rerun()

                with mc5:
                    if not is_owner_row:
                        if st.button("Remove", key=f"splitex_rm_m_{m['id']}", use_container_width=True):
                            ok, msg = sdb.delete_member(m["id"], group_id)
                            if ok:
                                st.rerun()
                            else:
                                st.warning(msg)

            target_mid = st.session_state.get("splitex_send_link_member_id")
            target_member = next((x for x in members if x["id"] == target_mid), None)
            if target_member:
                with st.container(border=True):
                    st.markdown(f"#### 📲 Send Invite Link to **{target_member['name']}**")
                    with st.form(f"splitex_invite_form_{target_mid}"):
                        inv_email = st.text_input(
                            "Member's Email ID",
                            value=target_member.get("email") or "",
                            placeholder="ravi.kumar@gmail.com",
                            key=f"splitex_inv_email_{target_mid}",
                        )
                        inv_mobile = st.text_input(
                            "10-Digit Mobile Number (WhatsApp)",
                            value=target_member.get("mobile_number") or "",
                            placeholder="9876543210",
                            key=f"splitex_inv_mob_{target_mid}",
                        )
                        fc1, fc2 = st.columns(2)
                        gen_btn = fc1.form_submit_button("Generate WhatsApp & Invite Link", use_container_width=True, type="primary")
                        cls_btn = fc2.form_submit_button("Close", use_container_width=True)
                        if cls_btn:
                            st.session_state.splitex_send_link_member_id = None
                            st.session_state.splitex_last_wa_info = None
                            st.rerun()
                        if gen_btn:
                            ok, res = sdb.save_member_invite_contact(
                                target_mid, group_id, inv_email, inv_mobile, app_base_url=_get_app_base_url()
                            )
                            if ok:
                                invite_url = res["invite_link"]
                                msg_text = (
                                    f"Hi {target_member['name']}, you've been added to '{group['title']}' on SplitEx. "
                                    f"Sign in or register to view/manage shared expenses here: {invite_url}"
                                )
                                wa_url = f"https://wa.me/91{res['mobile_number']}?text={quote(msg_text)}"
                                st.session_state.splitex_last_wa_info = {
                                    "invite_url": invite_url,
                                    "wa_url": wa_url,
                                    "member_name": target_member["name"],
                                }
                                st.rerun()
                            else:
                                st.error(res)

                    wa_info = st.session_state.get("splitex_last_wa_info")
                    if wa_info:
                        st.success(f"Invite link ready for **{wa_info['member_name']}**:")
                        st.code(wa_info["invite_url"], language="text")
                        wc1, wc2 = st.columns(2)
                        with wc1:
                            st.link_button("📲 Send via WhatsApp", wa_info["wa_url"], use_container_width=True, type="primary")
                        with wc2:
                            if st.button("📋 Copy Link", key=f"splitex_copy_inv_{target_mid}", use_container_width=True):
                                st.info("Use the copy icon on the link box above to copy to clipboard.")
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


def _render_dashboard(
    sdb: SplitExDB,
    group: Dict[str, Any],
    members: List[Dict[str, Any]],
    can_edit: bool,
    is_creator_or_sa: bool,
) -> None:
    group_id = group["id"]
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
            if is_creator_or_sa and can_edit and expenses and not bool(group.get("is_settled")):
                if st.button("🔒 Mark Group as Settled & Expire Links", key=f"splitex_mark_settled_{group_id}", use_container_width=True):
                    sdb.mark_group_settled(group_id)
                    st.rerun()
        else:
            u = st.session_state.get("splitex_user") or {}
            uid = u.get("id")
            user_member_ids = sdb.get_user_member_ids(group_id, uid) if uid else []
            req_map = sdb.get_group_settlement_requests(group_id)
            member_upi_map = {int(m["id"]): (m.get("upi_id") or "") for m in members}

            for idx, t in enumerate(transfers):
                from_id = int(t["from_id"])
                to_id = int(t["to_id"])
                owed_amt = round(float(t["amount"]), 2)
                is_payer = from_id in user_member_ids
                is_recipient = to_id in user_member_ids
                sreq = req_map.get((from_id, to_id))
                req_status = sreq["status"] if sreq else None

                st.info(f"**{t['from_name']}** owes **{t['to_name']}** `₹{owed_amt:,.2f}`")

                if is_recipient or (is_creator_or_sa and not is_payer):
                    if req_status == "pending_verification":
                        method_raw = sreq.get("payment_method") or "offline_cash"
                        method_lbl = "Offline (UPI)" if method_raw == "offline_upi" else "Offline (Cash)"
                        st.caption(f"📩 **{method_lbl}** settlement claim submitted by **{t['from_name']}** for `₹{owed_amt:,.2f}`:")
                        vc1, vc2, vc3 = st.columns(3)
                        if vc1.button("✅ Verify", key=f"splitex_verify_full_{group_id}_{from_id}_{to_id}", use_container_width=True, type="primary"):
                            ok, msg = sdb.verify_and_settle_request(
                                group_id, from_id, to_id, settlement_type="full", verified_by_user_id=uid
                            )
                            if ok:
                                st.session_state[f"splitex_partial_open_{group_id}_{from_id}_{to_id}"] = False
                                st.success(msg)
                                st.rerun()
                            else:
                                st.error(msg)

                        part_open_key = f"splitex_partial_open_{group_id}_{from_id}_{to_id}"
                        if vc2.button("➗ Partially Settled", key=f"splitex_part_btn_{group_id}_{from_id}_{to_id}", use_container_width=True):
                            st.session_state[part_open_key] = not st.session_state.get(part_open_key, False)

                        if vc3.button("❌ Reject", key=f"splitex_reject_{group_id}_{from_id}_{to_id}", use_container_width=True):
                            ok, msg = sdb.reject_settlement_request(
                                group_id, from_id, to_id, rejected_by_user_id=uid
                            )
                            if ok:
                                st.session_state[part_open_key] = False
                                st.warning(msg)
                                st.rerun()
                            else:
                                st.error(msg)

                        if st.session_state.get(part_open_key, False):
                            with st.container(border=True):
                                default_partial = round(min(max(owed_amt / 2.0, 0.01), max(owed_amt - 0.01, 0.01)), 2)
                                part_amt = st.number_input(
                                    f"Partial Amount Received from {t['from_name']} (₹)",
                                    min_value=0.01,
                                    max_value=float(owed_amt),
                                    value=default_partial,
                                    step=10.0,
                                    format="%.2f",
                                    key=f"splitex_part_amt_{group_id}_{from_id}_{to_id}",
                                )
                                if st.button("Confirm Partial Settlement", key=f"splitex_confirm_part_{group_id}_{from_id}_{to_id}", use_container_width=True, type="primary"):
                                    if part_amt <= 0 or part_amt >= owed_amt:
                                        st.error(f"Partial amount must be greater than ₹0.00 and less than ₹{owed_amt:,.2f}.")
                                    else:
                                        ok, msg = sdb.verify_and_settle_request(
                                            group_id, from_id, to_id, settlement_type="partial", verified_amount=part_amt, verified_by_user_id=uid
                                        )
                                        if ok:
                                            st.session_state[part_open_key] = False
                                            st.success(msg)
                                            st.rerun()
                                        else:
                                            st.error(msg)
                    else:
                        st.caption(f"⏳ Waiting for **{t['from_name']}** to initiate Settle Up.")
                elif is_payer:
                    if req_status == "pending_verification":
                        method_raw = sreq.get("payment_method") or "offline_cash"
                        method_lbl = "Offline (UPI)" if method_raw == "offline_upi" else "Offline (Cash)"
                        st.button(
                            "⏳ Pending Verification",
                            key=f"splitex_settle_locked_{group_id}_{from_id}_{to_id}",
                            disabled=True,
                            use_container_width=True,
                        )
                        st.caption(f"⏳ {method_lbl} payment submitted — awaiting verification from **{t['to_name']}**.")
                    else:
                        open_key = f"splitex_open_settle_{group_id}_{from_id}_{to_id}"
                        if st.button("Settle Up", key=f"splitex_settle_{group_id}_{from_id}_{to_id}", use_container_width=True):
                            st.session_state[open_key] = not st.session_state.get(open_key, False)
                        if st.session_state.get(open_key, False):
                            with st.container(border=True):
                                mc_off, mc_on = st.columns(2)
                                mc_off.markdown("**✅ Offline Payment**")
                                mc_on.button(
                                    "Online Payment (Coming Soon)",
                                    key=f"splitex_online_disabled_{group_id}_{from_id}_{to_id}",
                                    disabled=True,
                                    use_container_width=True,
                                )
                                sub_opt = st.radio(
                                    "Choose Offline Method",
                                    options=["UPI", "Cash"],
                                    horizontal=True,
                                    key=f"splitex_offline_sub_{group_id}_{from_id}_{to_id}",
                                )
                                if sub_opt == "UPI":
                                    creditor_upi = (member_upi_map.get(to_id) or "").strip()
                                    if creditor_upi:
                                        st.caption(f"Copy **{t['to_name']}'s** UPI ID below and pay `₹{owed_amt:,.2f}` in your UPI app:")
                                        st.code(creditor_upi, language=None)
                                    else:
                                        st.warning("UPI ID not provided by this user")
                                    if st.button(
                                        "📤 Mark UPI Payment as Sent",
                                        key=f"splitex_send_upi_off_{group_id}_{from_id}_{to_id}",
                                        use_container_width=True,
                                        type="primary",
                                    ):
                                        ok, msg = sdb.initiate_settlement_request(
                                            group_id, from_id, to_id, owed_amt, owed_amt, "offline_upi", upi_id=creditor_upi or None, created_by_user_id=uid
                                        )
                                        if ok:
                                            st.session_state[open_key] = False
                                            st.success(msg)
                                            st.rerun()
                                        else:
                                            st.error(msg)
                                else:
                                    if st.button(
                                        "💵 Submit Cash Settlement",
                                        key=f"splitex_send_cash_{group_id}_{from_id}_{to_id}",
                                        use_container_width=True,
                                        type="primary",
                                    ):
                                        ok, msg = sdb.initiate_settlement_request(
                                            group_id, from_id, to_id, owed_amt, owed_amt, "offline_cash", created_by_user_id=uid
                                        )
                                        if ok:
                                            st.session_state[open_key] = False
                                            st.success(msg)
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
            if can_edit:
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
            else:
                st.markdown(
                    f"**{badge}{exp['reason']}** — `₹{float(exp['amount']):,.2f}`  \n"
                    f"📅 {exp['expense_date']} | 💳 Paid by **{exp['paid_by_name']}** | Split ({exp['split_type']}): {split_desc}"
                )

            if can_edit and st.session_state.get("splitex_edit_expense_id") == exp["id"]:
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


def _render_invite_landing(sdb: SplitExDB, base_db: Any, invite_token: str, email_prefix: Optional[str]) -> None:
    grp = sdb.get_group_by_invite_token(invite_token)
    if not grp or bool(grp.get("is_settled")):
        _render_header(show_logout=False)
        _, mid, _ = st.columns([1, 2, 1])
        with mid:
            st.error("🔒 **Invite Link Expired**")
            st.info(
                "All expenses for this group have been settled (or the link is invalid). "
                "If you previously registered on SplitEx, your account remains active for future groups."
            )
            if st.button("🔑 Sign In to SplitEx", key="splitex_exp_signin", use_container_width=True, type="primary"):
                _clear_invite_params()
                st.session_state.splitex_auth_mode = "signin"
                st.rerun()
        return

    prefill_email = ""
    if email_prefix:
        inv_member = sdb.get_member_by_invite_prefix(grp["id"], email_prefix)
        if inv_member and inv_member.get("email"):
            prefill_email = inv_member["email"]

    if st.session_state.get("splitex_readonly_mode"):
        _render_header(show_logout=False, readonly=True)
        st.markdown(f"### 📁 {grp['title']} *(Read-Only)*")
        members = sdb.get_members(grp["id"])
        _render_dashboard(sdb, grp, members, can_edit=False, is_creator_or_sa=False)
        return

    # Personalized invite link -> go directly to Sign In / New User (no Read-Only option)
    _render_auth(sdb, base_db, invite_group=grp, prefill_email=prefill_email)


def render_splitex_app(base_db: Any) -> None:
    """Entry point for the isolated SplitEx Streamlit module."""
    _init_splitex_state()
    sdb = _get_splitex_db(base_db)

    # Capture invite query params if present
    try:
        qp_invite = st.query_params.get("splitex_invite")
        qp_user = st.query_params.get("user")
        qp_mode = st.query_params.get("mode")
        if qp_invite and str(qp_invite) != st.session_state.get("splitex_invite_token"):
            st.session_state.splitex_invite_token = str(qp_invite)
            st.session_state.splitex_invite_user_prefix = str(qp_user) if qp_user else None
            st.session_state.splitex_readonly_mode = bool(qp_mode and str(qp_mode).lower() == "readonly")
    except Exception:
        pass

    invite_token = st.session_state.get("splitex_invite_token")
    invite_prefix = st.session_state.get("splitex_invite_user_prefix")

    if st.session_state.get("splitex_readonly_mode") and invite_token:
        _render_invite_landing(sdb, base_db, invite_token, invite_prefix)
        return

    if not st.session_state.get("splitex_user"):
        if invite_token:
            _render_invite_landing(sdb, base_db, invite_token, invite_prefix)
            return
        _render_auth(sdb, base_db)
        return

    _render_header(show_logout=True)
    user = st.session_state.splitex_user
    is_sa = bool(st.session_state.get("splitex_is_superadmin"))
    _render_group_selector(sdb, user["id"], is_superadmin=is_sa)

    group_id = st.session_state.get("splitex_group_id")
    if group_id:
        grp = sdb.get_group(group_id, user_id=None if is_sa else user["id"])
        if grp:
            perms = sdb.get_user_permissions(group_id, user["id"], is_superadmin=is_sa)
            is_creator_or_sa = perms["is_owner"] or perms["is_co_owner"]
            can_add = perms["can_add_expense"]
            can_edit = perms["can_edit_expense"]
            st.markdown("---")
            settled_txt = " *(🔒 Settled)*" if bool(grp.get("is_settled")) else ""
            frozen_txt = " *(❄️ Expenses Frozen)*" if perms["is_frozen"] else ""
            hc1, hc2, hc3, hc4 = st.columns([3.2, 1.4, 1.4, 1.2])
            with hc1:
                st.markdown(f"### 📁 Active Group: **{grp['title']}**{settled_txt}{frozen_txt}")
            with hc2:
                if st.button("👁️ Read Only Link", key=f"splitex_ro_link_btn_{group_id}", use_container_width=True):
                    cur_ro = st.session_state.get("splitex_show_ro_link_group_id")
                    st.session_state.splitex_show_ro_link_group_id = None if cur_ro == group_id else group_id
                    st.rerun()
            with hc3:
                if perms["can_freeze_expenses"]:
                    freeze_lbl = "🔓 Unfreeze" if perms["is_frozen"] else "❄️ Freeze Expenses"
                    if st.button(freeze_lbl, key=f"splitex_freeze_btn_{group_id}", use_container_width=True):
                        sdb.set_group_frozen(group_id, not perms["is_frozen"])
                        st.rerun()
            with hc4:
                if perms["can_delete_group"]:
                    if st.button("🗑️ Delete Group", key=f"splitex_del_grp_btn_{group_id}", use_container_width=True):
                        ok, msg = sdb.delete_group(group_id, user["id"], is_superadmin=is_sa)
                        if ok:
                            st.session_state.splitex_group_id = None
                            st.success(msg)
                            st.rerun()
                        else:
                            st.error(msg)

            if st.session_state.get("splitex_show_ro_link_group_id") == group_id and grp.get("invite_token"):
                ro_url = f"{_get_app_base_url()}/?splitex_invite={grp['invite_token']}&mode=readonly"
                ro_wa_msg = f"View '{grp['title']}' shared expenses (Read-Only) on SplitEx: {ro_url}"
                ro_wa_url = f"https://wa.me/?text={quote(ro_wa_msg)}"
                with st.container(border=True):
                    st.markdown("**👁️ Common Read-Only Link** *(anyone with this link can view expenses without editing)*")
                    st.code(ro_url, language="text")
                    st.link_button("📲 Share Read-Only via WhatsApp", ro_wa_url, use_container_width=True)

            if perms["is_frozen"] and not (perms["is_owner"] or perms["is_co_owner"]):
                st.warning("❄️ **Expenses Frozen:** The Group Owner has frozen expenses. Only the Owner/Co-Owner can add or edit until unfrozen.")
            elif perms["access_level"] == "none" and not is_creator_or_sa:
                st.warning("👁️ **View-Only Access:** You can view all expenses and balances.")
            elif perms["access_level"] == "add":
                st.info("🔵 **Add-Only Access:** You can add new expenses, but cannot edit or delete existing expenses.")

            members = _render_people_section(sdb, grp, perms=perms, readonly=not (perms["can_manage_members"] and not (perms["is_frozen"] and not (perms["is_owner"] or perms["is_co_owner"]))))
            if len(members) >= 2:
                if can_add:
                    st.markdown("---")
                    _render_add_expense(sdb, group_id, members)
                _render_dashboard(sdb, grp, members, can_edit=can_edit, is_creator_or_sa=is_creator_or_sa)
