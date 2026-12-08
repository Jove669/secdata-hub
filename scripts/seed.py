#!/usr/bin/env python
"""初始化数据脚本（P0 占位）。

P0 刻意不写入任何数据：种子数据属于 P1-02（5 个预置角色 + 权限字典 + 首个平台管理员），
依赖 P1-01 的 users/roles/permissions 迁移。

本脚本当前只打印**计划写入的内容**并以非零码退出，避免"跑了但什么都没做"被误认为成功。

用法：
    python scripts/seed.py --dry-run     # 打印计划，退出码 2
"""

from __future__ import annotations

import argparse
import sys

PLAN = [
    (
        "roles",
        "platform_admin / mssp_admin / delivery_engineer / operations_engineer / customer_viewer",
    ),
    ("permissions", "resource:action 权限字典（DATA_MODEL §3.2）"),
    ("role_permissions", "预置角色 → 权限映射（DATA_MODEL §3.6）"),
    ("users", "首个平台管理员（BOOTSTRAP_ADMIN_USERNAME/PASSWORD，仅首次）"),
]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SecData Hub 初始化数据（P1-02 实现）")
    parser.add_argument("--dry-run", action="store_true", help="只打印计划")
    args = parser.parse_args(argv)

    print("初始化数据尚未实现（计划在 P1-02）。计划写入：")
    for table, desc in PLAN:
        print(f"  - {table}: {desc}")
    print("\n前置条件：P1-01 迁移完成；本脚本必须幂等（ON CONFLICT DO NOTHING）。")
    print("文档：docs/DATA_MODEL.md §3、docs/DEVELOPMENT_PLAN.md P1-02")

    if args.dry_run:
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
