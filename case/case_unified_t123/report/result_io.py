"""读取 pfile.py 导出的 result.json。

本模块只依赖结果 JSON，不导入 domain、状态或规划器，
因此后处理程序与具体规划算法无关。
"""

import json
import os
import re

CASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_RESULT = os.path.join(CASE_DIR, 'output', 'result.json')
DEFAULT_OUTPUT_DIR = os.path.join(CASE_DIR, 'output')


def load_result(path=None):
    path = path or DEFAULT_RESULT
    with open(path, 'r', encoding='utf-8') as f:
        data = json.load(f)

    actions = []
    for raw in data.get('actions', []):
        actions.append({
            'name': raw['name'],
            'params': list(raw.get('params', [])),
            'start': float(raw['start']),
            'end': float(raw['end']),
        })
    actions.sort(key=lambda a: (a['start'], a['end'], a['name']))

    data['actions'] = actions
    data['makespan'] = float(data.get('makespan', 0))
    return data


def aircraft_of(action):
    params = action.get('params') or []
    if params and isinstance(params[0], str) and re.match(r'^[A-Za-z]+\d+$', params[0]):
        return params[0]
    return '任务'


def group_by_aircraft(actions):
    groups = {}
    for action in actions:
        groups.setdefault(aircraft_of(action), []).append(action)
    for items in groups.values():
        items.sort(key=lambda a: (a['start'], a['end']))
    return dict(sorted(groups.items()))


def params_text(action):
    return ', '.join('-' if p is None else str(p) for p in action.get('params', []))


def fmt_time(value):
    value = float(value)
    if abs(value - round(value)) < 1e-9:
        return str(int(round(value)))
    return ('%.2f' % value).rstrip('0').rstrip('.')


def fmt_duration(start, end):
    return fmt_time(float(end) - float(start))
