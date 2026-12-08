from __future__ import annotations

import logging

from langbot_plugin.api.definition.components.common.event_listener import EventListener
from langbot_plugin.api.entities import context, events
from langbot_plugin.api.entities.builtin.platform import message as platform_message

logger = logging.getLogger("CrossBorderCS.monitor")


def _extract_plain_text(message_chain) -> str:
    """从 LangBot 消息链中拼接纯文本内容。"""
    parts: list[str] = []
    for component in message_chain or []:
        if isinstance(component, platform_message.Plain):
            parts.append(component.text)
    return "".join(parts).strip()


class CrossBorderMonitor(EventListener):
    """监听私聊与群聊消息，识别跨境外贸询盘与转人工告警信号。"""

    async def initialize(self):
        await super().initialize()

        @self.handler(events.PersonMessageReceived)
        async def on_person_message(event_context: context.EventContext):
            await self._safe_process("person", event_context)

        @self.handler(events.GroupMessageReceived)
        async def on_group_message(event_context: context.EventContext):
            await self._safe_process("group", event_context)

    async def _safe_process(self, channel_type: str, event_context: context.EventContext) -> None:
        """捕获所有异常，确保插件监控永远不会阻断主客服对话。"""
        try:
            event = event_context.event
            text = _extract_plain_text(getattr(event, "message_chain", []))
            if not text:
                return
            session_id = str(getattr(event, "launcher_id", "unknown"))
            sender_id = str(getattr(event, "sender_id", session_id))
            await self.plugin.handle_incoming_message(
                channel_type=channel_type,
                session_id=session_id,
                sender_id=sender_id,
                text=text,
            )
        except Exception:
            logger.exception("CrossBorderCS 事件监听处理异常")
