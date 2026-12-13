"""统一场景入口。

船场景由甲板编辑器导出的 map JSON 决定：
- deck_map.py 负责读取和归一化地图；
- scenario_map.py 负责生成 planner state。

航空公司机队仍由 AIRCRAFT_SPECS 定义。
"""

from process_module.resource_process import ResourceModel, ResourceType
import htn_planner.TIR_Pyhop as TIR_Pyhop

import deck_map
import scenario_map


INF = float('inf')


def _reusable(resource_id, kind, capacity=1):
    return ResourceModel(
        resource_id,
        kind,
        ResourceType.REUSABLE,
        [(0, 0), (capacity, INF)],
    )


AIRCRAFT_SPECS = {
    'A01': {'type': 'A', 'power': '270V'},
    'A02': {'type': 'A', 'power': '270V'},
    'B01': {'type': 'B', 'power': '115V'},
    'B02': {'type': 'B', 'power': '115V'},
    'B03': {'type': 'B', 'power': '115V'},
    'B04': {'type': 'B', 'power': '115V'},
    'B05': {'type': 'B', 'power': '115V'},
    'B06': {'type': 'B', 'power': '115V'},
}


def build_state(task_type='T3', map_path=None):
    """从甲板地图构造公共船场景。"""
    scene = deck_map.load_deck_map(map_path)
    return scenario_map.build_state_from_scene(
        scene, task_type, AIRCRAFT_SPECS, _reusable,
    )
