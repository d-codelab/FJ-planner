"""统一起动文件。

场景输入来自 scenario.py；
任务输入分别来自 inputs/t1.py、inputs/t2.py、inputs/t3.py。
通过 TASK_TYPE 选择任务，并导出 output/result.json 供后处理程序使用。
"""

import json
import os
import sys
import time

case_dir = os.path.dirname(os.path.abspath(__file__))
case_root = os.path.dirname(case_dir)
project_root = os.path.dirname(case_root)
sys.path.insert(0, project_root)
sys.path.insert(0, case_dir)

import domain
import scenario
import htn_planner.TIR_Pyhop as TIR_Pyhop
import htn_planner.plan_utils as utils
from inputs import load
from process_module.temporal_process import TemporalConstraint


# ====== 在这里选择任务 ======
# 可选：'T1' / 'T2' / 'T3'，也可用环境变量 TASK_TYPE 覆盖
TASK_TYPE = os.environ.get('TASK_TYPE', 'T3').upper()


def build_root(task):
    return {
        'TaskName': task.ROOT_TASK,
        'Parameters': [task.PARAMETERS],
        'StartTime': 'T_st',
        'EndTime': 'T_et',
        'ResourceDemand': {},
    }


def export_result(task_type, makespan, result):
    actions = []
    for item in result:
        actions.append({
            'name': item[0],
            'params': list(item[1:-2]),
            'start': item[-2],
            'end': item[-1],
        })

    payload = {
        'task_type': task_type,
        'makespan': makespan,
        'actions': actions,
    }

    output_dir = os.path.join(case_dir, 'output')
    os.makedirs(output_dir, exist_ok=True)
    task_path = os.path.join(output_dir, 'result_%s.json' % task_type)
    latest_path = os.path.join(output_dir, 'result.json')
    for path in (task_path, latest_path):
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
    return latest_path


def main():
    task_type = TASK_TYPE.upper()
    if task_type not in ('T1', 'T2', 'T3'):
        raise SystemExit('TASK_TYPE must be T1/T2/T3')

    task = load(task_type)
    state = scenario.build_state(task_type)
    task.apply_state(state)

    root = build_root(task)
    constraints = [
        TemporalConstraint('T_st', 'RT', 0),
        TemporalConstraint('RT', 'T_et', 20000),
    ]

    print('任务类型:', task_type)
    start_time = time.time()
    try:
        result = TIR_Pyhop.plan(
            state,
            [root],
            constraints,
            verbose=int(os.environ.get('PLAN_VERBOSE', '0')),
        )
    except NotImplementedError as exc:
        print('规划器暂不支持该任务：', exc)
        print('详见 README.md 的“规划器当前限制”。')
        return
    elapsed = time.time() - start_time

    print('\n** TimeCost: %.4f s' % elapsed)
    if not result:
        print('规划失败')
        return

    makespan = utils.get_finished_time(result)
    print('** Makespan:', makespan)

    result_path = export_result(task_type, makespan, result)
    print('结果已写入：', result_path)
    print('甘特图：python report/gantt.py')
    print('简令：  python report/briefing.py')


if __name__ == '__main__':
    main()
