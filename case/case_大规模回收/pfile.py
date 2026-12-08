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
# 1. 资源与状态常量
# ---------------------------------------------------------------------------

LANDING_ZONE = "着陆区"
ELEVATOR_IDS = ("ELEV_1", "ELEV_2")
TEMP_SLOT_IDS = tuple("P1-%d" % number for number in range(1, 13))
HORIZON = float("inf")

# ---------------------------------------------------------------------------
# 2. 状态：只保留飞机自身状态
# ---------------------------------------------------------------------------

state = TIR_Pyhop.State("case_t1_initial")

state.aircraft = {
    "A01": {"type": "A", "pos": "AIR", "landing_time": 0,  "inbound": False,  "target_slot": None},
    "A02": {"type": "A", "pos": "AIR", "landing_time": 200, "inbound": True, "target_slot": None},
    "A03": {"type": "A", "pos": "AIR", "landing_time": 0, "inbound": True, "target_slot": None},
}

# 资源层需要回传/校验的个体实例 ID（只读）
state.elevator_ids = ELEVATOR_IDS
state.temp_slot_ids = TEMP_SLOT_IDS

# ---------------------------------------------------------------------------
# 3. 根任务与资源
# ---------------------------------------------------------------------------
WAVES = [
    {"wave_id": "W1", "aircraft": ["A01", "A02","A03"], "has_inbound": True},
    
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


# 资源模型：机位、着陆区、牵引车、升降梯、机库
state.Resource_List = [
    _reusable(slot_id, "机位", 1)
    for slot_id in TEMP_SLOT_IDS
]
state.Resource_List.append(_reusable(LANDING_ZONE, "着陆区", 1))
# 牵引车：池化资源，9 台共用一条时间轴，不区分个体 ID
state.Resource_List.append(_reusable("牵引车", "牵引车", 9))
# 升降梯：个体资源，每个实例容量 1；顺序决定同刻平局时优先选 ELEV_1
state.Resource_List.extend(
    _reusable(elevator_id, "升降梯", 1) for elevator_id in ELEVATOR_IDS
)
state.Resource_List.append(_reusable("机库", "机库", 20))

# ---------------------------------------------------------------------------
# 4. 运行
# ---------------------------------------------------------------------------

Methods = TIR_Pyhop.get_methods()
Operators = TIR_Pyhop.get_operators()

start_time = time.time()
verbose = int(os.environ.get("PLAN_VERBOSE", "0"))
result = TIR_Pyhop.plan(
    state, TaskList,  Constraints_List, verbose=verbose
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
        # 机位/升降梯/牵引车的时间轴直接反映资源层占用
        f.write("** 资源时间轴 **\n")
        for resource in TIR_Pyhop.FINAL_STATE.Resource_List:
            f.write("** %s - Resource Timeline: %s\n"
                    % (resource.resource_id, resource.quantity_timeline))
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