"""从甲板编辑器地图构造规划 state。"""

import htn_planner.TIR_Pyhop as TIR_Pyhop
from path_service import FixedPathService


def build_state_from_scene(scene, task_type, aircraft_specs, reusable):
    state = TIR_Pyhop.State('case_unified_t123')
    state.task_type = task_type
    state.scene_source = 'deck-map'
    state.deck_scene = scene

    positions = []
    slot_resources = []

    # 1. 工位（地图 P*）
    for slot_id, spec in scene['slots'].items():
        res = reusable(slot_id, '工位', spec.get('capacity', 1))
        res.attributes = {
            'role': 'support',
            'one_stop': bool(spec.get('one_stop')),
            'temp': bool(spec.get('temp')),
            'type_compatible': tuple(spec.get('type_compatible') or ('A', 'B')),
            'services': tuple(spec.get('services') or ()),
            'fuel_ports': tuple(spec.get('fuel_ports') or ()),
            'charge_piles': tuple(spec.get('charge_piles') or ()),
            'map_id': spec.get('map_id'),
            'x': spec.get('x'),
            'y': spec.get('y'),
            'heading': spec.get('heading'),
        }
        positions.append(res)
        slot_resources.append(res)

    # 2. 起飞准备位（地图 T1/T2/T3）
    for pid, spec in scene['prep'].items():
        res = reusable(pid, '机位', spec.get('capacity', 1))
        res.attributes = {
            'role': 'prep',
            'one_stop': False,
            'temp': False,
            'map_id': spec.get('map_id'),
            'x': spec.get('x'),
            'y': spec.get('y'),
            'heading': spec.get('heading'),
        }
        positions.append(res)

    # 3. 起飞位（地图 C1/C2/C3）
    for cid, spec in scene['catapults'].items():
        res = reusable(cid, '发车位', spec.get('capacity', 1))
        res.attributes = {
            'role': 'catapult',
            'one_stop': False,
            'temp': False,
            'interference': tuple(spec.get('interference') or ()),
            'map_id': spec.get('map_id'),
            'x': spec.get('x'),
            'y': spec.get('y'),
            'heading': spec.get('heading'),
            'vertices': tuple(spec.get('vertices') or ()),
        }
        positions.append(res)

    # 4. 升降梯（地图 E1/E2）
    for eid, spec in scene['elevators'].items():
        res = reusable(eid, '升降梯', spec.get('capacity', 1))
        res.attributes = {
            'role': 'elevator',
            'one_stop': False,
            'temp': False,
            'map_id': spec.get('map_id'),
            'x': spec.get('x'),
            'y': spec.get('y'),
            'heading': spec.get('heading'),
            'vertices': tuple(spec.get('vertices') or ()),
        }
        positions.append(res)

    # 5. 降落区：正常飞机只使用一个降落区
    for lid, spec in scene['landing'].items():
        res = reusable(lid, '回收区', spec.get('capacity', 1))
        res.attributes = {
            'role': 'landing',
            'one_stop': False,
            'temp': False,
            'interference': tuple(spec.get('interference') or ()),
            'map_id': spec.get('map_id'),
            'x': spec.get('x'),
            'y': spec.get('y'),
            'heading': spec.get('heading'),
            'vertices': tuple(spec.get('vertices') or ()),
        }
        positions.append(res)

    # 6. 能源接口 A（油口）
    fuel_ports = []
    for pid, spec in scene['fuel_ports'].items():
        res = reusable(pid, '能源接口A', 1)
        res.attributes = {
            'role': 'fuel_port',
            'covered_slots': tuple(spec.get('covered_slots') or ()),
            'map_id': spec.get('map_id'),
            'x': spec.get('x'),
            'y': spec.get('y'),
        }
        fuel_ports.append(res)

    # 7. 能源接口 B（充电口按电压拆分）
    charge_piles = []
    for physical_id, port in scene['charge_ports'].items():
        for child_id, child in port['children'].items():
            res = reusable(child_id, '能源接口B', child['cable_count'])
            res.attributes = {
                'role': 'charge_port',
                'power_capability': (child['power_kind'],),
                'covered_slots': tuple(child.get('covered_slots') or ()),
                'cable_count': child['cable_count'],
                'physical_port': physical_id,
                'quota_cost': child.get('quota_cost', 1.0),
                'map_id': child_id,
            }
            charge_piles.append(res)

    # 8. 牵引设备、缓冲库
    tugs = []
    for tug_id in ('TUG_BAR', 'TUG_BARLESS'):
        spec = scene['virtual'].get(tug_id) or {}
        capacity = spec.get('capacity', 9 if tug_id == 'TUG_BAR' else 3)
        res = reusable(tug_id, '牵引设备', capacity)
        res.attributes = {'count': capacity}
        tugs.append(res)

    hangar_capacity = (scene['virtual'].get('hangar') or {}).get('capacity', 20)
    hangar = reusable('HANGAR', '缓冲库', hangar_capacity)
    hangar.attributes = {'capacity': hangar_capacity}

    state.Resource_List = positions + fuel_ports + charge_piles + tugs + [hangar]

    state.slot_resources = {r.resource_id: r for r in slot_resources}
    state.position_resources = {r.resource_id: r for r in positions}
    state.fuel_port_resources = {r.resource_id: r for r in fuel_ports}
    state.charge_pile_resources = {r.resource_id: r for r in charge_piles}
    state.tug_resources = {r.resource_id: r for r in tugs}
    state.hangar_resource = hangar

    state.slot_ids = tuple(scene['slots'])
    state.temp_slot_ids = tuple(scene['temp_slot_ids'])
    state.one_stop_slot_ids = tuple(scene['one_stop_slot_ids'])
    state.sideline_slot_ids = tuple(scene['clearing_slot_ids'])
    state.elevator_ids = tuple(scene['elevators'])
    state.catapult_ids = tuple(scene['catapults'])
    state.landing_area_ids = tuple(scene['landing'])
    state.transfer_slot_ids = ()
    state.prep_ids = tuple(scene['prep'])
    state.active_slot_ids = tuple(scene['slots'])

    state.slot_depth = {
        slot_id: index for index, slot_id in enumerate(state.slot_ids)
    }
    state.catapult_use_count = {}
    state.last_catapult_id = None
    state.takeoff_slot_sequence = []
    state.takeoff_order = {}
    state.takeoff_slot_type = {}
    state.layout_version = 'deck-map-v%s' % scene['meta'].get('map_version', 3)
    state.layout = dict(scene.get('layout') or {})

    state.aircraft = {}
    for ac, spec in aircraft_specs.items():
        state.aircraft[ac] = {
            'type': spec['type'],
            'power': spec['power'],
            'pos': 'AIR',
            'inbound': False,
            'landing_time': None,
            'takeoff_time': None,
            'target_slot': None,
            'assigned': False,
            'powered': False,
            'fueled': False,
            'armed': False,
            'ins_aligned': False,
            'charge_pile': None,
        }

    state.slot_owner = {pid: None for pid in state.position_resources}
    state.sorties = {}

    state.path_service = FixedPathService()
    state.path_reservations = {}
    return state
