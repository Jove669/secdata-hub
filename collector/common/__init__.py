"""Collector 共享组件（P0 空）。

P3 将在此实现：
- framing.py：NewlineFramer / OctetCountingFramer（半包、粘包、超长）
- queue.py：有界队列与背压
- source_resolver.py：来源识别（device_id 归属，依赖 OPEN-001 定稿）
- raw_writer.py：raw_events 写入（依赖 OPEN-002 定稿）
"""
