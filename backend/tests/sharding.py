"""将完整收集结果轮流分到独立 CI 作业，不改变单个测试的数据隔离。"""
import json
from pathlib import Path

import pytest


def pytest_addoption(parser):
    parser.addoption('--shard-count', type=int, default=1, help='分片总数')
    parser.addoption('--shard-index', type=int, default=0, help='当前分片，从 0 开始')
    parser.addoption('--shard-manifest', default='', help='输出收集结果，供覆盖检查使用')


def pytest_collection_modifyitems(config, items):
    count = config.getoption('--shard-count')
    index = config.getoption('--shard-index')
    if count < 1 or not 0 <= index < count:
        raise pytest.UsageError('分片总数必须为正，索引必须在 [0, 总数) 内')
    # 按 nodeid 排序，跨 runner 的收集顺序保持一致；相邻用例分到不同作业。
    ordered = sorted(items, key=lambda item: item.nodeid)
    selected = ordered[index::count]
    selected_ids = {item.nodeid for item in selected}
    deselected = [item for item in ordered if item.nodeid not in selected_ids]
    manifest = config.getoption('--shard-manifest')
    if manifest:
        Path(manifest).write_text(json.dumps({
            'all': [item.nodeid for item in ordered],
            'selected': [item.nodeid for item in selected],
            'count': count, 'index': index,
        }, ensure_ascii=False, indent=2), encoding='utf-8')
    items[:] = selected
    config.hook.pytest_deselected(items=deselected)
    reporter = config.pluginmanager.get_plugin('terminalreporter')
    if reporter:
        reporter.write_line(f'分片 {index + 1}/{count}：执行 {len(selected)}/{len(ordered)} 个用例')
