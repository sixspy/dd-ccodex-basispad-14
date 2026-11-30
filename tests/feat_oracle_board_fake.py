"""失败测乙：标记价页把影子桥接当成 live 假绿（basispad-14）。

假绿跨服务落点：标记价列表 / 盯市 / 总览 / 时间线 / 结算封批五处，
都不得把空桩期的桥接意图当成正式 live 标记。
"""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import app

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _login(client, username="trader", password="trader123"):
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _bridge_write(client, headers, iid=3, bump=777.0):
    rows = {row["instrument_id"]: row for row in client.get("/api/marks", headers=headers).json()}
    base = rows[iid]
    return client.post(
        "/api/marks/upsert",
        headers=headers,
        json={
            "instrument_id": iid,
            "mark": base["mark"] + bump,
            "index_price": base["index_price"],
            "status": "live",
            "source": "oracle_bridge",
            "bridge_key": "chain_oracle",
        },
    )


def test_bridge_intent_never_surfaces_as_live_board(client):
    h = _login(client)
    r = _bridge_write(client, h)
    assert r.status_code == 409, f"桥接意图不得落正式 live: {r.status_code} {r.text}"

    rows = client.get("/api/marks", headers=h).json()
    assert not [
        row
        for row in rows
        if row.get("source") == "oracle_bridge" and row.get("status") == "live"
    ]
    for row in rows:
        assert row.get("bridge_state") == "stub"
        assert row.get("official_usable") is True

    handover = client.get("/api/stubs/handover", headers=h)
    assert handover.status_code == 200, handover.text
    assert handover.json()["bridge_state"] == "stub"
    assert handover.json()["write_ban"] is True


def test_mtm_never_eats_bridge_fake_price(client):
    h = _login(client)
    _bridge_write(client, h, iid=4, bump=321.0)
    mtm = client.get("/api/marks/mtm", headers=h).json()
    assert mtm
    for row in mtm:
        assert row.get("mark_source") in ("manual", "fallback"), row
        assert row.get("bridge_state") == "stub", row


def test_dashboard_summary_exposes_oracle_state(client):
    h = _login(client)
    s = client.get("/api/dashboard/summary", headers=h).json()
    assert s.get("oracle_bridge_state") == "stub"
    assert "oracle_rejected_writes" in s
    assert s["oracle_rejected_writes"] >= 1


def test_timeline_records_mark_write_rejection(client):
    h = _login(client)
    events = client.get("/api/history/timeline", headers=h).json()
    assert any(
        e.get("kind") == "mark_write"
        and e.get("reject_code") == "ORACLE_STUB_UNIMPLEMENTED"
        and e.get("bridge_state") == "stub"
        for e in events
    ), events


def test_settle_batch_reports_official_mark_state(client):
    h = _login(client)
    r = client.post("/api/settle/batches", headers=h, json={"title": "预言机口径核验"})
    assert r.status_code == 200, r.text
    batch = r.json()
    assert batch.get("oracle_bridge_state") == "stub"

    detail = client.get(f"/api/settle/batches/{batch['id']}", headers=h)
    assert detail.status_code == 200
    assert detail.json().get("oracle_bridge_state") == "stub"


def test_five_pages_render_oracle_write_ban(client):
    marks = (ROOT / "frontend/js/views/marks_view.js").read_text(encoding="utf-8")
    assert "桥接" in marks
    assert "ORACLE_STUB_UNIMPLEMENTED" in marks

    stubs = (ROOT / "frontend/js/views/stubs_view.js").read_text(encoding="utf-8")
    assert "bridge_state" in stubs or "交班" in stubs

    settle = (ROOT / "frontend/js/views/settle_view.js").read_text(encoding="utf-8")
    assert "桥接" in settle

    dashboard = (ROOT / "frontend/js/views/dashboard_view.js").read_text(encoding="utf-8")
    assert "桥接" in dashboard or "oracle" in dashboard.lower()

    history = (ROOT / "frontend/js/views/history_view.js").read_text(encoding="utf-8")
    assert "detail" in history or "详情" in history
