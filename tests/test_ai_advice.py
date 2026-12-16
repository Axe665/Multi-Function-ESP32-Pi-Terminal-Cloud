"""L1-out 单条建议（方案 §4.3-3 / §4.5）：生成、校验与降级。

不发真请求：Ollama 用 mock 替换，store 的审计/标签用 no-op，
这样测试不依赖 Postgres，也不依赖模型是否已经加载。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("CLOUD_DATA_DIR", tempfile.mkdtemp(prefix="cloud-ai-advice-"))

from cloud import ai, api, config  # noqa: E402

PAYLOAD = {
    "schema": "orpi.model.request.v1",
    "request_id": "0e3a8c1c-9d1f-4f1a-9b7e-2c3d4e5f6a7b",
    "task": "trend_advice",
    "data_class": "L1-out",
    "metrics": [{
        "metric": "measurement.blood_pressure.systolic",
        "window_ms": 300000, "n": 42, "mean": 132.4, "slope": 1.2, "z": 1.8,
    }],
    "locale": "zh-CN",
    "max_tokens": 256,
}


def _reply(items):
    """构造一个假的 httpx 响应对象。"""
    response = mock.Mock()
    response.raise_for_status.return_value = None
    response.json.return_value = {"response": json.dumps({"items": items}, ensure_ascii=False)}
    client = mock.Mock()
    client.__enter__ = mock.Mock(return_value=client)
    client.__exit__ = mock.Mock(return_value=False)
    client.post.return_value = response
    return client


class AdviceRiskTest(unittest.TestCase):
    def test_thresholds(self):
        self.assertEqual(ai.advice_risk(0.1, 0.3), "info")
        self.assertEqual(ai.advice_risk(0.2, -1.6), "watch")
        self.assertEqual(ai.advice_risk(1.4, 0.2), "watch")
        self.assertEqual(ai.advice_risk(0.2, 2.6), "alert")


class ValidateTest(unittest.TestCase):
    def setUp(self):
        self.src = {"metric": "measurement.blood_pressure.systolic",
                    "n": 42, "mean": 132.4, "slope": 1.2, "z": 1.8,
                    "window_ms": 300000}

    def test_accepts_grounded_text(self):
        ok, why = ai._advice_ok({"text": "收缩压这阵子缓慢上升，记得复测"}, self.src)
        self.assertTrue(ok, why)

    def test_rejects_too_long(self):
        ok, why = ai._advice_ok({"text": "收" * 41}, self.src)
        self.assertFalse(ok)
        self.assertEqual(why, "too_long")

    def test_rejects_banned_word(self):
        ok, why = ai._advice_ok({"text": "建议就医诊断是否高血压病"}, self.src)
        self.assertFalse(ok)
        self.assertTrue(why.startswith("banned:"))

    def test_rejects_invented_number(self):
        # 历史缺陷：270M 反复引用输入里没有的数字
        ok, why = ai._advice_ok({"text": "收缩压 148 偏高"}, self.src)
        self.assertFalse(ok)
        self.assertTrue(why.startswith("number:"))

    def test_accepts_number_from_input(self):
        ok, why = ai._advice_ok({"text": "收缩压均值 132.4，比平时高一点"}, self.src)
        self.assertTrue(ok, why)

    def test_rejects_chinese_numeral(self):
        # 模型有时把 150.4 写成「一百五十点四」，正则匹配不到数字，
        # 「数字必须在输入里」这条检查会被绕过（实测发生过）。
        ok, why = ai._advice_ok({"text": "收缩压一百五十点四毫米汞柱，建议休息"}, self.src)
        self.assertFalse(ok)
        self.assertTrue(why.startswith("cn_number:"))

    def test_allows_common_yi_phrases(self):
        # 单个「一」是常用副词，不能当成数值拦掉，否则正常文案全废。
        ok, why = ai._advice_ok({"text": "收缩压 132.4 略高，注意休息一下"}, self.src)
        self.assertTrue(ok, why)

    def test_rejects_bogus_unit(self):
        # 历史缺陷：端上模型写出「148.5μgHg」
        ok, why = ai._advice_ok({"text": "收缩压 132.4μg 在正常范围"}, self.src)
        self.assertFalse(ok)
        self.assertTrue(why.startswith("unit:"))


class GenerateTest(unittest.TestCase):
    def setUp(self):
        self.patches = [
            mock.patch.object(ai.store, "metric_labels", return_value=[]),
            mock.patch.object(ai.store, "audit", return_value=None),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def test_generates_item_with_rule_risk(self):
        items = [{"metric": "measurement.blood_pressure.systolic",
                  "text": "收缩压均值 132.4，比平时略高，注意复测", "confidence": 0.7}]
        with mock.patch.object(ai.httpx, "Client", return_value=_reply(items)):
            out = ai.advice(PAYLOAD)
        self.assertIsNotNone(out)
        self.assertEqual(out["source"], "api")
        self.assertEqual(len(out["items"]), 1)
        item = out["items"][0]
        self.assertEqual(item["risk"], "watch")       # z=1.8 → watch，不是模型给的
        self.assertEqual(item["metric"], "measurement.blood_pressure.systolic")
        self.assertLessEqual(len(item["text"]), 40)

    def test_drops_unknown_metric(self):
        items = [{"metric": "measurement.blood_oxygen.spo2",
                  "text": "血氧偏低，注意休息", "confidence": 0.9}]
        with mock.patch.object(ai.httpx, "Client", return_value=_reply(items)):
            self.assertIsNone(ai.advice(PAYLOAD))

    def test_returns_none_when_ollama_unreachable(self):
        client = mock.Mock()
        client.__enter__ = mock.Mock(return_value=client)
        client.__exit__ = mock.Mock(return_value=False)
        client.post.side_effect = ai.httpx.ConnectError("boom")
        with mock.patch.object(ai.httpx, "Client", return_value=client):
            self.assertIsNone(ai.advice(PAYLOAD))

    def test_rejects_empty_metrics(self):
        self.assertIsNone(ai.advice({"metrics": []}))


class RouteTest(unittest.TestCase):
    """路由层：鉴权、原始字段、schema 与降级码。"""

    def setUp(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        # discover 顺序里 tests.test_ai 先跑，它把 CLOUD_AI_MODE 设成了 rules；
        # 这组用例断言的是 local 模式下的分支，固定成 local 并在清理时恢复。
        # EDGE_TOKEN 同理：CI 不带该环境变量，给个测试值让鉴权用例真正跑到；
        # DEMO_OPEN 会被其它测试模块在 import 时改成 True（test_ingest.py 顶层），
        # 那样 edge_guard 会直接放行，鉴权用例就测不到 403 了。
        self._saved = (config.AI_MODE, config.EDGE_TOKEN, config.DEMO_OPEN)
        config.AI_MODE = "local"
        config.EDGE_TOKEN = "test-token"
        config.DEMO_OPEN = False
        self.addCleanup(self._restore)
        app = FastAPI()
        app.include_router(api.router)
        self.client = TestClient(app)
        self.token = config.EDGE_TOKEN

    def _restore(self):
        config.AI_MODE, config.EDGE_TOKEN, config.DEMO_OPEN = self._saved

    def _post(self, body, token=None):
        headers = {"Authorization": f"Bearer {token if token is not None else self.token}"}
        return self.client.post("/api/v1/ai/advice", json=body, headers=headers)

    def test_requires_edge_token(self):
        from cloud import api as api_module  # noqa: F401
        if not self.token:
            self.skipTest("本部署未设置 CLOUD_EDGE_TOKEN")
        # 远端 edge_guard 的语义是 403（未鉴权即禁止），不是 401
        self.assertIn(self._post(PAYLOAD, token="wrong").status_code, (401, 403))

    def test_rejects_raw_fields(self):
        body = json.loads(json.dumps(PAYLOAD))
        body["metrics"][0]["min"] = 90
        with mock.patch.object(api.store, "bump", return_value=None), \
                mock.patch.object(api.store, "audit", return_value=None):
            r = self._post(body)
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.json()["detail"]["code"], "RAW_PAYLOAD_REJECTED")

    def test_rejects_bad_schema(self):
        body = json.loads(json.dumps(PAYLOAD))
        body["request_id"] = "not-a-uuid"
        with mock.patch.object(api.store, "audit", return_value=None):
            r = self._post(body)
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.json()["detail"]["code"], "SCHEMA_INVALID")

    def test_503_when_model_falls_back(self):
        with mock.patch.object(api, "ai") as fake_ai, \
                mock.patch.object(api.store, "audit", return_value=None):
            fake_ai.advice.return_value = None
            r = self._post(PAYLOAD)
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json()["detail"]["code"], "ADVICE_UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()
