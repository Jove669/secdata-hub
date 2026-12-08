"""Dispatcher 共享组件（P0 空）。

P6 将在此实现：
- outputs/http_output.py、outputs/syslog_output.py（格式待 OPEN-005）
- retry/backoff.py：指数退避与上限
- retry/dead_letter.py、retry/scheduler.py：扫描与并发隔离
"""
