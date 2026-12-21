"""云侧 PII 脱敏边界回归：身份证优先、中文邻接、干净文本零误杀。"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cloud import ai  # noqa: E402

# (id, raw, expected)；正例必须完整替换且不残留前缀/尾码
POSITIVE_CASES: list[tuple[str, str, str]] = [
    ("id_tail_digits", "证件 110101199003071234 待核", "证件 [证件号] 待核"),
    ("id_tail_upper_x", "证件 11010119900307123X 待核", "证件 [证件号] 待核"),
    ("id_tail_lower_x", "档案编号 31011519750620441x 今日测量完成。", "档案编号 [证件号] 今日测量完成。"),
    ("id_adjacent_cjk", "身份证11010119900307123X已登记", "身份证[证件号]已登记"),
    ("phone_ascii_context", "Alert: notify caregiver at 15987654321 if humidity stays high.",
     "Alert: notify caregiver at [手机号] if humidity stays high."),
    ("phone_adjacent_cjk", "紧急联系人电话18600001111，建议开窗通风。",
     "紧急联系人电话[手机号]，建议开窗通风。"),
    ("serial_adjacent_cjk", "绑定序列号SN-ORPI-2026A1电量", "绑定[设备号]电量"),
    ("serial_chinese_label", "设备序列号：ESP32S3-8899 电量偏低，请充电。",
     "设备[设备号] 电量偏低，请充电。"),
    ("serial_sn_colon", "传感器 SN:ORPI-2026A1 读数平稳。", "传感器 [设备号] 读数平稳。"),
    ("serial_snr", "Check module SNR:ABC987654 calibration offset.",
     "Check module [设备号] calibration offset."),
    ("device_mt_adjacent_cjk", "终端mt-3b-01光照偏低", "终端[设备号]光照偏低"),
    ("device_mt_upper_adjacent_cjk", "节点MT-99X-02过去一小时遮挡增多。", "节点[设备号]过去一小时遮挡增多。"),
    ("mixed_all_pii", "证件 11010119900307123X，手机 13812345678，邮箱 ops@example.com，"
     "序列号SN-ORPI-2026A1，请核对。",
     "证件 [证件号]，手机 [手机号]，邮箱 [邮箱]，[设备号]，请核对。"),
]

# 负例：干净遥测/业务文本，必须原样返回
NEGATIVE_CASES: list[tuple[str, str, str]] = [
    ("timestamp_ms_13", "时间戳 1797200000000 采样正常。", "时间戳 1797200000000 采样正常。"),
    ("sensor_units", "温度 25.3°C，气压 1019.8 hPa，光照 235 lx，湿度 59.7%。",
     "温度 25.3°C，气压 1019.8 hPa，光照 235 lx，湿度 59.7%。"),
    ("firmware_version", "固件版本 2.1.2，状态 online，电量 88%。",
     "固件版本 2.1.2，状态 online，电量 88%。"),
    ("numeric_counter", "计数增量 235 次，速率 12 次/min，编号 3。",
     "计数增量 235 次，速率 12 次/min，编号 3。"),
    ("timestamp_pair", "时间戳 1797200000000，下次采样 1800000000000 ms。",
     "时间戳 1797200000000，下次采样 1800000000000 ms。"),
    ("order_number_18", "订单号 123456789012345678 已生成。", "订单号 123456789012345678 已生成。"),
]

# 结构化报告：验证 headline/narrative/findings/actions 全路径脱敏，且不改原对象
STRUCTURED_REPORT = {
    "headline": "北京市朝阳区节点 11010119900307123X 周报",
    "narrative": "张先生手机号 13812345678，证件 11010119900307123X，序列号SN-ORPI-2026A1。",
    "findings": [
        {"label": "orpi-edge-01 湿度", "detail": "上海市浦东新区李女士设备均值 59.7%", "risk": "watch"}
    ],
    "actions": ["联系 15987654321 核查 mt-3b-01 传感器"],
}
STRUCTURED_LEAK_TOKENS = (
    "110101", "123X", "13812345678", "15987654321", "张先生", "李女士",
    "北京市", "朝阳区", "上海市", "浦东新区", "SN-ORPI-2026A1", "mt-3b-01", "orpi-edge-01",
)


class PiiScrubTest(unittest.TestCase):
    def test_positive_cases_fully_redact(self):
        for name, raw, expected in POSITIVE_CASES:
            with self.subTest(case=name):
                self.assertEqual(ai.scrub(raw), expected)

    def test_negative_cases_are_untouched(self):
        for name, raw, expected in NEGATIVE_CASES:
            with self.subTest(case=name):
                self.assertEqual(ai.scrub(raw), expected)

    def test_scrub_content_covers_all_fields_without_mutating_source(self):
        source = json.loads(json.dumps(STRUCTURED_REPORT, ensure_ascii=False))
        out = ai.scrub_content(source)
        serialized = json.dumps(out, ensure_ascii=False)
        for tok in STRUCTURED_LEAK_TOKENS:
            with self.subTest(token=tok):
                self.assertNotIn(tok, serialized)
        self.assertEqual(out["narrative"], "[姓名]手机号 [手机号]，证件 [证件号]，[设备号]。")
        self.assertEqual(out["findings"][0]["detail"], "[地名][地名][姓名]设备均值 59.7%")
        self.assertEqual(source, STRUCTURED_REPORT)
