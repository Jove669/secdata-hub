"""Processor 共享组件（P0 空）。

P4/P5 将在此实现：
- template_loader.py：按 (template_id, version) 加载 + 内存缓存 + 版本失效
- errors.py：ParseError（stage/code/detail）与 classify_error 唯一判定入口
- identity.py：幂等键与重复处理短路
"""
