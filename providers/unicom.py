# -*- coding: utf-8 -*-
"""中国联通（10010.com）——实验性适配：官网入口/登录/抓包已接入，字段解析待真机账号校准。"""
from .base import CarrierProvider
from .generic import generic_parse_bag

DOMAINS = ("10010.com",)


class UnicomProvider(CarrierProvider):
    id = "unicom"
    name = "中国联通"
    short = "联通"
    color = "#ef4444"
    hall_url = "https://iservice.10010.com/e5/"
    # 联通统一认证登录页，登录成功后跳回网上营业厅首页（首页带「我的余量」组件）
    login_url = "https://uac.10010.com/portal/mallLogin.jsp?redirectURL=https%3A%2F%2Fiservice.10010.com%2Fe5%2F"
    query_url = "https://iservice.10010.com/e5/"
    experimental = True
    login_tip = "中国联通网上营业厅：登录页支持密码登录/随机密码登录（随机密码会发短信），有拼图安全验证，请按页面提示完成。"

    def match_response(self, url: str, resource_type: str = "xhr") -> bool:
        return resource_type in ("xhr", "fetch") and any(d in (url or "") for d in DOMAINS)

    def parse(self, bag: list, expected_number: str = ""):
        return generic_parse_bag(bag, expected_number)