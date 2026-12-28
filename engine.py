# -*- coding: utf-8 -*-
"""
多卡运营商流量面板 - 后台浏览器抓取引擎 v3（多运营商 / 不限卡数量）
核心：
1. 卡列表与运营商完全由 data/config.json 驱动，不再写死 "1" / "2"；
2. 运营商适配逻辑在 providers/ 包里（电信广东已实测；移动/联通/广电实验性接入，样本落盘待校准）；
3. 登录成功瞬间导出完整 Cookie（含会话 Cookie 补有效期）+ localStorage/sessionStorage 快照；
4. 后台刷新时注入快照恢复登录态，免弹窗、免常驻后台；
5. 防串号：用接口（或页面）返回的本机号码与配置号码精确比对，不一致拒绝写入；
6. 登录成功后自动执行一次“关窗重开注入快照”自测，确保后续点刷新可用。
"""
import asyncio
import json
import os
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path
from playwright.async_api import async_playwright

from providers import get_provider, list_providers, provider_ids, DEFAULT_PROVIDER_ID
from providers.generic import parse_balance_from_text, generic_parse_text
# 兼容旧导入（如外部脚本 from engine import parse_telecom_json_bag）
from providers.telecom_gd import parse_telecom_json_bag, fmt_expire, find_flow_and_num_payloads
from diagnostics import (
    APP_VERSION, DIAG_DIR, mask_phone, redact_text, sanitize, collect_env_info, write_diagnostic,
)
from history import record_sample as history_record_sample

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
CONFIG_PATH = DATA_DIR / "config.json"
STATE_PATH = DATA_DIR / "state.json"
LOG_PATH = DATA_DIR / "app.log"
EDGE_EXE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
if not os.path.exists(EDGE_EXE):
    EDGE_EXE = r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"

CONFIG_VERSION = 2
GROUP_MODES = ("custom", "carrier", "none")
SORT_MODES = ("manual", "flow_desc", "flow_asc", "balance_desc", "balance_asc",
              "voice_desc", "voice_asc", "updated_desc")


def log(msg: str):
    # 日志统一脱敏：11 位手机号自动打码，日志可安全外发
    line = f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {redact_text(msg)}\n"
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line)
    except Exception:
        pass


# ---------------- 配置：读取 / 迁移 / 保存 ----------------

def _normalize_card_fields(cards: dict):
    idx = 0
    for cid, cc in cards.items():
        idx += 1
        if not isinstance(cc, dict):
            continue
        if cc.get("carrier") not in provider_ids():
            cc["carrier"] = DEFAULT_PROVIDER_ID
        if cc.get("group") is None:
            cc["group"] = ""
        else:
            cc["group"] = str(cc.get("group") or "").strip()
        if not isinstance(cc.get("order"), (int, float)) or isinstance(cc.get("order"), bool):
            cc["order"] = idx * 10
        if not cc.get("profile_dir"):
            cc["profile_dir"] = f"data/profile_card{cid}"
        if not cc.get("query_url"):
            cc["query_url"] = get_provider(cc["carrier"]).query_url


def migrate_config(cfg: dict) -> dict:
    """把旧版（v1：写死 1/2 号卡、只支持电信）配置就地升级为 v2，不丢任何字段。"""
    if not isinstance(cfg, dict):
        cfg = {}
    cards = cfg.get("cards")
    if not isinstance(cards, dict):
        cards = {}
        cfg["cards"] = cards
    _normalize_card_fields(cards)

    ui = cfg.get("ui")
    if not isinstance(ui, dict):
        ui = {}
        cfg["ui"] = ui
    if ui.get("group_mode") not in GROUP_MODES:
        ui["group_mode"] = "custom"
    if ui.get("sort_mode") not in SORT_MODES:
        ui["sort_mode"] = "manual"
    groups = ui.get("groups")
    if not isinstance(groups, list):
        groups = []
    clean_groups = []
    for g in groups:
        s = str(g or "").strip()
        if s and s not in clean_groups:
            clean_groups.append(s)
    for cc in cards.values():
        if isinstance(cc, dict):
            g = cc.get("group") or ""
            if g and g not in clean_groups:
                clean_groups.append(g)
    ui["groups"] = clean_groups
    cfg["version"] = CONFIG_VERSION
    return cfg


def load_config() -> dict:
    # 首次运行/克隆仓库时若本地配置不存在，自动从脱敏模板初始化（保护隐私且开箱即用）
    if not CONFIG_PATH.exists():
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        example_path = BASE_DIR / "config.example.json"
        if example_path.exists():
            with open(example_path, "r", encoding="utf-8") as src, open(CONFIG_PATH, "w", encoding="utf-8") as dst:
                dst.write(src.read())
        else:
            raise FileNotFoundError(f"缺少配置文件 {CONFIG_PATH} 与模板 config.example.json")
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    return migrate_config(cfg)


def save_config(cfg: dict):
    cfg = migrate_config(cfg)
    tmp = CONFIG_PATH.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(tmp, CONFIG_PATH)


def next_card_id(cfg: dict) -> str:
    mx = 0
    for cid in (cfg.get("cards") or {}).keys():
        try:
            mx = max(mx, int(str(cid)))
        except ValueError:
            continue
    return str(mx + 1)


def load_state() -> dict:
    if STATE_PATH.exists():
        try:
            with open(STATE_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def save_state(state: dict):
    tmp = STATE_PATH.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    os.replace(tmp, STATE_PATH)


def snapshot_path(cid: str) -> Path:
    return DATA_DIR / f"session_snapshot_card{cid}.json"


def load_snapshot(cid: str) -> dict | None:
    p = snapshot_path(cid)
    if not p.exists():
        return None
    try:
        with open(p, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def save_snapshot(cid: str, snap: dict):
    p = snapshot_path(cid)
    tmp = p.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(snap, f, ensure_ascii=False)
    os.replace(tmp, p)


class BrowserEngine:
    def __init__(self):
        self.loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._locks = {}
        self._locks_guard = threading.Lock()
        self.busy = {}
        self.busy_since = {}
        self.batch = None
        self.message = {}
        self.last_notice = ""
        self._confirm_events = {}
        self._msg_lock = threading.Lock()
        self.active_contexts = {}
        self._pw = None
        self._thread.start()
        for _ in range(50):
            if self.loop.is_running():
                break
            time.sleep(0.05)
        # 预先在 asyncio 线程里唯一启动一次 Playwright 驱动，避免并发首次启动多个 node driver
        fut = asyncio.run_coroutine_threadsafe(self._ensure_pw(), self.loop)
        try:
            fut.result(timeout=25)
        except Exception as e:
            log(f"预初始化 Playwright 异常: {e}")

    # ---------- 基础设施 ----------

    def _run_loop(self):
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def _get_lock(self, cid: str) -> asyncio.Lock:
        with self._locks_guard:
            if cid not in self._locks:
                self._locks[cid] = asyncio.Lock()
            return self._locks[cid]

    def submit(self, coro):
        return asyncio.run_coroutine_threadsafe(coro, self.loop)

    def _set_message(self, cid: str, text: str):
        with self._msg_lock:
            self.message[cid] = text
            self.last_notice = text

    def is_any_busy(self) -> bool:
        return any(bool(v) for v in list(self.busy.values()))

    def _browser_args(self, pos_x: int, pos_y: int):
        return [
            f"--window-position={pos_x},{pos_y}",
            "--window-size=1180,860",
            "--disable-blink-features=AutomationControlled",
            "--disable-background-timer-throttling",
            "--disable-renderer-backgrounding",
            "--disable-backgrounding-occluded-windows",
            "--no-first-run",
            "--no-default-browser-check",
        ]

    async def _ensure_pw(self):
        if self._pw is None:
            self._pw = await async_playwright().start()
        return self._pw

    async def _launch_ctx(self, cid: str, offscreen: bool):
        await self._ensure_pw()
        cfg = load_config()
        card = cfg["cards"][cid]
        udir = str((BASE_DIR / card["profile_dir"]).resolve())
        os.makedirs(udir, exist_ok=True)
        pos_x, pos_y = (32000, 32000) if offscreen else (110, 60)

        ctx = await self._pw.chromium.launch_persistent_context(
            user_data_dir=udir,
            executable_path=EDGE_EXE,
            headless=False,
            timeout=25000,
            args=self._browser_args(pos_x, pos_y),
            ignore_default_args=["--enable-automation"],
            viewport={"width": 1180, "height": 860},
            locale="zh-CN",
        )
        self.active_contexts[cid] = ctx
        return ctx

    async def _close_ctx(self, cid: str, ctx):
        try:
            if ctx:
                await asyncio.wait_for(ctx.close(), timeout=8)
        except Exception:
            pass
        if self.active_contexts.get(cid) is ctx:
            self.active_contexts.pop(cid, None)

    # ---------- 会话快照 ----------

    async def _save_session_snapshot(self, cid: str, ctx):
        """在 context 关闭前抓取所有 Cookie（含会话 Cookie）与 storage"""
        cookies = await ctx.cookies()
        future_exp = int(time.time()) + 7 * 86400
        uniq = {}
        for c in cookies:
            cc = dict(c)
            if not cc.get("expires") or cc.get("expires", -1) == -1:
                cc["expires"] = future_exp
            key = (cc.get("domain", ""), cc.get("path", "/"), cc.get("name", ""))
            uniq[key] = cc
        storage_map = {}
        for p in ctx.pages:
            try:
                if (p.url or "").startswith(("http://", "https://")):
                    st = await p.evaluate("""() => {
                        const ls = {}, ss = {};
                        try { for (let i=0;i<localStorage.length;i++){ const k=localStorage.key(i); ls[k]=localStorage.getItem(k); } } catch(e){}
                        try { for (let i=0;i<sessionStorage.length;i++){ const k=sessionStorage.key(i); ss[k]=sessionStorage.getItem(k); } } catch(e){}
                        return {origin: location.origin, ls: ls, ss: ss};
                    }""")
                    if st and st.get("origin"):
                        storage_map[st["origin"]] = {"ls": st.get("ls", {}), "ss": st.get("ss", {})}
            except Exception:
                pass
        snap = {"saved_at": time.time(), "cookies": list(uniq.values()), "storage": storage_map}
        save_snapshot(cid, snap)
        sess_names = [c["name"] for c in snap["cookies"] if c["name"] in ("JSESSIONID", "SESSIONID")]
        log(f"卡 {cid} 会话快照已保存：Cookie 共 {len(snap['cookies'])} 条（含会话凭证 {sess_names}），storage 源 {list(storage_map.keys())}")

    async def _apply_snapshot(self, cid: str, ctx) -> bool:
        snap = load_snapshot(cid)
        if not snap or not snap.get("cookies"):
            log(f"卡 {cid} 未找到会话快照，仅依赖 profile 自带 Cookie")
            return False
        try:
            # 清掉旧的多余 route Cookie，避免负载均衡漂移到无会话节点
            await ctx.clear_cookies(name="route")
        except Exception:
            pass
        try:
            storage_json = json.dumps(snap.get("storage") or {}, ensure_ascii=False)
            init_js = f"""
            (() => {{
                const restore = () => {{
                    try {{
                        const data = {storage_json};
                        const cur = data[location.origin];
                        if (cur) {{
                            for (const [k, v] of Object.entries(cur.ls || {{}})) {{
                                try {{ localStorage.setItem(k, v); }} catch(e) {{}}
                            }}
                            for (const [k, v] of Object.entries(cur.ss || {{}})) {{
                                try {{ sessionStorage.setItem(k, v); }} catch(e) {{}}
                            }}
                        }}
                    }} catch(e) {{}}
                }};
                restore();
                document.addEventListener('DOMContentLoaded', restore, {{once: true}});
            }})();
            """
            await ctx.add_init_script(init_js)
            await ctx.add_cookies(snap["cookies"])
            log(f"卡 {cid} 已注入快照 Cookie {len(snap['cookies'])} 条")
            return True
        except Exception as e:
            log(f"卡 {cid} 注入快照异常: {e}")
            return False

    async def _ensure_storage_on_pages(self, cid: str, ctx):
        """页面加载后直接对当前 http(s) 页面兜底补写 localStorage / sessionStorage"""
        snap = load_snapshot(cid)
        if not snap or not snap.get("storage"):
            return
        for page in ctx.pages:
            try:
                if not page.url or not page.url.startswith("http"):
                    continue
                await page.evaluate("""(data) => {
                    try {
                        const cur = data[location.origin];
                        if (!cur) return;
                        for (const [k, v] of Object.entries(cur.ss || {})) {
                            if (sessionStorage.getItem(k) !== v) sessionStorage.setItem(k, v);
                        }
                        for (const [k, v] of Object.entries(cur.ls || {})) {
                            if (!localStorage.getItem(k)) localStorage.setItem(k, v);
                        }
                    } catch(e) {}
                }""", snap["storage"])
            except Exception:
                pass

    # ---------- 抓包 & 解析 ----------

    def _attach_collector(self, ctx, bag: list, provider, trace: dict | None = None):
        async def on_resp(r):
            try:
                rt = r.request.resource_type
                if provider.match_response(r.url, rt):
                    status = r.status
                    ct = (r.headers or {}).get("content-type", "")
                    j = await r.json()
                    if isinstance(j, (dict, list)):
                        bag.append(j)
                        if len(bag) > 150:
                            del bag[:50]
                        if trace is not None:
                            try:
                                preview = json.dumps(sanitize(j), ensure_ascii=False)[:1200]
                            except Exception:
                                preview = ""
                            trace["responses"].append({
                                "url": (r.url or "").split("?")[0][:240],
                                "status": status,
                                "content_type": ct[:60],
                                "json_preview": preview,
                            })
                            if len(trace["responses"]) > 12:
                                del trace["responses"][:-12]
                elif trace is not None and r.status >= 400 and rt in ("xhr", "fetch", "document"):
                    trace["http_errors"].append({
                        "url": (r.url or "").split("?")[0][:240],
                        "status": r.status,
                        "type": rt,
                    })
                    if len(trace["http_errors"]) > 20:
                        del trace["http_errors"][:-20]
            except Exception:
                pass
        ctx.on("response", lambda r: asyncio.ensure_future(on_resp(r)))

        if trace is not None:
            def hook_page(p):
                def on_console(m):
                    try:
                        if m.type == "error":
                            trace["console_errors"].append(str(m.text)[:300])
                            if len(trace["console_errors"]) > 20:
                                del trace["console_errors"][:-20]
                    except Exception:
                        pass

                def on_pageerror(e):
                    try:
                        trace["console_errors"].append("pageerror: " + str(e)[:300])
                        if len(trace["console_errors"]) > 20:
                            del trace["console_errors"][:-20]
                    except Exception:
                        pass

                try:
                    p.on("console", on_console)
                    p.on("pageerror", on_pageerror)
                except Exception:
                    pass

            ctx.on("page", hook_page)
            for p in ctx.pages:
                hook_page(p)

    async def _scan_result(self, cid: str, ctx, bag: list, provider):
        card = load_config()["cards"].get(cid) or {}
        expected = card.get("number", "")
        res = provider.parse(bag, expected)
        if res and res.get("wrong_number"):
            return res

        # 实验性运营商：JSON 嗅探不到时尝试页面文本兜底（只认「通用流量」口径）
        if not res and provider.experimental:
            for p in ctx.pages:
                try:
                    if (p.url or "").startswith("http"):
                        txt = await p.inner_text("body", timeout=2500)
                        res2 = generic_parse_text(txt, expected)
                        if res2:
                            if res2.get("wrong_number"):
                                return res2
                            res = res2
                            break
                except Exception:
                    continue
        if not res:
            return None

        # 补充话费余额（页面可见文本兜底）与来源页面
        if res.get("balance") is None:
            for p in ctx.pages:
                try:
                    if (p.url or "").startswith("http"):
                        txt = await p.inner_text("body", timeout=2000)
                        b = parse_balance_from_text(txt)
                        if b is not None:
                            res["balance"] = b
                        res.setdefault("source_url", p.url)
                        if b is not None:
                            break
                except Exception:
                    continue
        else:
            for p in ctx.pages:
                if (p.url or "").startswith("http"):
                    res["source_url"] = p.url
                    break
        return res

    def _save_sample(self, cid: str, bag: list):
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            with open(DATA_DIR / f"sample_json_card{cid}.json", "w", encoding="utf-8") as f:
                json.dump(bag[-40:], f, ensure_ascii=False)
        except Exception:
            pass

    async def _write_diag(self, cid: str, action: str, result: str, provider, card: dict,
                          page, bag: list, trace: dict | None, reason: str, parsed: dict | None = None):
        """把一次失败/异常落盘到 data/diagnostics/（已脱敏），供「导出诊断包」带回来定位问题"""
        try:
            DIAG_DIR.mkdir(parents=True, exist_ok=True)
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            final_url, title, page_text, shot_rel = "", "", "", ""
            if page is not None:
                try:
                    final_url = page.url or ""
                except Exception:
                    pass
                try:
                    title = await page.title()
                except Exception:
                    pass
                try:
                    page_text = (await page.inner_text("body", timeout=2000))[:1500]
                except Exception:
                    pass
                try:
                    shot = DIAG_DIR / f"{action}_card{cid}_{ts}.png"
                    await page.screenshot(path=str(shot), timeout=5000)
                    shot_rel = str(shot.relative_to(BASE_DIR))
                except Exception:
                    pass
            trace = trace or {}
            record = {
                "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "app_version": APP_VERSION,
                "action": action,
                "result": result,
                "reason": reason,
                "cid": cid,
                "provider": provider.id,
                "provider_name": provider.name,
                "experimental": provider.experimental,
                "expected_number_masked": mask_phone(str(card.get("number", ""))),
                "target_url": provider.login_url if action == "login" else (provider.query_url or card.get("query_url", "")),
                "final_url": final_url,
                "page_title": title,
                "matched_response_count": len(bag),
                "matched_responses": trace.get("responses", []),
                "http_errors": trace.get("http_errors", []),
                "console_errors": trace.get("console_errors", []),
                "page_text_snippet": page_text,
                "parse_result": parsed,
                "screenshot": shot_rel,
                "env": collect_env_info(),
            }
            path = write_diagnostic(f"{action}_card{cid}_{ts}", record)
            try:
                rel = path.relative_to(BASE_DIR)
            except Exception:
                rel = path
            log(f"卡 {cid} 已写入诊断记录 data/{rel}（点「导出诊断包」可一并带出）")
        except Exception as e:
            log(f"卡 {cid} 写诊断记录失败: {e}")

    def _write_success_state(self, cid: str, res: dict, extra_status: str = "正常"):
        card = (load_config()["cards"].get(cid, {}) or {})
        provider = get_provider(card.get("carrier"))
        st = load_state()
        st[cid] = {
            "flow_gb": res.get("flow_gb"),
            "used_gb": res.get("used_gb"),
            "total_gb": res.get("total_gb"),
            "dir_flow_gb": res.get("dir_flow_gb"),
            "dir_total_gb": res.get("dir_total_gb"),
            "voice_min": res.get("voice_min"),
            "balance": res.get("balance"),
            "packages": res.get("packages", []),
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "status": extra_status,
            "error": None,
            "stale": False,
            "last_error_at": None,
            "carrier": provider.id,
            "verified": not provider.experimental,
        }
        save_state(st)
        # 【第四迭代】写入 SQLite 历史记录（data/history.db），用于趋势图与可撑天数看板
        try:
            history_record_sample(cid, card, st[cid])
        except Exception as e:
            log(f"卡 {cid} 写入历史记录失败: {e}")
        return st[cid]

    def _mark_refresh_error(self, cid: str, reason: str, wrong_msg: bool = False):
        """记录单卡失败状态：保留上次成功数据，并标记为旧数据（stale），不覆盖已有余量"""
        card = (load_config()["cards"].get(cid, {}) or {})
        provider = get_provider(card.get("carrier"))
        st = load_state()
        cur = st.setdefault(cid, {})
        cur["error"] = reason
        cur["carrier"] = provider.id
        cur["last_error_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cur["stale"] = cur.get("flow_gb") is not None
        if wrong_msg or "登录" in reason or "会话" in reason or "尾号" in reason:
            cur["status"] = "需重新登录"
        elif provider.experimental:
            cur["status"] = "待校准"
        elif cur.get("flow_gb") is not None:
            cur["status"] = "查询失败"
        else:
            cur["status"] = cur.get("status") or "异常"
        save_state(st)

    # ---------- 登录 ----------

    def confirm_login(self, cid: str):
        ev = self._confirm_events.get(cid)
        if ev and self.busy.get(cid) == "login":
            ev.set()
            self._set_message(cid, "已收到「完成登录」确认，正在保存会话快照…")
            return {"ok": True}
        return {"ok": False, "msg": "该卡当前不在登录流程中"}

    async def login(self, cid: str):
        lock = self._get_lock(cid)
        if lock.locked():
            self._set_message(cid, "该卡正在操作中，请稍候")
            return
        async with lock:
            self.busy[cid] = "login"
            self.busy_since[cid] = time.time()
            cfg = load_config()
            card = cfg["cards"].get(cid)
            if not card:
                self.busy[cid] = None
                self.busy_since.pop(cid, None)
                return
            provider = get_provider(card.get("carrier"))
            expected_num = card.get("number", "")
            tip = (f"请在弹出的 Edge 窗口登录 {provider.name} 尾号 {expected_num[-4:] or expected_num}："
                   f"{provider.login_tip or '按官方页面提示完成登录'}。登录后若未显示余量，请按页面提示点「流量查询/余量查询」。")
            self._set_message(cid, tip)
            ev = threading.Event()
            self._confirm_events[cid] = ev
            ctx = None
            p0 = None
            bag = []
            trace = {"responses": [], "http_errors": [], "console_errors": []}
            try:
                log(f"卡 {cid} 开始登录流程（{provider.name}，期望号码 {expected_num}）")
                ctx = await self._launch_ctx(cid, offscreen=False)
                p0 = ctx.pages[0] if ctx.pages else await ctx.new_page()
                self._attach_collector(ctx, bag, provider, trace)
                try:
                    await p0.goto(provider.login_url, wait_until="domcontentloaded", timeout=40000)
                except Exception as e:
                    log(f"卡 {cid} 导航异常: {e}")

                deadline = time.time() + 300
                wrong_tip_shown = False
                success_res = None
                confirmed = False

                while time.time() < deadline:
                    await asyncio.sleep(2.0)
                    res = await self._scan_result(cid, ctx, bag, provider)
                    if res and res.get("wrong_number"):
                        actual = res.get("actual_number", "") or ""
                        self._set_message(cid, f"当前窗口登录的是尾号 {actual[-4:]}（不是这张卡尾号 {expected_num[-4:]}）。请在窗口里点「退出/切换账号」，用 {expected_num} 重新登录。")
                        if not wrong_tip_shown:
                            log(f"卡 {cid} 检测到当前窗口登录号码 {actual}，与期望 {expected_num} 不同，等待用户切换")
                            wrong_tip_shown = True
                        continue
                    if res and res.get("flow_gb") is not None:
                        success_res = res
                        break
                    if ev.is_set():
                        confirmed = True
                        success_res = res
                        break

                if not success_res and not confirmed:
                    self._set_message(cid, "5 分钟内未识别到本卡已登录的余量数据，本次未完成绑定。可重新点「登录 / 重登」再试。")
                    log(f"卡 {cid} 登录超时：5 分钟内未识别到余量数据（{provider.name}）")
                    await self._write_diag(cid, "login", "fail", provider, card, p0, bag, trace,
                                           "5 分钟内未识别到本卡已登录的余量数据")
                    await self._close_ctx(cid, ctx)
                    ctx = None
                    return

                # 抓到正确号码的余量/或用户手动确认登录：立即保存完整会话快照再关窗！
                await self._save_session_snapshot(cid, ctx)
                if success_res:
                    self._write_success_state(cid, success_res, extra_status=("待核对" if provider.experimental else "正常"))
                else:
                    st = load_state()
                    st.setdefault(cid, {})
                    st[cid]["status"] = "待校准"
                    st[cid]["error"] = "已保存登录会话，但暂未识别到余量字段（实验性适配待校准）"
                    st[cid]["carrier"] = provider.id
                    st[cid]["verified"] = False
                    save_state(st)
                    self._save_sample(cid, bag)
                    await self._write_diag(cid, "login", "confirm_no_parse", provider, card, p0, bag, trace,
                                           "已保存登录会话，未识别到余量字段（实验性适配，样本已保存）")
                clean_u = ((success_res.get("source_url") if success_res else "") or provider.query_url or "").split("?")[0]
                cfg2 = load_config()
                if cid in cfg2["cards"]:
                    cfg2["cards"][cid]["query_url"] = clean_u
                    save_config(cfg2)
                await self._close_ctx(cid, ctx)
                ctx = None

                if not success_res:
                    self._set_message(cid, "登录会话已保存，但暂未识别到余量字段（该运营商为实验性适配，抓包样本已保存供后续校准）。可先点「刷新」观察，或把 data/sample_json_card" + cid + ".json 交给助手校准。")
                    log(f"卡 {cid} 手动确认登录，已保存快照但未解析到余量（{provider.name}）")
                    return

                # 自动做一次“关窗重开注入快照”自测，验证免登录刷新是否有效
                self._set_message(cid, "登录成功！正在后台自动验证一次「关窗重开刷新」是否免登录…")
                try:
                    ok, tip2 = await asyncio.wait_for(self._do_refresh_inner(cid), timeout=75)
                except asyncio.TimeoutError:
                    ok, tip2 = False, "重开自测超时已终止"
                if ok:
                    if provider.experimental:
                        self._set_message(cid, "登录绑定成功！已自动验证免登刷新（⚠️ 该运营商为实验性适配，余量数字请点「明细」或对照官方网厅核对）。")
                    else:
                        self._set_message(cid, "登录绑定成功！已自动验证：以后点「刷新」可直接静默更新，无需重新登录。")
                    log(f"卡 {cid} 登录后快照自测通过")
                else:
                    self._set_message(cid, f"已抓到本次余量，但重开自测未通过（{tip2}）。可再点一次「刷新」观察。")
                    log(f"卡 {cid} 登录后快照自测未通过: {tip2}")

            except Exception as e:
                log(f"卡 {cid} 登录异常: {traceback.format_exc()}")
                self._set_message(cid, f"登录过程出错：{str(e)[:80]}")
                await self._write_diag(cid, "login", "error", provider, card, p0, bag, trace,
                                       f"登录过程异常：{str(e)[:300]}")
                await self._close_ctx(cid, ctx)
            finally:
                self.busy[cid] = None
                self.busy_since.pop(cid, None)
                self._confirm_events.pop(cid, None)

    # ---------- 后台静默刷新 ----------

    async def _do_refresh_inner(self, cid: str) -> tuple[bool, str]:
        """执行一次后台静默刷新（内部不带锁，供 refresh 与 login 自测复用），返回 (是否成功, 原因)"""
        cfg = load_config()
        card = cfg["cards"].get(cid)
        if not card:
            return False, "卡片不存在"
        provider = get_provider(card.get("carrier"))
        expected_num = card.get("number", "")
        target_url = provider.query_url or card.get("query_url") or ""
        ctx = None
        page = None
        bag = []
        trace = {"responses": [], "http_errors": [], "console_errors": []}
        try:
            log(f"卡 {cid} 开始后台刷新（{provider.name}，目标 {target_url}）")
            ctx = await self._launch_ctx(cid, offscreen=True)
            await self._apply_snapshot(cid, ctx)
            self._attach_collector(ctx, bag, provider, trace)
            page = ctx.pages[0] if ctx.pages else await ctx.new_page()
            try:
                await page.goto(target_url, wait_until="domcontentloaded", timeout=35000)
            except Exception as e:
                log(f"卡 {cid} 刷新导航异常: {e}")
            await self._ensure_storage_on_pages(cid, ctx)

            deadline = time.time() + 30
            wrong_msg = None
            scan_round = 0
            while time.time() < deadline:
                await asyncio.sleep(2.0)
                scan_round += 1
                if scan_round % 3 == 0:
                    await self._ensure_storage_on_pages(cid, ctx)
                res = await self._scan_result(cid, ctx, bag, provider)
                if res and res.get("wrong_number"):
                    actual = res.get("actual_number", "") or ""
                    wrong_msg = f"当前网厅会话对应号码尾号是 {actual[-4:]}，非本卡尾号 {expected_num[-4:]}"
                    break
                if res and res.get("flow_gb") is not None:
                    self._write_success_state(cid, res, extra_status=("待核对" if provider.experimental else "正常"))
                    self._save_sample(cid, bag)
                    log(f"卡 {cid} 刷新成功（{provider.name}）：通用剩余 {res.get('flow_gb')} GB / 定向 {res.get('dir_flow_gb')} GB"
                        f" / 话费 {res.get('balance')} / 通话 {res.get('voice_min')} 分钟")
                    await self._close_ctx(cid, ctx)
                    ctx = None
                    return True, ""

            # 失败原因分类
            reason = wrong_msg
            if not reason:
                try:
                    u = page.url or ""
                    if "login" in u.lower():
                        reason = "登录态未生效（页面停留在登录页）"
                except Exception:
                    pass
            if not reason:
                reason = ("未识别到余量字段（实验性适配待校准，抓包样本已保存）"
                          if provider.experimental else "查询超时或未抓到接口数据")

            self._save_sample(cid, bag)
            await self._write_diag(cid, "refresh", "wrong_number" if wrong_msg else "fail",
                                   provider, card, page, bag, trace, reason)
            self._mark_refresh_error(cid, reason, wrong_msg=bool(wrong_msg))
            log(f"卡 {cid} 后台刷新未成功: {reason}")
            return False, reason
        except asyncio.CancelledError:
            # 外层 75 秒超时被取消：尽量留下诊断记录再退出
            try:
                await asyncio.shield(self._write_diag(
                    cid, "refresh", "timeout", provider, card, page, bag, trace,
                    "查询超过 75 秒被终止（整体超时，可能官网加载缓慢或接口无响应）"))
            except Exception:
                pass
            raise
        except Exception as e:
            reason = f"刷新异常：{str(e)[:80]}"
            log(f"卡 {cid} 刷新异常: {traceback.format_exc()}")
            try:
                await self._write_diag(cid, "refresh", "error", provider, card, page, bag, trace,
                                       f"刷新异常：{str(e)[:300]}")
            except Exception:
                pass
            return False, reason
        finally:
            await self._close_ctx(cid, ctx)

    async def refresh(self, cid: str):
        lock = self._get_lock(cid)
        if lock.locked():
            self._set_message(cid, "该卡正在查询或登录中，请稍候")
            return
        async with lock:
            self.busy[cid] = "refresh"
            self.busy_since[cid] = time.time()
            self._set_message(cid, "正在后台静默查询（约 15~30 秒，不弹窗）…")
            try:
                ok, reason = await asyncio.wait_for(self._do_refresh_inner(cid), timeout=75)
            except asyncio.TimeoutError:
                ok, reason = False, "查询超过 75 秒未完成（已自动终止本次查询）"
                self._mark_refresh_error(cid, reason)
            except Exception as e:
                ok, reason = False, f"刷新异常：{str(e)[:60]}"
                self._mark_refresh_error(cid, reason)
            if ok:
                self._set_message(cid, "刷新完成，数据为运营商最新查询结果。")
            else:
                if "登录" in reason or "尾号" in reason:
                    self._set_message(cid, f"本次免登录查询未生效（{reason}）。请点「登录 / 重登」重新绑定一次。")
                else:
                    self._set_message(cid, f"本次查询未完成（{reason}），可再点一次「刷新」。")
            self.busy[cid] = None
            self.busy_since.pop(cid, None)

    async def refresh_all(self):
        """串行刷新所有已配置的卡，避免同时启动多个重型浏览器争抢资源"""
        ids = list(load_config()["cards"].keys())
        if not ids:
            self._set_message("all", "还没有卡片，无法刷新。")
            return
        self.batch = {"started_at": time.time(), "total": len(ids), "done": 0, "kind": "all"}
        try:
            for cid in ids:
                try:
                    await self.refresh(cid)
                except Exception as e:
                    log(f"卡 {cid} 批量刷新异常（已跳过，继续下一张）: {e}")
                self.batch["done"] = int(self.batch.get("done", 0)) + 1
            self._set_message("all", f"全部 {len(ids)} 张卡后台查询已完成一轮，详见各卡片更新时间与状态。")
        finally:
            self.batch = None

    def shutdown(self):
        try:
            for cid in list(self.active_contexts.keys()):
                ctx = self.active_contexts[cid]
                fut = asyncio.run_coroutine_threadsafe(ctx.close(), self.loop)
                try:
                    fut.result(timeout=5)
                except Exception:
                    pass
            if self._pw:
                fut = asyncio.run_coroutine_threadsafe(self._pw.stop(), self.loop)
                try:
                    fut.result(timeout=5)
                except Exception:
                    pass
        except Exception:
            pass
        try:
            self.loop.call_soon_threadsafe(self.loop.stop)
        except Exception:
            pass