from __future__ import annotations

from typing import Any

from langbot_plugin.api.definition.components.tool.tool import Tool


class RecordCrossBorderInquiry(Tool):
    """供大模型调用的结构化外贸询盘登记工具。"""

    async def call(self, params: dict[str, Any]) -> dict[str, Any]:
        payload = {
            "customer_name": str(params.get("customer_name", "") or "").strip(),
            "contact": str(params.get("contact", "") or "").strip(),
            "destination_country": str(params.get("destination_country", "") or "").strip(),
            "product": str(params.get("product", "") or "").strip(),
            "quantity": str(params.get("quantity", "") or "").strip(),
            "incoterm": str(params.get("incoterm", "") or "").strip().upper(),
            "notes": str(params.get("notes", "") or "").strip(),
        }
        if not payload["contact"] or not payload["product"]:
            return {
                "status": "error",
                "message": "请至少提供客户联系方式 (contact) 与意向产品 (product)。",
            }
        return await self.plugin.save_structured_inquiry(payload)
