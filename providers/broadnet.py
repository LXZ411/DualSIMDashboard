# -*- coding: utf-8 -*-
"""中国广电（10099.com.cn）——实验性适配：官网入口/登录/抓包已接入，字段解析待真机账号校准。"""
from .base import CarrierProvider
from .generic import generic_parse_bag

DOMAINS = ("10099.com.cn",)


class BroadnetProvider(CarrierProvider):
    id = "broadnet"
    name = "中国广电"
    short = "广电"
    color = "#f59e0b"
    hall_url = "https://www.10099.com.cn/index.html#/"
    login_url = "https://www.10099.com.cn/login.html"
    query_url = "https://www.10099.com.cn/index.html#/"
    experimental = True
    login_tip = "中国广电网上营业厅：登录页为短信验证码登录 + 图形验证码，请用本卡收验证码登录；登录后可在「个人中心/服务-查询」查看余量。"

    def match_response(self, url: str, resource_type: str = "xhr") -> bool:
        return resource_type in ("xhr", "fetch") and any(d in (url or "") for d in DOMAINS)

    def parse(self, bag: list, expected_number: str = ""):
        return generic_parse_bag(bag, expected_number)