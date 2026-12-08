from __future__ import annotations

import json
import logging
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx

from langbot_plugin.api.definition.plugin import BasePlugin

logger = logging.getLogger("CrossBorderCS")

# 无安装上下文（兼容模式）时使用的作用域键
LEGACY_SCOPE = ""
INQUIRY_STORAGE_KEY = "crossborder_cs_inquiries"
HANDOFF_STORAGE_KEY = "crossborder_cs_handoffs"
MAX_STORED_RECORDS = 500

# 常用联系方式提取正则（覆盖邮箱、国际手机号/WhatsApp、微信号）
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
INTL_PHONE_RE = re.compile(r"(?<!\d)\+\d{1,3}[-\s]?\d{2,4}[-\s]?\d{3,4}[-\s]?\d{3,4}(?!\d)")
CN_MOBILE_RE = re.compile(r"(?<!\d)1[3-9]\d(?:[-\s]?\d{4}){2}(?!\d)")
WHATSAPP_RE = re.compile(
    r"(?:whatsapp|wa\.me/|wa)\s*[:：#]?\s*(\+?\d[\d\s-]{7,16}\d)",
    re.IGNORECASE,
)
WECHAT_RE = re.compile(
    r"(?:微信号?|weixin|wechat|vx|wx)\s*(?:号|id)?\s*[:：是为]?\s*([A-Za-z][-_A-Za-z0-9]{5,19})",
    re.IGNORECASE,
)
INCOTERM_RE = re.compile(r"\b(EXW|FOB|CIF|CFR|DDP|DAP|DDU|FCA)\b", re.IGNORECASE)
QTY_RE = re.compile(
    r"\b(\d{1,3}(?:,\d{3})+|\d+)\s*(pcs|pieces|units|sets|cartons|boxes|kg|tons|containers?|ft|件|套|箱|台|个|吨|柜)\b",
    re.IGNORECASE,
)

# 贸易条款附加费率与参考物流说明（用于阶梯估算工具的默认兜底参数）
INCOTERM_MARKUP_RATE: dict[str, float] = {
    "EXW": 0.00,
    "FOB": 0.03,
    "CIF": 0.11,
    "CFR": 0.10,
    "DAP": 0.16,
    "DDP": 0.22,
}

REGION_LEAD_DAYS: dict[str, dict[str, str]] = {
    "north_america": {"air": "5-8 工作日", "sea": "22-35 天", "label": "北美（美国/加拿大）"},
    "europe": {"air": "5-9 工作日", "sea": "28-40 天", "label": "欧洲（欧盟/英国）"},
    "latin_america": {"air": "7-12 工作日", "sea": "30-45 天", "label": "拉美（墨西哥/巴西/智利等）"},
    "southeast_asia": {"air": "3-5 工作日", "sea": "10-18 天", "label": "东南亚"},
    "middle_east": {"air": "5-8 工作日", "sea": "18-28 天", "label": "中东"},
    "other": {"air": "6-12 工作日", "sea": "25-45 天", "label": "其他海外地区"},
}


def detect_language(text: str) -> str:
    """基于字符分布与高频词的轻量级多语言识别，无需额外依赖。"""
    sample = (text or "").strip()
    if not sample:
        return "unknown"

    # 日文假名优先于汉字判断
    if re.search(r"[\u3040-\u30ff]", sample):
        return "ja"
    if re.search(r"[\uac00-\ud7af]", sample):
        return "ko"
    if re.search(r"[\u0400-\u04ff]", sample):
        return "ru"
    if re.search(r"[\u0600-\u06ff]", sample):
        return "ar"
    if re.search(r"[\u4e00-\u9fff]", sample):
        return "zh"

    lower = sample.lower()
    if re.search(r"[¿¡ñáéíóú]", lower) or any(
        w in lower for w in ("hola", "precio", "cotización", "cotizacion", "envío", "pedido", "gracias")
    ):
        return "es"
    if any(w in lower for w in ("bonjour", "devis", "livraison", "merci", "commande")):
        return "fr"
    if re.search(r"[äöüß]", lower) or any(w in lower for w in ("hallo", "angebot", "preis", "versand", "danke")):
        return "de"
    return "en"


def extract_contacts(text: str) -> dict[str, list[str]]:
    """从消息文本中提取邮箱、WhatsApp、电话与微信号。"""
    content = text or ""
    emails = list(dict.fromkeys(m.group(0).strip() for m in EMAIL_RE.finditer(content)))
    whatsapps = list(dict.fromkeys(m.group(1).strip() for m in WHATSAPP_RE.finditer(content)))
    phones_raw = [m.group(0).strip() for m in INTL_PHONE_RE.finditer(content)]
    phones_raw.extend(m.group(0).strip() for m in CN_MOBILE_RE.finditer(content))
    phones = list(dict.fromkeys(p for p in phones_raw if p not in whatsapps))
    wechats = list(dict.fromkeys(m.group(1).strip() for m in WECHAT_RE.finditer(content)))
    return {
        "emails": emails,
        "whatsapps": whatsapps,
        "phones": phones,
        "wechats": wechats,
    }


def extract_trade_signals(text: str) -> dict[str, list[str]]:
    """提取贸易术语（FOB/CIF/DDP 等）与采购数量片段。"""
    content = text or ""
    incoterms = list(dict.fromkeys(m.group(1).upper() for m in INCOTERM_RE.finditer(content)))
    quantities = list(dict.fromkeys(f"{m.group(1)} {m.group(2)}" for m in QTY_RE.finditer(content)))
    return {"incoterms": incoterms, "quantities": quantities}


def parse_csv_keywords(raw: str | list[str] | None) -> list[str]:
    """将逗号分隔字符串或列表解析为去重后的关键词列表。"""
    if isinstance(raw, list):
        items = [str(item).strip() for item in raw]
    else:
        items = [part.strip() for part in str(raw or "").replace("，", ",").split(",")]
    return list(dict.fromkeys(item for item in items if item))


def is_after_hours(tz_name: str = "Asia/Shanghai", hours_range: str = "09:00-18:30", now: datetime | None = None) -> bool:
    """判断给定时间是否处于人工值班时段之外（夜间/时差值守）。"""
    try:
        tz = ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, ValueError):
        # Windows 最小化环境可能缺少 tzdata，默认兜底东八区
        tz = timezone(timedelta(hours=8))

    current = now.astimezone(tz) if now is not None else datetime.now(tz)
    match = re.match(r"^\s*(\d{1,2}):(\d{2})\s*-\s*(\d{1,2}):(\d{2})\s*$", hours_range or "")
    if not match:
        return False

    start_minutes = int(match.group(1)) * 60 + int(match.group(2))
    end_minutes = int(match.group(3)) * 60 + int(match.group(4))
    current_minutes = current.hour * 60 + current.minute

    if start_minutes <= end_minutes:
        return not (start_minutes <= current_minutes <= end_minutes)
    # 跨午夜班次
    return not (current_minutes >= start_minutes or current_minutes <= end_minutes)


def detect_webhook_type(webhook_url: str, configured_type: str = "auto") -> str:
    """根据配置或 URL 域名自动识别 Webhook 通道类型。"""
    if configured_type and configured_type != "auto":
        return configured_type
    lower = (webhook_url or "").lower()
    if "open.feishu.cn" in lower or "open.larksuite.com" in lower:
        return "feishu"
    if "qyapi.weixin.qq.com" in lower:
        return "wecom"
    if "oapi.dingtalk.com" in lower:
        return "dingtalk"
    return "generic"


def build_webhook_payload(webhook_type: str, title: str, lines: list[str], extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """构建兼容飞书、企业微信、钉钉与通用 JSON 的 Webhook 请求体。"""
    body_text = "\n".join(lines)
    if webhook_type == "feishu":
        return {
            "msg_type": "post",
            "content": {
                "post": {
                    "zh_cn": {
                        "title": title,
                        "content": [[{"tag": "text", "text": line}] for line in lines],
                    }
                }
            },
        }
    if webhook_type == "wecom":
        md = f"### {title}\n" + "\n".join(f"> {line}" for line in lines)
        return {"msgtype": "markdown", "markdown": {"content": md}}
    if webhook_type == "dingtalk":
        md = f"### {title}\n\n" + "\n\n".join(lines)
        return {"msgtype": "markdown", "markdown": {"title": title, "text": md}}
    return {
        "title": title,
        "text": body_text,
        "details": extra or {},
    }


def estimate_tier_quote(
    unit_price: float,
    quantity: int,
    incoterm: str = "FOB",
    destination_region: str = "north_america",
    currency: str = "USD",
) -> dict[str, Any]:
    """计算外贸阶梯参考报价与估算交期，避免大模型口算错误。"""
    if unit_price <= 0:
        raise ValueError("unit_price 必须大于 0")
    if quantity <= 0:
        raise ValueError("quantity 必须为正整数")

    # 阶梯折扣规则（可按客户实际价格表调整）
    if quantity >= 5000:
        discount_rate = 0.15
        tier_label = "大宗整柜阶梯 (5,000+)"
    elif quantity >= 1000:
        discount_rate = 0.10
        tier_label = "标准批发阶梯 (1,000-4,999)"
    elif quantity >= 300:
        discount_rate = 0.05
        tier_label = "中小批量阶梯 (300-999)"
    else:
        discount_rate = 0.00
        tier_label = "试单/小单阶梯 (<300)"

    norm_incoterm = (incoterm or "FOB").strip().upper()
    if norm_incoterm not in INCOTERM_MARKUP_RATE:
        norm_incoterm = "FOB"

    norm_region = (destination_region or "other").strip().lower()
    region_info = REGION_LEAD_DAYS.get(norm_region, REGION_LEAD_DAYS["other"])

    discounted_unit = round(unit_price * (1.0 - discount_rate), 4)
    trade_unit = round(discounted_unit * (1.0 + INCOTERM_MARKUP_RATE[norm_incoterm]), 2)
    subtotal = round(trade_unit * quantity, 2)
    # 给出 ±5% 的参考报价区间，提醒客户最终价格以正式 PI 为准
    low_total = round(subtotal * 0.95, 2)
    high_total = round(subtotal * 1.05, 2)

    return {
        "currency": (currency or "USD").upper(),
        "quantity": quantity,
        "tier": tier_label,
        "discount_percent": int(discount_rate * 100),
        "incoterm": norm_incoterm,
        "estimated_unit_price": trade_unit,
        "estimated_total": subtotal,
        "estimated_total_range": f"{low_total:,.2f} - {high_total:,.2f} {(currency or 'USD').upper()}",
        "destination": region_info["label"],
        "estimated_shipping_time": {
            "air_express": region_info["air"],
            "sea_freight": region_info["sea"],
        },
        "disclaimer": "以上为系统估算参考价，实际单价与运费需结合包装体积、目的港邮编及最新汇率由客户经理出具正式 PI（形式发票）确认。",
    }


class CrossBorderCS(BasePlugin):
    """跨境与外贸 AI 客服套件主插件类（兼容 LangBot v4 共享运行时）。"""

    def __init__(self):
        super().__init__()
        # 按安装作用域隔离的冷却表：{scope: {(session_key, alert_kind): last_timestamp}}
        self._cooldowns: dict[str, dict[tuple[str, str], float]] = {}

    async def initialize(self):
        logger.info("CrossBorderCS 插件初始化完成")

    async def on_installation_revoked(self, binding) -> None:
        """卸载或回收安装实例时释放内存中的冷却状态。"""
        self._cooldowns.pop(self._scope(binding), None)

    def _scope(self, binding=None) -> str:
        """返回当前调用的租户安装作用域，防止共享运行时下跨工作区串状态。"""
        if binding is None:
            binding = self.get_installation_binding()
        if binding is None:
            return LEGACY_SCOPE
        return f"{binding.instance_uuid}:{binding.workspace_uuid}:{binding.installation_uuid}"

    def check_cooldown(self, session_key: str, alert_kind: str, now_ts: float | None = None) -> bool:
        """检查当前会话的同类型告警是否已过冷却期。"""
        config = self.get_config()
        cooldown = max(0, int(config.get("cooldown_seconds", 300)))
        now = time.time() if now_ts is None else now_ts
        table = self._cooldowns.setdefault(self._scope(), {})
        key = (session_key, alert_kind)
        if now - table.get(key, 0.0) < cooldown:
            return False
        table[key] = now
        return True

    def analyze_message(self, text: str) -> dict[str, Any]:
        """分析单条客户消息的语言、联系方式、贸易信号与告警意图。"""
        config = self.get_config()
        lower = (text or "").lower()

        handoff_keywords = parse_csv_keywords(config.get("handoff_keywords", ""))
        inquiry_keywords = parse_csv_keywords(config.get("inquiry_keywords", ""))

        matched_handoff = [kw for kw in handoff_keywords if kw.lower() in lower]
        matched_inquiry = [kw for kw in inquiry_keywords if kw.lower() in lower]

        contacts = extract_contacts(text)
        has_contact = any(contacts.values())
        trade_signals = extract_trade_signals(text)
        language = detect_language(text)
        after_hours = is_after_hours(
            tz_name=str(config.get("business_hours_tz", "Asia/Shanghai")),
            hours_range=str(config.get("business_hours_range", "09:00-18:30")),
        )

        # 决定告警级别：转人工/投诉最高优；带联系方式或明确外贸询盘为高意向线索
        alert_kind = None
        if matched_handoff:
            alert_kind = "handoff"
        elif has_contact and (matched_inquiry or trade_signals["incoterms"] or trade_signals["quantities"]):
            alert_kind = "hot_inquiry"
        elif len(matched_inquiry) >= 2 or (matched_inquiry and (trade_signals["incoterms"] or trade_signals["quantities"])):
            alert_kind = "inquiry"

        return {
            "language": language,
            "after_hours": after_hours,
            "matched_handoff": matched_handoff,
            "matched_inquiry": matched_inquiry,
            "contacts": contacts,
            "has_contact": has_contact,
            "trade_signals": trade_signals,
            "alert_kind": alert_kind,
        }

    async def append_record(self, storage_key: str, record: dict[str, Any]) -> int:
        """将询盘或转人工记录追加持久化到 LangBot 插件存储中。"""
        records: list[dict[str, Any]] = []
        try:
            raw = await self.get_plugin_storage(storage_key)
            if raw:
                parsed = json.loads(raw.decode("utf-8"))
                if isinstance(parsed, list):
                    records = parsed
        except Exception:
            records = []

        records.append(record)
        if len(records) > MAX_STORED_RECORDS:
            records = records[-MAX_STORED_RECORDS:]

        await self.set_plugin_storage(storage_key, json.dumps(records, ensure_ascii=False).encode("utf-8"))
        return len(records)

    async def send_webhook_alert(self, title: str, lines: list[str], extra: dict[str, Any] | None = None) -> bool:
        """异步发送飞书/企微/钉钉/通用 Webhook 告警，失败不影响主对话。"""
        config = self.get_config()
        webhook_url = str(config.get("webhook_url", "") or "").strip()
        if not webhook_url:
            logger.debug("未配置 webhook_url，跳过推送：%s", title)
            return False

        webhook_type = detect_webhook_type(webhook_url, str(config.get("webhook_type", "auto")))
        payload = build_webhook_payload(webhook_type, title, lines, extra=extra)

        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.post(webhook_url, json=payload)
                if resp.status_code >= 400:
                    logger.warning("Webhook 推送返回异常状态码 %s: %s", resp.status_code, resp.text[:200])
                    return False
            return True
        except Exception as exc:
            logger.error("Webhook 推送失败: %s", exc)
            return False

    async def handle_incoming_message(self, channel_type: str, session_id: str, sender_id: str, text: str) -> dict[str, Any]:
        """处理来自私聊或群聊的客户消息，完成检测、留痕与告警推送。"""
        analysis = self.analyze_message(text)
        alert_kind = analysis["alert_kind"]
        if not alert_kind:
            return {"triggered": False, "analysis": analysis}

        session_key = f"{channel_type}:{session_id}:{sender_id}"
        if not self.check_cooldown(session_key, alert_kind):
            return {"triggered": False, "reason": "cooldown", "analysis": analysis}

        timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        shift_tag = "🌙 夜间/时差值守" if analysis["after_hours"] else "☀️ 人工值班时段"

        record = {
            "timestamp": timestamp,
            "alert_kind": alert_kind,
            "channel_type": channel_type,
            "session_id": session_id,
            "sender_id": sender_id,
            "language": analysis["language"],
            "after_hours": analysis["after_hours"],
            "matched_handoff": analysis["matched_handoff"],
            "matched_inquiry": analysis["matched_inquiry"],
            "contacts": analysis["contacts"],
            "trade_signals": analysis["trade_signals"],
            "excerpt": (text or "")[:400],
        }

        storage_key = HANDOFF_STORAGE_KEY if alert_kind == "handoff" else INQUIRY_STORAGE_KEY
        try:
            await self.append_record(storage_key, record)
        except Exception as exc:
            logger.warning("持久化跨境客服记录失败（不影响告警推送）: %s", exc)

        title_map = {
            "handoff": "🚨 跨境客服转人工/高优告警",
            "hot_inquiry": "🔥 高意向外贸询盘（已含联系方式）",
            "inquiry": "💼 潜在外贸询盘提醒",
        }
        title = title_map[alert_kind]

        contact_items = []
        for label, key in (("邮箱", "emails"), ("WhatsApp", "whatsapps"), ("电话", "phones"), ("微信", "wechats")):
            vals = analysis["contacts"].get(key) or []
            if vals:
                contact_items.append(f"{label}: {', '.join(vals)}")

        lines = [
            f"时段状态：{shift_tag}",
            f"渠道 / 会话：{channel_type} / {session_id}（发送者：{sender_id}）",
            f"识别语种：{analysis['language']}",
        ]
        if analysis["matched_handoff"]:
            lines.append(f"命中转人工词：{', '.join(analysis['matched_handoff'])}")
        if analysis["matched_inquiry"]:
            lines.append(f"命中询盘词：{', '.join(analysis['matched_inquiry'])}")
        if analysis["trade_signals"]["incoterms"] or analysis["trade_signals"]["quantities"]:
            signals = analysis["trade_signals"]["incoterms"] + analysis["trade_signals"]["quantities"]
            lines.append(f"提取贸易要素：{', '.join(signals)}")
        if contact_items:
            lines.append(f"客户联系方式：{' | '.join(contact_items)}")
        lines.append(f"消息摘录：{(text or '')[:300]}")
        lines.append(f"触发时间：{timestamp}")

        pushed = await self.send_webhook_alert(title, lines, extra=record)
        return {"triggered": True, "alert_kind": alert_kind, "webhook_pushed": pushed, "record": record}

    async def save_structured_inquiry(self, payload: dict[str, Any]) -> dict[str, Any]:
        """由 LLM 工具调用：保存结构化外贸询盘单并实时通知销售。"""
        timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        config = self.get_config()
        after_hours = is_after_hours(
            tz_name=str(config.get("business_hours_tz", "Asia/Shanghai")),
            hours_range=str(config.get("business_hours_range", "09:00-18:30")),
        )
        record = {
            "timestamp": timestamp,
            "source": "llm_tool",
            "after_hours": after_hours,
            **payload,
        }
        total_count = await self.append_record(INQUIRY_STORAGE_KEY, record)

        shift_tag = "🌙 夜间/时差值守" if after_hours else "☀️ 人工值班时段"
        lines = [
            f"时段状态：{shift_tag}",
            f"客户称呼：{payload.get('customer_name') or '未提供'}",
            f"联系方式：{payload.get('contact') or '未提供'}",
            f"目标市场：{payload.get('destination_country') or '未提供'}",
            f"意向产品：{payload.get('product') or '未提供'}",
            f"预计数量：{payload.get('quantity') or '未提供'}",
            f"贸易条款：{payload.get('incoterm') or '待确认'}",
            f"预算 / 备注：{payload.get('notes') or '无'}",
            f"记录时间：{timestamp}",
        ]
        pushed = await self.send_webhook_alert("📋 新建结构化外贸询盘单", lines, extra=record)
        return {
            "status": "saved",
            "stored_total": total_count,
            "webhook_notified": pushed,
            "inquiry": record,
        }
