"""统一起动文件。

场景输入来自 scenario.py，任务输入来自 task_input.py，
任务相关的初始状态由 state_input.py 落到 state 上。
通过 TASK_TYPE 选择 T1/T2/T3 的顶层任务。
"""

import copy
import datetime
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
import state_input
import task_input
import htn_planner.TIR_Pyhop as TIR_Pyhop
import htn_planner.plan_utils as utils
from process_module.temporal_process import TemporalConstraint


# ====== 在这里选择任务 ======
# 可选：'T1' / 'T2' / 'T3'
TASK_TYPE = 'T3'

# ====== 简令基准时刻：规划基准时间 RT 对应的业务时间，格式要求 HH:MM ======
RT_BASE_TIME = '06:00'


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
        return {
            'TaskName': 'TakeoffPreparation',
            'Parameters': [task_input.T2_TAKEOFF_ORDER],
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

    state = scenario.build_state()
    # 规划会就地修改资源时间轴；在套用任务初始状态前留一份名义容量基线，
    # 供甘特图计算“初始可用 - 最终可用”的占用曲线。
    resource_list_init = copy.deepcopy(state.Resource_List)
    state_input.apply_task_state(state, task_type, task_input)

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

    # 同一次运行的甘特图与简令共用一个时间戳，便于配对归档。
    output_stamp = datetime.datetime.now().strftime('%m%d_%H_%M_%S')

    # 生成“最后一次运行结果”的甘特图（独立工具，规划器本身不依赖它）。
    # PLAN_GANTT=0 可关闭；matplotlib 缺失时只提示，不影响规划结果。
    try:
        from utils.gantt_visualize_unified import visualize_gantt

        final_resources = getattr(TIR_Pyhop.FINAL_STATE, 'Resource_List', [])
        gantt_path = visualize_gantt(
            result,
            resource_list_init,
            final_resources,
            case_dir,
            output_name='gantt_%s_%s.png' % (task_type, output_stamp),
            task_type=task_type,
        )
        if gantt_path:
            print('** 甘特图:', gantt_path)
    except Exception as exc:  # 可视化失败不应影响规划结果
        print('** 甘特图生成失败:', exc)

    # 生成“最后一次运行结果”的简令（独立工具，规划器本身不依赖它）。
    # 基准时刻由本文件的 RT_BASE_TIME 显式传入。
    # 增加 `write_file=False` 时返回文本。
    try:
        from utils.briefing_generate_unified import generate_briefing

        briefing_path = generate_briefing(
            result,
            resource_list_init,
            getattr(TIR_Pyhop.FINAL_STATE, 'Resource_List', []),
            case_dir,
            output_name='briefing_%s_%s.txt' % (task_type, output_stamp),
            task_type=task_type,
            base_time=RT_BASE_TIME,
        )
        if briefing_path:
            print('** 简令:', briefing_path)
    except Exception as exc:  # 简令失败不应影响规划结果
        print('** 简令生成失败:', exc)


if __name__ == '__main__':
    main()
