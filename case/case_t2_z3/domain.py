"""T2 起飞准备的 HTN 分解与候选生成。

与 TIR_Pyhop 的 domain 约定一致：
- 方法负责把复合任务分解成原子任务，并给出结构性的时间先后关系；
- provider 负责"当前状态下按偏好有哪些候选"，这里按机位深度从近到远。
"""

import data


def decompose(state):
    """TakeoffPreparation -> TowTransfer x N。

    返回 tasks 与结构性先后约束 (before_key, after_key)。
    时间先后来自临时位出依赖；目标机位由搜索阶段实例化。
    """
    tasks = []
    for ac, info in state['aircraft'].items():
        tasks.append({
            'key': 'tow_%s' % ac,
            'aircraft': ac,
            'type': info['type'],
            'from_slot': info['pos'],
            'duration': data.DURATION,
        })

    precedences = []
    for temp_slot, deps in state['exit_deps'].items():
        ac = state['temp_owner'][temp_slot]
        for dep_slot in deps:
            dep_ac = state['temp_owner'][dep_slot]
            precedences.append(('tow_%s' % dep_ac, 'tow_%s' % ac))

    return tasks, precedences


def candidates(state, task):
    """目标机位候选：型号匹配，按深度从近到远（体现"最近机位"偏好）。"""
    ac_type = task['type']
    slots = [s for s, t in state['slot_type'].items() if t == ac_type]
    return sorted(slots, key=lambda s: (state['slot_depth'][s], s))
