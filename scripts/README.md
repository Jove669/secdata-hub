# scripts —— 开发与运维脚本

> 状态：**空目录**（P0 起逐步填充）
> 上级：[README](../README.md)

## 计划内容

| 目录/脚本 | 用途 | 阶段 |
|---|---|---|
| `dev.sh` | 启动开发环境、跑迁移、造种子数据 | P0 |
| `migrate.sh` | `alembic upgrade head` 封装（含空库校验） | P0 |
| `seed.py` | 种子数据：角色、权限、演示租户/设备/模板 | P0–P1 |
| `e2e/` | 端到端测试驱动（对应 `TC-E2E-*`） | P8 |
| `perf/run_load.py` | 压测脚本（对应 `TEST_PLAN §6`） | P8 |
| `drills/drill.py --case DR-xx` | 故障演练注入与校验 | P5、P8 |
| `backup.sh` / `restore.sh` | 备份与恢复（必须实测过一次 restore） | P8 |

## 规则

- 脚本必须可重复执行（幂等），失败要有明确非零退出码，不用 `set -e` 掩盖真实错误位置。
- 不允许在脚本里硬编码密码、Token、客户信息；一律从 `.env` 读取。
- 任何会删除数据的脚本，执行前必须打印将要删除的对象并要求显式确认参数（如 `--yes`）。
