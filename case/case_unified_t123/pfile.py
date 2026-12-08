"""统一起动文件。

场景输入来自 scenario.py，任务输入来自 task_input.py。
通过 TASK_TYPE 选择 T1/T2/T3 的顶层任务。
"""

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
import task_input
import htn_planner.TIR_Pyhop as TIR_Pyhop
import htn_planner.plan_utils as utils
from process_module.temporal_process import TemporalConstraint


# ====== 在这里选择任务 ======
# 可选：'T1' / 'T2' / 'T3'
TASK_TYPE = 'T3'


def build_root(task_type, state):
    if task_type == 'T1':
        return {
            'TaskName': 'LargeScaleRecovery',
            'Parameters': [task_input.T1_WAVES],
            'StartTime': 'T_st',
            'EndTime': 'T_et',
            'ResourceDemand': {},
        }

    if task_type == 'T2':
        sequence = task_input.T2_TAKEOFF_ORDER
        state.sorties = {
            'S%02d' % (i + 1): {'aircraft': None}
            for i in range(len(sequence))
        }
        # 机位本身只有起飞顺序；具体型号由飞行计划的起飞顺序决定
        state.takeoff_slot_type = {}
        for slot in state.takeoff_slot_sequence:
            order = state.takeoff_order[slot]
            if order <= len(sequence):
                state.takeoff_slot_type[slot] = sequence[order - 1]
        return {
            'TaskName': 'TakeoffPreparation',
            'Parameters': [sequence],
            'StartTime': 'T_st',
            'EndTime': 'T_et',
            'ResourceDemand': {},
        }

    return {
        'TaskName': 'WaveRotation',
        'Parameters': [task_input.T3_WAVE_PLAN],
        'StartTime': 'T_st',
        'EndTime': 'T_et',
        'ResourceDemand': {},
    }


def main():
    task_type = TASK_TYPE.upper()
    if task_type not in ('T1', 'T2', 'T3'):
        raise SystemExit('TASK_TYPE must be T1/T2/T3')

    state = scenario.build_state(task_type)

    if task_type == 'T1':
        for wave in task_input.T1_WAVES:
            for item in wave['aircraft']:
                state.aircraft[item['id']]['inbound'] = item['inbound']
                state.aircraft[item['id']]['landing_time'] = item['landing_time']

    root = build_root(task_type, state)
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

    print('** Makespan:', utils.get_finished_time(result))
    print('** 动作 **')
    for item in result:
        print(item)

    print('\n** 资源时间轴 **')
    for resource in TIR_Pyhop.FINAL_STATE.Resource_List:
        print('%s: %s' % (resource.resource_id, resource.quantity_timeline))


if __name__ == '__main__':
    main()
