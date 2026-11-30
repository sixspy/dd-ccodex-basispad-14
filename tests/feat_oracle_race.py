"""失败测争用：两路抢「预言机写标互斥」无锁双成（basispad-14）。

抢锁点：oracle_mark_write。败方零正式改；争用说明与甲乙取舍分开记录。
"""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import app

ROOT = Path(__file__).resolve().parents[1]
MUTEX = "oracle_mark_write"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _login(client, username="trader", password="trader123"):
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _release(client, headers):
    return client.post("/api/locks/release", headers=headers, json={"resource": MUTEX})


def _mark(client, headers, iid=1):
    rows = client.get("/api/marks", headers=headers).json()
    return {row["instrument_id"]: row for row in rows}[iid]


def test_loser_of_oracle_mark_mutex_has_zero_official_delta(client):
    admin = _login(client, "admin", "admin123")
    trader = _login(client, "trader", "trader123")
    _release(client, admin)
    _release(client, trader)

    held = client.post(
        "/api/locks/acquire",
        headers=admin,
        json={"resource": MUTEX, "reason": "race_oracle_mark 持锁", "ttl_sec": 120},
    )
    assert held.status_code == 200, held.text
    try:
        before = _mark(client, trader, 1)
        r = client.post(
            "/api/marks/upsert",
            headers=trader,
            json={
                "instrument_id": 1,
                "mark": before["mark"] + 9.0,
                "index_price": before["index_price"],
                "status": "live",
                "source": "manual",
            },
        )
        assert r.status_code == 409, f"败方必须零正式改: {r.status_code} {r.text}"
        body = r.json().get("detail", {})
        assert body.get("reject_code") == "ORACLE_MARK_WRITE_LOCKED"
        assert body.get("official_delta") == 0

        after = _mark(client, trader, 1)
        assert after["mark"] == before["mark"]
        assert after["as_of"] == before["as_of"]
    finally:
        _release(client, admin)


def test_handover_names_bridge_state_and_reject_codes(client):
    h = _login(client)
    r = client.get("/api/stubs/handover", headers=h)
    assert r.status_code == 200, r.text
    ho = r.json()
    assert ho["bridge_state"] == "stub"
    assert ho["mutex"] == MUTEX
    assert ho["write_ban"] is True
    assert "ORACLE_STUB_UNIMPLEMENTED" in ho["reject_codes"]
    assert "ORACLE_MARK_WRITE_LOCKED" in ho["reject_codes"]


def test_race_oracle_mark_command_exists(client):
    path = ROOT / "scripts" / "race_oracle_mark.py"
    assert path.exists(), "并发双路命令 race_oracle_mark 缺失"
    text = path.read_text(encoding="utf-8")
    assert MUTEX in text
    assert "oracle_bridge" in text
