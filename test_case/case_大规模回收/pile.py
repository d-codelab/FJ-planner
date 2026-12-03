import os
import sys
import time

case_dir = os.path.dirname(os.path.abspath(__file__))
test_case_dir = os.path.dirname(case_dir)
project_root = os.path.dirname(test_case_dir)
sys.path.insert(0, project_root)
sys.path.insert(0, case_dir)

import domain
import htn_planner.TIR_Pyhop as TIR_Pyhop
import htn_planner.plan_utils as utils
from process_module.resource_process import ResourceModel, ResourceType
from process_module.temporal_process import TemporalConstraint


# ---------------------------------------------------------------------------
# 1. 资源描述：区域 1 的机位、油口、充电口
# ---------------------------------------------------------------------------

REGION_ID = "区域1"
LANDING_ZONE = "着陆区"
ELEVATOR_ID = "ELEV_1"
TEMP_SLOT_IDS = tuple("P1-%d" % number for number in range(1, 13))
HORIZON = float("inf")

# ---------------------------------------------------------------------------
# 2. 初始状态
# ---------------------------------------------------------------------------

state = TIR_Pyhop.State("case_t1_initial")

state.region_id = REGION_ID
state.region = {
    (REGION_ID,): {
        "slots": TEMP_SLOT_IDS + (ELEVATOR_ID,),
        "slot_mutex_pairs": (("P1-3", "P1-11"), ("P1-4", "P1-12")),
    },
}
state.slot_mutex_pairs = state.region[(REGION_ID,)]["slot_mutex_pairs"]
state.temp_slot_ids = TEMP_SLOT_IDS
state.slot = {(slot_id,): "free" for slot_id in TEMP_SLOT_IDS + (ELEVATOR_ID,)}
state.slot_owner = {slot_id: None for slot_id in TEMP_SLOT_IDS + (ELEVATOR_ID,)}
state.landing_zone = {(LANDING_ZONE,): {"status": "free", "occupied_by": None}}
state.tow_vehicle = {("牵引车1",): {"status": "free", "capacity": 1}}
state.hangar = {("机库1",): {"max_capacity": 20}}
state.move_time = {}
state.aircraft = {
    "A01": {"type": "A", "pos": "AIR", "landing_time": 0,  "inbound": False,  "target_slot": None},
    "A02": {"type": "A", "pos": "AIR", "landing_time": 200, "inbound": True, "target_slot": None},
}

# ---------------------------------------------------------------------------
# 3. 根任务与资源
# ---------------------------------------------------------------------------
WAVES = [
    {"wave_id": "W1", "aircraft": ["A01", "A02"], "has_inbound": True}
]

TaskList = [
    {
        "TaskName": "LargeScaleRecovery",
        "Parameters": [WAVES],
        "StartTime": "T1_st",
        "EndTime": "T1_et",
        "ResourceDemand": {},
    }
]

Constraints_List = [
    TemporalConstraint("T1_st", "RT", 0),
    TemporalConstraint("RT", "T1_et", 6000),
]


def _reusable(resource_id, resource_kind, quantity):
    return ResourceModel(
        resource_id,
        resource_kind,
        ResourceType.REUSABLE,
        [(0, 0), (quantity, HORIZON)],
    )


Resource_List = [
    _reusable(slot_id, "机位", 1)
    for slot_id in TEMP_SLOT_IDS
]
Resource_List.append(_reusable(LANDING_ZONE, "着陆区", 1))
Resource_List.append(_reusable("牵引车1", "牵引车", 1))
Resource_List.append(_reusable(ELEVATOR_ID, "升降梯", 1))


# ---------------------------------------------------------------------------
# 4. 运行
# ---------------------------------------------------------------------------

Methods = TIR_Pyhop.get_methods()
Operators = TIR_Pyhop.get_operators()

start_time = time.time()
verbose = int(os.environ.get("PLAN_VERBOSE", "0"))
result, resource_list = TIR_Pyhop.plan(
    state, TaskList, Operators, Methods, Constraints_List, Resource_List, verbose=verbose
)
time_cost = time.time() - start_time

print("\n** TimeCost: %.4f s" % time_cost)

if result:
    max_finish_time = utils.get_finished_time(result)
    timed_actions = [item for item in result if item[-1] > item[-2]]
    instant_actions = [item for item in result if item[-1] == item[-2]]

    result_path = os.path.join(case_dir, "result.txt")
    with open(result_path, "w", encoding="utf-8") as f:
        f.write("** TimeCost: %.4f s\n" % time_cost)
        f.write("** Makespan: %s\n" % max_finish_time)
        f.write("** 有持续时间的动作 **\n")
        for item in timed_actions:
            f.write(str(item) + "\n")
        f.write("** 零时长动作 **\n")
        for item in instant_actions:
            f.write(str(item) + "\n")

    print("结果已写入：", result_path)
    print("有持续时间的动作数：", len(timed_actions))
    print("零时长动作数：", len(instant_actions))
else:
    print("规划失败，未生成结果文件。")