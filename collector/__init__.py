"""Collector 进程：日志接入（P0 仅入口占位）。

职责边界见 docs/ARCHITECTURE.md §4.1 与 collector/README.md：
接收 Syslog UDP/TCP 与 HTTP、framing、来源识别、限流、写 raw_events、入队。
**不解析业务字段，不发下游。**
"""

__version__ = "0.1.0"
