# -*- coding: utf-8 -*-
"""中国移动（10086.cn）——实验性适配：官网入口/登录/抓包已接入，字段解析待真机账号校准。"""
from .base import CarrierProvider
from .generic import generic_parse_bag

DOMAINS = ("10086.cn",)


class MobileProvider(CarrierProvider):
    id = "mobile"
    name = "中国移动"
    short = "移动"
    color = "#22c55e"
    hall_url = "https://www.10086.cn/"
    # 余量查询入口，未登录会自动跳到 login.10086.cn 登录页
    login_url = "https://shop.10086.cn/i/?f=packremainqry"
    query_url = "https://shop.10086.cn/i/?f=packremainqry"
    experimental = True
    login_tip = "中国移动网上营业厅：打开后按官方页面提示登录（当前 PC 登录页提供中国移动客户端扫码登录；若页面没有短信登录入口，请用官方 App 扫码，或改用其他官方入口）。"

    def match_response(self, url: str, resource_type: str = "xhr") -> bool:
        return resource_type in ("xhr", "fetch") and any(d in (url or "") for d in DOMAINS)

    def parse(self, bag: list, expected_number: str = ""):
        return generic_parse_bag(bag, expected_number)