#!/usr/bin/env bash
# ==============================================================================
# LangBot 商业交付数据备份脚本（支持 crontab 每日定时执行）
# 用法：./backup.sh [保留天数，默认 14]
# ==============================================================================
set -euo pipefail

RETENTION_DAYS="${1:-14}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEPLOY_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
DATA_DIR="${DEPLOY_DIR}/data"
BACKUP_DIR="${DEPLOY_DIR}/backups"
TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
ARCHIVE_PATH="${BACKUP_DIR}/langbot_data_${TIMESTAMP}.tar.gz"

mkdir -p "${BACKUP_DIR}"

if [[ ! -d "${DATA_DIR}" ]]; then
  echo "[错误] 数据目录不存在: ${DATA_DIR}"
  exit 1
fi

echo "[备份] 正在打包 ${DATA_DIR} -> ${ARCHIVE_PATH} ..."
tar -czf "${ARCHIVE_PATH}" -C "${DEPLOY_DIR}" data

echo "[清理] 删除超过 ${RETENTION_DAYS} 天的历史备份..."
find "${BACKUP_DIR}" -type f -name "langbot_data_*.tar.gz" -mtime +"${RETENTION_DAYS}" -delete

echo "[完成] 备份成功：${ARCHIVE_PATH} ($(du -h "${ARCHIVE_PATH}" | awk '{print $1}'))"
