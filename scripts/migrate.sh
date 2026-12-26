#!/usr/bin/env bash
# Alembic 迁移封装。在线仅向独立进程注入 MIGRATION_DATABASE_URL。
# 用法：
#   ./scripts/migrate.sh upgrade head
#   ./scripts/migrate.sh downgrade base
#   ./scripts/migrate.sh current
#   ./scripts/migrate.sh revision -m "add users" --autogenerate
set -euo pipefail

cd "$(dirname "$0")/.."

# 只清除脚本及其子进程继承的其他数据库身份，不修改调用者的环境。
unset DATABASE_URL APP_DB_USER APP_DB_PASSWORD APP_DB_NAME APP_DB_HOST
unset POSTGRES_USER POSTGRES_PASSWORD POSTGRES_DB PGUSER PGPASSWORD PGPASSFILE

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
