# LangBot 跨境外贸 AI 客服商业交付版 — 部署与实施手册

本仓库基于开源项目 [langbot-app/LangBot](https://github.com/langbot-app/LangBot)（Apache 2.0 协议）进行行业化与商业交付增强，面向 **外贸 B2B / 跨境电商独立站 / 海外社媒 24 小时 AI 客服** 场景，提供开箱即用的插件、提示词、知识库模板与一键运维工具。

---

## 一、本改造版新增资产总览

| 目录 / 文件 | 用途说明 |
| --- | --- |
| `plugins/misc/CrossBorderCS/` | **跨境外贸 AI 客服插件**：自动多语种识别、邮箱/WhatsApp/微信提取、夜间时差标记、投诉/大单飞书/企微/钉钉 Webhook 告警、大模型阶梯报价计算工具 (`estimate_trade_quote`) 与询盘登记工具 (`record_crossborder_inquiry`) |
| `solutions/cross-border-cs/prompts/` | **B2B 外贸销冠 / B2C 跨境独立站** 两套即插即用系统提示词 |
| `solutions/cross-border-cs/knowledge-base-templates/` | 4 份标准化知识库模板（产品阶梯报价、Incoterms 与物流时效、付款/打样/OEM 政策、中英销冠异议处理话术） |
| `solutions/cross-border-cs/workflows/night-shift-inquiry-sop.md` | 24 小时夜间询盘值守与人工转接 SOP 配置手册 |
| `deploy/docker-compose.commercial.yaml` | 商业交付增强版 Docker Compose（含日志轮转限制、一键切换 PostgreSQL profile、自动挂载插件与场景包） |
| `deploy/.env.example` | 中文注释全量环境变量模板 |
| `deploy/scripts/setup.sh` | Linux / macOS 一键初始化密钥、启动与健康检查脚本 |
| `deploy/scripts/backup.sh` | 数据目录自动打包与按天轮转清理备份脚本 |
| `deploy/scripts/manage.ps1` | Windows PowerShell 一键运维脚本（`init`/`up`/`status`/`logs`/`backup`） |

---

## 二、10 分钟服务器一键部署

### 方式 A：Linux / macOS 服务器（推荐生产交付）

```bash
git clone https://github.com/guwen123456/langbot-crossborder-cs.git
cd langbot-crossborder-cs

# 1. 标准模式（SQLite，适合单个中小商家，2核4G服务器即可流畅运行）
bash deploy/scripts/setup.sh

# 2. 高并发生产模式（启用内置 PostgreSQL + pgvector）
# 先将 deploy/.env 中的 DATABASE__USE 改为 postgresql 并修改 POSTGRES_PASSWORD
bash deploy/scripts/setup.sh --postgres
```

### 方式 B：Windows 本地测试或客户内网部署

```powershell
cd deploy\scripts
.\manage.ps1 up       # 自动初始化 .env 安全密钥并启动容器
.\manage.ps1 status   # 查看容器运行与健康状态
.\manage.ps1 logs     # 查看核心日志
.\manage.ps1 backup   # 一键打包备份 deploy/data
```

启动完成后，浏览器访问 `http://<服务器IP>:5300` 完成管理员初始化注册。

---

## 三、数据定时备份（防客户数据丢失）

在 Linux 服务器执行 `crontab -e`，添加每日凌晨 3:30 自动备份（默认保留最近 14 天）：

```cron
30 3 * * * /bin/bash /opt/langbot-crossborder-cs/deploy/scripts/backup.sh 14 >> /var/log/langbot-backup.log 2>&1
```

---

## 四、商家交付验收清单（建议逐项打勾）

- [ ] **基础环境**：`http://<域名>:5300/healthz` 返回 200，HTTPS 反向代理（Nginx/Caddy）配置完成，已设置 `API__WEBHOOK_PREFIX`。
- [ ] **模型连通**：已在面板配置主模型（如 DeepSeek / GPT-4o / Claude）与备用模型，对话调试响应正常。
- [ ] **知识库导入**：已将商家真实产品报价表、物流条款、付款/打样政策替换 `solutions/cross-border-cs/knowledge-base-templates/` 并完成向量化切分。
- [ ] **插件启用**：已安装并启用 `CrossBorderCS`，填入销售群飞书/企微/钉钉 Webhook，测试告警卡片送达。
- [ ] **渠道联调**：已完成至少一个 IM 渠道（企微客服 / Telegram / Discord / Slack / 公众号）真机收发测试。
- [ ] **夜间留资与转人工演练**：
  - 发送英文/西语大单询盘并附邮箱 → 确认同语种回复 + 销售群收到「🔥 高意向外贸询盘」通知。
  - 发送“refund / 投诉 / 人工” → 确认销售群收到「🚨 跨境客服转人工/高优告警」且同一会话冷却期内不刷屏。
- [ ] **定时备份验证**：手动跑通一次 `backup.sh` 或 `manage.ps1 backup` 确认归档非空。

---

## 五、开源合规说明

本项目遵循上游 [LICENSE](LICENSE)（Apache License 2.0），保留上游版权与变更声明（见 [NOTICE](NOTICE)）。商业交付给终端客户时，建议一并保留 `LICENSE` 与 `NOTICE` 文件，不冒用“LangBot 官方”名义进行宣传。
