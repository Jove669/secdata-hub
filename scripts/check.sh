#!/usr/bin/env bash
# 本地质量门禁：与 CI 跑同一套检查，提交前跑一次。
#
# 用法：
#   ./scripts/check.sh              # PII 扫描 + lint + format + 单元测试 + 前端类型/格式
#   ./scripts/check.sh --full       # 额外跑前端构建（慢，约 5s）
#   ./scripts/check.sh --backend    # 只跑后端相关（含 PII 扫描）
#   ./scripts/check.sh --frontend   # 只跑前端
#   ./scripts/check.sh --no-pii     # 跳过隐私与凭证扫描
#
# 退出码：0 全通过；非 0 表示有检查未通过（不会静默跳过）。
set -uo pipefail

cd "$(dirname "$0")/.."

RUN_BACKEND=1
RUN_FRONTEND=1
RUN_PII=1
FULL=0

for arg in "$@"; do
  case "$arg" in
    --backend) RUN_FRONTEND=0 ;;
    --frontend) RUN_BACKEND=0 ;;
    --no-pii) RUN_PII=0 ;;
    --full) FULL=1 ;;
    -h | --help)
      sed -n '2,13p' "$0"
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

# ---------------------------------------------------------------------------
# 隐私与凭证扫描
#
# 两类规则：
#   1) 自定义名单 .pii-denylist（本机文件，已被 .gitignore 排除，绝不入库）
#      —— 拦截真实姓名、私人邮箱、学号等"与项目无关但会暴露身份"的字符串。
#      —— 名单本身绝不能进仓库，否则等于换个地方泄露。
#   2) 通用高风险模式（QQ/163 邮箱、私钥、云厂商与 GitHub 令牌）
#
# 扫描范围：工作区已跟踪文件 + **全部历史**（含提交信息）。
# 历史扫描是关键：内容一旦进过某次提交，改文件不会让它消失（见 CHANGELOG 0.2.0）。
#
# 误报处理：在该行任意位置加 `pii-ignore` 注释即可跳过。
# ---------------------------------------------------------------------------
PII_DENYLIST=".pii-denylist"

scan_pii() {
  local hits=0

  if [ -f "$PII_DENYLIST" ]; then
    local rule_no=0 pat
    while IFS= read -r pat || [ -n "$pat" ]; do
      case "$pat" in '' | '#'*) continue ;; esac
      rule_no=$((rule_no + 1))

      local in_files
      in_files=$(git grep -n -I -F -e "$pat" -- . 2>/dev/null | grep -v 'pii-ignore' || true)
      if [ -n "$in_files" ]; then
        printf '  自定义名单第 %d 条命中【工作区文件】：\n%s\n' "$rule_no" "$in_files"
        hits=1
      fi

      # 直接管道统计历史（不落临时文件，避免 mktemp 在受限环境下静默失败）
      local in_hist
      in_hist=$(git log --all -p --format="%B" 2>/dev/null | grep -F -c -e "$pat" || true)
      if [ "${in_hist:-0}" -gt 0 ] 2>/dev/null; then
        printf '  自定义名单第 %d 条命中【历史提交】%s 处（改文件没用，需要重写历史）\n' \
          "$rule_no" "$in_hist"
        hits=1
      fi
    done <"$PII_DENYLIST"
  else
    printf '\033[33m[WARN]\033[0m 未找到 %s，跳过自定义名单（可 cp %s.example %s 后填写）\n' \
      "$PII_DENYLIST" "$PII_DENYLIST" "$PII_DENYLIST"
  fi

  local -a generic_patterns=(
    '[A-Za-z0-9._%+-]+@(qq|163|126|sina|sohu|foxmail|yeah)\.(com|net|cn)'
    'BEGIN [A-Z ]*PRIVATE KEY'
    'AKIA[0-9A-Z]{16}'
    'gh[pousr]_[A-Za-z0-9]{36,}'
    'AIza[0-9A-Za-z_-]{35}'
  )

  local p found in_hist
  for p in "${generic_patterns[@]}"; do
    found=$(git grep -n -I -E -e "$p" -- . 2>/dev/null \
      | grep -v 'pii-ignore' \
      | grep -v 'package-lock.json' || true)
    if [ -n "$found" ]; then
      printf '  通用规则命中【工作区文件】[%s]：\n%s\n' "$p" "$found"
      hits=1
    fi

    in_hist=$(git log --all -p --format="%B" 2>/dev/null | grep -E -c -e "$p" || true)
    if [ "${in_hist:-0}" -gt 0 ] 2>/dev/null; then
      printf '  通用规则命中【历史提交】[%s] %s 处\n' "$p" "$in_hist"
      hits=1
    fi
  done

  return "$hits"
}

if [ "$RUN_PII" -eq 1 ]; then
  step "隐私与凭证扫描（工作区 + 全部历史）"
  scan_pii
  report $? "PII / secret scan"
fi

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
