"""开发脚本测试共用的独立子进程环境。"""

import os
import shutil
import sys
from pathlib import Path


def process_env():
    env = {
        k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATH") if k in os.environ
    }
    env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env["PATH"]
    env["PYTHONUTF8"] = "1"
    return env


def bash_path():
    if sys.platform == "win32":
        # Windows 系统同名命令可能指向 WSL，本组用 Git Bash 运行临时工作区。
        root = Path(shutil.which("git")).resolve().parents[1]
        if root.name.lower() in {"mingw64", "mingw32", "ucrt64"}:
            root = root.parent
        return root / "bin" / "bash.exe"
    return "bash"
