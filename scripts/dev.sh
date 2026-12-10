#!/usr/bin/env bash
# 启动本地开发依赖（PostgreSQL + Redis），并等待健康。
# 用法：./scripts/dev.sh            # 只起依赖
#       ./scripts/dev.sh --with-api # 依赖 + backend
set -euo pipefail

cd "$(dirname "$0")/.."

if [[ ! -f .env ]]; then
  echo "[dev] 缺少 .env，正在从 .env.example 复制（首次运行）"
  cp .env.example .env
fi

if ! command -v docker >/dev/null 2>&1; then
  echo "[dev] 未找到 docker，无法启动依赖。请安装 Docker Desktop 后重试。" >&2
  exit 1
fi

SERVICES="postgres redis"
if [[ "${1:-}" == "--with-api" ]]; then
  SERVICES="postgres redis backend"
fi

echo "[dev] 启动: ${SERVICES}"
docker compose -f deploy/docker-compose.yml up -d ${SERVICES}

echo "[dev] 等待健康检查通过..."
for _ in $(seq 1 30); do
  unhealthy=$(docker compose -f deploy/docker-compose.yml ps --format '{{.Service}} {{.Health}}' \
    | grep -v "healthy" | grep -v "^$" | wc -l || true)
  if [[ "${unhealthy}" -eq 0 ]]; then
    echo "[dev] 全部健康"
    break
  fi
  sleep 2
done

echo
echo "[dev] 依赖已就绪："
echo "  PostgreSQL  postgresql+asyncpg://secdata:secdata@localhost:5432/secdata"
echo "  Redis       redis://localhost:6379/0"
echo
echo "下一步："
echo "  python -m pip install -e '.[dev]'   # 安装依赖（首次）"
echo "  ./scripts/migrate.sh upgrade head  # 建库结构"
echo "  cd backend && uvicorn app.main:app --reload"
