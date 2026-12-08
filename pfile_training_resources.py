"""独立的训练资源场景，容量和规格均为合成配置。"""

from copy import deepcopy
from math import inf

from htn_planner.TIR_Pyhop import State
from process_module.resource_process import (
    ResourceModel,
    ResourceType,
    get_quantity_at_time,
)


AIRCRAFT_INITIAL = {
    "SIM_TRAINER_01": {"type": "TRAINING", "pos": "SIM_SLOT_01"},
}

# 每行代表一个实例或资源池。规格标签保存在配置中，可用量由时间轴维护。
RESOURCE_CONFIGS = {
    "SIM_SLOT_01": {
        "resource_kind": "机位",
        "role": "temp",
        "capacity": 1,
        "initial_available": 0,
    },
    "SIM_SLOT_02": {
        "resource_kind": "机位",
        "role": "temp",
        "capacity": 1,
        "initial_available": 1,
    },
    "SIM_FUEL_PORT_01": {
        "resource_kind": "加油口",
        "capacity": 1,
        "initial_available": 1,
    },
    "SIM_CHARGE_PORT_01": {
        "resource_kind": "充电桩",
        "specification": "演练供电规格",
        "capacity": 1,
        "initial_available": 1,
    },
    "SIM_TUG_POOL_BAR": {
        "resource_kind": "牵引车",
        "vehicle_type": "有杆",
        "capacity": 2,
        "initial_available": 2,
    },
    "SIM_TUG_POOL_BARLESS": {
        "resource_kind": "牵引车",
        "vehicle_type": "无杆",
        "capacity": 1,
        "initial_available": 1,
    },
    "SIM_LIFT_01": {
        "resource_kind": "升降梯",
        "capacity": 1,
        "initial_available": 1,
    },
    "SIM_LANDING_AREA_01": {
        "resource_kind": "着陆区",
        "capacity": 1,
        "initial_available": 1,
    },
    "SIM_HANGAR": {
        "resource_kind": "机库",
        "capacity": 3,
        "initial_available": 3,
    },
}


def build_initial_state():
    """构造一份可交给现有规划器的独立状态。"""
    resources_by_id = {}
    for resource_id, config in RESOURCE_CONFIGS.items():
        available = config["initial_available"]
        if not 0 <= available <= config["capacity"]:
            raise ValueError(f"{resource_id} 的初始可用量超出配置容量")
        resources_by_id[resource_id] = ResourceModel(
            resource_id=resource_id,
            resource_kind=config["resource_kind"],
            resource_type=ResourceType.REUSABLE,
            quantity_timeline=[(0, 0), (available, inf)],
        )

    state = State("sim_training_resources")
    state.aircraft = deepcopy(AIRCRAFT_INITIAL)
    state.Resource_List = list(resources_by_id.values())
    state.position_resources = {
        resource.resource_id: resource
        for resource in state.Resource_List
        if resource.resource_kind in {"机位", "着陆区"}
    }
    state.charge_pile_resources = {
        resource.resource_id: resource
        for resource in state.Resource_List
        if resource.resource_kind == "充电桩"
    }
    state.fuel_port_resources = {
        resource.resource_id: resource
        for resource in state.Resource_List
        if resource.resource_kind == "加油口"
    }
    state.temp_slot_ids = tuple(
        resource_id
        for resource_id, config in RESOURCE_CONFIGS.items()
        if config.get("role") == "temp"
    )
    state.elevator_ids = tuple(
        resource.resource_id
        for resource in state.Resource_List
        if resource.resource_kind == "升降梯"
    )

    for aircraft_id, aircraft in state.aircraft.items():
        if aircraft["pos"] not in state.position_resources:
            raise ValueError(f"{aircraft_id} 的初始位置未登记在位置索引中")

    return state


def main():
    state = build_initial_state()
    print("训练对象初始位置")
    for aircraft_id, aircraft in state.aircraft.items():
        print(f"{aircraft_id}  {aircraft['pos']}")

    print("\n资源初始可用量")
    for resource in state.Resource_List:
        available = get_quantity_at_time(resource.quantity_timeline, 0)
        capacity = RESOURCE_CONFIGS[resource.resource_id]["capacity"]
        print(f"{resource.resource_id}  {resource.resource_kind}  {available}/{capacity}")


if __name__ == "__main__":
    main()
