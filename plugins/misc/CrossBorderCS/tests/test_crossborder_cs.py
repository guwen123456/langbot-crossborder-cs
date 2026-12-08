from __future__ import annotations

import asyncio
import importlib.util
import json
import sys
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock

PLUGIN_ROOT = Path(__file__).resolve().parents[1]


def _ensure_sdk_stubs() -> None:
    """在未安装完整运行时依赖的纯 Python 环境中注入轻量级 SDK 桩，便于单元测试独立运行。"""
    if "httpx" not in sys.modules:
        try:
            import httpx  # noqa: F401
        except ImportError:
            httpx_mod = types.ModuleType("httpx")

            class _DummyClient:
                def __init__(self, *args, **kwargs):
                    pass

                async def __aenter__(self):
                    return self

                async def __aexit__(self, exc_type, exc, tb):
                    return False

                async def post(self, *args, **kwargs):
                    return types.SimpleNamespace(status_code=200, text="ok")

            httpx_mod.AsyncClient = _DummyClient
            sys.modules["httpx"] = httpx_mod

    if "langbot_plugin.api.definition.plugin" not in sys.modules:
        try:
            import langbot_plugin.api.definition.plugin  # noqa: F401
        except ImportError:
            for mod_name in (
                "langbot_plugin",
                "langbot_plugin.api",
                "langbot_plugin.api.definition",
                "langbot_plugin.api.definition.plugin",
                "langbot_plugin.api.definition.components",
                "langbot_plugin.api.definition.components.tool",
                "langbot_plugin.api.definition.components.tool.tool",
                "langbot_plugin.api.definition.components.common",
                "langbot_plugin.api.definition.components.common.event_listener",
                "langbot_plugin.api.entities",
                "langbot_plugin.api.entities.builtin",
                "langbot_plugin.api.entities.builtin.platform",
                "langbot_plugin.api.entities.builtin.platform.message",
            ):
                if mod_name not in sys.modules:
                    sys.modules[mod_name] = types.ModuleType(mod_name)

            class _BasePlugin:
                def __init__(self):
                    self._config = {}
                    self._storage = {}
                    self._binding = None

                def get_config(self):
                    return self._config

                def get_installation_binding(self):
                    return self._binding

                async def get_plugin_storage(self, key: str):
                    return self._storage.get(key)

                async def set_plugin_storage(self, key: str, value: bytes):
                    self._storage[key] = value

            class _Tool:
                def __init__(self, plugin=None):
                    self.plugin = plugin

            sys.modules["langbot_plugin.api.definition.plugin"].BasePlugin = _BasePlugin
            sys.modules["langbot_plugin.api.definition.components.tool.tool"].Tool = _Tool


_ensure_sdk_stubs()


def _load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


cb_main = _load_module(PLUGIN_ROOT / "main.py", "crossborder_cs_main")
sys.modules["main"] = cb_main
quote_tool_mod = _load_module(PLUGIN_ROOT / "components/tools/calculate_quote.py", "crossborder_quote_tool")
inquiry_tool_mod = _load_module(PLUGIN_ROOT / "components/tools/record_inquiry.py", "crossborder_inquiry_tool")


class TestCrossBorderHelpers(unittest.TestCase):
    """测试多语言识别、联系方式提取、时段判定与报价计算等核心纯函数。"""

    def test_detect_language(self):
        self.assertEqual(cb_main.detect_language("你好，请问这款产品起订量是多少？"), "zh")
        self.assertEqual(cb_main.detect_language("Hello, what is your FOB price for 1000 pcs?"), "en")
        self.assertEqual(cb_main.detect_language("Hola, necesito una cotización para México."), "es")
        self.assertEqual(cb_main.detect_language("こんにちは、見積もりをお願いします。"), "ja")

    def test_extract_contacts_and_trade_signals(self):
        msg = (
            "Hi, we need 2,000 pcs DDP to Los Angeles. "
            "Please email buyer@acme-trade.com or WhatsApp: +1-310-555-0199, vx: buyer_wx88."
        )
        contacts = cb_main.extract_contacts(msg)
        self.assertEqual(contacts["emails"], ["buyer@acme-trade.com"])
        self.assertEqual(contacts["whatsapps"], ["+1-310-555-0199"])
        self.assertEqual(contacts["wechats"], ["buyer_wx88"])

        signals = cb_main.extract_trade_signals(msg)
        self.assertIn("DDP", signals["incoterms"])
        self.assertIn("2,000 pcs", signals["quantities"])

    def test_is_after_hours(self):
        # UTC 04:00 = 北京时间 12:00（值班中）
        noon_cn = datetime(2026, 12, 8, 4, 0, tzinfo=timezone.utc)
        self.assertFalse(cb_main.is_after_hours("Asia/Shanghai", "09:00-18:30", now=noon_cn))

        # UTC 15:30 = 北京时间 23:30（夜间值守）
        night_cn = datetime(2026, 12, 8, 15, 30, tzinfo=timezone.utc)
        self.assertTrue(cb_main.is_after_hours("Asia/Shanghai", "09:00-18:30", now=night_cn))

    def test_webhook_detection_and_payload(self):
        self.assertEqual(cb_main.detect_webhook_type("https://open.feishu.cn/open-apis/bot/v2/hook/abc"), "feishu")
        self.assertEqual(cb_main.detect_webhook_type("https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=1"), "wecom")
        self.assertEqual(cb_main.detect_webhook_type("https://oapi.dingtalk.com/robot/send?access_token=1"), "dingtalk")
        self.assertEqual(cb_main.detect_webhook_type("https://crm.example.com/hook"), "generic")

        feishu_payload = cb_main.build_webhook_payload("feishu", "测试标题", ["第一行", "第二行"])
        self.assertEqual(feishu_payload["msg_type"], "post")
        wecom_payload = cb_main.build_webhook_payload("wecom", "测试标题", ["第一行"])
        self.assertEqual(wecom_payload["msgtype"], "markdown")

    def test_estimate_tier_quote(self):
        res = cb_main.estimate_tier_quote(
            unit_price=10.0,
            quantity=1000,
            incoterm="FOB",
            destination_region="latin_america",
            currency="USD",
        )
        # 10.0 * (1 - 0.10) * (1 + 0.03) = 9.27
        self.assertEqual(res["discount_percent"], 10)
        self.assertEqual(res["estimated_unit_price"], 9.27)
        self.assertEqual(res["estimated_total"], 9270.0)
        self.assertIn("拉美", res["destination"])


class TestCrossBorderPluginFlow(unittest.IsolatedAsyncioTestCase):
    """测试插件事件处理、租户冷却隔离与两个 LLM 工具调用流程。"""

    def _make_plugin(self):
        plugin = cb_main.CrossBorderCS()
        plugin._config = {
            "webhook_url": "https://open.feishu.cn/open-apis/bot/v2/hook/demo",
            "webhook_type": "auto",
            "handoff_keywords": "refund,complaint,human agent,人工,投诉,OEM",
            "inquiry_keywords": "moq,fob,ddp,quote,quotation,报价,样品",
            "business_hours_tz": "Asia/Shanghai",
            "business_hours_range": "09:00-18:30",
            "cooldown_seconds": 300,
            "default_currency": "USD",
        }
        plugin.send_webhook_alert = AsyncMock(return_value=True)
        return plugin

    async def test_handoff_and_cooldown(self):
        plugin = self._make_plugin()
        first = await plugin.handle_incoming_message(
            channel_type="person",
            session_id="u-1001",
            sender_id="u-1001",
            text="I need a human agent, my parcel arrived damaged and I want a refund!",
        )
        self.assertTrue(first["triggered"])
        self.assertEqual(first["alert_kind"], "handoff")
        self.assertEqual(plugin.send_webhook_alert.await_count, 1)

        # 冷却期内重复消息不重复轰炸
        second = await plugin.handle_incoming_message(
            channel_type="person",
            session_id="u-1001",
            sender_id="u-1001",
            text="Still waiting for refund!",
        )
        self.assertFalse(second["triggered"])
        self.assertEqual(second["reason"], "cooldown")
        self.assertEqual(plugin.send_webhook_alert.await_count, 1)

    async def test_hot_inquiry_persistence(self):
        plugin = self._make_plugin()
        result = await plugin.handle_incoming_message(
            channel_type="person",
            session_id="buyer-mx",
            sender_id="buyer-mx",
            text="Hi, please send FOB quote for 1500 pcs to Mexico. Email: carlos@mximport.com",
        )
        self.assertTrue(result["triggered"])
        self.assertEqual(result["alert_kind"], "hot_inquiry")

        raw = await plugin.get_plugin_storage(cb_main.INQUIRY_STORAGE_KEY)
        records = json.loads(raw.decode("utf-8"))
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["contacts"]["emails"], ["carlos@mximport.com"])

    async def test_tools_execution(self):
        plugin = self._make_plugin()

        q_tool = quote_tool_mod.EstimateTradeQuote()
        q_tool.plugin = plugin
        q_res = await q_tool.call({"unit_price": 20, "quantity": 500, "incoterm": "DDP", "destination_region": "europe"})
        self.assertEqual(q_res["status"], "ok")
        self.assertEqual(q_res["quote"]["discount_percent"], 5)

        i_tool = inquiry_tool_mod.RecordCrossBorderInquiry()
        i_tool.plugin = plugin
        i_res = await i_tool.call({
            "customer_name": "Elena",
            "contact": "elena@eu-retail.de",
            "destination_country": "Germany",
            "product": "Smart LED Lamp SKU-02",
            "quantity": "1000 pcs",
            "incoterm": "CIF",
        })
        self.assertEqual(i_res["status"], "saved")
        self.assertTrue(i_res["webhook_notified"])
        self.assertEqual(i_res["stored_total"], 1)


if __name__ == "__main__":
    unittest.main()
