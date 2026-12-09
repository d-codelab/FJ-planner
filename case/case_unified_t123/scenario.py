"""统一场景输入：飞机、位置、资源、覆盖关系。

任务只决定“用哪架飞机、什么时候起飞/降落、起飞顺序”；
资源场景保持固定。

资源配置依据《资源描述 1.0》：

* 工位 18 个：P1-1~P1-12（区域1）、P2-1~P2-3（区域2）、P3-1~P3-3（区域3）
* 能源接口 A（油口）9 个，每个容量 1，按覆盖工位供给
* 能源接口 B（充电口）8 个物理口，按电压拆成 270V / 115V 两档，容量取电缆根数
* 每个物理充电口有一把 115V 互斥锁，用于 270V/115V 电压互斥
* 发车位 C1~C3、回收区 LAND_1、升降通道 ELEV_1/ELEV_2
* 牵引设备两池、缓冲库 20
* 起飞准备区的 T1/T2/T3 三个机位按要求**不配置**

资源规则不写在本文件：进/出依赖、区域互斥、展翼判定、发车位与回收区规则
统一放在 rules/*.json，由 resource_rules.py 加载，domain 直接查询。
"""

from process_module.resource_process import ResourceModel, ResourceType
import htn_planner.TIR_Pyhop as TIR_Pyhop
import resource_rules
from path_service import FixedPathService

INF = float('inf')
RULES = resource_rules.get_rules()


def _reusable(resource_id, kind, capacity=1):
    return ResourceModel(
        resource_id,
        kind,
        ResourceType.REUSABLE,
        [(0, 0), (capacity, INF)],
    )


# ---------------------------------------------------------------------------
# 工位（18 个，容量均为 1）
# ---------------------------------------------------------------------------
# one_stop：一站式保障位，一次占用即可完成全部保障工序
# type_compatible：可保障的单元型号
# fuel_ports：可接入的能源接口 A
# charge_piles：可接入的能源接口 B（按电压拆分的实例 ID）
# services：本工位具备的保障能力
# depth：同组内的排序深度

ONE_STOP_SLOT_IDS = ('P1-1', 'P1-2', 'P1-3', 'P1-4')

SUPPORT_SLOT_SPECS = {
    # ----- 区域 1：P1-1 ~ P1-12 -----
    'P1-1': {
        'one_stop': True,
        'fuel_ports': ('OIL_5',),
        'charge_piles': ('CHG_5',),
        'services': ('fuel', 'load', 'power_270', 'align'),
        'depth': 1,
    },
    'P1-2': {
        'one_stop': True,
        'fuel_ports': ('OIL_5',),
        'charge_piles': ('CHG_5',),
        'services': ('fuel', 'load', 'power_270', 'align'),
        'depth': 2,
    },
    'P1-3': {
        'one_stop': True,
        'fuel_ports': ('OIL_6',),
        'charge_piles': ('CHG_6_270', 'CHG_6_115'),
        'services': ('fuel', 'load', 'power_270', 'power_115', 'align'),
        'depth': 3,
    },
    'P1-4': {
        'one_stop': True,
        'fuel_ports': ('OIL_6', 'OIL_7'),
        'charge_piles': ('CHG_6_270', 'CHG_6_115'),
        'services': ('fuel', 'load', 'power_270', 'power_115', 'align'),
        'depth': 4,
    },
    'P1-5': {
        'one_stop': False,
        'fuel_ports': ('OIL_9',),
        'charge_piles': ('CHG_7',),
        'services': ('fuel', 'load', 'power_270'),
        'depth': 5,
    },
    'P1-6': {
        'one_stop': False,
        'fuel_ports': ('OIL_9',),
        'charge_piles': ('CHG_7',),
        'services': ('fuel', 'load', 'power_270'),
        'depth': 6,
    },
    'P1-7': {
        'one_stop': False,
        'fuel_ports': ('OIL_8', 'OIL_9'),
        'charge_piles': ('CHG_7',),
        'services': ('fuel', 'load', 'power_270'),
        'depth': 7,
    },
    'P1-8': {
        'one_stop': False,
        'fuel_ports': ('OIL_8',),
        'charge_piles': (),
        'services': ('fuel', 'load'),
        'depth': 8,
    },
    'P1-9': {
        'one_stop': False,
        'fuel_ports': ('OIL_8',),
        'charge_piles': ('CHG_8_270', 'CHG_8_115'),
        'services': ('fuel', 'load', 'power_270', 'power_115'),
        'depth': 9,
    },
    'P1-10': {
        'one_stop': False,
        'fuel_ports': ('OIL_7',),
        'charge_piles': ('CHG_8_270', 'CHG_8_115'),
        'services': ('fuel', 'load', 'power_270', 'power_115'),
        'depth': 10,
    },
    'P1-11': {
        'one_stop': False,
        'fuel_ports': ('OIL_6',),
        'charge_piles': ('CHG_6_270', 'CHG_6_115'),
        'services': ('fuel', 'load', 'power_270', 'power_115'),
        'depth': 11,
    },
    'P1-12': {
        'one_stop': False,
        'fuel_ports': ('OIL_7',),
        'charge_piles': ('CHG_6_270', 'CHG_6_115'),
        'services': ('fuel', 'load', 'power_270', 'power_115'),
        'depth': 12,
    },
    # ----- 区域 2：P2-1 ~ P2-3 -----
    'P2-1': {
        'one_stop': False,
        'fuel_ports': ('OIL_3',),
        'charge_piles': ('CHG_3',),
        'services': ('fuel', 'load', 'power_270', 'align'),
        'depth': 21,
    },
    'P2-2': {
        'one_stop': False,
        'fuel_ports': (),
        'charge_piles': ('CHG_4_270', 'CHG_4_115'),
        'services': ('load', 'power_270', 'power_115', 'align'),
        'depth': 22,
    },
    'P2-3': {
        'one_stop': False,
        'fuel_ports': ('OIL_4',),
        'charge_piles': ('CHG_4_270', 'CHG_4_115'),
        'services': ('fuel', 'load', 'power_270', 'power_115', 'align'),
        'depth': 23,
    },
    # ----- 区域 3：P3-1 ~ P3-3 -----
    'P3-1': {
        'one_stop': False,
        'fuel_ports': ('OIL_1',),
        'charge_piles': ('CHG_1_270', 'CHG_1_115'),
        'services': ('fuel', 'load', 'power_270', 'power_115', 'align'),
        'depth': 31,
    },
    'P3-2': {
        'one_stop': False,
        'fuel_ports': ('OIL_1', 'OIL_2'),
        'charge_piles': ('CHG_1_270', 'CHG_1_115', 'CHG_2'),
        'services': ('fuel', 'load', 'power_270', 'power_115', 'align'),
        'depth': 32,
    },
    'P3-3': {
        'one_stop': False,
        'fuel_ports': ('OIL_2',),
        'charge_piles': ('CHG_2',),
        'services': ('fuel', 'load', 'power_270', 'align'),
        'depth': 33,
    },
}

# 可承接中转停放的工位（原 temp 位职责由工位兼任，不另立临时位）
# 实际参与规划的由 ACTIVE_SLOT_IDS 过滤，故此处定义为全部工位，
# 避免不同任务剪枝后 temp 候选为空。

# ---------------------------------------------------------------------------
# 本任务可用工位
# ---------------------------------------------------------------------------
# 资源规则尚未配置完整，18 个工位全部参与候选会让偏序搜索空间爆炸
# （原简化场景 11 个工位 0.56 s 可解，全量 20 个工位超 300 s 未解）。
# 这里按任务限定参与规划的工位；规则补齐后可放开为全量 SLOT_IDS_ALL。
#
# 这只是搜索范围，不是资源定义：所有工位仍在 Resource_List 里，
# 容量、覆盖关系、相邻关系均按文档保留。

SLOT_IDS_ALL = tuple(SUPPORT_SLOT_SPECS)

# 可承接中转停放的工位：与工位同一批，按任务的可用范围再过滤
TEMP_SLOT_IDS = SLOT_IDS_ALL

ACTIVE_SLOT_IDS = {
    # 回收后转场：降落单元只做停放中转，取区域 1 前 8 个工位。
    # TODO(T1): 尚未跑通。4 架单元同时降落到带中转依赖的工位上会形成
    # 层层等待，搜索超时。已排除候选数量、temp 数量、依赖定义、能源接口
    # 数量的影响；根因疑为"工位兼任中转位"后 temp 链与保障位重叠。
    # 待资源规则补齐后处理，届时可放开为全量 SLOT_IDS_ALL。
    'T1': (
        'P1-1', 'P1-2', 'P1-3', 'P1-4',
        'P1-5', 'P1-6', 'P1-7', 'P1-8',
    ),
    # 起飞准备：只需少量工位停放待发单元
    'T2': (
        'P1-1', 'P1-2', 'P1-3', 'P1-4',
        'P1-5', 'P1-6', 'P1-7', 'P1-8',
    ),
    # 波次轮转：区域 1 为主，含 115V 供电能力的 P1-3/P1-4 必须在内
    'T3': (
        'P1-1', 'P1-2', 'P1-3', 'P1-4',
        'P1-5', 'P1-6', 'P1-7', 'P1-8',
        'P1-9', 'P1-10', 'P1-11', 'P1-12',
    ),
}

# 目标起飞位（起飞准备区 T1/T2/T3 按需求不配置）
TAKEOFF_SLOT_SEQUENCE = ('T01', 'T02')
TAKEOFF_ORDER = {'T01': 1, 'T02': 2}


# ---------------------------------------------------------------------------
# 能源接口 A（油口）：9 个，每个容量 1
# ---------------------------------------------------------------------------

FUEL_PORT_SPECS = {
    'OIL_1': {'covered_slots': ('P3-1', 'P3-2')},
    'OIL_2': {'covered_slots': ('P3-2', 'P3-3')},
    'OIL_3': {'covered_slots': ('P2-1',)},
    'OIL_4': {'covered_slots': ('P2-3',)},
    'OIL_5': {'covered_slots': ('P1-1', 'P1-2')},
    'OIL_6': {'covered_slots': ('P1-3', 'P1-4', 'P1-11')},
    'OIL_7': {'covered_slots': ('P1-4', 'P1-10', 'P1-12')},
    'OIL_8': {'covered_slots': ('P1-7', 'P1-8', 'P1-9')},
    'OIL_9': {'covered_slots': ('P1-5', 'P1-6', 'P1-7')},
}


# ---------------------------------------------------------------------------
# 能源接口 B（充电口）：8 个物理口，按电压拆分，容量取电缆根数
# 文档中一支 115V 电缆占两份 270V 额度；本轮按电压各自独立计时，
# 共享额度规则留待规则层补充。
# ---------------------------------------------------------------------------

CHARGE_PILE_SPECS = {
    # 区域 3
    'CHG_1_270': {'power_kind': '270V', 'cable_count': 2, 'covered_slots': ('P3-1', 'P3-2')},
    'CHG_1_115': {'power_kind': '115V', 'cable_count': 1, 'covered_slots': ('P3-1', 'P3-2')},
    'CHG_2': {'power_kind': '270V', 'cable_count': 2, 'covered_slots': ('P3-2', 'P3-3')},
    # 区域 2
    'CHG_3': {'power_kind': '270V', 'cable_count': 2, 'covered_slots': ('P2-1',)},
    'CHG_4_270': {'power_kind': '270V', 'cable_count': 2, 'covered_slots': ('P2-2', 'P2-3')},
    'CHG_4_115': {'power_kind': '115V', 'cable_count': 1, 'covered_slots': ('P2-2', 'P2-3')},
    # 区域 1
    'CHG_5': {'power_kind': '270V', 'cable_count': 2, 'covered_slots': ('P1-1', 'P1-2')},
    'CHG_6_270': {'power_kind': '270V', 'cable_count': 4, 'covered_slots': ('P1-3', 'P1-4', 'P1-11', 'P1-12')},
    'CHG_6_115': {'power_kind': '115V', 'cable_count': 2, 'covered_slots': ('P1-3', 'P1-4', 'P1-11', 'P1-12')},
    'CHG_7': {'power_kind': '270V', 'cable_count': 4, 'covered_slots': ('P1-5', 'P1-6', 'P1-7')},
    'CHG_8_270': {'power_kind': '270V', 'cable_count': 2, 'covered_slots': ('P1-9', 'P1-10')},
    'CHG_8_115': {'power_kind': '115V', 'cable_count': 1, 'covered_slots': ('P1-9', 'P1-10')},
}


# ---------------------------------------------------------------------------
# 其他位置资源
# ---------------------------------------------------------------------------

ELEVATOR_IDS = ('ELEV_1', 'ELEV_2')
CATAPULT_IDS = ('C1', 'C2', 'C3')
LANDING_AREA_IDS = ('LAND_1',)
# 转场位：适配类型与干涉位置见 rules/transfer_slot.json
TRANSFER_SLOT_IDS = ('H1', 'H2', 'H3', 'H4', 'H5')

# 牵引设备与缓冲库
TUG_TYPES = {
    'TUG_BAR': {'count': 9},
    'TUG_BARLESS': {'count': 3},
}
HANGAR_CAPACITY = 20


# ---------------------------------------------------------------------------
# 规则：统一由 rules/*.json 管理，这里不再重复定义
# ---------------------------------------------------------------------------
# 相邻关系、进/出依赖、区域互斥、展翼判定表、发车位与回收区规则，
# 全部在 rules/ 目录下按类别分文件配置，由 resource_rules.py 加载。
# 改规则只需改 JSON，domain 会在下次加载时生效。
#
# 文件清单：
#   rules/slot_dependencies.json  工位进出依赖、离开顺序组、区域互斥、展翼邻接
#   rules/catapult.json           发车位干涉位置、冷却、间隔、偏好顺序
#   rules/transfer_slot.json      转场位适配类型与干涉位置
#   rules/landing_area.json       回收区使用间隔与干涉位置
#   rules/wing_spread.json        原地展翼判定表
#   rules/service_resource.json   充电额度共享、升降通道转运


# ---------------------------------------------------------------------------
# 作业单元
# ---------------------------------------------------------------------------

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
    # 115V 单元停在有 115V 供电的工位，避免挤占唯一的 115V 充电口
    'T3': {
        'A01': 'P1-5', 'B01': 'P1-3', 'A02': 'P1-7',
        'A03': 'P1-4', 'A04': 'P1-8',
    },
}

def _slot_attributes(slot_id, spec):
    """补齐工位的通用属性。"""
    attrs = dict(spec)
    attrs.setdefault('type_compatible', ('A', 'B'))
    attrs['role'] = 'support'
    attrs['one_stop'] = bool(spec.get('one_stop', False))
    attrs['zone'] = slot_id[:2]
    # 同时兼任中转位，供 SelfTransfer 选择
    attrs['is_temp'] = slot_id in TEMP_SLOT_IDS
    return attrs


def build_state(task_type='T3'):
    state = TIR_Pyhop.State('case_unified_t123')
    state.task_type = task_type

    positions = []

    for slot_id, spec in SUPPORT_SLOT_SPECS.items():
        res = _reusable(slot_id, '工位', 1)
        res.attributes = _slot_attributes(slot_id, spec)
        positions.append(res)

    # 目标起飞位
    for slot_id in TAKEOFF_SLOT_SEQUENCE:
        res = _reusable(slot_id, '机位', 1)
        res.attributes = {
            'role': 'target',
            'depth': TAKEOFF_ORDER[slot_id],
            'one_stop': False,
        }
        positions.append(res)

    for elevator_id in ELEVATOR_IDS:
        res = _reusable(elevator_id, '升降梯', 1)
        res.attributes = {'role': 'elevator', 'one_stop': False}
        positions.append(res)

    for area_id in LANDING_AREA_IDS:
        res = _reusable(area_id, '回收区', 1)
        res.attributes = {'role': 'landing', 'one_stop': False}
        positions.append(res)

    for catapult_id in CATAPULT_IDS:
        res = _reusable(catapult_id, '发车位', 1)
        res.attributes = {'role': 'catapult', 'one_stop': False}
        positions.append(res)

    for transfer_id in TRANSFER_SLOT_IDS:
        res = _reusable(transfer_id, '转场位', 1)
        res.attributes = {'role': 'transfer', 'one_stop': False}
        positions.append(res)

    # 能源接口 A：每口容量 1
    fuel_ports = []
    for port_id, attrs in FUEL_PORT_SPECS.items():
        res = _reusable(port_id, '能源接口A', 1)
        res.attributes = dict(attrs)
        fuel_ports.append(res)

    # 能源接口 B：容量取电缆根数
    charge_piles = []
    for pile_id, attrs in CHARGE_PILE_SPECS.items():
        capacity = attrs.get('cable_count', 1)
        res = _reusable(pile_id, '能源接口B', capacity)
        res.attributes = {
            'power_capability': (attrs['power_kind'],),
            'covered_slots': attrs['covered_slots'],
            'cable_count': capacity,
        }
        charge_piles.append(res)

    # 115V 互斥锁：每个物理充电口一把，270V 占用时扣 1，115V 要求锁满
    charge_locks = []
    charge_lock_resources = {}
    if RULES.voltage_exclusion_enabled():
        for port_id in RULES.charge_quota_ports():
            lock = _reusable(
                '%s_115V_LOCK' % port_id,
                '充电锁',
                RULES.voltage_lock_capacity(),
            )
            lock.attributes = {
                'role': 'charge_lock',
                'physical_port': port_id,
            }
            charge_locks.append(lock)
            charge_lock_resources[port_id] = lock

    # 牵引设备按类型池化
    tugs = []
    for tug_id, attrs in TUG_TYPES.items():
        res = _reusable(tug_id, '牵引设备', attrs['count'])
        res.attributes = {'count': attrs['count']}
        tugs.append(res)

    hangar = _reusable('HANGAR', '缓冲库', HANGAR_CAPACITY)
    hangar.attributes = {'capacity': HANGAR_CAPACITY}

    state.Resource_List = positions + fuel_ports + charge_piles + charge_locks + tugs + [hangar]

    state.slot_resources = {
        r.resource_id: r for r in state.Resource_List
        if r.resource_kind in ('工位', '机位')
    }
    state.position_resources = {
        r.resource_id: r for r in state.Resource_List
        if r.resource_kind in ('工位', '机位', '升降梯', '回收区', '发车位', '转场位')
    }
    state.charge_pile_resources = {r.resource_id: r for r in charge_piles}
    state.charge_lock_resources = charge_lock_resources
    state.fuel_port_resources = {r.resource_id: r for r in fuel_ports}
    state.tug_resources = {r.resource_id: r for r in tugs}
    state.hangar_resource = hangar

    state.slot_ids = tuple(state.slot_resources)
    state.active_slot_ids = ACTIVE_SLOT_IDS[task_type]
    state.temp_slot_ids = tuple(
        slot for slot in TEMP_SLOT_IDS if slot in state.active_slot_ids
    )
    state.one_stop_slot_ids = tuple(
        slot_id for slot_id in state.slot_ids
        if state.slot_resources[slot_id].attributes.get('one_stop')
    )
    state.slot_depth = {
        slot_id: r.attributes.get('depth', 0)
        for slot_id, r in state.slot_resources.items()
    }
    state.elevator_ids = tuple(ELEVATOR_IDS)
    state.catapult_ids = tuple(CATAPULT_IDS)
    state.landing_area_ids = tuple(LANDING_AREA_IDS)
    # 转场位（按规则参与候选）；升降梯、回收区、发车位也属于位置资源
    state.transfer_slot_ids = tuple(TRANSFER_SLOT_IDS)
    # 发车位使用计数，供规则里的偏好序列取位
    state.catapult_use_count = {}

    state.takeoff_slot_sequence = list(TAKEOFF_SLOT_SEQUENCE)
    state.takeoff_slot_type = {}
    state.takeoff_order = dict(TAKEOFF_ORDER)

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

    # 路径层接口壳子：固定时长 + 简单可达判断。
    # 后续替换成真实路径服务即可；路径预留由规划器持有。
    state.path_service = FixedPathService()
    state.path_reservations = {}
    state.layout_version = 'deck_v1'
    return state
