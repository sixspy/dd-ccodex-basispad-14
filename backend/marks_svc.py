"""标记价与基差。

basispad-14 · 甲路径（预言机空桩禁写标）：
- 空桩未实现期间，桥接来源的写入一律拒写，正式标记零增；
- 正式标记只接受人工来源，来源与桥接态随行可追溯；
- 写标互斥点固定为 ``oracle_mark_write``，败方零正式改。
"""
from __future__ import annotations

import json
import time

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from auth import current_user, require_roles
from db import audit, connect, row_to_dict
from locks import acquire_lock, release_lock
from oracle_policy import (
    BRIDGE_SOURCES,
    MARK_MUTEX,
    REJECT_LOCKED,
    REJECT_STUB,
    bridge_state,
    official_mark,
)
from policies import assert_writable_role, unrealized_pnl

router = APIRouter(prefix="/api/marks", tags=["marks"])


class MarkBody(BaseModel):
    instrument_id: int
    mark: float
    index_price: float
    status: str = "live"
    source: str = "manual"
    bridge_key: str = "chain_oracle"


def _record_write(
    conn,
    *,
    instrument_id: int | None,
    source: str,
    bridge_key: str | None,
    state: str,
    verdict: str,
    reject_code: str,
    official_delta: float,
    actor: str,
    payload: dict,
) -> None:
    conn.execute(
        "INSERT INTO mark_write_ledger(instrument_id,source,bridge_key,bridge_state,verdict,"
        "reject_code,official_delta,actor,payload,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (
            instrument_id,
            source,
            bridge_key,
            state,
            verdict,
            reject_code,
            official_delta,
            actor,
            json.dumps(payload, ensure_ascii=False),
            time.time(),
        ),
    )


@router.get("")
def list_marks(user=Depends(current_user)):
    with connect() as conn:
        rows = conn.execute(
            "SELECT m.*, i.symbol FROM mark_prices m JOIN instruments i ON i.id=m.instrument_id ORDER BY m.instrument_id"
        ).fetchall()
        bridge = bridge_state(conn)
        out = []
        for r in rows:
            item = dict(r)
            item["bridge_state"] = bridge["state"]
            item["bridge_key"] = bridge["bridge_key"]
            item["official_usable"] = not (
                bridge["state"] == "stub" and item["source"] not in ("manual", "seed")
            )
            out.append(item)
        return out


@router.post("/upsert")
def upsert_mark(body: MarkBody, user=Depends(require_roles("admin", "trader"))):
    assert_writable_role(user["role"])
    source = (body.source or "manual").strip()
    is_bridge = source in BRIDGE_SOURCES
    with connect() as conn:
        inst = conn.execute("SELECT * FROM instruments WHERE id=?", (body.instrument_id,)).fetchone()
        if not inst:
            raise HTTPException(404, "标的不存在")
        # 结算锁定时禁止改标记价
        if conn.execute("SELECT 1 FROM settle_batches WHERE status='locked'").fetchone():
            raise HTTPException(409, "结算批次锁定中，禁止改标记价")

        bridge = bridge_state(conn, body.bridge_key if is_bridge else "chain_oracle")

        # 甲路径：空桩未实现 → 桥接来源拒写，正式标记零增
        if is_bridge and bridge["state"] == "stub":
            _record_write(
                conn,
                instrument_id=body.instrument_id,
                source=source,
                bridge_key=bridge["bridge_key"],
                state=bridge["state"],
                verdict="rejected",
                reject_code=REJECT_STUB,
                official_delta=0.0,
                actor=user["username"],
                payload=body.model_dump(),
            )
            audit(
                conn,
                user["username"],
                "reject",
                "mark_write",
                body.instrument_id,
                f"{REJECT_STUB} source={source} bridge_state=stub",
            )
            conn.commit()
            raise HTTPException(
                409,
                detail={
                    "detail": "链上预言机空桩未实现，桥接结果禁止写入正式标记价",
                    "reject_code": REJECT_STUB,
                    "bridge_state": bridge["state"],
                    "official_delta": 0,
                },
            )

        # 写标互斥：抢 oracle_mark_write；败方零正式改
        try:
            acquire_lock(conn, MARK_MUTEX, user["username"], "oracle_mark_write")
            conn.commit()
        except HTTPException:
            _record_write(
                conn,
                instrument_id=body.instrument_id,
                source=source,
                bridge_key=bridge["bridge_key"] if is_bridge else None,
                state=bridge["state"],
                verdict="rejected",
                reject_code=REJECT_LOCKED,
                official_delta=0.0,
                actor=user["username"],
                payload=body.model_dump(),
            )
            audit(
                conn,
                user["username"],
                "reject",
                "mark_write",
                body.instrument_id,
                f"{REJECT_LOCKED} mutex={MARK_MUTEX}",
            )
            conn.commit()
            raise HTTPException(
                409,
                detail={
                    "detail": "预言机写标互斥被占用，败方零正式改",
                    "reject_code": REJECT_LOCKED,
                    "bridge_state": bridge["state"],
                    "official_delta": 0,
                },
            )
        try:
            if conn.execute("SELECT 1 FROM settle_batches WHERE status='locked'").fetchone():
                raise HTTPException(409, "结算批次锁定中，禁止改标记价")
            prev = conn.execute(
                "SELECT mark FROM mark_prices WHERE instrument_id=?", (body.instrument_id,)
            ).fetchone()
            basis = 0.0
            if body.index_price:
                basis = (body.mark - body.index_price) / body.index_price * 10000.0
            now = time.time()
            conn.execute(
                "INSERT INTO mark_prices(instrument_id,mark,index_price,basis_bps,status,as_of,source,bridge_state,official_usable)"
                " VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(instrument_id) DO UPDATE SET"
                " mark=excluded.mark, index_price=excluded.index_price, basis_bps=excluded.basis_bps,"
                " status=excluded.status, as_of=excluded.as_of, source=excluded.source,"
                " bridge_state=excluded.bridge_state, official_usable=excluded.official_usable",
                (
                    body.instrument_id,
                    body.mark,
                    body.index_price,
                    basis,
                    body.status,
                    now,
                    source,
                    bridge["state"],
                    0 if is_bridge else 1,
                ),
            )
            official_delta = 0.0
            if prev:
                official_delta = body.mark - prev["mark"]
            _record_write(
                conn,
                instrument_id=body.instrument_id,
                source=source,
                bridge_key=bridge["bridge_key"] if is_bridge else None,
                state=bridge["state"],
                verdict="written",
                reject_code="",
                official_delta=official_delta,
                actor=user["username"],
                payload=body.model_dump(),
            )
            audit(conn, user["username"], "upsert", "mark", body.instrument_id, f"mark={body.mark} source={source}")
            conn.commit()
            return row_to_dict(
                conn.execute("SELECT * FROM mark_prices WHERE instrument_id=?", (body.instrument_id,)).fetchone()
            )
        finally:
            release_lock(conn, MARK_MUTEX, user["username"])
            conn.commit()


@router.get("/mtm")
def mtm_report(user=Depends(current_user)):
    with connect() as conn:
        bridge = bridge_state(conn)
        out = []
        for p in conn.execute("SELECT * FROM positions WHERE qty != 0").fetchall():
            m, mark_source = official_mark(conn, p["instrument_id"], p["avg_entry"])
            out.append(
                {
                    "sleeve_id": p["sleeve_id"],
                    "instrument_id": p["instrument_id"],
                    "qty": p["qty"],
                    "avg_entry": p["avg_entry"],
                    "mark": m,
                    "mark_source": mark_source,
                    "bridge_state": bridge["state"],
                    "upnl": unrealized_pnl(p["qty"], p["avg_entry"], m),
                }
            )
        return out


@router.post("/{instrument_id}/freeze")
def freeze_mark(instrument_id: int, user=Depends(require_roles("admin"))):
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM mark_prices WHERE instrument_id=?", (instrument_id,)
        ).fetchone()
        if not row:
            raise HTTPException(404, "无标记价")
        conn.execute(
            "UPDATE mark_prices SET status='frozen' WHERE instrument_id=?", (instrument_id,)
        )
        audit(conn, user["username"], "freeze", "mark", instrument_id, "frozen")
        conn.commit()
        return {"ok": True, "status": "frozen"}
