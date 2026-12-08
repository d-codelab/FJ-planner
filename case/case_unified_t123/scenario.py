"""统一场景输入：飞机、位置、资源、覆盖关系。

任务只决定“用哪架飞机、什么时候起飞/降落、T2 的起飞顺序”；
资源场景保持固定。
"""

from process_module.resource_process import ResourceModel, ResourceType
import htn_planner.TIR_Pyhop as TIR_Pyhop

INF = float('inf')


def _reusable(resource_id, kind, capacity=1):
    return ResourceModel(
        resource_id,
        kind,
        ResourceType.REUSABLE,
        [(0, 0), (capacity, INF)],
    )


SUPPORT_SLOT_SPECS = {
    'S1': {
        'one_stop': True,
        'type_compatible': ('A', 'B'),
        'charge_piles': ('CHG_1', 'CHG_2'),
        'fuel_ports': ('FUEL_1', 'FUEL_2'),
        'depth': 1,
    },
    'S2': {
        'one_stop': True,
        'type_compatible': ('A', 'B'),
        'charge_piles': ('CHG_1', 'CHG_2'),
        'fuel_ports': ('FUEL_1', 'FUEL_2'),
        'depth': 2,
    },
    'S3': {
        'one_stop': False,
        'type_compatible': ('A', 'B'),
        'charge_piles': ('CHG_2',),
        'fuel_ports': ('FUEL_2',),
        'depth': 3,
    },
}

TEMP_SLOT_IDS = ('P1-1', 'P1-2', 'P1-3', 'P1-4', 'P1-5', 'P1-6')

TAKEOFF_SLOT_SEQUENCE = ('T01', 'T02')
TAKEOFF_ORDER = {'T01': 1, 'T02': 2}

CHARGE_PILE_SPECS = {
    'CHG_1': {
        'power_capability': ('270V', '115V'),
        'covered_slots': ('S1', 'S2'),
    },
    'CHG_2': {
        'power_capability': ('270V', '115V'),
        'covered_slots': ('S1', 'S2', 'S3'),
    },
}

FUEL_PORT_SPECS = {
    'FUEL_1': {'covered_slots': ('S1', 'S2')},
    'FUEL_2': {'covered_slots': ('S1', 'S2', 'S3')},
}

ELEVATOR_IDS = ('ELEV_1', 'ELEV_2')
CATAPULT_IDS = ('CAT_1', 'CAT_2')
LANDING_AREA_IDS = ('LAND_1',)

SLOT_NEIGHBORS = {
    'S1': ('S2',),
    'S2': ('S1', 'S3'),
    'S3': ('S2',),
    'P1-1': ('P1-2',),
    'P1-2': ('P1-1', 'P1-3'),
    'P1-3': ('P1-2', 'P1-4'),
    'P1-4': ('P1-3', 'P1-5'),
    'P1-5': ('P1-4', 'P1-6'),
    'P1-6': ('P1-5',),
}

WING_SPREAD_TABLE = {
    ('A', None): True,
    ('B', None): True,
    ('A', 'A'): False,
    ('A', 'B'): False,
    ('B', 'A'): False,
    ('B', 'B'): False,
}

AIRCRAFT_SPECS = {
    'A01': {'type': 'A', 'power': '270V'},
    'A02': {'type': 'A', 'power': '270V'},
    'A03': {'type': 'B', 'power': '115V'},
    'A04': {'type': 'A', 'power': '270V'},
    'B01': {'type': 'B', 'power': '115V'},
}

# 场景固定，但不同任务从不同初始位置开始
INITIAL_POSITIONS = {
    'T1': {
        'A01': 'AIR', 'A02': 'AIR', 'A03': 'AIR',
        'A04': 'AIR', 'B01': 'AIR',
    },
    'T2': {
        'A01': 'P1-1', 'A02': 'P1-2', 'A03': 'P1-3',
        'A04': 'P1-4', 'B01': 'P1-5',
    },
    'T3': {
        'A01': 'S1', 'B01': 'S2', 'A02': 'S3',
        'A03': 'P1-4', 'A04': 'P1-6',
    },
}

# T2 临时位出位依赖
TEMP_SLOT_EXIT_DEPS = {
    'P1-1': (),
    'P1-2': ('P1-1',),
    'P1-3': ('P1-2',),
    'P1-4': ('P1-3',),
    'P1-5': ('P1-4',),
    'P1-6': ('P1-5',),
}

# T1 机位依赖
SLOT_ENTRY_DEPS = {}
SLOT_EXIT_DEPS = {}
SLOT_MUTEX_PAIRS = ()


def build_state(task_type='T3'):
    state = TIR_Pyhop.State('case_unified_t123')
    state.task_type = task_type

    positions = []

    for slot_id, attrs in SUPPORT_SLOT_SPECS.items():
        res = _reusable(slot_id, '机位', 1)
        res.attributes = dict(attrs)
        res.attributes['role'] = 'support'
        positions.append(res)

    for index, slot_id in enumerate(TEMP_SLOT_IDS, 1):
        res = _reusable(slot_id, '机位', 1)
        res.attributes = {'role': 'temp', 'depth': 10 + index}
        positions.append(res)

    for slot_id in TAKEOFF_SLOT_SEQUENCE:
        res = _reusable(slot_id, '机位', 1)
        res.attributes = {
            'role': 'target',
            'depth': TAKEOFF_ORDER[slot_id],
        }
        positions.append(res)

    for elevator_id in ELEVATOR_IDS:
        res = _reusable(elevator_id, '升降梯', 1)
        res.attributes = {'role': 'elevator'}
        positions.append(res)

    for area_id in LANDING_AREA_IDS:
        res = _reusable(area_id, '着陆区', 1)
        res.attributes = {'role': 'landing'}
        positions.append(res)

    for catapult_id in CATAPULT_IDS:
        res = _reusable(catapult_id, '弹射器', 1)
        res.attributes = {'role': 'catapult'}
        positions.append(res)

    charge_piles = []
    for pile_id, attrs in CHARGE_PILE_SPECS.items():
        res = _reusable(pile_id, '充电桩', 1)
        res.attributes = dict(attrs)
        charge_piles.append(res)

    fuel_ports = []
    for port_id, attrs in FUEL_PORT_SPECS.items():
        res = _reusable(port_id, '加油口', 1)
        res.attributes = dict(attrs)
        fuel_ports.append(res)

    tug = _reusable('TUG_POOL', '牵引车', 2)
    hangar = _reusable('HANGAR', '机库', 20)

    state.Resource_List = positions + charge_piles + fuel_ports + [tug, hangar]

    state.slot_resources = {
        r.resource_id: r for r in state.Resource_List
        if r.resource_kind == '机位'
    }
    state.position_resources = {
        r.resource_id: r for r in state.Resource_List
        if r.resource_kind in ('机位', '升降梯', '着陆区', '弹射器')
    }
    state.charge_pile_resources = {r.resource_id: r for r in charge_piles}
    state.fuel_port_resources = {r.resource_id: r for r in fuel_ports}

    state.slot_ids = tuple(state.slot_resources)
    state.temp_slot_ids = tuple(TEMP_SLOT_IDS)
    state.slot_depth = {
        slot_id: r.attributes.get('depth', 0)
        for slot_id, r in state.slot_resources.items()
    }
    state.elevator_ids = tuple(ELEVATOR_IDS)
    state.catapult_ids = tuple(CATAPULT_IDS)
    state.landing_area_ids = tuple(LANDING_AREA_IDS)
    state.slot_neighbors = dict(SLOT_NEIGHBORS)
    state.wing_spread_table = dict(WING_SPREAD_TABLE)

    state.takeoff_slot_sequence = list(TAKEOFF_SLOT_SEQUENCE)
    state.takeoff_slot_type = {}
    state.takeoff_order = dict(TAKEOFF_ORDER)
    state.temp_slot_exit_deps = dict(TEMP_SLOT_EXIT_DEPS)
    state.slot_entry_deps = dict(SLOT_ENTRY_DEPS)
    state.slot_exit_deps = dict(SLOT_EXIT_DEPS)
    state.slot_mutex_pairs = tuple(SLOT_MUTEX_PAIRS)

    initial_positions = INITIAL_POSITIONS[task_type]
    state.aircraft = {}
    for ac, spec in AIRCRAFT_SPECS.items():
        state.aircraft[ac] = {
            'type': spec['type'],
            'power': spec['power'],
            'pos': initial_positions[ac],
            'inbound': False,
            'landing_time': None,
            'takeoff_time': None,
            'target_slot': None,
            'assigned': False,
            'powered': False,
            'fueled': task_type == 'T2',
            'armed': task_type == 'T2',
            'ins_aligned': task_type == 'T2',
            'charge_pile': None,
        }

    state.slot_owner = {pid: None for pid in state.position_resources}
    for ac, info in state.aircraft.items():
        if info['pos'] in state.slot_owner:
            state.slot_owner[info['pos']] = ac
            state.position_resources[info['pos']].update_timeline(0, INF, 1)

    state.sorties = {}
    return state
