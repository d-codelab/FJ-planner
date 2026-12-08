"""波次轮转结果的独立校验（只读，不修改任何模块或 pfile）。

用法（在本目录执行，先跑过 pfile.py 生成 result.txt）：
    python -B check_plan.py

校验内容：
1. 同一架飞机的起飞早于降落；
2. 各资源时间轴不出现负可用量（说明没有超容量占用）；
3. 按时刻排序输出动作序列与资源占用，供人工核对。
"""

import os
import sys

from pfile import build_state
from process_module.resource_process import get_quantity_at_time


CASE_DIR = os.path.dirname(os.path.abspath(__file__))
RESULT_PATH = os.path.join(CASE_DIR, 'result.txt')


def load_actions():
    """从 result.txt 读取形如 ('Land', 'A01', None, 9000, 9060) 的动作行。"""
    actions = []
    if not os.path.exists(RESULT_PATH):
        return actions
    with open(RESULT_PATH, encoding='utf-8') as handle:
        for line in handle:
            line = line.strip()
            if not line.startswith('('):
                continue
            try:
                value = eval(line, {'__builtins__': {}}, {})
            except (SyntaxError, ValueError):
                continue
            if isinstance(value, tuple) and len(value) >= 4:
                actions.append(value)
    return actions


def check_temporal(actions):
    """同一架飞机：起飞时刻不晚于降落时刻。"""
    problems = []
    takeoff, landing = {}, {}
    for action in actions:
        name, ac, start = action[0], action[1], action[-2]
        if name == 'Takeoff':
            takeoff[ac] = start
        elif name == 'Land':
            landing[ac] = start
    for ac, land_start in landing.items():
        if ac in takeoff and land_start < takeoff[ac]:
            problems.append(f'{ac} 的降落时刻 {land_start:g} 早于起飞时刻 {takeoff[ac]:g}')
    return problems


def load_timelines():
    """从 result.txt 读取形如 `** 充电口6/270V : [(0, 0), (4, inf)]` 的资源时间轴。"""
    timelines = {}
    if not os.path.exists(RESULT_PATH):
        return timelines
    marker = '** '
    with open(RESULT_PATH, encoding='utf-8') as handle:
        for line in handle:
            line = line.strip()
            if not line.startswith(marker) or ' : ' not in line:
                continue
            name, _, value = line[len(marker):].partition(' : ')
            try:
                timeline = eval(value, {'__builtins__': {}}, {'inf': float('inf')})
            except (SyntaxError, ValueError):
                continue
            timelines[name] = timeline
    return timelines


def check_resource_usage(timelines):
    """资源可用量不得为负，也不得超过容量。

    超过容量通常意味着对“从未占用过”的位置做了释放（搜索顺序与时间顺序不一致时会
    出现），这是最隐蔽的一类错误：结果看起来可行，但资源被凭空多归还了一份。
    """
    problems = []
    for resource_id, timeline in timelines.items():
        for quantity, moment in timeline:
            if quantity < 0:
                problems.append(
                    '%s 在 %g 的可用量为 %g（超容量占用）' % (resource_id, moment, quantity))
    return problems


def check_capacity_overflow(timelines, capacity):
    """按配置里的容量上限，检查每条时间轴是否超出容量。"""
    problems = []
    for resource_id, timeline in timelines.items():
        limit = capacity.get(resource_id)
        if limit is None:
            continue
        for quantity, moment in timeline:
            if quantity > limit:
                problems.append(
                    '%s 在 %g 的可用量为 %g，超过容量 %g'
                    % (resource_id, moment, quantity, limit))
    return problems


def check_initial_occupancy(state):
    """初始停在机位上的飞机，对应机位初始可用量应为 0（已被占用）。"""
    problems = []
    for ac, info in state.aircraft.items():
        resource = state.position_resources.get(info['pos'])
        if resource is None:
            problems.append(f'{ac} 的初始位置 {info["pos"]} 未登记')
            continue
        if get_quantity_at_time(resource.quantity_timeline, 0) != 0:
            problems.append(
                f'{ac} 停在 {info["pos"]}，但该位置初始可用量不是 0')
        if state.slot_owner.get(info['pos']) != ac:
            problems.append(f'{info["pos"]} 的占用方不是 {ac}')
    return problems


def main():
    state = build_state()
    actions = load_actions()
    if not actions:
        print('没有读到动作序列，请先运行：python -B pfile.py')
        return 1

    timed = [action for action in actions if action[-2] != action[-1]]
    makespan = max(action[-1] for action in actions)

    print('动作数：%d（其中有时长 %d 个）' % (len(actions), len(timed)))
    print('Makespan：%g' % makespan)

    print('\n动作序列（按开始时刻排序）：')
    for action in sorted(actions, key=lambda item: (item[-2], item[-1])):
        name, ac = action[0], action[1]
        start, end = action[-2], action[-1]
        span = '' if start == end else f'{start:>7.0f} ~ {end:<7.0f}'
        print(f'  {span:<18} {name:<14} {ac}')

    problems = []
    problems += check_temporal(actions)
    timelines = load_timelines()
    problems += check_resource_usage(timelines)
    capacity = {rid: resource.capacity for rid, resource in state.resource_by_id.items()}
    problems += check_capacity_overflow(timelines, capacity)
    problems += check_initial_occupancy(state)

    if timelines:
        print('\n发生变化的资源时间轴：')
        for resource_id, timeline in sorted(timelines.items()):
            print(f'  {resource_id:<16} {timeline}')

    if problems:
        print('\n发现问题：')
        for item in problems:
            print('  -', item)
        return 1

    print('\n时序与资源容量检查通过。')
    return 0


if __name__ == '__main__':
    sys.exit(main())
