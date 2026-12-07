"""T2 起飞准备场景数据（移植自 case_t2_binding）。"""

DURATION = 600
HORIZON = 6000
TUG_CAPACITY = 2

# 目标机位型号：T01/T02 为 B 型，T03/T04 为 A 型
TAKEOFF_TYPE_SEQUENCE = ['B', 'B', 'A', 'A']
SLOT_IDS = ['T01', 'T02', 'T03', 'T04']
TEMP_SLOT_IDS = ['P1-1', 'P1-2', 'P1-3', 'P1-4']

SLOT_TYPE = dict(zip(SLOT_IDS, TAKEOFF_TYPE_SEQUENCE))
SLOT_DEPTH = {'T01': 1, 'T02': 2, 'T03': 3, 'T04': 4}

# 飞机：型号、当前临时停机位
AIRCRAFT = {
    'A01': {'type': 'A', 'pos': 'P1-1'},
    'B01': {'type': 'B', 'pos': 'P1-2'},
    'A02': {'type': 'A', 'pos': 'P1-3'},
    'B02': {'type': 'B', 'pos': 'P1-4'},
}

# 临时位出依赖：某临时位上的飞机必须等依赖临时位的飞机离开
TEMP_SLOT_EXIT_DEPS = {
    'P1-1': (),
    'P1-2': ('P1-1',),
    'P1-3': (),
    'P1-4': ('P1-3',),
}

TEMP_OWNER = {info['pos']: ac for ac, info in AIRCRAFT.items()}

# 示例干涉关系：外侧机位被占用时，内侧机位不可用。
# case_t2_binding 本身没有 C1/C2 数据，这里用 T01->T02、T03->T04 演示。
INTERFERENCE = {
    'T01': ('T02',),
    'T03': ('T04',),
}

OUTER_SLOTS = ('T01', 'T03')
INNER_SLOTS = ('T02', 'T04')


def build_state():
    """构造一份可被 domain / planner 读取的场景状态。"""
    return {
        'aircraft': {ac: dict(info) for ac, info in AIRCRAFT.items()},
        'slot_type': dict(SLOT_TYPE),
        'slot_depth': dict(SLOT_DEPTH),
        'temp_owner': dict(TEMP_OWNER),
        'exit_deps': {k: tuple(v) for k, v in TEMP_SLOT_EXIT_DEPS.items()},
        'tug_capacity': TUG_CAPACITY,
        'interference': {k: tuple(v) for k, v in INTERFERENCE.items()},
    }
