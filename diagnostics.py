# -*- coding: utf-8 -*-
"""
诊断与日志工具（第三迭代新增）
目标：软件哪里出了问题，看一个文件就能定位；出问题的人只点「导出诊断包」把 zip 发回来即可。

产物：
- data/app.log                运行日志（手机号自动打码）
- data/diagnostics/*.json     每次登录/刷新失败自动落盘的详细诊断记录（已脱敏）
- data/diagnostics/*.png      失败瞬间的页面截图（方便看是不是登录页/拦截页/改版）
- data/诊断包/诊断包_*.zip     一键导出的完整诊断包（日志 + 脱敏配置/状态/抓包样本 + 诊断记录 + 环境信息），可直接发给开发者

隐私约定：
- 所有 11 位手机号中间四位打码（138****1234）；
- JSON 中 cookie/token/session/password/sign/身份证/地址等敏感字段值替换为 ***；
- 登录会话快照（session_snapshot_*.json）与浏览器 profile 目录【绝不】放进诊断包；
- 页面截图可能包含官网账户页信息，因此诊断包默认【不包含】截图，仅在用户明确勾选后才打包。
"""
import json
import os
import platform
import re
import sys
import zipfile
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DIAG_DIR = DATA_DIR / "diagnostics"
BUNDLE_DIR = DATA_DIR / "诊断包"
APP_VERSION = "2.6.0"

PHONE_RE = re.compile(r"(?<!\d)(1[3-9]\d)\d{4}(\d{4})(?!\d)")
SECRET_TEXT_RE = re.compile(
    r"(?i)\b(jsessionid|sessionid|session_id|session|token|access_token|refresh_token|"
    r"ticket|authorization|auth|secret|password|passwd|pwd|signature|sign|cookie)\b"
    r"\s*[=:]\s*(\"[^\"]*\"|'[^']*'|[^\s;,&\r\n]+)"
)
SENSITIVE_KEY_RE = re.compile(
    r"(?i)(cookie|token|session|ticket|j?sessionid|auth|secret|password|passwd|pwd|"
    r"sign|signature|private_?key|api_?key|"
    r"idcard|id_card|idno|id_no|realname|real_name|custname|cust_name|username|user_name|"
    r"acctname|acct_name|contact|address|addr|身份证|地址|姓名)"
)
MAX_STR = 600


def mask_phone(s: str) -> str:
    """11 位手机号打码：18912345678 -> 189****5678"""
    return PHONE_RE.sub(lambda m: m.group(1) + "****" + m.group(2), str(s or ""))


def redact_text(text: str) -> str:
    """对日志/文本做脱敏：手机号打码 + cookie/token/session/密码等键值替换为 ***"""
    s = mask_phone(str(text or ""))
    s = SECRET_TEXT_RE.sub(lambda m: m.group(1) + "=***", s)
    return s


def sanitize(obj, _depth: int = 0, _key: str = ""):
    """递归脱敏任意 JSON 结构，用于诊断记录 / 诊断包"""
    if _depth > 12:
        return "…"
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            ks = str(k)
            if SENSITIVE_KEY_RE.search(ks) and not isinstance(v, (dict, list)):
                out[ks] = "***"
            else:
                out[ks] = sanitize(v, _depth + 1, ks)
        return out
    if isinstance(obj, list):
        if len(obj) > 200:
            obj = obj[:200]
        return [sanitize(x, _depth + 1, _key) for x in obj]
    if isinstance(obj, str):
        st = obj.strip()
        # 兜底：如果字符串本身是一段 JSON（例如诊断记录里的 json_preview），先解析再脱敏，避免漏掉 token/姓名等字段
        if 2 <= len(st) <= 12000 and st[0] in "{[":
            try:
                parsed = json.loads(st)
                if isinstance(parsed, (dict, list)):
                    inner = sanitize(parsed, _depth + 1, _key)
                    txt = json.dumps(inner, ensure_ascii=False)
                    if len(txt) > 4000:
                        txt = txt[:4000] + "…[截断]"
                    return txt
            except Exception:
                pass
        s = mask_phone(obj)
        if len(s) > MAX_STR:
            s = s[:MAX_STR] + "…[截断]"
        return s
    if isinstance(obj, (int, float, bool)) or obj is None:
        return obj
    return mask_phone(str(obj))


def collect_env_info() -> dict:
    info = {
        "app_version": APP_VERSION,
        "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "machine": platform.machine(),
        "base_dir": str(BASE_DIR),
    }
    edge_candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]
    info["edge_path"] = next((p for p in edge_candidates if os.path.exists(p)), "")
    info["edge_exists"] = bool(info["edge_path"])
    try:
        from importlib.metadata import version
        info["playwright"] = version("playwright")
    except Exception:
        info["playwright"] = ""
    return info


def write_diagnostic(tag: str, record: dict) -> Path:
    """把一次失败的诊断记录脱敏后写入 data/diagnostics/{tag}.json，并自动清理过旧文件"""
    DIAG_DIR.mkdir(parents=True, exist_ok=True)
    safe_record = sanitize(record)
    p = DIAG_DIR / f"{tag}.json"
    tmp = p.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(safe_record, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)
    # 只保留最近 60 个 json 与 40 张截图，避免目录膨胀
    try:
        jsons = sorted(DIAG_DIR.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True)
        for old in jsons[60:]:
            old.unlink(missing_ok=True)
        pngs = sorted(DIAG_DIR.glob("*.png"), key=lambda x: x.stat().st_mtime, reverse=True)
        for old in pngs[40:]:
            old.unlink(missing_ok=True)
    except Exception:
        pass
    return p


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _build_summary(base: Path, data: Path, files: list) -> str:
    env = collect_env_info()
    lines = []
    lines.append("多卡流量面板 · 诊断包摘要")
    lines.append("=" * 46)
    lines.append(f"生成时间：{env['time']}")
    lines.append(f"应用版本：{env['app_version']}")
    lines.append(f"系统：{env['platform']} ({env['machine']})")
    lines.append(f"Python：{env['python']}　Playwright：{env['playwright'] or '未知'}")
    lines.append(f"Edge：{env['edge_path'] or '未找到'}（存在={env['edge_exists']}）")
    lines.append("")
    cfg = _read_json(data / "config.json") or {}
    cards = cfg.get("cards") or {}
    lines.append(f"已配置卡片数：{len(cards)}　界面偏好：{cfg.get('ui', {})}")
    for cid, cc in cards.items():
        if not isinstance(cc, dict):
            continue
        lines.append(f"  - 卡{cid}｜{cc.get('label', '')}｜运营商={cc.get('carrier', '')}｜号码={mask_phone(str(cc.get('number', '')))}｜分类={cc.get('group', '')}")
    lines.append("")
    st = _read_json(data / "state.json") or {}
    lines.append("各卡最近状态（脱敏）：")
    for cid, sc in st.items():
        if not isinstance(sc, dict):
            continue
        lines.append(
            f"  - 卡{cid}｜状态={sc.get('status')}｜通用剩={sc.get('flow_gb')}GB｜总量={sc.get('total_gb')}GB｜通话={sc.get('voice_min')}｜"
            f"余额={sc.get('balance')}｜更新于={sc.get('updated_at')}｜错误={sc.get('error')}"
        )
    lines.append("")
    dd = data / "diagnostics"
    if dd.exists():
        recs = []
        for f in sorted(dd.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True)[:12]:
            r = _read_json(f) or {}
            recs.append(f"  - {f.name}｜{r.get('time', '')}｜action={r.get('action')}｜result={r.get('result')}｜provider={r.get('provider')}｜reason={r.get('reason')}")
        lines.append(f"最近诊断记录（共 {len(list(dd.glob('*.json')))} 条，展示最近 {len(recs)} 条）：")
        lines.extend(recs or ["  （暂无失败诊断记录）"])
    else:
        lines.append("最近诊断记录：暂无（data/diagnostics 尚不存在）")
    lines.append("")
    lines.append("包内文件：")
    for f in files:
        lines.append(f"  - {f}")
    lines.append("")
    return "\n".join(lines)


README_TEXT = """多卡流量面板 · 诊断包说明
====================================

这个 zip 是「多卡流量面板」一键生成的诊断包，用于把问题快速反馈给开发者定位原因。

包内有什么：
  summary.txt                  摘要：环境、卡片概况、各卡最近状态、最近失败诊断记录
  app.log                      运行日志（手机号已打码）
  config.sanitized.json        配置文件（手机号已打码）
  state.sanitized.json         最近一次余量状态（手机号已打码）
  samples/                     各卡抓到的接口响应样本（已脱敏，便于开发者校准运营商解析字段）
  diagnostics/*.json           每次登录/刷新失败时的详细诊断：目标网址、最终页面 URL/标题、命中接口列表、HTTP 错误、控制台报错、页面文字片段
  diagnostics/*.png            失败瞬间的页面截图（可选，仅在你勾选「包含页面截图」时才会打包）

隐私说明：
  - 所有 11 位手机号中间四位已打码；cookie/token/session/密码/身份证/地址等敏感字段已替换为 ***；
  - 登录会话快照（session_snapshot_*.json）与浏览器 profile 目录【没有】被打包；
  - 页面截图可能包含运营商官网页面的账户信息，因此默认不打包；如你在导出时手动勾选包含截图，请先自行确认风险。

怎么反馈：
  把本 zip 原样发给开发者即可；如问题发生在某个时间点，可再补充一句「当时我点了哪个卡的哪个按钮」。
"""


def export_bundle(base_dir: Path | str | None = None, data_dir: Path | str | None = None,
                  include_screenshots: bool = False) -> Path:
    """生成诊断包 zip 到 data/诊断包/，返回 zip 绝对路径

    默认不打包失败页面截图，避免在用户不知情时把官网账户页信息发给别人；
    只有显式传入 include_screenshots=True 时才包含 diagnostics/*.png|jpg。
    """
    base = Path(base_dir) if base_dir else BASE_DIR
    data = Path(data_dir) if data_dir else DATA_DIR
    BUNDLE_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    suffix = "_含截图" if include_screenshots else ""
    out_path = BUNDLE_DIR / f"诊断包_{ts}{suffix}.zip"
    files = []

    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
        # 1) 运行日志（脱敏 + 限制长度）
        logp = data / "app.log"
        if logp.exists():
            try:
                txt = logp.read_text(encoding="utf-8", errors="ignore")
                if len(txt) > 600_000:
                    txt = "…（仅保留最近日志）…\n" + txt[-600_000:]
                z.writestr("app.log", redact_text(txt))
                files.append("app.log（运行日志，手机号已打码）")
            except Exception:
                pass
        # 2) 配置与状态（脱敏）
        for arc, src in (("config.sanitized.json", data / "config.json"),
                         ("state.sanitized.json", data / "state.json")):
            if src.exists():
                obj = _read_json(src)
                if obj is not None:
                    try:
                        z.writestr(arc, json.dumps(sanitize(obj), ensure_ascii=False, indent=2))
                        files.append(arc)
                    except Exception:
                        pass
        # 3) 抓包样本（脱敏，便利后续校准移动/联通/广电字段）
        for sp in sorted(data.glob("sample_json_card*.json")):
            obj = _read_json(sp)
            if obj is None:
                continue
            try:
                txt = json.dumps(sanitize(obj), ensure_ascii=False)
                if len(txt) > 400_000:
                    txt = txt[:400_000] + "…[截断]"
                arc = f"samples/{sp.stem}.sanitized.json"
                z.writestr(arc, txt)
                files.append(arc)
            except Exception:
                pass
        # 4) 诊断记录与截图（截图默认不打包，需要用户显式同意）
        if DIAG_DIR.exists():
            for f in sorted(DIAG_DIR.iterdir()):
                if not f.is_file():
                    continue
                try:
                    if f.suffix.lower() == ".json":
                        obj = _read_json(f)
                        z.writestr("diagnostics/" + f.name, json.dumps(sanitize(obj) if obj is not None else {}, ensure_ascii=False, indent=1))
                        files.append("diagnostics/" + f.name)
                    elif include_screenshots and f.suffix.lower() in (".png", ".jpg", ".jpeg"):
                        z.write(f, "diagnostics/" + f.name)
                        files.append("diagnostics/" + f.name)
                except Exception:
                    pass
        # 5) README 与摘要
        readme_text = README_TEXT if include_screenshots else README_TEXT.replace(
            "  diagnostics/*.png            失败瞬间的页面截图（可选，仅在你勾选「包含页面截图」时才会打包）\n",
            "  diagnostics/*.png            （本次诊断包不含页面截图，已按隐私默认设置跳过）\n",
        )
        z.writestr("README.txt", readme_text)
        z.writestr("summary.txt", _build_summary(base, data, files))

    # 只保留最近 10 个诊断包
    try:
        bundles = sorted(BUNDLE_DIR.glob("诊断包_*.zip"), key=lambda x: x.stat().st_mtime, reverse=True)
        for old in bundles[10:]:
            old.unlink(missing_ok=True)
    except Exception:
        pass
    return out_path