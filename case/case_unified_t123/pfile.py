"""统一起动文件。

场景输入来自 scenario.py，任务输入来自 task_input.py，
任务相关的初始状态由 state_input.py 落到 state 上。
通过 TASK_TYPE 选择 T1/T2/T3 的顶层任务。
"""

import copy
import json
import math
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
import takeoff_order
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


def _timeline_json(timeline):
    return [
        [qty, None if math.isinf(t) else t]
        for qty, t in timeline
    ]


def export_result_json(task_type, makespan, result, init_resources, final_resources,
                       output_dir, base_time, takeoff_order_data=None):
    payload = {
        'task_type': task_type,
        'makespan': makespan,
        'base_time': base_time,
        'actions': [
            {
                'name': item[0],
                'params': list(item[1:-2]),
                'start': item[-2],
                'end': item[-1],
            }
            for item in result
        ],
        'resources_init': [
            {
                'resource_id': r.resource_id,
                'resource_kind': r.resource_kind,
                'quantity_timeline': _timeline_json(r.quantity_timeline),
            }
            for r in init_resources
        ],
        'resources_final': [
            {
                'resource_id': r.resource_id,
                'resource_kind': r.resource_kind,
                'quantity_timeline': _timeline_json(r.quantity_timeline),
            }
            for r in final_resources
        ],
    }
    if takeoff_order_data is not None:
        payload['takeoff_order'] = takeoff_order_data
    path = os.path.join(output_dir, 'result_%s.json' % task_type)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    return path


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
        TemporalConstraint('RT', 'T_et', 40000),
    ]

    print('任务类型:', task_type)

    result_dir = os.path.join(case_dir, 'result')
    os.makedirs(result_dir, exist_ok=True)

    # 搜索日志：默认写 result/plan_T*.log；PLAN_LOG=0 关闭，PLAN_LOG=路径 可指定文件。
    log_env = os.environ.get('PLAN_LOG', 'auto').strip()
    if log_env.lower() in ('0', 'off', 'false', 'none'):
        plan_log = None
    elif log_env and log_env.lower() not in ('auto', '1', 'on', 'true'):
        plan_log = log_env
    else:
        plan_log = os.path.join(result_dir, 'plan_%s.log' % task_type)
    log_detail = os.environ.get('PLAN_LOG_DETAIL', '0').lower() in (
        '1', 'true', 'on', 'yes')
    try:
        log_every = int(os.environ.get('PLAN_LOG_EVERY', '200'))
    except ValueError:
        log_every = 200
    max_nodes_text = os.environ.get('PLAN_MAX_NODES', '').strip()
    max_nodes = int(max_nodes_text) if max_nodes_text else None
    if plan_log:
        print('搜索日志:', plan_log)

    start_time = time.time()
    try:
        result = TIR_Pyhop.plan(
            state,
            [root],
            constraints,
            verbose=int(os.environ.get('PLAN_VERBOSE', '0')),
            log_path=plan_log,
            log_detail=log_detail,
            log_every=log_every,
            max_nodes=max_nodes,
        )
    except NotImplementedError as exc:
        print('规划器暂不支持该任务：', exc)
        print('详见 README.md 的“规划器当前限制”。')
        return
    elapsed = time.time() - start_time

    print('\n** TimeCost: %.4f s' % elapsed)
    if plan_log:
        print('** 搜索日志:', plan_log)
    if not result:
        print('规划失败')
        return

    makespan = utils.get_finished_time(result)
    print('** Makespan:', makespan)

    takeoff_order_data = None
    if task_type == 'T2':
        try:
            takeoff_order_data = takeoff_order.build_takeoff_order(
                TIR_Pyhop.FINAL_STATE,
                task_input.T2_TAKEOFF_ORDER,
                zone_priority=task_input.T2_ZONE_PRIORITY,
            )
        except ValueError as exc:
            print('** 起飞顺序生成失败:', exc)
        else:
            print('** 起飞顺序:')
            for item in takeoff_order_data['details']:
                print('  %2d. %s (%s, %s, %s)' % (
                    item['order'], item['aircraft'], item['type'],
                    item['zone'], item['position'],
                ))

    print('** 动作 **')
    for item in result:
        print(item)

    print('\n** 资源时间轴 **')
    for resource in TIR_Pyhop.FINAL_STATE.Resource_List:
        print('%s: %s' % (resource.resource_id, resource.quantity_timeline))

    # 所有可视化结果统一放在 case/result 目录，按任务固定文件名覆盖。
    final_resources = getattr(TIR_Pyhop.FINAL_STATE, 'Resource_List', [])
    result_path = export_result_json(
        task_type, makespan, result, resource_list_init, final_resources,
        result_dir, RT_BASE_TIME, takeoff_order_data=takeoff_order_data,
    )
    print('** 结果JSON:', result_path)
    viewer_path = os.path.join(case_dir, 'tools', 'report_viewer.html')
    print('** 甘特图/简令：用浏览器打开 %s，导入 result_%s.json 即可生成。' % (
        viewer_path, task_type,
    ))


if __name__ == '__main__':
    main()
