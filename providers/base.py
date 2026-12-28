# -*- coding: utf-8 -*-
"""运营商适配层公共基类。

每个运营商实现一个 CarrierProvider 子类：
- 元数据：id / name / short / color / hall_url / login_url / query_url / experimental
- match_response(url, resource_type)：判断某条网络响应是否属于本运营商的业务接口
- parse(bag, expected_number)：从收集到的 JSON 响应列表中解析余量
  - 返回 None：未识别到有效余量
  - 返回 {"wrong_number": True, "actual_number": "..."}：检测到串号
  - 返回 dict：包含 flow_gb / total_gb / used_gb / dir_flow_gb / dir_total_gb / voice_min / balance / packages 等
"""


class CarrierProvider:
    id = "base"
    name = "未知运营商"
    short = "未知"
    color = "#9ca3af"
    hall_url = ""
    login_url = ""
    query_url = ""
    # experimental=True 表示：入口与抓包已接入，但余量字段解析尚未用真实账号校准，界面会标「实验性」
    experimental = False
    login_tip = ""

    def match_response(self, url: str, resource_type: str = "xhr") -> bool:
        return False

    def parse(self, bag: list, expected_number: str = ""):
        return None

    def meta(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "short": self.short,
            "color": self.color,
            "hall_url": self.hall_url,
            "login_url": self.login_url,
            "query_url": self.query_url,
            "experimental": self.experimental,
            "login_tip": self.login_tip,
        }