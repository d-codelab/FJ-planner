# pfile.py —— T1 大规模回收（自包含算例）
# 3 波 × 每波 4 架，每波 1 架入库。
# 机位、进/出依赖、区域互斥、油口/充电口数据都写在本文件里，不依赖 case_hs。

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

OIL_COVERAGE = {
    "油口5": ("P1-1", "P1-2"),
    "油口6": ("P1-3", "P1-4", "P1-11"),
    "油口7": ("P1-4", "P1-10", "P1-12"),
    "油口8": ("P1-7", "P1-8", "P1-9"),
    "油口9": ("P1-5", "P1-6", "P1-7"),
}

SLOT_OIL_SOURCES = {
    "P1-1": ("油口5",),
    "P1-2": ("油口5",),
    "P1-3": ("油口6",),
    "P1-4": ("油口7",),
    "P1-5": ("油口9",),
    "P1-6": ("油口9",),
    "P1-7": ("油口9",),
    "P1-8": ("油口8",),
    "P1-9": ("油口8",),
    "P1-10": ("油口7",),
    "P1-11": ("油口6",),
    "P1-12": ("油口7",),
}

CHARGING_CONFIGURATION = {
    "充电口5": (0, 2, ("P1-1", "P1-2")),
    "充电口6": (2, 4, ("P1-3", "P1-4", "P1-11", "P1-12")),
    "充电口7": (0, 4, ("P1-5", "P1-6", "P1-7")),
    "充电口8": (1, 2, ("P1-9", "P1-10")),
}


# ---------------------------------------------------------------------------
# 2. 初始状态
# ---------------------------------------------------------------------------

state = TIR_Pyhop.State("case_t1_initial")

state.region_id = REGION_ID
state.region = {
    (REGION_ID,): {
        "slots": TEMP_SLOT_IDS + (ELEVATOR_ID,),
        "oil_ports": tuple(OIL_COVERAGE),
        "charging_ports": tuple(CHARGING_CONFIGURATION),
        "slot_mutex_pairs": (("P1-3", "P1-11"), ("P1-4", "P1-12")),
    },
}
state.slot_mutex_pairs = state.region[(REGION_ID,)]["slot_mutex_pairs"]
state.temp_slot_ids = TEMP_SLOT_IDS
state.slot = {(slot_id,): "free" for slot_id in TEMP_SLOT_IDS + (ELEVATOR_ID,)}
state.slot_owner = {slot_id: None for slot_id in TEMP_SLOT_IDS + (ELEVATOR_ID,)}

# 进依赖：前一个机位已 occupied 后，后一个机位才可进。
state.slot_entry_dependencies = {
    ("P1-5",): (),
    ("P1-6",): ("P1-5",),
    ("P1-7",): ("P1-6",),
    ("P1-8",): ("P1-7",),
    ("P1-9",): ("P1-8",),
    ("P1-10",): ("P1-9",),
}
# 出依赖：相关机位必须空闲，飞机才能离开该位。
state.slot_exit_dependencies = {
    ("P1-5",): ("P1-6", "P1-7"),
    ("P1-6",): ("P1-8",),
    ("P1-7",): ("P1-8",),
    ("P1-8",): ("P1-9", "P1-10"),
    ("P1-9",): (),
    ("P1-10",): (),
}

state.oil_port = {
    (port_id,): {"status": "free", "capacity": 1, "coverage": coverage}
    for port_id, coverage in OIL_COVERAGE.items()
}
state.charging_port = {
    (port_id,): {
        "status": "free",
        "coverage": coverage,
        "cable_capacity": {"115V": cables_115v, "270V": cables_270v},
        "shared_capacity": cables_270v,
        "quota_per_cable": {"115V": 2, "270V": 1},
    }
    for port_id, (cables_115v, cables_270v, coverage)
    in CHARGING_CONFIGURATION.items()
}
state.slot_properties = {}
for slot_id in TEMP_SLOT_IDS:
    oil_sources = tuple(
        port_id for port_id in SLOT_OIL_SOURCES[slot_id]
        if slot_id in OIL_COVERAGE[port_id]
    )
    charging_sources = tuple(
        port_id for port_id, (_, _, coverage) in CHARGING_CONFIGURATION.items()
        if slot_id in coverage
    )
    state.slot_properties[(slot_id,)] = {
        "region": REGION_ID,
        "declared_oil_ports": SLOT_OIL_SOURCES[slot_id],
        "oil_ports": oil_sources,
        "charging_ports": charging_sources,
    }

state.landing_zone = {(LANDING_ZONE,): {"status": "free", "occupied_by": None}}
state.tow_vehicle = {("牵引车1",): {"status": "free", "capacity": 1}}
state.hangar = {("机库1",): {"max_capacity": 20}}
state.move_time = {}


# ---------------------------------------------------------------------------
# 3. 波次与飞机：直接读入飞机列表，每架飞机自带属性
# ---------------------------------------------------------------------------

AIRCRAFT_PLAN = [
    {"id": "A01", "type": "15", "wave": "W1", "landing_time": 0, "inbound": False},
    {"id": "A02", "type": "15", "wave": "W1", "landing_time": 300, "inbound": False},
    {"id": "A03", "type": "15", "wave": "W1", "landing_time": 600, "inbound": True},
    {"id": "A04", "type": "15", "wave": "W1", "landing_time": 900, "inbound": True},

    {"id": "A05", "type": "15", "wave": "W2", "landing_time": 1800, "inbound": False},
    {"id": "A06", "type": "15", "wave": "W2", "landing_time": 2100, "inbound": False},
    {"id": "A07", "type": "15", "wave": "W2", "landing_time": 2400, "inbound": False},
    {"id": "A08", "type": "15", "wave": "W2", "landing_time": 2700, "inbound": True},

    {"id": "A09", "type": "15", "wave": "W3", "landing_time": 3600, "inbound": False},
    {"id": "A10", "type": "15", "wave": "W3", "landing_time": 3900, "inbound": False},
    {"id": "A11", "type": "15", "wave": "W3", "landing_time": 4200, "inbound": False},
    {"id": "A12", "type": "15", "wave": "W3", "landing_time": 4500, "inbound": True},
]

state.wave_order = []
state.waves = {}
state.aircraft = {}

for record in AIRCRAFT_PLAN:
    wave = record["wave"]
    if wave not in state.waves:
        state.waves[wave] = {"aircraft": [], "has_inbound": False}
        state.wave_order.append(wave)

    state.waves[wave]["aircraft"].append(record["id"])
    state.waves[wave]["has_inbound"] = (
        state.waves[wave]["has_inbound"] or record["inbound"]
    )
    state.aircraft[record["id"]] = {
        "type": record["type"],
        "wave": wave,
        "landing_time": record["landing_time"],
        "inbound": record["inbound"],
        "pos": "AIR",
        "target_slot": None,
        "hangar_status": "none",
    }


# ---------------------------------------------------------------------------
# 4. 根任务与资源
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


def _reusable(resource_id, resource_kind, quantity):
    return ResourceModel(
        resource_id,
        resource_kind,
        ResourceType.REUSABLE,
        [(0, 0), (quantity, HORIZON)],
    )


Resource_List = [
    _reusable(slot_id, "机位", 1)
    for slot_id in TEMP_SLOT_IDS + (ELEVATOR_ID,)
]
Resource_List.extend(
    _reusable(port_id, "加油口", attributes["capacity"])
    for (port_id,), attributes in state.oil_port.items()
)
Resource_List.extend(
    _reusable(port_id, "充电口", attributes["shared_capacity"])
    for (port_id,), attributes in state.charging_port.items()
)
Resource_List.append(_reusable(LANDING_ZONE, "着陆区", 1))
Resource_List.append(_reusable("牵引车1", "牵引车", 1))


# ---------------------------------------------------------------------------
# 5. 运行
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
    # 只保留有持续时间的动作；零时长的决策动作（如 ReserveSlot）不写入结果。
    timed_actions = [item for item in result if item[-1] > item[-2]]
    result_path = os.path.join(case_dir, "result.txt")
    with open(result_path, "w", encoding="utf-8") as f:
        f.write("** TimeCost: %.4f s\n" % time_cost)
        f.write("** Makespan: %s\n" % max_finish_time)
        f.write("** 有持续时间的动作 **\n")
        for item in timed_actions:
            f.write(str(item) + "\n")
    print("结果已写入：", result_path)
    print("有持续时间的动作数：", len(timed_actions))
else:
    print("规划失败，未生成结果文件。")
