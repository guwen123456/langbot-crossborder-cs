# 24 小时夜间询盘值守与转人工 SOP（LangBot 配置指南）

本指南帮助实施人员在 **10 分钟内** 将本仓库资产装配为可交付给外贸/跨境商家的 24 小时 AI 客服系统。

## 流程图

```text
海外客户发来消息（企微 / Telegram / Discord / Slack / 微信公众号等）
   │
   ├─► [CrossBorderCS 插件监听]
   │      ├─ 命中投诉 / 退款 / 人工 / OEM 整柜 ──► 立即推送飞书/企微/钉钉「🚨 转人工高优告警」
   │      └─ 命中邮箱/WhatsApp + 询盘词/数量   ──► 立即推送「🔥 高意向外贸询盘」并入库
   │
   └─► [LangBot 流水线 / Agent]
          ├─ 1. 检索知识库（01~04 模板替换为商家资料）
          ├─ 2. 自动跟随客户语种生成专业回复
          ├─ 3. 客户询价时调用 `estimate_trade_quote` 计算阶梯参考价
          └─ 4. 收齐联系方式与需求后调用 `record_crossborder_inquiry` 正式登记询盘单并推群通知销售
```

## 快速装配步骤

1. **配置大模型**：在 LangBot 面板 → **模型配置** 中接入 DeepSeek / OpenAI / Claude / 通义千问等模型（推荐中英文与多语种表现均衡的模型，如 DeepSeek-V3 / GPT-4o / Claude Sonnet）。
2. **创建商家知识库**：在 **知识库** 新建 `外贸产品与政策库`，上传修改后的 `knowledge-base-templates/01~04` 四个 Markdown 文件（以及商家自己的 PDF 产品册 / Excel 报价单）。
3. **配置对话处理器（Chat / Agent）**：
   - 粘贴 `prompts/b2b-foreign-trade-system-prompt.md`（或 B2C 版本）到系统提示词，替换公司名与主营品类。
   - 绑定刚刚创建的知识库。
   - 勾选启用 `CrossBorderCS` 插件提供的工具：`estimate_trade_quote`、`record_crossborder_inquiry`。
4. **配置告警 Webhook**：
   - 在 **扩展 / 已安装 → CrossBorderCS** 中填入销售群机器人 Webhook（支持飞书、企业微信、钉钉自动识别）。
   - 按商家实际情况调整 `business_hours_range`（人工值班时段）与 `handoff_keywords`（转人工关键词）。
5. **绑定 IM 渠道并验收**：
   - 在 **机器人** 页面接入企业微信客服 / Telegram / Discord / Slack 等渠道并绑定上述处理器。
   - 用英文或西语发送测试询盘（如 `Hi, what is your DDP price for 1000 pcs to USA? Email: test@buyer.com`），验证：
     - AI 是否自动用同语种回复并调用报价工具；
     - 销售群是否在 3 秒内收到结构化询盘告警卡片。
