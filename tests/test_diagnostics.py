# -*- coding: utf-8 -*-
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import diagnostics


class DiagnosticsTest(unittest.TestCase):
    def test_mask_phone(self):
        self.assertEqual(diagnostics.mask_phone("联系 13812345678 处理"), "联系 138****5678 处理")
        self.assertEqual(diagnostics.mask_phone("订单号 2026122812345678"), "订单号 2026122812345678")

    def test_redact_text(self):
        text = "手机号 13812345678 token=abc123; JSESSIONID: xyz"
        out = diagnostics.redact_text(text)
        self.assertIn("138****5678", out)
        self.assertNotIn("13812345678", out)
        self.assertNotIn("abc123", out)
        self.assertNotIn("xyz", out)

    def test_sanitize_nested(self):
        obj = {
            "phone": "13812345678",
            "cookie": "sid=123",
            "nested": {"token": "secret", "list": [{"address": "某地址", "flow_gb": 1.2}]},
            "json_preview": json.dumps({"userName": "张三", "phone": "13900001111", "flow": 2}),
            "plain": "联系 13900001111",
        }
        out = diagnostics.sanitize(obj)
        self.assertEqual(out["cookie"], "***")
        self.assertEqual(out["nested"]["token"], "***")
        self.assertEqual(out["nested"]["list"][0]["address"], "***")
        self.assertEqual(out["nested"]["list"][0]["flow_gb"], 1.2)
        self.assertEqual(out["phone"], "138****5678")
        self.assertIn("139****1111", out["json_preview"])
        self.assertNotIn("张三", out["json_preview"])
        self.assertNotIn("13900001111", out["plain"])

    def test_export_bundle_screenshot_privacy(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            data = root / "data"
            diag = data / "diagnostics"
            diag.mkdir(parents=True)
            bundles = root / "bundles"
            bundles.mkdir()
            (data / "app.log").write_text("手机号 13812345678 token=abc", encoding="utf-8")
            (data / "config.json").write_text(json.dumps({"cards": {"1": {"number": "13812345678"}}}), encoding="utf-8")
            (data / "sample_json_card1.json").write_text(json.dumps({"currNum": "13812345678", "token": "xyz"}), encoding="utf-8")
            (data / "session_snapshot_1.json").write_text("{}", encoding="utf-8")
            (diag / "refresh_card1_20261228.json").write_text(json.dumps({"reason": "test", "cookie": "sid"}), encoding="utf-8")
            (diag / "refresh_card1_20261228.png").write_bytes(b"\x89PNG\r\n\x1a\nFAKE")

            with mock.patch.object(diagnostics, "DIAG_DIR", diag), mock.patch.object(diagnostics, "BUNDLE_DIR", bundles):
                # 默认导出：不能包含截图
                p1 = diagnostics.export_bundle(base_dir=root, data_dir=data)
                with zipfile.ZipFile(p1) as z:
                    names1 = set(z.namelist())
                    self.assertIn("app.log", names1)
                    self.assertIn("diagnostics/refresh_card1_20261228.json", names1)
                    self.assertFalse(any(n.endswith(".png") for n in names1))
                    self.assertFalse(any("session_snapshot" in n for n in names1))
                    log_text = z.read("app.log").decode("utf-8")
                    self.assertIn("138****5678", log_text)
                    self.assertNotIn("abc", log_text)
                    readme = z.read("README.txt").decode("utf-8")
                    self.assertIn("不含页面截图", readme)

                # 显式勾选后才包含截图，且文件名带标记
                p2 = diagnostics.export_bundle(base_dir=root, data_dir=data, include_screenshots=True)
                self.assertIn("含截图", p2.name)
                with zipfile.ZipFile(p2) as z:
                    names2 = set(z.namelist())
                    self.assertIn("diagnostics/refresh_card1_20261228.png", names2)
                    self.assertFalse(any("session_snapshot" in n for n in names2))


if __name__ == "__main__":
    unittest.main()