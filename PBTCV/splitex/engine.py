"""
Pure calculation helpers for SplitEx balances, equal splits, and debt simplification.
"""
from typing import Dict, List, Any


def split_equally(amount: float, member_ids: List[int]) -> Dict[int, float]:
    """Split amount equally across member_ids, distributing rounding remainder to the first members."""
    if not member_ids:
        return {}
    total_paise = int(round(float(amount) * 100))
    n = len(member_ids)
    base, rem = divmod(total_paise, n)
    shares: Dict[int, float] = {}
    for idx, mid in enumerate(member_ids):
        paise = base + (1 if idx < rem else 0)
        shares[mid] = round(paise / 100.0, 2)
    return shares


def compute_member_balances(
    members: List[Dict[str, Any]],
    expenses: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Compute per-member paid, share, and net balance (paid - share),
    plus total group spend and non-settlement expense count.
    """
    stats: Dict[int, Dict[str, Any]] = {
        m["id"]: {
            "member_id": m["id"],
            "name": m["name"],
            "paid": 0.0,
            "share": 0.0,
            "net": 0.0,
        }
        for m in members
    }

    total_spend = 0.0
    expense_count = 0

    for exp in expenses:
        amt = float(exp["amount"])
        is_settlement = bool(exp.get("is_settlement"))
        if not is_settlement:
            total_spend += amt
            expense_count += 1

        payer_id = exp["paid_by_member_id"]
        if payer_id in stats:
            stats[payer_id]["paid"] = round(stats[payer_id]["paid"] + amt, 2)

        for sp in exp.get("splits", []):
            mid = sp["member_id"]
            if mid in stats:
                stats[mid]["share"] = round(stats[mid]["share"] + float(sp["share_amount"]), 2)

    for row in stats.values():
        row["net"] = round(row["paid"] - row["share"], 2)

    return {
        "total_spend": round(total_spend, 2),
        "expense_count": expense_count,
        "member_stats": list(stats.values()),
    }


def simplify_debts(
    members: List[Dict[str, Any]],
    expenses: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """
    Greedy minimum-transfer debt simplification.
    Returns list of {"from_id", "from_name", "to_id", "to_name", "amount"}.
    """
    summary = compute_member_balances(members, expenses)
    debtors = []
    creditors = []

    for row in summary["member_stats"]:
        net = round(row["net"], 2)
        if net < -0.01:
            debtors.append({"id": row["member_id"], "name": row["name"], "amt": round(-net, 2)})
        elif net > 0.01:
            creditors.append({"id": row["member_id"], "name": row["name"], "amt": net})

    debtors.sort(key=lambda x: x["amt"], reverse=True)
    creditors.sort(key=lambda x: x["amt"], reverse=True)

    transfers: List[Dict[str, Any]] = []
    i = 0
    j = 0
    while i < len(debtors) and j < len(creditors):
        d = debtors[i]
        c = creditors[j]
        transfer_amt = round(min(d["amt"], c["amt"]), 2)
        if transfer_amt > 0.01:
            transfers.append({
                "from_id": d["id"],
                "from_name": d["name"],
                "to_id": c["id"],
                "to_name": c["name"],
                "amount": transfer_amt,
            })
        d["amt"] = round(d["amt"] - transfer_amt, 2)
        c["amt"] = round(c["amt"] - transfer_amt, 2)
        if d["amt"] <= 0.01:
            i += 1
        if c["amt"] <= 0.01:
            j += 1

    return transfers
