# -*- coding: utf-8 -*-
"""
历史用量入库与趋势统计（第四迭代新增）
- 数据文件：data/history.db（SQLite，纯标准库 sqlite3）
- 每次成功刷新（含登录后确认到余量）自动写入一条快照：时间、卡 cid、备注名、运营商、
  通用剩余/已用/总量、定向剩余、剩余通话、话费余额
- 统计口径：只累计「通用流量剩余」的下降量；充值/套餐重置/结转到账造成的上升会被忽略
  近 N 天日均消耗 = 窗口内累计下降量 ÷ 首末样本时间跨度（天）
  预计可撑天数 = 当前通用剩余 ÷ 日均消耗
- 样本不足保护：少于 2 条有效样本、跨度不足 6 小时、或窗口内没有观察到下降时，
  不给出日均/可撑天数（返回 None），界面显示「— / 数据不足」，避免误导
"""
import csv
import io
import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "history.db"
RETENTION_DAYS = 180          # 历史数据保留天数
DEDUPE_SECONDS = 120          # 2 分钟内完全相同的样本视为重复（如登录后自测刷新）

_SCHEMA = """
CREATE TABLE IF NOT EXISTS history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,            -- 本地时间 'YYYY-MM-DD HH:MM:SS'
    ts_epoch REAL NOT NULL,      -- Unix 时间戳，便于范围查询与排序
    cid TEXT NOT NULL,
    label TEXT,
    carrier TEXT,
    flow_gb REAL,
    used_gb REAL,
    total_gb REAL,
    dir_flow_gb REAL,
    voice_min REAL,
    balance REAL
);
CREATE INDEX IF NOT EXISTS idx_history_cid_ts ON history(cid, ts_epoch);
"""


def _connect(db_path=None):
    p = Path(db_path) if db_path else DB_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(str(p), timeout=6.0)


def init_db(db_path=None):
    """建库建表（幂等），返回数据库路径"""
    p = Path(db_path) if db_path else DB_PATH
    conn = _connect(p)
    try:
        conn.executescript(_SCHEMA)
        conn.commit()
    finally:
        conn.close()
    return p


def _num(v):
    try:
        if v is None or v == "":
            return None
        return float(v)
    except Exception:
        return None


def _close(a, b, tol=1e-6):
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False
    try:
        return abs(float(a) - float(b)) <= tol
    except Exception:
        return False


def record_sample(cid, card, state, db_path=None, now=None):
    """成功刷新后写入一条历史快照；返回 True=已写入，False=跳过/失败
    - 没有 flow_gb 的结果不记录
    - 与上一条同卡样本在 DEDUPE_SECONDS 内且关键数值完全相同 → 去重跳过
    - 顺带清理 RETENTION_DAYS 天以前的旧数据
    """
    state = state or {}
    flow_gb = _num(state.get("flow_gb"))
    if flow_gb is None:
        return False
    now = now or datetime.now()
    ts_epoch = now.timestamp()
    ts = now.strftime("%Y-%m-%d %H:%M:%S")
    card = card or {}
    vals = (
        ts, ts_epoch, str(cid), str(card.get("label") or ""), str(card.get("carrier") or ""),
        flow_gb, _num(state.get("used_gb")), _num(state.get("total_gb")),
        _num(state.get("dir_flow_gb")), _num(state.get("voice_min")), _num(state.get("balance")),
    )
    try:
        init_db(db_path)
        conn = _connect(db_path)
        try:
            last = conn.execute(
                "SELECT ts_epoch, flow_gb, balance, voice_min, dir_flow_gb FROM history WHERE cid=? ORDER BY ts_epoch DESC, id DESC LIMIT 1",
                (str(cid),),
            ).fetchone()
            if last is not None and (ts_epoch - float(last[0])) <= DEDUPE_SECONDS:
                if (_close(flow_gb, last[1], 0.005) and _close(vals[10], last[2], 0.005)
                        and _close(vals[9], last[3], 0.01) and _close(vals[8], last[4], 0.005)):
                    return False
            conn.execute(
                "INSERT INTO history(ts, ts_epoch, cid, label, carrier, flow_gb, used_gb, total_gb, dir_flow_gb, voice_min, balance) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                vals,
            )
            conn.execute("DELETE FROM history WHERE ts_epoch < ?", (ts_epoch - RETENTION_DAYS * 86400,))
            conn.commit()
            return True
        finally:
            conn.close()
    except Exception:
        return False


def compute_trend(samples, current_flow=None, now=None):
    """根据样本列表计算趋势统计。samples: [{ts, ts_epoch, flow_gb}, ...] 按时间升序"""
    now = now or datetime.now()
    pts = [s for s in samples if s.get("flow_gb") is not None]
    cur = current_flow
    if cur is None and pts:
        cur = pts[-1]["flow_gb"]
    res = {
        "samples_n": len(pts),
        "window_samples_n": len(samples),
        "span_days": 0.0,
        "consumed_gb": 0.0,
        "daily_avg_gb": None,
        "days_left": None,
        "runout_date": None,
        "level": "unknown",
        "note": "",
        "current_flow_gb": cur,
    }
    if len(pts) < 2:
        res["note"] = "样本不足：至少需要 2 次成功刷新（且期间有流量下降）才能估算日均消耗与可撑天数"
        if cur is not None:
            res["level"] = "danger" if cur <= 1 else ("warn" if cur <= 5 else "unknown")
        return res

    consumed = 0.0
    for a, b in zip(pts, pts[1:]):
        d = float(a["flow_gb"]) - float(b["flow_gb"])
        if d > 0.02:          # 只累计下降；上升（充值/重置）忽略
            consumed += d
    span = max(0.0, (float(pts[-1]["ts_epoch"]) - float(pts[0]["ts_epoch"])) / 86400.0)
    res["span_days"] = round(span, 2)
    res["consumed_gb"] = round(consumed, 3)

    level = "unknown"
    if consumed <= 0.02:
        res["note"] = "窗口内没有观察到通用流量下降（可能尚未消耗或套餐刚重置），暂无法估算可撑天数"
    elif span < 0.25:
        res["note"] = "数据跨度不足 6 小时，暂不估算日均（隔几小时或隔天再刷新后即可估算）"
    else:
        daily = consumed / span
        res["daily_avg_gb"] = round(daily, 3)
        if cur is not None and daily > 1e-6:
            dl = float(cur) / daily
            res["days_left"] = round(dl, 1)
            if dl < 3650:
                res["runout_date"] = (now + timedelta(days=dl)).strftime("%Y-%m-%d")
            level = "ok"
            if dl <= 3:
                level = "danger"
            elif dl <= 7:
                level = "warn"
            res["note"] = f"按 {span:.1f} 天样本估算（累计消耗 {consumed:.2f} GB，共 {len(pts)} 条样本）"

    if cur is not None:
        if cur <= 1.0:
            level = "danger"
        elif cur <= 5.0 and level != "danger":
            level = "warn"
    else:
        level = "unknown"
    res["level"] = level
    return res


def get_card_trend(cid, days=7, current_flow=None, now=None, db_path=None):
    """取某张卡近 days 天的样本 + 趋势统计"""
    now = now or datetime.now()
    days = max(1, min(180, int(days or 7)))
    since = now.timestamp() - days * 86400
    samples = []
    last_flow = None
    try:
        init_db(db_path)
        conn = _connect(db_path)
        try:
            rows = conn.execute(
                "SELECT ts, ts_epoch, flow_gb, dir_flow_gb, voice_min, balance FROM history "
                "WHERE cid=? AND ts_epoch>=? ORDER BY ts_epoch ASC, id ASC",
                (str(cid), since),
            ).fetchall()
            last = conn.execute(
                "SELECT flow_gb FROM history WHERE cid=? AND flow_gb IS NOT NULL ORDER BY ts_epoch DESC, id DESC LIMIT 1",
                (str(cid),),
            ).fetchone()
            if last is not None:
                last_flow = last[0]
        finally:
            conn.close()
        for r in rows:
            samples.append({
                "ts": r[0], "ts_epoch": r[1], "flow_gb": r[2],
                "dir_flow_gb": r[3], "voice_min": r[4], "balance": r[5],
            })
    except Exception:
        pass

    cur = current_flow if current_flow is not None else last_flow
    if cur is None and samples:
        cur = samples[-1]["flow_gb"]
    stats = compute_trend(samples, current_flow=cur, now=now)
    points = [[s["ts"], s["flow_gb"], s["dir_flow_gb"], s["balance"]] for s in samples if s.get("flow_gb") is not None]
    out = {"ok": True, "cid": str(cid), "days": days, "points": points}
    out.update(stats)
    return out


HISTORY_COLUMNS = [
    "ts", "cid", "label", "carrier", "flow_gb", "used_gb", "total_gb",
    "dir_flow_gb", "voice_min", "balance",
]


def fetch_all_samples(db_path=None):
    """读取全部历史样本（按时间升序），用于导出 CSV / JSON 备份"""
    init_db(db_path)
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            "SELECT ts, cid, label, carrier, flow_gb, used_gb, total_gb, dir_flow_gb, voice_min, balance "
            "FROM history ORDER BY ts_epoch ASC, id ASC"
        ).fetchall()
    finally:
        conn.close()
    return [dict(zip(HISTORY_COLUMNS, r)) for r in rows]


def export_history_csv(db_path=None) -> str:
    """把全部历史样本导出为 CSV 文本（带 UTF-8 BOM，可直接用 Excel 打开）"""
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=HISTORY_COLUMNS)
    writer.writeheader()
    for row in fetch_all_samples(db_path):
        writer.writerow(row)
    return "\ufeff" + buf.getvalue()


def export_history_json(db_path=None) -> dict:
    """把全部历史样本导出为 JSON 结构（便于备份或二次分析）"""
    data = fetch_all_samples(db_path)
    return {
        "app": "DualSIMDashboard",
        "exported_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "columns": HISTORY_COLUMNS,
        "count": len(data),
        "samples": data,
    }