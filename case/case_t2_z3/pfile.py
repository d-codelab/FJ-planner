"""T2 起飞准备 —— HTN 分解 + Z3 约束引擎算例入口。

用法：
    python case/case_t2_z3/pfile.py
    python case/case_t2_z3/pfile.py --no-interference
    python case/case_t2_z3/pfile.py --optimize
"""

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import data
import domain
from planner import solve
from z3_engine import Z3Engine


def print_plan(title, tasks, assignment, times):
    by_key = {t['key']: t for t in tasks}
    print('\n== %s ==' % title)
    makespan = 0
    for key in sorted(assignment, key=lambda k: times[k][0]):
        task = by_key[key]
        start, end = times[key]
        makespan = max(makespan, end)
        print('  %-4s  %-5s -> %-3s  [%5d, %5d)  dur=%d' % (
            task['aircraft'], task['from_slot'], assignment[key],
            start, end, task['duration']))
    print('  makespan = %d' % makespan)

    occupancy = {}
    for key, slot in assignment.items():
        occupancy.setdefault(slot, []).append(times[key])
    print('  slot occupancy:')
    for slot in sorted(occupancy):
        windows = ', '.join('[%d,%d)' % w for w in sorted(occupancy[slot]))
        print('    %-3s %s' % (slot, windows))


def print_interference(assignment, times, interference):
    if not interference:
        print('\n== Interference ==\n  disabled')
        return
    print('\n== Interference-derived blocked windows ==')
    by_slot = {}
    for key, slot in assignment.items():
        by_slot.setdefault(slot, []).append(key)
    for outer, inners in sorted(interference.items()):
        for outer_key in by_slot.get(outer, ()):
            start, end = times[outer_key]
            for inner in inners:
                print('  %-3s occupied [%d,%d) -> %-3s unavailable' % (
                    outer, start, end, inner))


def main(argv=None):
    parser = argparse.ArgumentParser(
        description='T2 takeoff preparation: HTN decomposition + Z3 engine')
    parser.add_argument('--no-interference', action='store_true',
                        help='关闭示例干涉关系，观察基础排程')
    parser.add_argument('--raw', action='store_true',
                        help='直接展示增量 Solver 的可行模型（不优化，时间可能不紧凑）')
    args = parser.parse_args(argv)

    state = data.build_state()
    interference = {} if args.no_interference else state['interference']
    tasks, precedences = domain.decompose(state)

    engine = Z3Engine(data.HORIZON, interference=interference)
    engine.declare(
        tasks,
        precedences,
        pool_keys=[t['key'] for t in tasks],
        pool_capacity=state['tug_capacity'],
    )

    assignment = solve(engine, tasks, domain.candidates, state)
    if assignment is None:
        print('No feasible plan.')
        return 1

    raw_times = engine.model_times()
    suffix = ' (no interference)' if args.no_interference else ''

    if args.raw:
        times = raw_times
        title = 'HTN + Z3 feasible model (raw)' + suffix
    else:
        # Solver 只保证可行；用 Optimize 在固定分配上给出紧凑/偏好的时间
        times = engine.optimize_fixed(
            assignment,
            outer_slots=data.OUTER_SLOTS,
            inner_slots=data.INNER_SLOTS,
        )
        if times is None:
            times = raw_times
            title = 'HTN + Z3 feasible model (raw fallback)' + suffix
        else:
            title = 'HTN + Z3 plan (Optimize: makespan + outer-first soft)' + suffix

    print_plan(title, tasks, assignment, times)
    print_interference(assignment, times, interference)
    return 0


if __name__ == '__main__':
    sys.exit(main())
