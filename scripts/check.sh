#!/usr/bin/env bash
# 本地质量门禁：与 CI 跑同一套检查，提交前跑一次。
#
# 用法：
#   ./scripts/check.sh              # lint + format + 单元测试 + 前端类型/格式
#   ./scripts/check.sh --full       # 额外跑前端构建（慢，约 5s）
#   ./scripts/check.sh --backend    # 只跑后端
#   ./scripts/check.sh --frontend   # 只跑前端
#
# 退出码：0 全通过；非 0 表示有检查未通过（不会静默跳过）。
set -uo pipefail

cd "$(dirname "$0")/.."

RUN_BACKEND=1
RUN_FRONTEND=1
FULL=0

for arg in "$@"; do
  case "$arg" in
    --backend) RUN_FRONTEND=0 ;;
    --frontend) RUN_BACKEND=0 ;;
    --full) FULL=1 ;;
    -h | --help)
      sed -n '2,12p' "$0"
      exit 0
      ;;
    *)
      echo "未知参数: $arg（用 --help 查看用法）" >&2
      exit 2
      ;;
  esac
done

fail=0
step() { printf '\n\033[1m==> %s\033[0m\n' "$1"; }
report() {
  if [ "$1" -ne 0 ]; then
    printf '\033[31m[FAIL]\033[0m %s\n' "$2"
    fail=1
  else
    printf '\033[32m[ OK ]\033[0m %s\n' "$2"
  fi
}

if [ "$RUN_BACKEND" -eq 1 ]; then
  step "后端：ruff lint"
  python -m ruff check .
  report $? "ruff check"

  step "后端：ruff format"
  python -m ruff format --check .
  report $? "ruff format --check"

  step "后端：单元测试（不连真实依赖）"
  python -m pytest -m unit -q
  report $? "pytest -m unit"
fi

if [ "$RUN_FRONTEND" -eq 1 ]; then
  if [ ! -d frontend/node_modules ]; then
    printf '\033[33m[SKIP]\033[0m 前端依赖未安装（cd frontend && npm ci），跳过前端检查\n'
  else
    step "前端：类型检查"
    (cd frontend && npm run typecheck --silent)
    report $? "vue-tsc --noEmit"

    step "前端：格式检查"
    (cd frontend && npm run format:check --silent)
    report $? "prettier --check"

    if [ "$FULL" -eq 1 ]; then
      step "前端：构建"
      (cd frontend && npm run build --silent)
      report $? "vite build"
    fi
  fi
fi

echo
if [ "$fail" -ne 0 ]; then
  printf '\033[31m门禁未通过：请修复后再提交（CI 会跑同一套检查）。\033[0m\n'
  exit 1
fi
printf '\033[32m门禁全部通过。\033[0m\n'
