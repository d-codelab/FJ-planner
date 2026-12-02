# pfile.py —— T1 大规模回收，使用 case_hs 的资源描述
# 3 波 × 每波 4 架，每波 1 架入库；机位分配由资源内容规则决定。

import copy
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
from test_case.case_hs import pfile as res


# ---------------------------------------------------------------------------
# 1. 在 case_hs 资源状态上补充波次、飞机和升降梯位
# ---------------------------------------------------------------------------

state = copy.deepcopy(res.initialState)

# 升降梯位：资源描述里暂未列出，先补一个单容量机位。
state.slot[("ELEV_1",)] = "free"
state.slot_owner = {slot: None for slot in state.slot}
state.region[(res.REGION_ID,)]["slots"] = tuple(res.SLOT_IDS) + ("ELEV_1",)

wave_specs = [
    ("W1", 0, 300, ["A01", "A02", "A03", "A04"]),
    ("W2", 1800, 300, ["A05", "A06", "A07", "A08"]),
    ("W3", 3600, 300, ["A09", "A10", "A11", "A12"]),
]

state.wave_order = [w[0] for w in wave_specs]
state.waves = {}
state.aircraft = {}

for wave, T, dt, aircrafts in wave_specs:
    state.waves[wave] = {
        "T": T,
        "dt": dt,
        "has_inbound": True,
        "aircraft": aircrafts,
    }
    for i, ac in enumerate(aircrafts):
        state.aircraft[ac] = {
            "type": "15",
            "wave": wave,
            "pos": "AIR",
            "support": "inbound" if i == 3 else "normal",
            "target_slot": None,
            "hangar_status": "none",
        }


# ---------------------------------------------------------------------------
# 2. 根任务与资源
# ---------------------------------------------------------------------------

TaskList = [
    {
        "TaskName": "LargeScaleRecovery",
        "Parameters": ["ALL"],
        "StartTime": "T1_st",
        "EndTime": "T1_et",
        "ResourceDemand": {},
    }
]

Constraints_List = [
    TemporalConstraint("T1_st", "RT", 0),
    TemporalConstraint("RT", "T1_et", 6000),
]

Resource_List = copy.deepcopy(res.Resource_List)
Resource_List.append(
    ResourceModel("ELEV_1", "机位", ResourceType.REUSABLE, [(0, 0), (1, float("inf"))])
)


# ---------------------------------------------------------------------------
# 3. 运行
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
    result_path = os.path.join(case_dir, "result.txt")
    with open(result_path, "w", encoding="utf-8") as f:
        f.write("** TimeCost: %.4f s\n" % time_cost)
        f.write("** Makespan: %s\n" % max_finish_time)
        f.write("** 规划结果 **\n")
        for item in result:
            f.write(str(item) + "\n")
    print("结果已写入：", result_path)
else:
    print("规划失败，未生成结果文件。")
