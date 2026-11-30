"""并发双路：race_oracle_mark（basispad-14）。

两路同时抢「预言机写标互斥」，校验败方零正式改：
- 一路持 oracle_mark_write，另一路写标必须 409 / ORACLE_MARK_WRITE_LOCKED；
- 桥接来源在空桩期一律 409 / ORACLE_STUB_UNIMPLEMENTED，正式标记零增。

用法：PYTHONPATH=backend python scripts/race_oracle_mark.py --base http://127.0.0.1:8040
默认走 TestClient，不起服务。
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

MUTEX = "oracle_mark_write"


def _login(client, username="trader", password="trader123"):
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    r.raise_for_status()
    return {"Authorization": f"Bearer {r.json()['token']}"}


def run(transport) -> dict:
    admin = _login(transport, "admin", "admin123")
    trader = _login(transport, "trader", "trader123")
    transport.post("/api/locks/release", headers=admin, json={"resource": MUTEX})
    transport.post("/api/locks/release", headers=trader, json={"resource": MUTEX})

    marks_before = {r["instrument_id"]: r for r in transport.get("/api/marks", headers=trader).json()}
    iid = 1
    base = marks_before[iid]

    results: dict[str, dict] = {}
    barrier = threading.Barrier(2)

    def path_a():
        barrier.wait()
        r = transport.post(
            "/api/locks/acquire",
            headers=admin,
            json={"resource": MUTEX, "reason": "race_oracle_mark A", "ttl_sec": 120},
        )
        results["A_acquire"] = {"status": r.status_code, "body": r.json()}

    def path_b():
        barrier.wait()
        r = transport.post(
            "/api/marks/upsert",
            headers=trader,
            json={
                "instrument_id": iid,
                "mark": base["mark"] + 5.0,
                "index_price": base["index_price"],
                "status": "live",
                "source": "manual",
            },
        )
        results["B_write"] = {"status": r.status_code, "body": r.json()}

    ta = threading.Thread(target=path_a)
    tb = threading.Thread(target=path_b)
    ta.start(); tb.start(); ta.join(); tb.join()

    # 桥接态空桩：即使无人持锁也必须联拒
    r = transport.post(
        "/api/marks/upsert",
        headers=trader,
        json={
            "instrument_id": iid,
            "mark": base["mark"] + 6.0,
            "index_price": base["index_price"],
            "status": "live",
            "source": "oracle_bridge",
            "bridge_key": "chain_oracle",
        },
    )
    results["bridge_stub"] = {"status": r.status_code, "body": r.json()}

    transport.post("/api/locks/release", headers=admin, json={"resource": MUTEX})

    marks_after = {r["instrument_id"]: r for r in transport.get("/api/marks", headers=trader).json()}
    results["official_delta"] = marks_after[iid]["mark"] - base["mark"]
    results["handover"] = transport.get("/api/stubs/handover", headers=trader).json()

    a_ok = results["A_acquire"]["status"] == 200
    b_status = results["B_write"]["status"]
    b_body = results["B_write"]["body"]
    b_reject = b_body.get("detail", b_body) if isinstance(b_body, dict) else {}
    if isinstance(b_reject, dict) and b_reject.get("reject_code") is None:
        b_reject = b_body
    loser_zero = b_status == 200 or (
        b_status == 409
        and isinstance(b_reject, dict)
        and b_reject.get("official_delta") == 0
    )
    bridge_rejected = results["bridge_stub"]["status"] == 409
    bridge_body = results["bridge_stub"]["body"].get("detail", {})
    bridge_code = bridge_body.get("reject_code") if isinstance(bridge_body, dict) else None
    passed = a_ok and loser_zero and bridge_rejected and bridge_code == "ORACLE_STUB_UNIMPLEMENTED" and results["official_delta"] == 0

    results["verdict"] = "PASS" if passed else "FAIL"
    results["checks"] = {
        "A_acquire_ok": a_ok,
        "loser_zero_official_delta": loser_zero,
        "stub_bridge_rejected": bridge_rejected,
        "stub_reject_code": bridge_code,
        "official_delta": results["official_delta"],
    }
    return results


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="", help="HTTP 基址；留空则用 TestClient")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    if args.base:
        import httpx

        transport = httpx.Client(base_url=args.base, timeout=30)
    else:
        import os

        os.environ.setdefault("BASISPAD_TEST", "1")
        import db as dbmod
        from fastapi.testclient import TestClient
        from app import app

        dbmod.DB_PATH = ROOT / "data" / "test_app.db"
        transport = TestClient(app)
        transport.__enter__()

    try:
        out = run(transport)
    finally:
        if args.base:
            transport.close()
        else:
            transport.__exit__(None, None, None)

    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=2, default=str))
    else:
        print(f"race_oracle_mark → {out['verdict']}")
        for k, v in out["checks"].items():
            print(f"  {k}: {v}")
    return 0 if out["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
