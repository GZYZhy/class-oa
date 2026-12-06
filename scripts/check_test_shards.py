"""检查 CI 分片清单是否完整且互斥，不运行任何测试。"""
import json
import sys
from pathlib import Path

paths = sorted(Path(sys.argv[1]).rglob('shard-manifest.json'))
if not paths:
    raise SystemExit('没有找到分片清单')
records = [json.loads(path.read_text()) for path in paths]
count = records[0]['count']
if len(records) != count or {r['index'] for r in records} != set(range(count)):
    raise SystemExit('分片清单缺失或索引重复')
all_ids = records[0]['all']
if not all(r['all'] == all_ids and r['count'] == count for r in records):
    raise SystemExit('各 runner 收集的用例不一致')
selected = [node for r in records for node in r['selected']]
if len(selected) != len(set(selected)) or set(selected) != set(all_ids):
    raise SystemExit('用例有遗漏或重复')
print(f'{count} 个分片完整覆盖 {len(all_ids)} 个用例，无遗漏、无重复')
