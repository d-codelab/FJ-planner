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
# 1. 输入：飞行计划与目标机位顺序
# ---------------------------------------------------------------------------

# 飞行计划：A 型先起飞 2 架，B 型后起飞 2 架
TAKEOFF_TYPE_SEQUENCE = ['A', 'A', 'B', 'B']

# 先写定 4 个目标机位、4 个临时停机位
TAKEOFF_SLOT_SEQUENCE = ['T01', 'T02', 'T03', 'T04']
TEMP_SLOT_IDS = ('P1-1', 'P1-2', 'P1-3', 'P1-4')


# ---------------------------------------------------------------------------
# 2. 状态：飞机只保留一份
# ---------------------------------------------------------------------------

state = TIR_Pyhop.State('case_t2_binding_initial')

state.aircraft = {
    'A01': {'type': 'A', 'pos': 'P1-1', 'assigned': False},
    'A02': {'type': 'A', 'pos': 'P1-2', 'assigned': False},
    'B01': {'type': 'B', 'pos': 'P1-3', 'assigned': False},
    'B02': {'type': 'B', 'pos': 'P1-4', 'assigned': False},
}

state.temp_slot_ids = TEMP_SLOT_IDS
state.takeoff_slot_sequence = TAKEOFF_SLOT_SEQUENCE

# 使用 rules.json 中的默认规则
state.slot_rule = domain.RULES['default_rule']

# 临时位出依赖先放在 state 里
state.temp_slot_exit_deps = {
    'P1-1': (),
    'P1-2': ('P1-1',),
    'P1-3': (),
    'P1-4': ('P1-3',),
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


# 牵引车资源
tug = _reusable('TUG1', 'Tug', 2)

# 四个目标机位资源，属性在这里直接写定
slot_t01 = _reusable('T01', '机位', 1)
slot_t01.attributes = {'role': 'target', 'type': TAKEOFF_TYPE_SEQUENCE[0], 'depth': 1}

slot_t02 = _reusable('T02', '机位', 1)
slot_t02.attributes = {'role': 'target', 'type': TAKEOFF_TYPE_SEQUENCE[1], 'depth': 2}

slot_t03 = _reusable('T03', '机位', 1)
slot_t03.attributes = {'role': 'target', 'type': TAKEOFF_TYPE_SEQUENCE[2], 'depth': 3}

slot_t04 = _reusable('T04', '机位', 1)
slot_t04.attributes = {'role': 'target', 'type': TAKEOFF_TYPE_SEQUENCE[3], 'depth': 4}

# 四个临时停机位也作为资源；初始被飞机占用，所以数量为 0
temp_p11 = ResourceModel(
    'P1-1', '机位', ResourceType.REUSABLE,
    [(0, 0), (0, float('inf'))],
)
temp_p11.attributes = {'role': 'temp', 'depth': 1}

temp_p12 = ResourceModel(
    'P1-2', '机位', ResourceType.REUSABLE,
    [(0, 0), (0, float('inf'))],
)
temp_p12.attributes = {'role': 'temp', 'depth': 2}

temp_p13 = ResourceModel(
    'P1-3', '机位', ResourceType.REUSABLE,
    [(0, 0), (0, float('inf'))],
)
temp_p13.attributes = {'role': 'temp', 'depth': 3}

temp_p14 = ResourceModel(
    'P1-4', '机位', ResourceType.REUSABLE,
    [(0, 0), (0, float('inf'))],
)
temp_p14.attributes = {'role': 'temp', 'depth': 4}

state.Resource_List = [
    tug,
    slot_t01,
    slot_t02,
    slot_t03,
    slot_t04,
    temp_p11,
    temp_p12,
    temp_p13,
    temp_p14,
]

# 全局停机位：临时位 + 目标位；空位记 None
state.all_slot_ids = tuple(state.temp_slot_ids) + tuple(TAKEOFF_SLOT_SEQUENCE)

# 由 domain 提供的解析函数生成，供方法只读
state.takeoff_slot_type = domain.build_slot_type(state.Resource_List)
state.slot_resources = domain.build_slot_resources(state.Resource_List)
state.slot_owner = domain.build_slot_owner(
    state.aircraft, state.all_slot_ids
)


# ---------------------------------------------------------------------------
# 4. 根任务
# ---------------------------------------------------------------------------

TaskList = [
    {
        'TaskName': 'TakeoffPreparation',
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
    # 规划器已支持 Instantiation：TowTransfer 的 to 会在调用前绑定成具体机位。
    verbose = int(os.environ.get('PLAN_VERBOSE', '0'))
    result = TIR_Pyhop.plan(state, TaskList, Constraints_List, verbose=verbose)
    print('result:', result)

    if result:
        print('\n资源时间轴：')
        for resource in TIR_Pyhop.FINAL_STATE.Resource_List:
            print('%s (%s): %s' % (
                resource.resource_id,
                resource.resource_kind,
                resource.quantity_timeline,
            ))
