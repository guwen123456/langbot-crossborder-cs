# CrossBorderCS（跨境与外贸 AI 客服套件）

面向跨境电商、外贸 B2B 与海外社媒/IM 客户承接场景打造的 LangBot v4 插件。

## 核心能力

1. **多语言询盘与转人工实时监测（EventListener）**
   - 自动识别客户语种（中 / 英 / 西 / 法 / 德 / 日 / 韩 / 俄 / 阿）。
   - 自动提取邮箱、WhatsApp、国际电话、微信号、贸易条款（EXW/FOB/CIF/DDP）与采购数量片段。
   - 自动判断当前是否处于人工值班时段之外，夜间/海外时差询盘会打上 `🌙 夜间/时差值守` 标签。
   - 命中投诉、退款、急单、整柜/OEM 大单或高意向留资时，自动推送告警至 **飞书 / 企业微信 / 钉钉 / 通用 Webhook**，并支持按会话作用域防刷屏冷却。
2. **结构化外贸询盘登记工具（Tool: `record_crossborder_inquiry`）**
   - 供大模型在多轮对话收集齐客户联系方式、产品、数量、目的国与贸易条款后主动调用，入库并秒级通知销售。
3. **阶梯报价与物流时效估算工具（Tool: `estimate_trade_quote`）**
   - 供大模型基于基准 EXW 单价自动按数量阶梯与贸易条款计算参考价区间与空/海运参考时效，避免大模型口算出错。

## 安装与配置

1. 在 LangBot Web 面板 → **扩展 / 插件** 中从本地目录 `plugins/misc/CrossBorderCS` 安装或打包导入。
2. 在插件配置页填入销售群 **Webhook URL**（飞书/企业微信/钉钉均可自动识别）。
3. 在对应机器人或流水线的工具列表中启用 `record_crossborder_inquiry` 与 `estimate_trade_quote`。
4. 配合仓库 `solutions/cross-border-cs/` 中的系统提示词和知识库模板使用，效果最佳。
