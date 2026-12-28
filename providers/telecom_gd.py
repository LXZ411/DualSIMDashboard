# -*- coding: utf-8 -*-
"""中国电信（广东网上营业厅 gd.189.cn）——已实测通过的正式适配。"""
import re

from .base import CarrierProvider

DOMAIN_MARK = "gd.189.cn/J/"
QUERY_URL = "https://gd.189.cn/TS/cx/llcx.htm"


def fmt_expire(raw: str):
    if not raw or len(raw) < 8 or not raw[:8].isdigit():
        return None
    return f"{raw[0:4]}-{raw[4:6]}-{raw[6:8]}"


def find_flow_and_num_payloads(obj, out: dict):
    if isinstance(obj, dict):
        if "currNum" in obj:
            out["curr_num"] = obj.get("currNum")
            out["curr_num_code"] = obj.get("code")
            out["curr_num_msg"] = obj.get("msg")
        r01 = obj.get("r01")
        if isinstance(r01, list) and r01 and isinstance(r01[0], dict) and "r0102" in r01[0]:
            sample_pkgs = r01[0].get("r0102") or []
            if sample_pkgs and "r010205" in sample_pkgs[0]:
                out["flow_r"] = obj
        for v in obj.values():
            find_flow_and_num_payloads(v, out)
    elif isinstance(obj, list):
        for it in obj:
            find_flow_and_num_payloads(it, out)


def parse_telecom_json_bag(bag: list, expected_number: str = ""):
    found = {}
    for item in bag:
        find_flow_and_num_payloads(item, found)
    r = found.get("flow_r")
    cn = found.get("curr_num")
    if cn and expected_number and cn != expected_number:
        return {"wrong_number": True, "actual_number": cn}
    if not r:
        return None

    general_rem_mb = 0.0
    general_total_mb = 0.0
    dir_rem_mb = 0.0
    dir_total_mb = 0.0
    voice_min = None
    pkgs_detail = []

    for grp in (r.get("r01") or []):
        gtype = str(grp.get("r0101", ""))
        pkgs = grp.get("r0102") or []
        for p in pkgs:
            name = str(p.get("r010201", ""))
            is_dead = str(p.get("r010232", "0")) == "1"
            try:
                total_mb = float(str(p.get("r010205", "0")).replace(",", "") or 0)
            except ValueError:
                total_mb = 0.0
            try:
                rem_mb = float(str(p.get("r010207", "0")).replace(",", "") or 0)
            except ValueError:
                rem_mb = 0.0
            exp = fmt_expire(str(p.get("r010229", "")))

            if gtype == "3" or ("语音" in name and "流量" not in name):
                if voice_min is None and not is_dead:
                    voice_min = int(rem_mb)
                continue
            if gtype != "1" and "流量" not in name:
                continue
            if is_dead:
                continue

            is_dir = str(p.get("r010223", "0")) == "1" or ("定向流量" in name and "通用" not in name)
            t_gb = round(total_mb / 1024.0, 2)
            r_gb = round(rem_mb / 1024.0, 2)
            if is_dir:
                dir_total_mb += total_mb
                dir_rem_mb += rem_mb
            else:
                general_total_mb += total_mb
                general_rem_mb += rem_mb
            pkgs_detail.append({
                "name": name, "is_dir": is_dir,
                "total_gb": t_gb, "remain_gb": r_gb, "expire": exp,
            })

    general_pkgs = [p for p in pkgs_detail if not p["is_dir"]]
    if not general_pkgs:
        return None
    return {
        "flow_gb": round(general_rem_mb / 1024.0, 2),
        "total_gb": round(general_total_mb / 1024.0, 2),
        "used_gb": round(max(0.0, (general_total_mb - general_rem_mb) / 1024.0), 2),
        "dir_flow_gb": round(dir_rem_mb / 1024.0, 2),
        "dir_total_gb": round(dir_total_mb / 1024.0, 2),
        "voice_min": voice_min,
        "packages": pkgs_detail,
        "curr_num": cn,
    }


def parse_balance_from_text(text: str):
    bm = re.search(r"(?:账户|话费|可用)?(?:话费)?余额\s*[：:]?\s*[¥￥]?\s*([\d,.]+)\s*元", text or "")
    if bm:
        try:
            return round(float(bm.group(1).replace(",", "")), 2)
        except ValueError:
            return None
    return None


class TelecomGdProvider(CarrierProvider):
    id = "telecom_gd"
    name = "中国电信（广东）"
    short = "电信"
    color = "#4b8bf5"
    hall_url = QUERY_URL
    login_url = QUERY_URL
    query_url = QUERY_URL
    experimental = False
    login_tip = "广东电信网上营业厅：打开后若提示登录，用本卡短信验证码登录；若自动带出别的号码，请点页面退出/切换账号后手动输入本卡号。"

    def match_response(self, url: str, resource_type: str = "xhr") -> bool:
        return DOMAIN_MARK in (url or "") and resource_type in ("xhr", "fetch")

    def parse(self, bag: list, expected_number: str = ""):
        return parse_telecom_json_bag(bag, expected_number)