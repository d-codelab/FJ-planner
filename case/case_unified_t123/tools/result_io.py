"""读取 pfile.py 导出的 result_*.json。

本模块只依赖 JSON 和标准库，不导入 domain、scenario 或规划器。
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass

CASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_RESULT_DIR = os.path.join(CASE_DIR, 'result')


@dataclass(frozen=True)
class SimpleResource:
    resource_id: str
    resource_kind: str
    quantity_timeline: tuple


def _timeline(raw):
    out = []
    for qty, t in raw:
        out.append((qty, float('inf') if t is None else t))
    return tuple(out)


def _resource(raw):
    return SimpleResource(
        resource_id=raw['resource_id'],
        resource_kind=raw.get('resource_kind', ''),
        quantity_timeline=_timeline(raw.get('quantity_timeline', ())),
    )


def load_result(path):
    with open(path, encoding='utf-8') as f:
        data = json.load(f)

    actions = [
        (
            item['name'],
            *item.get('params', ()),
            item['start'],
            item['end'],
        )
        for item in data.get('actions', ())
    ]
    resources_init = [_resource(r) for r in data.get('resources_init', ())]
    resources_final = [_resource(r) for r in data.get('resources_final', ())]

    return {
        'task_type': data.get('task_type', 'T3'),
        'makespan': data.get('makespan'),
        'base_time': data.get('base_time', '06:00'),
        'actions': actions,
        'resources_init': resources_init,
        'resources_final': resources_final,
    }
