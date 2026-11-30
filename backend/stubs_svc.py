"""题面空桩：链上预言机 / CEX 行情桥。

basispad-14 · 空桩禁写标：桩保持 501 拒写，并对外暴露桥接态、拒写码与交班点。
"""
from __future__ import annotations

import time

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from auth import current_user
from db import connect

router = APIRouter(prefix="/api/stubs", tags=["stubs"])

BRIDGES = (
    {"key": "chain_oracle", "title": "链上预言机桥", "path": "/api/stubs/chain_oracle"},
    {"key": "cex_bridge", "title": "中心化所行情桥", "path": "/api/stubs/cex_bridge"},
)
REJECT_STUB = "ORACLE_STUB_UNIMPLEMENTED"
REJECT_LOCKED = "ORACLE_MARK_WRITE_LOCKED"


def _state(bridge_key: str) -> dict:
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM oracle_bridge_state WHERE bridge_key=?", (bridge_key,)
        ).fetchone()
        if row:
            return dict(row)
    return {"bridge_key": bridge_key, "state": "stub", "write_ban": 1, "reason": ""}


def _stub(bridge_key: str) -> JSONResponse:
    st = _state(bridge_key)
    return JSONResponse(
        status_code=501,
        content={
            "detail": f"{bridge_key} 空桩未实现",
            "stub": bridge_key,
            "bridge_state": st["state"],
            "write_ban": bool(st["write_ban"]),
            "reject_code": REJECT_STUB,
        },
    )


@router.get("")
def list_stubs(user=Depends(current_user)):
    out = []
    for b in BRIDGES:
        st = _state(b["key"])
        out.append(
            {
                "key": b["key"],
                "title": b["title"],
                "status": "not_implemented",
                "bridge_state": st["state"],
                "write_ban": bool(st["write_ban"]),
                "path": b["path"],
            }
        )
    return out


@router.get("/handover")
def handover(user=Depends(current_user)):
    """交班点：点名桥接态与拒写码；只报本枪口径，不夹带邻题叙事。"""
    st = _state("chain_oracle")
    with connect() as conn:
        rejected = conn.execute(
            "SELECT COUNT(*) c FROM mark_write_ledger WHERE verdict='rejected'"
        ).fetchone()["c"]
        book = conn.execute(
            "SELECT * FROM oracle_lockbook ORDER BY id DESC LIMIT 1"
        ).fetchone()
    return {
        "bridge_state": st["state"],
        "write_ban": bool(st["write_ban"]),
        "mutex": "oracle_mark_write",
        "reject_codes": [REJECT_STUB, REJECT_LOCKED],
        "official_mark_delta_on_stub": 0,
        "rejected_write_count": rejected,
        "path_choice": book["path_choice"] if book else "甲",
        "as_of": time.time(),
    }


@router.get("/chain_oracle")
@router.post("/chain_oracle")
def chain_oracle(user=Depends(current_user)):
    return _stub("chain_oracle")


@router.get("/cex_bridge")
@router.post("/cex_bridge")
def cex_bridge(user=Depends(current_user)):
    return _stub("cex_bridge")
