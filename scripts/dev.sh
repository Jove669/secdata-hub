#!/usr/bin/env bash
# 启动本地开发依赖（PostgreSQL + Redis），并等待健康。
# 用法：./scripts/dev.sh            # 只起依赖
#       ./scripts/dev.sh --with-api # 依赖 + backend
set -euo pipefail

# 先检查数量，再检查内容。只看第一个参数会把重复选项或多余输入当成合法请求。
if (( $# > 1 )) || { (( $# == 1 )) && [[ "$1" != --with-api ]]; }; then
  echo "[dev] stage=args reason=invalid_arguments 用法：./scripts/dev.sh 或 ./scripts/dev.sh --with-api" >&2
  exit 2
fi

# 未分类错误只给阶段和状态，不输出命令原文、参数或工作区路径。
stage=workspace
trap 'echo "[dev] stage=$stage reason=internal_error status=$? 请核对项目目录与 Python 环境" >&2; exit 1' ERR
script_dir=$(dirname -- "$0" 2>/dev/null)
# CDPATH 可能把相对路径解析到另一个项目，导致后续检查与启动都选错工作区。
CDPATH= cd -- "$script_dir/.." 2>/dev/null

stage=tools
if ! command -v docker >/dev/null 2>&1; then
  echo "[dev] stage=tools reason=docker_missing 请检查 Docker CLI 和 PATH" >&2
  exit 3
fi
# 只转发检查器主动生成的提示，解释器原始错误可能含本地路径。
if python scripts/check_dev_tools.py >&2 2>/dev/null; then
  stage=config
else
  status=$?
  # 只有检查器明确识别出的工具故障才返回 3，其他异常不能误报为 Docker 未安装。
  if (( status == 3 )); then
    exit 3
  fi
  echo "[dev] stage=tools reason=internal_error status=$status 请核对 Python 环境和预检脚本" >&2
  exit 1
fi

if [[ ! -f .env || ! -f .env.postgres ]]; then
  echo "[dev] 配置缺失，请分别准备应用和初始化配置，保留已有数据卷" >&2
  exit 4
fi

compose=(docker compose --env-file .env --env-file .env.postgres -f deploy/docker-compose.yml)
# 展开结果含密码，只允许通过管道交给校验进程。失败前不启动任何服务。
if ! "${compose[@]}" config --format json 2>/dev/null | python scripts/check_dev_config.py 2>/dev/null; then
  echo "[dev] 配置校验失败，请核对两份配置、角色与宿主环境" >&2
  exit 4
fi

services=(postgres redis)
if [[ "${1:-}" == "--with-api" ]]; then
  services+=(backend)
fi

stage=start
echo "[dev] 启动: ${services[*]}"
if ! "${compose[@]}" up -d "${services[@]}" >/dev/null 2>&1; then
  echo "[dev] 服务启动失败，已保留现有资源" >&2
  exit 5
fi

stage=health
echo "[dev] 正在查询容器状态..."
# 传入与启动一致的目标。查询故障或超时必须原样返回，不能继续打印成功提示。
if python scripts/check_dev_health.py "${services[@]}" >&2 2>/dev/null; then
  echo "[dev] 容器健康检查通过: ${services[*]}"
else
  status=$?
  case "$status" in
    6|7|130) exit "$status" ;;
    *) echo "[dev] stage=health reason=internal_error 请核对检查脚本与 Python 环境" >&2; exit 1 ;;
  esac
fi

echo
echo "[dev] 启动请求已提交，请单独核对应用身份和服务就绪状态"
echo
echo "下一步："
echo "  核实目标和独立迁移权限后再执行迁移"
if [[ "${1:-}" != "--with-api" ]]; then
  echo "  cd backend && uvicorn app.main:app --reload"
fi
