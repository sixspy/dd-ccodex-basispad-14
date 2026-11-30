"""预言机空桩口径（basispad-14 · 甲路径）。

- 空桩未实现：桥接来源的正式标记写入一律拒写，正式标记零增；
- 乙路径影子标记草案本枪封存，不落正式区，两路不得混用；
- 盯市/结算/撮合只认可入正式的标记，空桩期不吃桥接假价。

争用说明与甲乙取舍分别落 ``oracle_lockbook``，互斥点固定 ``oracle_mark_write``。
"""
from __future__ import annotations

MARK_MUTEX = "oracle_mark_write"
REJECT_STUB = "ORACLE_STUB_UNIMPLEMENTED"
REJECT_LOCKED = "ORACLE_MARK_WRITE_LOCKED"
BRIDGE_SOURCES = ("oracle_bridge", "cex_bridge", "bridge")
PATH_CHOICE = "甲"


def bridge_state(conn, bridge_key: str = "chain_oracle") -> dict:
    row = conn.execute(
        "SELECT * FROM oracle_bridge_state WHERE bridge_key=?", (bridge_key,)
    ).fetchone()
    if not row:
        return {"bridge_key": bridge_key, "state": "stub", "write_ban": 1, "reason": ""}
    return dict(row)


def official_mark(conn, instrument_id: int, fallback: float) -> tuple[float, str]:
    """返回可入正式的标记与来源；空桩期桥接标的只看人工来源，否则回退。"""
    st = bridge_state(conn)
    row = conn.execute(
        "SELECT mark, source, bridge_state, official_usable FROM mark_prices WHERE instrument_id=?",
        (instrument_id,),
    ).fetchone()
    if not row:
        return fallback, "fallback"
    if st["state"] == "stub" and row["source"] not in ("manual", "seed"):
        return fallback, "fallback"
    if not row["official_usable"]:
        return fallback, "fallback"
    return row["mark"], row["source"]
