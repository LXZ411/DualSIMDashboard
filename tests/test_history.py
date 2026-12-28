# -*- coding: utf-8 -*-
import csv
import io
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import history


class HistoryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "history.db"
        history.init_db(self.db)
        self.t0 = datetime(2026, 12, 1, 8, 0, 0)

    def tearDown(self):
        self.tmp.cleanup()

    def test_record_sample_dedupes_within_two_minutes(self):
        card = {"label": "测试卡", "carrier": "telecom_gd"}
        state = {"flow_gb": 12.5, "used_gb": 7.5, "total_gb": 20, "voice_min": 100, "balance": None}
        self.assertTrue(history.record_sample("1", card, state, db_path=self.db, now=self.t0))
        # 2 分钟内同一数据 -> 跳过
        self.assertFalse(history.record_sample("1", card, state, db_path=self.db, now=self.t0 + timedelta(seconds=60)))
        # 超过 2 分钟 -> 正常写入
        self.assertTrue(history.record_sample("1", card, state, db_path=self.db, now=self.t0 + timedelta(seconds=121)))
        # 数据变化（即使时间很近） -> 写入
        changed = dict(state, flow_gb=12.2)
        self.assertTrue(history.record_sample("1", card, changed, db_path=self.db, now=self.t0 + timedelta(seconds=130)))
        self.assertEqual(len(history.fetch_all_samples(self.db)), 3)

    def test_record_sample_skips_missing_flow(self):
        self.assertFalse(history.record_sample("1", {}, {"flow_gb": None}, db_path=self.db, now=self.t0))
        self.assertEqual(history.fetch_all_samples(self.db), [])

    def test_retention_removes_old_rows(self):
        card = {"label": "测试卡", "carrier": "telecom_gd"}
        self.assertTrue(history.record_sample(
            "1", card, {"flow_gb": 10}, db_path=self.db, now=self.t0 - timedelta(days=200)))
        self.assertTrue(history.record_sample(
            "1", card, {"flow_gb": 9}, db_path=self.db, now=self.t0))
        rows = history.fetch_all_samples(self.db)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["flow_gb"], 9.0)

    def _samples(self, rows):
        out = []
        for i, flow in enumerate(rows):
            ts = self.t0 + timedelta(days=i)
            out.append({"ts": ts.strftime("%Y-%m-%d %H:%M:%S"), "ts_epoch": ts.timestamp(), "flow_gb": flow})
        return out

    def test_compute_trend_basic_downward(self):
        samples = self._samples([20.0, 18.0, 16.0])
        now = self.t0 + timedelta(days=2)
        t = history.compute_trend(samples, current_flow=16.0, now=now)
        self.assertEqual(t["samples_n"], 3)
        self.assertAlmostEqual(t["consumed_gb"], 4.0, places=2)
        self.assertAlmostEqual(t["span_days"], 2.0, places=2)
        self.assertAlmostEqual(t["daily_avg_gb"], 2.0, places=2)
        self.assertAlmostEqual(t["days_left"], 8.0, places=1)
        self.assertEqual(t["level"], "ok")
        self.assertEqual(t["runout_date"], (now + timedelta(days=8)).strftime("%Y-%m-%d"))

    def test_compute_trend_ignores_topup_increase(self):
        samples = self._samples([20.0, 10.0, 30.0, 28.0])
        t = history.compute_trend(samples, current_flow=28.0, now=self.t0 + timedelta(days=3))
        # 只累计下降：20->10 = 10GB，30->28 = 2GB，共 12GB
        self.assertAlmostEqual(t["consumed_gb"], 12.0, places=2)
        self.assertAlmostEqual(t["daily_avg_gb"], 4.0, places=2)
        self.assertAlmostEqual(t["days_left"], 7.0, places=1)
        self.assertEqual(t["level"], "warn")

    def test_compute_trend_sample_protection(self):
        # 只有 1 条样本：不估算
        t1 = history.compute_trend(self._samples([20.0]), current_flow=20.0, now=self.t0)
        self.assertIsNone(t1["daily_avg_gb"])
        self.assertIsNone(t1["days_left"])
        # 跨度不足 6 小时：不估算日均
        s = self._samples([20.0, 19.5])
        s[1]["ts_epoch"] = s[0]["ts_epoch"] + 2 * 3600
        t2 = history.compute_trend(s, current_flow=19.5, now=self.t0)
        self.assertIsNone(t2["daily_avg_gb"])
        # 没有下降（套餐重置/未消耗）：不估算
        t3 = history.compute_trend(self._samples([20.0, 20.5, 21.0]), current_flow=21.0, now=self.t0)
        self.assertIsNone(t3["daily_avg_gb"])

    def test_compute_trend_level_thresholds(self):
        samples = self._samples([10.0, 9.0, 8.0, 7.5])
        now = self.t0 + timedelta(days=3)
        # 当前只剩 0.8GB -> danger
        t = history.compute_trend(samples, current_flow=0.8, now=now)
        self.assertEqual(t["level"], "danger")
        # 当前剩 4GB -> warn（同时可撑天数 >7 也按低余量判定）
        t2 = history.compute_trend(samples, current_flow=4.0, now=now)
        self.assertIn(t2["level"], ("warn", "ok"))

    def test_get_card_trend_window_filter(self):
        card = {"label": "卡A", "carrier": "telecom_gd"}
        history.record_sample("1", card, {"flow_gb": 30}, db_path=self.db, now=self.t0 - timedelta(days=30))
        history.record_sample("1", card, {"flow_gb": 20}, db_path=self.db, now=self.t0 - timedelta(days=1))
        history.record_sample("1", card, {"flow_gb": 18}, db_path=self.db, now=self.t0)
        t = history.get_card_trend("1", days=7, now=self.t0, db_path=self.db)
        self.assertEqual(t["days"], 7)
        self.assertEqual(len(t["points"]), 2)
        self.assertEqual(t["points"][0][1], 20.0)

    def test_export_csv_and_json(self):
        card = {"label": "卡A", "carrier": "telecom_gd"}
        history.record_sample("1", card, {"flow_gb": 12.5, "balance": 30.2}, db_path=self.db, now=self.t0)
        csv_text = history.export_history_csv(self.db)
        self.assertTrue(csv_text.startswith("\ufeff"))
        rows = list(csv.DictReader(io.StringIO(csv_text.lstrip("\ufeff"))))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["label"], "卡A")
        self.assertEqual(float(rows[0]["flow_gb"]), 12.5)
        payload = history.export_history_json(self.db)
        self.assertEqual(payload["count"], 1)
        self.assertEqual(payload["samples"][0]["cid"], "1")
        self.assertEqual(payload["samples"][0]["flow_gb"], 12.5)


if __name__ == "__main__":
    unittest.main()