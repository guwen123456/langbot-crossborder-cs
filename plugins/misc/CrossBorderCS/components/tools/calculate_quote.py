from __future__ import annotations

from typing import Any

from langbot_plugin.api.definition.components.tool.tool import Tool
from main import estimate_tier_quote


class EstimateTradeQuote(Tool):
    """供大模型调用的阶梯报价与交期估算工具，防止口算出错。"""

    async def call(self, params: dict[str, Any]) -> dict[str, Any]:
        try:
            unit_price = float(params["unit_price"])
            quantity = int(params["quantity"])
        except (KeyError, TypeError, ValueError):
            return {"status": "error", "message": "参数 unit_price 与 quantity 必须为有效正数。"}

        config = self.plugin.get_config()
        currency = str(params.get("currency") or config.get("default_currency") or "USD")
        incoterm = str(params.get("incoterm") or "FOB")
        destination_region = str(params.get("destination_region") or "north_america")

        try:
            result = estimate_tier_quote(
                unit_price=unit_price,
                quantity=quantity,
                incoterm=incoterm,
                destination_region=destination_region,
                currency=currency,
            )
        except ValueError as exc:
            return {"status": "error", "message": str(exc)}

        return {"status": "ok", "quote": result}
