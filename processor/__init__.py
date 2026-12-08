"""Processor 进程：解析与标准化（P0 仅入口占位）。

职责边界见 docs/ARCHITECTURE.md §4.3 与 processor/README.md：
消费 Streams、加载模板版本、解析/映射/校验、写标准事件或隔离、更新状态、ACK。
**不接收日志、不改下游、不修改模板配置。**
"""

__version__ = "0.1.0"
