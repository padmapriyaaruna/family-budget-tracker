"""
Isolated FastAPI router for SplitEx mobile & web API endpoints.
All routes are prefixed with /api/splitex.
"""
from datetime import datetime, timedelta
import os
from typing import Any, Dict, List, Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt
from pydantic import BaseModel

from splitex.db import SplitExDB
from splitex.engine import compute_member_balances, simplify_debts, split_equally


JWT_SECRET = os.getenv("JWT_SECRET_KEY", "your-secret-key-change-in-production")
JWT_ALGORITHM = "HS256"
_bearer = HTTPBearer()

router = APIRouter(prefix="/api/splitex", tags=["SplitEx"])

_base_db_ref: Any = None


def init_splitex_router(base_db: Any) -> APIRouter:
    global _base_db_ref
    _base_db_ref = base_db
    return router


def _get_sdb() -> SplitExDB:
    return SplitExDB(_base_db_ref)


def _get_app_base_url() -> str:
    return (os.getenv("APP_BASE_URL") or "https://family-budget-tracker.onrender.com").rstrip("/")


def _create_splitex_jwt(user_id: int, email: str, name: str, is_superadmin: bool = False) -> str:
    payload = {
        "splitex_user_id": user_id,
        "email": email,
        "name": name,
        "is_superadmin": is_superadmin,
        "exp": datetime.utcnow() + timedelta(hours=72),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def _verify_splitex_jwt(credentials: HTTPAuthorizationCredentials = Depends(_bearer)) -> Dict[str, Any]:
    try:
        payload = jwt.decode(credentials.credentials, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        if "splitex_user_id" not in payload:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid SplitEx token")
        return payload
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="SplitEx token expired")
    except Exception:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid SplitEx token")


# ==================== Pydantic Schemas ====================

class SplitExRegisterReq(BaseModel):
    email: str
    password: str
    name: Optional[str] = None


class SplitExLoginReq(BaseModel):
    email: str
    password: str


class SplitExSuperAdminReq(BaseModel):
    password: str


class SplitExForgotReq(BaseModel):
    email: str


class SplitExResetReq(BaseModel):
    token: str
    new_password: str


class SplitExGroupReq(BaseModel):
    title: str


class SplitExMemberReq(BaseModel):
    name: str


class SplitExInviteReq(BaseModel):
    email: str
    mobile_number: str


class SplitExAccessReq(BaseModel):
    access_level: str  # 'none', 'add', 'full'


class SplitExExpenseReq(BaseModel):
    expense_date: str
    reason: str
    amount: float
    paid_by_member_id: int
    split_type: str = "equal"
    member_ids: Optional[List[int]] = None
    custom_shares: Optional[Dict[int, float]] = None


class SplitExSettleReq(BaseModel):
    from_id: int
    to_id: int
    amount: float
    from_name: Optional[str] = None
    to_name: Optional[str] = None


class SplitExSettleInitiateReq(BaseModel):
    from_id: int
    to_id: int
    amount: float
    payment_method: str  # 'offline' | 'online'
    upi_id: Optional[str] = None


class SplitExSettleVerifyReq(BaseModel):
    from_id: int
    to_id: int


class SplitExLinkInviteReq(BaseModel):
    email_prefix: Optional[str] = None


# ==================== Auth Routes ====================

@router.post("/auth/register")
def splitex_register(req: SplitExRegisterReq):
    sdb = _get_sdb()
    ok, res = sdb.register_user(req.email, req.password, req.name)
    if not ok:
        raise HTTPException(status_code=400, detail=res)
    token = _create_splitex_jwt(res["id"], res["email"], res.get("name") or res["email"], is_superadmin=False)
    return {"status": "success", "data": {"token": token, "user": {**res, "is_superadmin": False}}}


@router.post("/auth/login")
def splitex_login(req: SplitExLoginReq):
    sdb = _get_sdb()
    ok, res = sdb.authenticate_user(req.email, req.password)
    if not ok:
        raise HTTPException(status_code=401, detail=res)
    token = _create_splitex_jwt(res["id"], res["email"], res.get("name") or res["email"], is_superadmin=False)
    return {"status": "success", "data": {"token": token, "user": {**res, "is_superadmin": False}}}


@router.post("/auth/superadmin")
def splitex_superadmin_login(req: SplitExSuperAdminReq):
    ok, user_data = _base_db_ref.authenticate_user("superadmin", req.password)
    if not ok or not user_data or user_data.get("role") != "superadmin":
        raise HTTPException(status_code=401, detail="Invalid master password or SuperAdmin account not found")
    name = user_data.get("full_name", "Super Administrator")
    token = _create_splitex_jwt(0, "superadmin", name, is_superadmin=True)
    return {"status": "success", "data": {"token": token, "user": {"id": 0, "name": name, "email": "superadmin", "is_superadmin": True}}}


@router.post("/auth/forgot-password")
def splitex_forgot_password(req: SplitExForgotReq):
    sdb = _get_sdb()
    ok, res = sdb.create_password_reset_token(req.email)
    if not ok:
        raise HTTPException(status_code=400, detail=res)
    return {"status": "success", "data": {"token": res}}


@router.post("/auth/reset-password")
def splitex_reset_password(req: SplitExResetReq):
    sdb = _get_sdb()
    ok, msg = sdb.reset_password_with_token(req.token, req.new_password)
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    return {"status": "success", "message": msg}


# ==================== Groups & Members ====================

@router.get("/groups")
def splitex_list_groups(current: Dict[str, Any] = Depends(_verify_splitex_jwt)):
    sdb = _get_sdb()
    is_sa = bool(current.get("is_superadmin"))
    uid = current["splitex_user_id"]
    groups = sdb.get_all_groups_superadmin() if is_sa else sdb.get_accessible_groups(uid)
    enriched = []
    for g in groups:
        members = sdb.get_members(g["id"])
        expenses = sdb.get_group_expenses(g["id"])
        summary = compute_member_balances(members, expenses)
        enriched.append({
            **g,
            "member_count": len(members),
            "total_spend": summary["total_spend"],
            "expense_count": summary["expense_count"],
            "access_level": sdb.get_user_access_level(g["id"], uid, is_superadmin=is_sa),
            "is_creator": is_sa or (g["user_id"] == uid),
        })
    return {"status": "success", "data": enriched}


@router.post("/groups")
def splitex_create_group(req: SplitExGroupReq, current: Dict[str, Any] = Depends(_verify_splitex_jwt)):
    sdb = _get_sdb()
    if current.get("is_superadmin"):
        raise HTTPException(status_code=400, detail="Sign in as a SplitEx user to create a personal group")
    ok, res = sdb.create_group(current["splitex_user_id"], req.title)
    if not ok:
        raise HTTPException(status_code=400, detail=res)
    return {"status": "success", "data": res}


@router.get("/groups/{group_id}")
def splitex_get_group_detail(group_id: int, current: Dict[str, Any] = Depends(_verify_splitex_jwt)):
    sdb = _get_sdb()
    is_sa = bool(current.get("is_superadmin"))
    uid = current["splitex_user_id"]
    grp = sdb.get_group(group_id, user_id=None if is_sa else uid)
    if not grp:
        raise HTTPException(status_code=404, detail="Group not found")
    members = sdb.get_members(group_id)
    expenses = sdb.get_group_expenses(group_id)
    summary = compute_member_balances(members, expenses)
    transfers = simplify_debts(members, expenses)
    access_level = sdb.get_user_access_level(group_id, uid, is_superadmin=is_sa)
    user_member_ids = sdb.get_user_member_ids(group_id, uid)
    req_map = sdb.get_group_settlement_requests(group_id)
    member_upi_map = {int(m["id"]): m.get("upi_id") for m in members}
    for t in transfers:
        pair = (int(t["from_id"]), int(t["to_id"]))
        sreq = req_map.get(pair)
        t["to_upi_id"] = (sreq.get("upi_id") if sreq else None) or member_upi_map.get(int(t["to_id"]))
        t["settlement_status"] = sreq["status"] if sreq else None
        t["payment_method"] = sreq["payment_method"] if sreq else None
    ro_url = f"{_get_app_base_url()}/?splitex_invite={grp['invite_token']}&mode=readonly" if grp.get("invite_token") else ""
    return {
        "status": "success",
        "data": {
            "group": grp,
            "members": members,
            "expenses": expenses,
            "summary": summary,
            "transfers": transfers,
            "access_level": access_level,
            "is_creator_or_sa": is_sa or (grp["user_id"] == uid),
            "current_user_member_ids": user_member_ids,
            "readonly_link": ro_url,
        },
    }


@router.post("/groups/{group_id}/members")
def splitex_add_member(group_id: int, req: SplitExMemberReq, current: Dict[str, Any] = Depends(_verify_splitex_jwt)):
    sdb = _get_sdb()
    is_sa = bool(current.get("is_superadmin"))
    grp = sdb.get_group(group_id, user_id=None if is_sa else current["splitex_user_id"])
    if not grp or (not is_sa and grp["user_id"] != current["splitex_user_id"]):
        raise HTTPException(status_code=403, detail="Only the group creator or SuperAdmin can add members")
    ok, msg = sdb.add_member(group_id, req.name)
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    return {"status": "success", "message": msg}


@router.delete("/groups/{group_id}/members/{member_id}")
def splitex_delete_member(group_id: int, member_id: int, current: Dict[str, Any] = Depends(_verify_splitex_jwt)):
    sdb = _get_sdb()
    is_sa = bool(current.get("is_superadmin"))
    grp = sdb.get_group(group_id, user_id=None if is_sa else current["splitex_user_id"])
    if not grp or (not is_sa and grp["user_id"] != current["splitex_user_id"]):
        raise HTTPException(status_code=403, detail="Only the group creator or SuperAdmin can remove members")
    ok, msg = sdb.delete_member(member_id, group_id)
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    return {"status": "success", "message": msg}


@router.post("/groups/{group_id}/members/{member_id}/invite")
def splitex_invite_member(group_id: int, member_id: int, req: SplitExInviteReq, current: Dict[str, Any] = Depends(_verify_splitex_jwt)):
    sdb = _get_sdb()
    is_sa = bool(current.get("is_superadmin"))
    grp = sdb.get_group(group_id, user_id=None if is_sa else current["splitex_user_id"])
    if not grp or (not is_sa and grp["user_id"] != current["splitex_user_id"]):
        raise HTTPException(status_code=403, detail="Only the group creator or SuperAdmin can send invite links")
    ok, res = sdb.save_member_invite_contact(member_id, group_id, req.email, req.mobile_number, app_base_url=_get_app_base_url())
    if not ok:
        raise HTTPException(status_code=400, detail=res)
    member = next((m for m in sdb.get_members(group_id) if m["id"] == member_id), None)
    m_name = member["name"] if member else "Friend"
    msg_text = f"Hi {m_name}, you've been added to '{grp['title']}' on SplitEx. Sign in or register to view/manage shared expenses here: {res['invite_link']}"
    wa_url = f"https://wa.me/91{res['mobile_number']}?text={quote(msg_text)}"
    return {"status": "success", "data": {**res, "wa_url": wa_url}}


@router.put("/groups/{group_id}/members/{member_id}/access")
def splitex_set_access(group_id: int, member_id: int, req: SplitExAccessReq, current: Dict[str, Any] = Depends(_verify_splitex_jwt)):
    sdb = _get_sdb()
    is_sa = bool(current.get("is_superadmin"))
    grp = sdb.get_group(group_id, user_id=None if is_sa else current["splitex_user_id"])
    if not grp or (not is_sa and grp["user_id"] != current["splitex_user_id"]):
        raise HTTPException(status_code=403, detail="Only the group creator or SuperAdmin can grant access")
    if not sdb.set_member_access_level(member_id, group_id, req.access_level):
        raise HTTPException(status_code=400, detail="Failed to update access level")
    return {"status": "success", "access_level": req.access_level}


# ==================== Expenses & Settlements ====================

@router.post("/groups/{group_id}/expenses")
def splitex_add_expense(group_id: int, req: SplitExExpenseReq, current: Dict[str, Any] = Depends(_verify_splitex_jwt)):
    sdb = _get_sdb()
    is_sa = bool(current.get("is_superadmin"))
    lvl = sdb.get_user_access_level(group_id, current["splitex_user_id"], is_superadmin=is_sa)
    if lvl not in ("add", "full"):
        raise HTTPException(status_code=403, detail="Add access required")
    members = sdb.get_members(group_id)
    target_ids = req.member_ids if req.member_ids else [m["id"] for m in members]
    if req.custom_shares:
        shares = {int(k): float(v) for k, v in req.custom_shares.items()}
    else:
        shares = split_equally(req.amount, target_ids)
    ok, msg = sdb.add_expense(group_id, req.expense_date, req.reason, req.amount, req.paid_by_member_id, req.split_type, shares)
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    return {"status": "success", "message": msg}


@router.put("/groups/{group_id}/expenses/{expense_id}")
def splitex_update_expense(group_id: int, expense_id: int, req: SplitExExpenseReq, current: Dict[str, Any] = Depends(_verify_splitex_jwt)):
    sdb = _get_sdb()
    is_sa = bool(current.get("is_superadmin"))
    if sdb.get_user_access_level(group_id, current["splitex_user_id"], is_superadmin=is_sa) != "full":
        raise HTTPException(status_code=403, detail="Full access required to edit expenses")
    members = sdb.get_members(group_id)
    target_ids = req.member_ids if req.member_ids else [m["id"] for m in members]
    shares = split_equally(req.amount, target_ids)
    ok, msg = sdb.update_expense(expense_id, group_id, req.expense_date, req.reason, req.amount, req.paid_by_member_id, req.split_type, shares)
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    return {"status": "success", "message": msg}


@router.delete("/groups/{group_id}/expenses/{expense_id}")
def splitex_delete_expense(group_id: int, expense_id: int, current: Dict[str, Any] = Depends(_verify_splitex_jwt)):
    sdb = _get_sdb()
    is_sa = bool(current.get("is_superadmin"))
    if sdb.get_user_access_level(group_id, current["splitex_user_id"], is_superadmin=is_sa) != "full":
        raise HTTPException(status_code=403, detail="Full access required to delete expenses")
    if not sdb.delete_expense(expense_id, group_id):
        raise HTTPException(status_code=400, detail="Failed to delete expense")
    return {"status": "success"}


@router.post("/groups/{group_id}/settle-initiate")
def splitex_settle_initiate(group_id: int, req: SplitExSettleInitiateReq, current: Dict[str, Any] = Depends(_verify_splitex_jwt)):
    sdb = _get_sdb()
    is_sa = bool(current.get("is_superadmin"))
    uid = current["splitex_user_id"]
    grp = sdb.get_group(group_id, user_id=None if is_sa else uid)
    if not grp:
        raise HTTPException(status_code=404, detail="Group not found")
    user_member_ids = sdb.get_user_member_ids(group_id, uid)
    lvl = sdb.get_user_access_level(group_id, uid, is_superadmin=is_sa)
    if int(req.from_id) not in user_member_ids and lvl not in ("add", "full") and not is_sa and grp["user_id"] != uid:
        raise HTTPException(status_code=403, detail="Not authorized to initiate settlement for this transfer")
    ok, msg = sdb.initiate_settlement_request(
        group_id=group_id,
        from_member_id=req.from_id,
        to_member_id=req.to_id,
        amount=req.amount,
        payment_method=req.payment_method,
        upi_id=req.upi_id,
        created_by_user_id=uid,
    )
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    return {"status": "success", "message": msg}


@router.post("/groups/{group_id}/settle-verify")
def splitex_settle_verify(group_id: int, req: SplitExSettleVerifyReq, current: Dict[str, Any] = Depends(_verify_splitex_jwt)):
    sdb = _get_sdb()
    is_sa = bool(current.get("is_superadmin"))
    uid = current["splitex_user_id"]
    grp = sdb.get_group(group_id, user_id=None if is_sa else uid)
    if not grp:
        raise HTTPException(status_code=404, detail="Group not found")
    user_member_ids = sdb.get_user_member_ids(group_id, uid)
    if int(req.to_id) not in user_member_ids and not is_sa and grp["user_id"] != uid:
        raise HTTPException(status_code=403, detail="Only the payment recipient or group owner can verify receipt")
    ok, msg = sdb.verify_settlement_request(
        group_id=group_id,
        from_member_id=req.from_id,
        to_member_id=req.to_id,
        verified_by_user_id=uid,
    )
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    return {"status": "success", "message": msg}


@router.post("/groups/{group_id}/settle")
def splitex_settle(group_id: int, req: SplitExSettleReq, current: Dict[str, Any] = Depends(_verify_splitex_jwt)):
    sdb = _get_sdb()
    is_sa = bool(current.get("is_superadmin"))
    uid = current["splitex_user_id"]
    grp = sdb.get_group(group_id, user_id=None if is_sa else uid)
    if not grp:
        raise HTTPException(status_code=404, detail="Group not found")
    user_member_ids = sdb.get_user_member_ids(group_id, uid)
    lvl = sdb.get_user_access_level(group_id, uid, is_superadmin=is_sa)
    if int(req.to_id) not in user_member_ids and lvl != "full" and not is_sa and grp["user_id"] != uid:
        raise HTTPException(status_code=403, detail="Recipient or full access required to mark settled")
    reason = f"Settlement: {req.from_name or req.from_id} -> {req.to_name or req.to_id}"
    ok, msg = sdb.add_expense(
        group_id=group_id,
        expense_date=datetime.now().strftime("%Y-%m-%d"),
        reason=reason,
        amount=req.amount,
        paid_by_member_id=req.from_id,
        split_type="exact",
        splits={req.to_id: req.amount},
        is_settlement=True,
    )
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    sdb.complete_settlement_request(group_id, req.from_id, req.to_id)
    sdb.check_and_auto_settle_group(group_id)
    return {"status": "success", "message": "Settlement recorded"}


@router.post("/groups/{group_id}/mark-settled")
def splitex_mark_settled(group_id: int, current: Dict[str, Any] = Depends(_verify_splitex_jwt)):
    sdb = _get_sdb()
    is_sa = bool(current.get("is_superadmin"))
    grp = sdb.get_group(group_id, user_id=None if is_sa else current["splitex_user_id"])
    if not grp or (not is_sa and grp["user_id"] != current["splitex_user_id"]):
        raise HTTPException(status_code=403, detail="Only creator or SuperAdmin can mark settled")
    sdb.mark_group_settled(group_id)
    return {"status": "success"}


@router.get("/invite/{invite_token}")
def splitex_public_invite_view(invite_token: str):
    sdb = _get_sdb()
    grp = sdb.get_group_by_invite_token(invite_token)
    if not grp or bool(grp.get("is_settled")):
        return {"status": "expired", "expired": True}
    members = sdb.get_members(grp["id"])
    expenses = sdb.get_group_expenses(grp["id"])
    summary = compute_member_balances(members, expenses)
    transfers = simplify_debts(members, expenses)
    return {
        "status": "success",
        "expired": False,
        "data": {"group": grp, "members": members, "expenses": expenses, "summary": summary, "transfers": transfers},
    }


@router.post("/invite/{invite_token}/link")
def splitex_link_invite(invite_token: str, req: SplitExLinkInviteReq, current: Dict[str, Any] = Depends(_verify_splitex_jwt)):
    sdb = _get_sdb()
    grp = sdb.get_group_by_invite_token(invite_token)
    if not grp or bool(grp.get("is_settled")):
        raise HTTPException(status_code=400, detail="Invite link expired or invalid")
    sdb.link_user_to_member(grp["id"], current["splitex_user_id"], current["email"], email_prefix=req.email_prefix)
    return {"status": "success", "group_id": grp["id"]}
