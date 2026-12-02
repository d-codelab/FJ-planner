"""区域 1 回收算例的初始业务状态和资源可用量。"""

from htn_planner.TIR_Pyhop import State
from process_module.resource_process import (
    ResourceModel,
    ResourceType,
    intersect_timelines,
)


REGION_ID = "区域1"
LANDING_ZONE_ID = "着陆区"
SLOT_IDS = tuple(f"P1-{number}" for number in range(1, 13))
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

# 各充电口的 115V 电缆数、270V 电缆数以及覆盖机位。
CHARGING_CONFIGURATION = {
    "充电口5": (0, 2, ("P1-1", "P1-2")),
    "充电口6": (2, 4, ("P1-3", "P1-4", "P1-11", "P1-12")),
    "充电口7": (0, 4, ("P1-5", "P1-6", "P1-7")),
    "充电口8": (1, 2, ("P1-9", "P1-10")),
}

initialState = State("case_hs_initial")
initialState.region = {
    (REGION_ID,): {
        "slots": SLOT_IDS,
        "oil_ports": tuple(OIL_COVERAGE),
        "charging_ports": tuple(CHARGING_CONFIGURATION),
        "slot_mutex_pairs": (("P1-3", "P1-11"), ("P1-4", "P1-12")),
    },
}
initialState.slot = {(slot_id,): "free" for slot_id in SLOT_IDS}
# 区域 1 的进依赖要求前一个机位已入位，出依赖要求相关机位空闲。
initialState.slot_entry_dependencies = {
    ("P1-5",): (),
    ("P1-6",): ("P1-5",),
    ("P1-7",): ("P1-6",),
    ("P1-8",): ("P1-7",),
    ("P1-9",): ("P1-8",),
    ("P1-10",): ("P1-9",),
}
initialState.slot_exit_dependencies = {
    ("P1-5",): ("P1-6", "P1-7"),
    ("P1-6",): ("P1-8",),
    ("P1-7",): ("P1-8",),
    ("P1-8",): ("P1-9", "P1-10"),
    ("P1-9",): (),
    ("P1-10",): (),
}

# 领域知识约定一个加油口在作业期间独占。
initialState.oil_port = {
    (port_id,): {"status": "free", "capacity": 1, "coverage": coverage}
    for port_id, coverage in OIL_COVERAGE.items()
}

# 规格限额保存在属性中。共享容量以 270V 等效额度计。
initialState.charging_port = {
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

initialState.slot_properties = {}
for slot_id in SLOT_IDS:
    # 原文的机位来源和油口覆盖均支持时，才列为可选来源。
    oil_sources = tuple(
        port_id for port_id in SLOT_OIL_SOURCES[slot_id]
        if slot_id in OIL_COVERAGE[port_id]
    )
    charging_sources = tuple(
        port_id for port_id, (_, _, coverage) in CHARGING_CONFIGURATION.items()
        if slot_id in coverage
    )
    initialState.slot_properties[(slot_id,)] = {
        "region": REGION_ID,
        "declared_oil_ports": SLOT_OIL_SOURCES[slot_id],
        "oil_ports": oil_sources,
        "charging_ports": charging_sources,
    }

# Land 将着陆区标为占用，由从该区出发的 TransferToSlot 在转移完成后释放。
initialState.landing_zone = {
    (LANDING_ZONE_ID,): {"status": "free", "occupied_by": None},
}
initialState.tow_vehicle = {("牵引车1",): {"status": "free", "capacity": 1}}
initialState.hangar = {("机库1",): {"max_capacity": 20}}

# 波次和飞机信息随具体实例填写。键格式与 case_hs/domain.py 一致。
initialState.wave_aircrafts = {}
initialState.wave_has_store = {}
initialState.wave_store_aircrafts = {}
initialState.wave_T = {}
initialState.wave_dt = {}
initialState.airborne = {}
initialState.position = {}
initialState.move_time = {}
initialState.wait_time = {}
initialState.occupy_time = {}
initialState.store_status = {}


def _reusable_resource(resource_id, resource_kind, available_quantity):
    # 可用量写在区间的右端点。这里的初值覆盖 [0, HORIZON)。
    return ResourceModel(
        resource_id,
        resource_kind,
        ResourceType.REUSABLE,
        [(0, 0), (available_quantity, HORIZON)],
    )


Resource_List = [
    _reusable_resource(slot_id, "机位", int(status == "free"))
    for (slot_id,), status in initialState.slot.items()
]
Resource_List.extend(
    _reusable_resource(port_id, "加油口", attributes["capacity"])
    for (port_id,), attributes in initialState.oil_port.items()
)
Resource_List.extend(
    _reusable_resource(port_id, "充电口", attributes["shared_capacity"])
    for (port_id,), attributes in initialState.charging_port.items()
)
Resource_List.append(_reusable_resource(LANDING_ZONE_ID, "着陆区", 1))
Resource_List.append(_reusable_resource("牵引车1", "牵引车", 1))


def _occupied_window(resource):
    """按原时间轴的端点生成单容量机位的占用时段。"""
    timeline = resource.quantity_timeline
    return ResourceModel(
        resource.resource_id,
        resource.resource_kind,
        resource.resource_type,
        timeline[:1] + [(int(quantity == 0), time) for quantity, time in timeline[1:]],
    )


def select_slot(
    state,
    resource_list,
    earliest_time=0,
    *,
    candidate_slots=None,
    source_slot=None,
):
    """查询首个符合条件的 (机位编号, 时刻)，无解时返回 None。

    以资源时间轴查询占用状态。进依赖要求前序机位已占用，
    候选机位、出依赖机位及相关互斥位均须空闲。
    给定 source_slot 时，也检查该起点的出依赖。
    candidate_slots 可限定候选机位编号集合，默认查询区域 1。
    earliest_time 使用算例的相对秒。同一时刻按机位数字编号选取。
    调用方传入对应规划分支的资源时间轴，并将该分支的占用变化同步到时间轴。
    """
    region = state.region[(REGION_ID,)]
    slot_resources = {
        item.resource_id: item for item in resource_list
        if item.resource_kind == "机位"
    }
    candidates = set(region["slots"] if candidate_slots is None else candidate_slots)
    ordered_slots = sorted(
        candidates.intersection(region["slots"]),
        key=lambda slot_id: int(slot_id.rsplit("-", 1)[1]),
    )
    departing_dependencies = state.slot_exit_dependencies.get((source_slot,), ())
    best = None
    for slot_id in ordered_slots:
        required_slots = {slot_id, *departing_dependencies}
        required_slots.update(state.slot_exit_dependencies.get((slot_id,), ()))
        free_slots = required_slots.copy()
        for left, right in region["slot_mutex_pairs"]:
            if left in required_slots or right in required_slots:
                free_slots.update((left, right))
        entered_slots = set(state.slot_entry_dependencies.get((slot_id,), ()))
        if not (free_slots | entered_slots).issubset(slot_resources):
            continue

        required_resources = [slot_resources[slot_id]]
        required_resources.extend(
            slot_resources[other_slot] for other_slot in sorted(free_slots - {slot_id})
        )
        required_resources.extend(
            _occupied_window(slot_resources[previous_slot])
            for previous_slot in sorted(entered_slots)
        )
        if any(not resource.quantity_timeline for resource in required_resources):
            continue
        first_time = max(
            resource.quantity_timeline[0][1] for resource in required_resources
        )
        read_time = max(earliest_time, first_time)

        common = required_resources[0]
        for resource in required_resources[1:]:
            common = intersect_timelines(common, resource)
            if common is None:
                break
        if common is None:
            continue

        timeline = common.quantity_timeline
        for (_, left), (quantity, right) in zip(timeline, timeline[1:]):
            start = max(read_time, left)
            if quantity >= 1 and start < right:
                if best is None or start < best[1]:
                    best = (slot_id, start)
                break
    return best
