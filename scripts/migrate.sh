#!/usr/bin/env bash
# Alembic 迁移封装。统一从仓库根目录执行，连接串来自环境变量 DATABASE_URL。
# 用法：
#   ./scripts/migrate.sh upgrade head
#   ./scripts/migrate.sh downgrade base
#   ./scripts/migrate.sh current
#   ./scripts/migrate.sh revision -m "add users" --autogenerate
set -euo pipefail

cd "$(dirname "$0")/.."

if [[ ! -f .env ]]; then
  echo "[migrate] 缺少 .env，请先 cp .env.example .env 并填写 DATABASE_URL" >&2
  exit 1
fi

if ! command -v alembic >/dev/null 2>&1; then
  echo "[migrate] 未找到 alembic，请先：python -m pip install -e '.[dev]'" >&2
  exit 1
fi

# 迁移脚本改动后必须在空库上跑通 upgrade + downgrade（DATA_MODEL §13）
if [[ $# -eq 0 ]]; then
  echo "用法: ./scripts/migrate.sh <alembic 子命令> [参数...]" >&2
  echo "示例: ./scripts/migrate.sh upgrade head" >&2
  exit 2
fi

exec alembic "$@"
