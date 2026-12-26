#!/usr/bin/env bash
# 启动本地开发依赖（PostgreSQL + Redis），并等待健康。
# 用法：./scripts/dev.sh            # 只起依赖
#       ./scripts/dev.sh --with-api # 依赖 + backend
set -euo pipefail

cd "$(dirname "$0")/.."

if [[ ! -f .env || ! -f .env.postgres ]]; then
  echo "[dev] 配置缺失，请分别准备应用和初始化配置，保留已有数据卷" >&2
  exit 4
fi

if ! command -v docker >/dev/null 2>&1; then
  echo "[dev] 未找到 docker，无法启动依赖。请安装 Docker Desktop 后重试。" >&2
  exit 3
fi

compose=(docker compose --env-file .env --env-file .env.postgres -f deploy/docker-compose.yml)
# 展开结果含密码，只允许通过管道交给校验进程。失败前不启动任何服务。
if ! "${compose[@]}" config --format json 2>/dev/null | python scripts/check_dev_config.py 2>/dev/null; then
  echo "[dev] 配置校验失败，请核对两份配置、角色与宿主环境" >&2
  exit 4
fi

SERVICES="postgres redis"
if [[ "${1:-}" == "--with-api" ]]; then
  SERVICES="postgres redis backend"
fi

echo "[dev] 启动: ${SERVICES}"
if ! "${compose[@]}" up -d ${SERVICES} >/dev/null 2>&1; then
  echo "[dev] 服务启动失败，已保留现有资源" >&2
  exit 5
fi

echo "[dev] 等待健康检查通过..."
for _ in $(seq 1 30); do
  unhealthy=$("${compose[@]}" ps --format '{{.Service}} {{.Health}}' 2>/dev/null \
    | grep -v "healthy" | grep -v "^$" | wc -l || true)
  if [[ "${unhealthy}" -eq 0 ]]; then
    echo "[dev] 全部健康"
    break
  fi
  sleep 2
done

echo
echo "[dev] 启动请求已提交，请单独核对应用身份和服务就绪状态"
echo
echo "下一步："
echo "  核实目标和独立迁移权限后再执行迁移"
if [[ "${1:-}" != "--with-api" ]]; then
  echo "  cd backend && uvicorn app.main:app --reload"
fi
