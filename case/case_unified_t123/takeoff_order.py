"""T2 起飞顺序后处理。

输入 T2 规划完成后的最终布列（state.aircraft 的最终 pos）、机型序列和
跨区域优先级，输出满足以下约束的飞机起飞顺序：

- 机型序列是硬约束：第 i 架飞机的型号必须等于 type_sequence[i]；
- 机位出依赖是硬约束：RULES.exit_deps(slot) 上的飞机必须先于本机位飞机；
- zone_priority 是候选排序偏好：例如 P3 > P2 > P1；
- 必要时回溯，避免贪心在后续位置找不到匹配型号。

本模块不修改规划状态，也不属于 T2 的 HTN 领域方法。
"""

from __future__ import annotations

import re
from functools import lru_cache

import resource_rules


def _natural_key(text):
    return tuple(
        (0, int(part)) if part.isdigit() else (1, part)
        for part in re.split(r'(\d+)', str(text))
        if part
    )


def _zone_of(slot):
    return str(slot).split('-', 1)[0]


def _zone_rank(slot, zone_priority):
    zone = _zone_of(slot)
    try:
        return zone_priority.index(zone)
    except ValueError:
        return len(zone_priority)


def build_takeoff_order(final_state, type_sequence,
                        zone_priority=('P3', 'P2', 'P1'),
                        rules=None):
    """从最终布列生成满足机型序列与出依赖的起飞顺序。

    :returns: dict:
        {
            'type_sequence': [...],
            'zone_priority': [...],
            'sequence': [aircraft_id, ...],
            'details': [
                {'order': 1, 'aircraft': ..., 'type': ...,
                 'zone': ..., 'position': ...}, ...
            ],
        }
    """
    if rules is None:
        rules = resource_rules.get_rules()

    type_sequence = list(type_sequence or ())
    zone_priority = tuple(zone_priority or ())
    if not type_sequence:
        raise ValueError('T2 takeoff order requires a non-empty type_sequence')

    # 只取停在保障机位上的飞机；T2 最终布列中的 A 型飞机也会被包含。
    slot_ids = set(getattr(final_state, 'slot_resources', {}))
    pos_to_aircraft = {}
    for ac, info in final_state.aircraft.items():
        pos = info.get('pos')
        if pos not in slot_ids:
            continue
        if pos in pos_to_aircraft:
            raise ValueError(
                'multiple aircraft at slot %s: %s, %s' % (
                    pos, pos_to_aircraft[pos], ac))
        pos_to_aircraft[pos] = ac

    if len(pos_to_aircraft) != len(type_sequence):
        raise ValueError(
            'aircraft count %d != type_sequence length %d' % (
                len(pos_to_aircraft), len(type_sequence)))

    aircraft_to_pos = {ac: pos for pos, ac in pos_to_aircraft.items()}
    positions = sorted(pos_to_aircraft, key=_natural_key)
    pos_index = {pos: i for i, pos in enumerate(positions)}
    aircrafts = [pos_to_aircraft[pos] for pos in positions]
    aircraft_types = [
        final_state.aircraft[ac]['type'] for ac in aircrafts
    ]

    # 出依赖边：dep 上的飞机 -> 本机位上的飞机，仅保留最终布列中占用的机位。
    dep_indices = []
    for pos in positions:
        dep_indices.append(tuple(
            pos_index[dep]
            for dep in rules.exit_deps(pos)
            if dep in pos_index
        ))

    @lru_cache(maxsize=None)
    def dfs(done_mask, index):
        if index == len(type_sequence):
            return ()
        need_type = type_sequence[index]
        candidates = []
        for i, pos in enumerate(positions):
            bit = 1 << i
            if done_mask & bit:
                continue
            if aircraft_types[i] != need_type:
                continue
            if any(not (done_mask & (1 << dep)) for dep in dep_indices[i]):
                continue
            candidates.append(i)

        candidates.sort(key=lambda i: (
            _zone_rank(positions[i], zone_priority),
            _natural_key(positions[i]),
        ))

        for i in candidates:
            rest = dfs(done_mask | (1 << i), index + 1)
            if rest is not None:
                return (i,) + rest
        return None

    picked = dfs(0, 0)
    if picked is None:
        raise ValueError(
            'no takeoff order satisfies type_sequence %r, exit dependencies '
            'and zone_priority %r' % (type_sequence, zone_priority))

    sequence = []
    details = []
    for order, i in enumerate(picked, start=1):
        pos = positions[i]
        ac = aircrafts[i]
        sequence.append(ac)
        details.append({
            'order': order,
            'aircraft': ac,
            'type': final_state.aircraft[ac]['type'],
            'zone': _zone_of(pos),
            'position': pos,
        })

    return {
        'type_sequence': type_sequence,
        'zone_priority': list(zone_priority),
        'sequence': sequence,
        'details': details,
    }
