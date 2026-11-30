"""变更与业务历史聚合。"""
from __future__ import annotations

from fastapi import APIRouter, Depends

from auth import current_user
from db import connect

router = APIRouter(prefix="/api/history", tags=["history"])


@router.get("/timeline")
def timeline(user=Depends(current_user)):
    with connect() as conn:
        events = []
        for r in conn.execute(
            "SELECT id, code, status, created_at, 'ticket' AS kind FROM tickets ORDER BY id DESC LIMIT 30"
        ).fetchall():
            events.append(dict(r))
        for r in conn.execute(
            "SELECT id, code, source AS status, created_at, 'fill' AS kind FROM fills ORDER BY id DESC LIMIT 30"
        ).fetchall():
            events.append(dict(r))
        for r in conn.execute(
            "SELECT id, code, status, created_at, 'funding' AS kind FROM funding_snapshots ORDER BY id DESC LIMIT 20"
        ).fetchall():
            events.append(dict(r))
        for r in conn.execute(
            "SELECT id, code, status, created_at, 'settle' AS kind FROM settle_batches ORDER BY id DESC LIMIT 20"
        ).fetchall():
            events.append(dict(r))
        for r in conn.execute(
            "SELECT id, code, status, created_at, 'liq' AS kind FROM liquidation_queue ORDER BY id DESC LIMIT 20"
        ).fetchall():
            events.append(dict(r))
        for r in conn.execute(
            "SELECT id, instrument_id, source, bridge_state, verdict, reject_code, official_delta, created_at"
            " FROM mark_write_ledger ORDER BY id DESC LIMIT 20"
        ).fetchall():
            events.append(
                {
                    "id": r["id"],
                    "code": f"MARK-{r['instrument_id']}",
                    "kind": "mark_write",
                    "status": r["verdict"],
                    "source": r["source"],
                    "bridge_state": r["bridge_state"],
                    "reject_code": r["reject_code"],
                    "official_delta": r["official_delta"],
                    "created_at": r["created_at"],
                }
            )
        events.sort(key=lambda x: x.get("created_at") or 0, reverse=True)
        return events[:80]
