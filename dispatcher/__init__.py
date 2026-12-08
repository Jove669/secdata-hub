"""Dispatcher 进程：下游转发（P0 仅入口占位）。

职责边界见 docs/ARCHITECTURE.md §4.4 与 dispatcher/README.md：
扫描待投递事件、按目标路由、HTTP/Syslog 发送、退避重试、死信、投递记录。
**不重新解析、不改事件内容、不回滚已生成的事件。**
"""

__version__ = "0.1.0"
