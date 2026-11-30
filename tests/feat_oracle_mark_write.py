"""失败测甲：501 空桩后仍写正式标记（basispad-14 · 甲路径）。

口径：chain_oracle 空桩未实现时，桥接来源的正式标记写入一律拒写，
正式标记零增；人工来源仍可写且来源可追溯。
"""
from __future__ import annotations

import sqlite3

import pytest
from fastapi.testclient import TestClient

import db as dbmod
from app import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _login(client, username="trader", password="trader123"):
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _mark_rows(client, headers):
    r = client.get("/api/marks", headers=headers)
    assert r.status_code == 200, r.text
    return {row["instrument_id"]: row for row in r.json()}


def test_stub_501_reports_bridge_state_and_reject_code(client):
    h = _login(client)
    r = client.get("/api/stubs/chain_oracle", headers=h)
    assert r.status_code == 501, r.text
    body = r.json()
    assert body.get("bridge_state") == "stub"
    assert body.get("reject_code") == "ORACLE_STUB_UNIMPLEMENTED"


def test_bridge_write_after_501_is_rejected_zero_official_delta(client):
    h = _login(client)
    before = _mark_rows(client, h)
    iid = 1
    base = before[iid]
    payload = {
        "instrument_id": iid,
        "mark": base["mark"] + 1234.0,
        "index_price": base["index_price"],
        "status": "live",
        "source": "oracle_bridge",
        "bridge_key": "chain_oracle",
    }
    r = client.post("/api/marks/upsert", headers=h, json=payload)
    assert r.status_code == 409, f"空桩期桥接写标必须拒写: {r.status_code} {r.text}"
    body = r.json().get("detail", {})
    assert body.get("reject_code") == "ORACLE_STUB_UNIMPLEMENTED"
    assert body.get("bridge_state") == "stub"
    assert body.get("official_delta") == 0

    after = _mark_rows(client, h)
    assert after[iid]["mark"] == base["mark"]
    assert after[iid]["status"] == base["status"]
    assert after[iid]["as_of"] == base["as_of"]


def test_bridge_state_and_write_ledger_persisted_cross_table(client):
    _login(client)
    conn = sqlite3.connect(dbmod.DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        state = conn.execute(
            "SELECT state FROM oracle_bridge_state WHERE bridge_key='chain_oracle'"
        ).fetchone()
        assert state is not None and state["state"] == "stub"

        row = conn.execute(
            "SELECT * FROM mark_write_ledger WHERE verdict='rejected' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        assert row is not None
        assert row["source"] == "oracle_bridge"
        assert row["bridge_state"] == "stub"
        assert row["reject_code"] == "ORACLE_STUB_UNIMPLEMENTED"
        assert row["official_delta"] == 0
    finally:
        conn.close()


def test_manual_mark_write_keeps_source_traceable(client):
    h = _login(client)
    before = _mark_rows(client, h)
    iid = 2
    base = before[iid]
    r = client.post(
        "/api/marks/upsert",
        headers=h,
        json={
            "instrument_id": iid,
            "mark": base["mark"],
            "index_price": base["index_price"],
            "status": base["status"],
            "source": "manual",
        },
    )
    assert r.status_code == 200, r.text
    row = r.json()
    assert row.get("source") == "manual"

    after = _mark_rows(client, h)
    assert after[iid]["source"] == "manual"
