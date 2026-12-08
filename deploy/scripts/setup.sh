#!/usr/bin/env bash
# ==============================================================================
# LangBot 跨境外贸 AI 客服商业交付版 - Linux/macOS 一键初始化与启动脚本
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEPLOY_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
COMPOSE_FILE="${DEPLOY_DIR}/docker-compose.commercial.yaml"
ENV_FILE="${DEPLOY_DIR}/.env"
ENV_EXAMPLE="${DEPLOY_DIR}/.env.example"

PROFILE_ARGS=()
if [[ "${1:-}" == "--postgres" ]]; then
  PROFILE_ARGS=(--profile postgres)
elif [[ "${1:-}" == "--all" ]]; then
  PROFILE_ARGS=(--profile all)
fi

if ! command -v docker >/dev/null 2>&1; then
  echo "[错误] 未检测到 docker，请先安装 Docker 与 Docker Compose 插件。"
  exit 1
fi

if ! docker compose version >/dev/null 2>&1; then
  echo "[错误] 未检测到 docker compose (v2)，请升级 Docker。"
  exit 1
fi

gen_token() {
  if command -v openssl >/dev/null 2>&1; then
    openssl rand -hex 24
  else
    python3 -c 'import secrets; print(secrets.token_hex(24))'
  fi
}

if [[ ! -f "${ENV_FILE}" ]]; then
  echo "[1/4] 从 .env.example 生成 deploy/.env 并注入随机安全密钥..."
  cp "${ENV_EXAMPLE}" "${ENV_FILE}"
  PLUGIN_TOKEN="$(gen_token)"
  BOX_TOKEN="$(gen_token)"
  sed -i.bak "s|^LANGBOT_PLUGIN_RUNTIME_CONTROL_TOKEN=.*|LANGBOT_PLUGIN_RUNTIME_CONTROL_TOKEN=${PLUGIN_TOKEN}|" "${ENV_FILE}"
  sed -i.bak "s|^LANGBOT_BOX_CONTROL_TOKEN=.*|LANGBOT_BOX_CONTROL_TOKEN=${BOX_TOKEN}|" "${ENV_FILE}"
  rm -f "${ENV_FILE}.bak"
else
  echo "[1/4] 检测到已有 deploy/.env，保留现有配置。"
fi

mkdir -p "${DEPLOY_DIR}/data/plugins" "${DEPLOY_DIR}/data/plugin-runtime" "${DEPLOY_DIR}/backups"

echo "[2/4] 拉取并启动服务..."
cd "${DEPLOY_DIR}"
docker compose -f "${COMPOSE_FILE}" "${PROFILE_ARGS[@]}" up -d

PORT="$(grep -E '^LANGBOT_PORT=' "${ENV_FILE}" | tail -n1 | cut -d'=' -f2 || true)"
PORT="${PORT:-5300}"

echo "[3/4] 等待服务健康检查通过 (http://127.0.0.1:${PORT}/healthz)..."
for i in $(seq 1 30); do
  if curl -fsS "http://127.0.0.1:${PORT}/healthz" >/dev/null 2>&1; then
    echo "[4/4] 启动成功！"
    echo "------------------------------------------------------------"
    echo "Web 管理面板: http://127.0.0.1:${PORT}"
    echo "内置跨境插件路径: plugins/misc/CrossBorderCS"
    echo "外贸知识库与提示词: solutions/cross-border-cs/"
    echo "------------------------------------------------------------"
    exit 0
  fi
  sleep 2
done

echo "[提示] 服务正在初始化中，可执行以下命令查看实时日志："
echo "docker compose -f ${COMPOSE_FILE} logs -f langbot"
