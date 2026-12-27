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
trap 'echo "[dev] stage=$stage reason=interrupted 请复查后台资源后重试" >&2; exit 130' INT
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
  if (( status == 130 )); then exit 130; fi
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

# 由同一进程给启动命令、查询和复核分配剩余时间。只转发经过筛选的消息。
stage=start
if report=$(python - "$@" 2>/dev/null <<'PY'
import sys
sys.path.insert(0, "scripts")
from start_dev import start
raise SystemExit(start(sys.argv[1:] == ["--with-api"]))
PY
); then
  printf '%s\n' "$report"
  if [[ "${1:-}" == "--with-api" ]]; then
    echo "[dev] 容器健康检查通过: postgres redis backend。API 已就绪"
  else
    echo "[dev] 容器健康检查通过: postgres redis"
  fi
else
  status=$?
  case "$status" in
    4|5|6|7|8|130) printf '%s\n' "$report" >&2; exit "$status" ;;
    *) echo "[dev] stage=start reason=internal_error 请核对启动脚本与 Python 环境" >&2; exit 1 ;;
  esac
fi
