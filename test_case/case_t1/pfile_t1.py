# pfile_t1.py —— T1 大规模回收的可执行问题实例
# 3 波 × 每波 4 架，每波 1 架入库；所有飞机先到舰首临时位，入库飞机再牵引到升降梯并入库。

import os
import sys
import time

# 当前文件在 FJ-planner/test_case/case_t1/ 下
case_dir = os.path.dirname(os.path.abspath(__file__))
test_case_dir = os.path.dirname(case_dir)
project_root = os.path.dirname(test_case_dir)
sys.path.insert(0, project_root)
sys.path.insert(0, case_dir)

import domain_t1
import htn_planner.TIR_Pyhop as TIR_Pyhop
import htn_planner.plan_utils as utils
from process_module.resource_process import ResourceModel
from process_module.temporal_process import TemporalConstraint


# ---------------------------------------------------------------------------
# 1. 初始状态
# ---------------------------------------------------------------------------

state = TIR_Pyhop.State('state0')

wave_specs = [
    ('W1', 0, 300, ['A01', 'A02', 'A03', 'A04']),
    ('W2', 1800, 300, ['A05', 'A06', 'A07', 'A08']),
    ('W3', 3600, 300, ['A09', 'A10', 'A11', 'A12']),
]

state.wave_order = [w[0] for w in wave_specs]
state.waves = {}
state.aircraft = {}
state.slots = {'LA1': {'kind': 'landing_area', 'occupied_by': None, 'reserved_by': None}}
state.move_time = {}

# 舰首临时位与升降梯位：位置由规划器分配，这里只提供候选机位。
for i in range(1, 13):
    state.slots['TEMP_%d' % i] = {'kind': 'temp', 'occupied_by': None, 'reserved_by': None}
state.slots['ELEV_1'] = {'kind': 'elevator', 'occupied_by': None, 'reserved_by': None}

for wave, T, dt, aircrafts in wave_specs:
    state.waves[wave] = {
        'T': T,
        'dt': dt,
        'has_inbound': True,
        'aircraft': aircrafts,
    }
    for i, ac in enumerate(aircrafts):
        support = 'inbound' if i == 3 else 'normal'
        state.aircraft[ac] = {
            'type': '15',
            'wave': wave,
            'pos': 'AIR',
            'support': support,
            'target_slot': None,
            'hangar_status': 'none',
        }


# ---------------------------------------------------------------------------
# 2. 根任务与初始约束
# ---------------------------------------------------------------------------

TaskList = [
    {
        'TaskName': 'LargeScaleRecovery',
        'Parameters': ['ALL'],
        'StartTime': 'T1_st',
        'EndTime': 'T1_et',
        'ResourceDemand': {},
    }
]

Constraints_List = [
    TemporalConstraint('T1_st', 'RT', 0),
    TemporalConstraint('RT', 'T1_et', 6000),
]


# ---------------------------------------------------------------------------
# 3. 资源（简化表示）
# ---------------------------------------------------------------------------

Resource_List = [
    ResourceModel('AG1', 'ArrestingGear', 'Reusable', [(0, 0), (1, float('inf'))]),
    ResourceModel('LA1', 'LandingArea', 'Reusable', [(0, 0), (1, float('inf'))]),
    ResourceModel('TUG1', 'Tug', 'Reusable', [(0, 0), (2, float('inf'))]),
]


# ---------------------------------------------------------------------------
# 4. 运行
# ---------------------------------------------------------------------------

Methods = TIR_Pyhop.get_methods()
Operators = TIR_Pyhop.get_operators()

start_time = time.time()
verbose = int(os.environ.get('PLAN_VERBOSE', '0'))
result, resource_list = TIR_Pyhop.plan(
    state, TaskList, Operators, Methods, Constraints_List, Resource_List, verbose=verbose
)
time_cost = time.time() - start_time

print('\n** TimeCost: %.4f s' % time_cost)

if result:
    max_finish_time = utils.get_finished_time(result)
    utils.record_result(result, time_cost, resource_list, max_finish_time, case_dir)

    # 甘特图是可选的；当前资源与任务名较简化，失败时不影响规划结果。
    try:
        import utils.gantt_visualize as visualize
        visualize.visualize_gantt(result, Resource_List, resource_list, case_dir, [])
    except Exception as exc:
        print('甘特图跳过：', exc)
else:
    print('规划失败，未生成结果文件。')
