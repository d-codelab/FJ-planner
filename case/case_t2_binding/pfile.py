# pfile.py —— T2 起飞准备：具体飞机 + 目标机位变量
#
# 当前 v2 规划器还不支持 Var 实例化。
# 本文件先把输入、状态、资源定义好，等规划器支持实例化后再运行。

import os
import sys

case_dir = os.path.dirname(os.path.abspath(__file__))
test_case_dir = os.path.dirname(case_dir)
project_root = os.path.dirname(test_case_dir)
sys.path.insert(0, project_root)
sys.path.insert(0, case_dir)

import domain
import htn_planner.TIR_Pyhop as TIR_Pyhop
from process_module.resource_process import ResourceModel, ResourceType
from process_module.temporal_process import TemporalConstraint


# ---------------------------------------------------------------------------
# 1. 输入：飞机列表放入状态，domain 不再通过任务参数接收
# ---------------------------------------------------------------------------

AIRCRAFT_POOL = [
    {'id': 'A01', 'type': 'A', 'temp_slot': 'P1-1'},
    {'id': 'A02', 'type': 'A', 'temp_slot': 'P1-2'},
    {'id': 'B01', 'type': 'B', 'temp_slot': 'P1-3'},
    {'id': 'B02', 'type': 'B', 'temp_slot': 'P1-4'},
]

# 飞行计划：A 型先起飞 2 架，B 型后起飞 2 架
TAKEOFF_TYPE_SEQUENCE = ['A', 'A', 'B', 'B']

TAKEOFF_SLOT_SEQUENCE = ['T01', 'T02', 'T03', 'T04']


# ---------------------------------------------------------------------------
# 2. 状态
# ---------------------------------------------------------------------------

state = TIR_Pyhop.State('case_t2_binding_initial')

state.aircraft = {
    'A01': {'type': 'A', 'pos': 'P1-1', 'assigned': False},
    'A02': {'type': 'A', 'pos': 'P1-2', 'assigned': False},
    'B01': {'type': 'B', 'pos': 'P1-3', 'assigned': False},
    'B02': {'type': 'B', 'pos': 'P1-4', 'assigned': False},
}

# 飞机变量列表放到状态里，由 domain 读取，不再作为任务参数传递
state.aircraft_pool = AIRCRAFT_POOL

# 临时位出依赖
state.temp_slot_exit_deps = {
    'P1-1': (),
    'P1-2': ('P1-1',),
    'P1-3': (),
    'P1-4': ('P1-3',),
}

# 起飞顺序 → 固定目标机位
state.takeoff_slot_sequence = TAKEOFF_SLOT_SEQUENCE

# 目标机位对应机型，由起飞类型顺序决定
state.takeoff_slot_types = dict(
    zip(TAKEOFF_SLOT_SEQUENCE, TAKEOFF_TYPE_SEQUENCE)
)

# 目标机位占用：None 表示空；原子动作 TowTransfer 检查并写入
state.takeoff_slots = {
    slot: None for slot in TAKEOFF_SLOT_SEQUENCE
}


# ---------------------------------------------------------------------------
# 3. 资源
# ---------------------------------------------------------------------------

def _reusable(resource_id, resource_kind, quantity):
    return ResourceModel(
        resource_id,
        resource_kind,
        ResourceType.REUSABLE,
        [(0, 0), (quantity, float('inf'))],
    )


# 当前只把牵引车作为资源；机位由 state.takeoff_slots 记录占用
state.Resource_List = [
    _reusable('TUG1', 'Tug', 2),
]


# ---------------------------------------------------------------------------
# 4. 根任务
# ---------------------------------------------------------------------------

TaskList = [
    {
        'TaskName': 'TakeoffPreparation',
        # 飞机列表由 state.aircraft_pool 提供，不再作为任务参数
        'Parameters': [TAKEOFF_TYPE_SEQUENCE],
        'StartTime': 'T2_st',
        'EndTime': 'T2_et',
        'ResourceDemand': {},
    }
]

Constraints_List = [
    TemporalConstraint('T2_st', 'RT', 0),
    TemporalConstraint('RT', 'T2_et', 6000),
]


# ---------------------------------------------------------------------------
# 5. 运行入口
# ---------------------------------------------------------------------------

if __name__ == '__main__':
    # TODO: 当前规划器还不支持 Var 实例化。
    # 实例化实现后，顶层任务里的 to 会在 TowTransfer 调用前绑定成具体机位。
    verbose = int(os.environ.get('PLAN_VERBOSE', '0'))
    result = TIR_Pyhop.plan(state, TaskList, Constraints_List, verbose=verbose)
    print('result:', result)
