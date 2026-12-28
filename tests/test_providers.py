# -*- coding: utf-8 -*-
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from providers import get_provider, list_providers, provider_ids
from providers.telecom_gd import fmt_expire, parse_telecom_json_bag
from providers.generic import (
    generic_parse_bag, generic_parse_text, find_phones_in_bag, to_gb,
)


class ProvidersTest(unittest.TestCase):
    def test_registry_metadata(self):
        self.assertEqual(provider_ids(), ["telecom_gd", "mobile", "unicom", "broadnet"])
        metas = {m["id"]: m for m in list_providers()}
        self.assertFalse(metas["telecom_gd"]["experimental"])
        for pid in ("mobile", "unicom", "broadnet"):
            self.assertTrue(metas[pid]["experimental"])
        self.assertEqual(get_provider("unknown").id, "telecom_gd")

    def test_fmt_expire(self):
        self.assertEqual(fmt_expire("20260101"), "2026-01-01")
        self.assertIsNone(fmt_expire(""))
        self.assertIsNone(fmt_expire("abc"))

    def test_telecom_parse_bag(self):
        bag = [{
            "currNum": "13800138000",
            "r01": [
                {
                    "r0101": "1",
                    "r0102": [
                        {"r010201": "国内通用流量", "r010223": "0", "r010205": "10240",
                         "r010207": "5120", "r010229": "20260101", "r010232": "0"},
                        {"r010201": "定向流量", "r010223": "1", "r010205": "30720",
                         "r010207": "20480", "r010229": "", "r010232": "0"},
                        {"r010201": "过期通用流量", "r010223": "0", "r010205": "1024",
                         "r010207": "1024", "r010229": "", "r010232": "1"},
                    ],
                },
                {
                    "r0101": "3",
                    "r0102": [
                        {"r010201": "国内语音", "r010205": "500", "r010207": "300", "r010232": "0"},
                    ],
                },
            ],
        }]
        res = parse_telecom_json_bag(bag, expected_number="13800138000")
        self.assertIsNotNone(res)
        self.assertNotIn("wrong_number", res)
        self.assertEqual(res["flow_gb"], 5.0)
        self.assertEqual(res["total_gb"], 10.0)
        self.assertEqual(res["used_gb"], 5.0)
        self.assertEqual(res["dir_flow_gb"], 20.0)
        self.assertEqual(res["dir_total_gb"], 30.0)
        self.assertEqual(res["voice_min"], 300)
        # 过期包不应出现在明细里
        self.assertEqual(len(res["packages"]), 2)
        self.assertTrue(any(p["expire"] == "2026-01-01" for p in res["packages"]))

    def test_telecom_wrong_number(self):
        bag = [{"currNum": "13800138000"}]
        res = parse_telecom_json_bag(bag, expected_number="13900139000")
        self.assertEqual(res, {"wrong_number": True, "actual_number": "13800138000"})

    def test_generic_parse_text(self):
        text = "国内通用流量 剩余：12.5GB 话费余额：56.78元 剩余通话 120 分钟"
        res = generic_parse_text(text, expected_number="13800138000")
        self.assertIsNotNone(res)
        self.assertEqual(res["flow_gb"], 12.5)
        self.assertEqual(res["balance"], 56.78)
        self.assertEqual(res["voice_min"], 120)

    def test_generic_wrong_masked_number(self):
        text = "当前号码 139****0000 国内通用流量 剩余：12.5GB"
        res = generic_parse_text(text, expected_number="13800138000")
        self.assertTrue(res and res.get("wrong_number"))
        self.assertEqual(res["actual_number"], "1390000")

    def test_generic_parse_bag_and_helpers(self):
        self.assertEqual(to_gb("1024", "MB"), 1.0)
        self.assertEqual(to_gb("1.5", "GB"), 1.5)
        bag = [{"userInfo": {"phone": "13800138000"}, "data": {"remainFlow": "3.5GB"}}]
        self.assertEqual(find_phones_in_bag(bag), {"13800138000"})
        res = generic_parse_bag(bag, expected_number="13800138000")
        self.assertIsNotNone(res)
        self.assertEqual(res["flow_gb"], 3.5)
        wrong = generic_parse_bag(bag, expected_number="13900139000")
        self.assertTrue(wrong and wrong.get("wrong_number"))


if __name__ == "__main__":
    unittest.main()