# -*- coding: utf-8 -*-
"""通用解析辅助：号码嗅探（防串号） + 通用 JSON / 页面文本余量嗅探。

⚠️ 重要定位：本模块只服务于「实验性适配」的运营商（移动 / 联通 / 广电）。
它们的官方网厅接口字段尚未用真实账号校准，这里的嗅探规则是保守兜底：
- 只认「通用流量」口径，凡是无法确认的字段一律不猜；
- 解析成功的结果在状态里标记为「待核对」，界面显示「实验性」；
- 解析失败不覆盖旧数据，抓包样本落盘到 data/sample_json_cardX.json 供后续校准。
"""
import re

PHONE11_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
MASKED_PHONE_RE = re.compile(r"(?<!\d)(\d{3})\*{4}(\d{4})(?!\d)")
NUMBER_KEY_RE = re.compile(
    r"(?i)(phone|mobile|msisdn|serv_?num|user_?num|acct_?num|cust_?num|currnum|tel|号码|手机)"
)

UNIT_FACTOR = {"TB": 1024.0, "T": 1024.0, "GB": 1.0, "G": 1.0, "MB": 1 / 1024.0, "M": 1 / 1024.0, "KB": 1 / 1048576.0}


def iter_nodes(obj):
    """深度遍历所有 dict / list 节点"""
    yield obj
    if isinstance(obj, dict):
        for v in obj.values():
            yield from iter_nodes(v)
    elif isinstance(obj, list):
        for x in obj:
            yield from iter_nodes(x)


def find_phones_in_bag(bag) -> set:
    """从抓到的 JSON 里找「本机号码」候选（只认键名像号码的 11 位数字）"""
    nums = set()
    for node in iter_nodes(bag):
        if not isinstance(node, dict):
            continue
        for k, v in node.items():
            if isinstance(v, (str, int)) and NUMBER_KEY_RE.search(str(k)):
                s = str(v).strip()
                if PHONE11_RE.fullmatch(s):
                    nums.add(s)
    return nums


def to_gb(value, unit: str) -> float:
    try:
        v = float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return 0.0
    return round(v * UNIT_FACTOR.get((unit or "GB").upper(), 1.0), 2)


# ---------------- 通用 JSON 嗅探（保守） ----------------

_REMAIN_FLOW_KEY_RE = re.compile(
    r"(?i)^(remain|left|surplus|can_?use|usable|avail(able)?|rest|balance|sy)[_\-]?"
    r"(flow|traffic|data|gprs|ll|liuliang|net)"
    r"|^(flow|traffic|data|ll|liuliang)[_\-]?(remain|left|surplus|balance|sy)$"
)
_DIR_FLOW_HINT_RE = re.compile(r"(定向|专属|定向流量|dir|exclusive|special)", re.I)
_GENERAL_HINT_RE = re.compile(r"(通用|国内通用|general|common|nation)", re.I)


def _num(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        m = re.search(r"[-+]?\d+(?:\.\d+)?", v.replace(",", ""))
        if m:
            try:
                return float(m.group(0))
            except ValueError:
                return None
    return None


def _detect_unit(d: dict, value_key: str, unit_hint=None) -> str:
    """在 dict 内找单位线索：优先 value 自带单位，其次同字典里的 unit 字段/文件名"""
    v = d.get(value_key)
    if isinstance(v, str):
        m = re.search(r"(TB|GB|MB|KB|G|M|B)\b", v, re.I)
        if m:
            return m.group(1).upper()
    if unit_hint:
        return str(unit_hint).upper()
    for k, val in d.items():
        kl = str(k).lower()
        if "unit" in kl or "dw" in kl:
            sv = str(val).upper()
            for u in ("TB", "GB", "MB", "KB"):
                if u in sv:
                    return u
    return "MB"  # 运营商接口余量常用 MB 为单位


def _try_parse_flow_dict(d: dict):
    """尝试从单个 dict 解析「通用流量剩余」；保守：只认键名明确含 remain/left/surplus + flow 的数值字段"""
    if not isinstance(d, dict):
        return None
    # 整个 dict 的文本上下文（名称、类型）
    ctx_text = " ".join(str(v) for k, v in d.items() if isinstance(v, str) and len(str(v)) < 60)
    if _DIR_FLOW_HINT_RE.search(ctx_text):
        return None  # 定向流量不纳入主数字

    candidates = []
    for k, v in d.items():
        if _REMAIN_FLOW_KEY_RE.match(str(k)):
            n = _num(v)
            if n is not None:
                candidates.append((k, n))
    if not candidates:
        return None
    unit_hint = None
    for k, val in d.items():
        kl = str(k).lower()
        if "unit" in kl or "dw" in kl:
            unit_hint = str(val)
    # 若同一 dict 有总量 + 剩余，则直接采用剩余字段
    k0, n0 = candidates[0]
    unit = _detect_unit(d, k0, unit_hint)
    remain_gb = round(n0 * UNIT_FACTOR.get(unit, 1 / 1024.0), 2)
    total_gb = None
    for k, v in d.items():
        if re.search(r"(?i)^(total|all|sum|package_?total|flow_?total)[_\-]?(flow|traffic|data|ll)?$", str(k)):
            tn = _num(v)
            if tn is not None:
                total_gb = round(tn * UNIT_FACTOR.get(unit, 1 / 1024.0), 2)
                break
    used_gb = round(max(0.0, total_gb - remain_gb), 2) if total_gb is not None else None
    return {
        "flow_gb": remain_gb,
        "total_gb": total_gb,
        "used_gb": used_gb,
        "dir_flow_gb": None,
        "dir_total_gb": None,
        "voice_min": None,
        "balance": None,
        "packages": [],
        "_source": "json-heuristic",
    }


def generic_parse_bag(bag, expected_number: str = ""):
    """通用 JSON 嗅探入口，返回格式同 provider.parse"""
    phones = find_phones_in_bag(bag)
    if expected_number and phones and expected_number not in phones:
        return {"wrong_number": True, "actual_number": sorted(phones)[0]}
    for node in iter_nodes(bag):
        if isinstance(node, dict):
            res = _try_parse_flow_dict(node)
            if res:
                res["curr_num"] = expected_number if expected_number in phones else (sorted(phones)[0] if phones else None)
                return res
    return None


# ---------------- 通用页面文本兜底解析 ----------------

def _clean_text(text: str) -> str:
    t = (text or "").replace("\u00a0", " ").replace("\r", " ")
    t = re.sub(r"[ \t]+", " ", t)
    return t


def _extract_flow_matches(t: str):
    """返回 [(match_span_start, remain_gb, total_gb_or_None)]；只认明确带「通用」口径的句子"""
    out = []
    patterns = [
        # 例：国内流量（国内通用流量，除港澳台）共30720.00MB 已用3330.66MB 剩余27389.34MB（移动页面风格）
        (re.compile(r"通用流量[^。；;\n]{0,40}?共\s*([\d,.]+)\s*(TB|GB|MB|KB|G|M)[^。；;\n]{0,40}?剩余\s*([\d,.]+)\s*(TB|GB|MB|KB|G|M)", re.I), "two"),
        # 例：通用流量剩余：123.4GB
        (re.compile(r"通用流量[^。；;\n]{0,30}?剩余\s*[：:]?\s*([\d,.]+)\s*(TB|GB|MB|KB|G|M)", re.I), "one"),
        # 例：剩余国内通用流量 30.97GB
        (re.compile(r"剩余[^。；;\n]{0,10}?通用流量\s*[：:]?\s*([\d,.]+)\s*(TB|GB|MB|KB|G|M)", re.I), "one"),
        # 例：国内通用流量 剩余：xx GB
        (re.compile(r"国内通用流量\s*[：:]?\s*剩余\s*[：:]?\s*([\d,.]+)\s*(TB|GB|MB|KB|G|M)", re.I), "one"),
    ]
    for pat, kind in patterns:
        for m in pat.finditer(t):
            if kind == "two":
                total_gb = to_gb(m.group(1), m.group(2))
                rem_gb = to_gb(m.group(3), m.group(4))
            else:
                rem_gb = to_gb(m.group(1), m.group(2))
                total_gb = None
            out.append((m.start(), rem_gb, total_gb))
    return out


def generic_parse_text(text: str, expected_number: str = ""):
    """从官方网厅渲染后的页面文本里保守提取余量（实验性运营商兜底）"""
    if not text:
        return None
    t = _clean_text(text)

    # 号码校验：页面里出现了掩码/完整号码且与期望不符 → 判串号
    if expected_number:
        masked = [m.group(1) + m.group(2) for m in MASKED_PHONE_RE.finditer(t)]
        fulls = PHONE11_RE.findall(t)
        cands = [f for f in fulls if f != expected_number] + [m for m in masked if m != expected_number[:3] + expected_number[-4:]]
        matched = (expected_number in fulls) or any(m == expected_number[:3] + expected_number[-4:] for m in masked)
        if cands and not matched:
            actual = cands[0]
            return {"wrong_number": True, "actual_number": actual}

    flow_matches = _extract_flow_matches(t)
    if not flow_matches:
        return None
    # 多个命中取「剩余最大」的保守策略？不：取第一个（页面通常主套餐口径在最前）。这里把最大剩余当作主口径更符合“通用流量剩余”总和语义，但仍只认带通用字样。
    best = max(flow_matches, key=lambda x: x[1])

    res = {
        "flow_gb": round(best[1], 2),
        "total_gb": round(best[2], 2) if best[2] is not None else None,
        "used_gb": round(max(0.0, best[2] - best[1]), 2) if best[2] is not None else None,
        "dir_flow_gb": None,
        "dir_total_gb": None,
        "voice_min": None,
        "balance": None,
        "packages": [],
        "_source": "page-text",
    }
    if res["total_gb"] is None:
        mt = re.search(r"通用(?:流量)?(?:总量|共)\s*[：:]?\s*([\d,.]+)\s*(TB|GB|MB|KB|G|M)", t, re.I)
        if mt:
            res["total_gb"] = to_gb(mt.group(1), mt.group(2))
            res["used_gb"] = round(max(0.0, res["total_gb"] - res["flow_gb"]), 2)

    mb = re.search(r"(?:话费|账户|可用)?余额\s*[：:]?\s*[¥￥]?\s*([\d,]+(?:\.\d+)?)\s*元", t)
    if mb:
        try:
            res["balance"] = round(float(mb.group(1).replace(",", "")), 2)
        except ValueError:
            pass
    mv = (re.search(r"(?:语音|通话)[^。；;\n]{0,30}?剩余\s*[：:]?\s*(\d+)\s*分钟", t)
          or re.search(r"剩余(?:国内)?(?:语音|通话)(?:时长|分钟|分钟数)?\s*[：:]?\s*(\d+)\s*分钟", t))
    if mv:
        try:
            res["voice_min"] = int(mv.group(1))
        except ValueError:
            pass
    md = re.search(r"定向流量[^。；;\n]{0,30}?剩余\s*[：:]?\s*([\d,.]+)\s*(TB|GB|MB|KB|G|M)", t, re.I)
    if md:
        res["dir_flow_gb"] = to_gb(md.group(1), md.group(2))
    md2 = re.search(r"定向流量[^。；;\n]{0,30}?(?:共|总量)\s*[：:]?\s*([\d,.]+)\s*(TB|GB|MB|KB|G|M)", t, re.I)
    if md2:
        res["dir_total_gb"] = to_gb(md2.group(1), md2.group(2))
    return res


def parse_balance_from_text(text: str):
    m = re.search(r"(?:账户|话费|可用)?余额\s*[：:]?\s*[¥￥]?\s*([\d,.]+)\s*元", text or "")
    if m:
        try:
            return round(float(m.group(1).replace(",", "")), 2)
        except ValueError:
            return None
    return None