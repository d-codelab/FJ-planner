"""波次轮转场景的资源配置与初始状态。

资源配置按《资源描述1.0》逐项登记：区域（机位）、油口、充电口、直升机位、
降落区、牵引车、机库、弹射器、起飞准备区。任务输入与对象字段按《波次轮转领域》。

本文件只做三件事：
1. 用配置表声明资源类别、规格、容量和初始可用量；
2. 把配置表构造成 ResourceModel 时间轴，登记到 state.Resource_List；
3. 构造飞机对象字典、位置索引和服务口索引，供 domain 按 ID 查找。

配置文件不修改原场景、领域和资源模块，仅使用它们的公开接口。
"""

import os
import sys
import time

case_dir = os.path.dirname(os.path.abspath(__file__))
test_case_dir = os.path.dirname(case_dir)
project_root = os.path.dirname(test_case_dir)
sys.path.insert(0, project_root)
sys.path.insert(0, case_dir)

import domain  # noqa: F401  导入即完成方法/操作符声明
import htn_planner.TIR_Pyhop as TIR_Pyhop
import htn_planner.plan_utils as utils
from process_module.resource_process import (
    ResourceModel,
    ResourceType,
    get_quantity_at_time,
)
from process_module.temporal_process import TemporalConstraint


HORIZON = float('inf')

# ---------------------------------------------------------------------------
# 1. 飞机初始状态
# ---------------------------------------------------------------------------
# 字段口径按《波次轮转领域》1.2 节：位置、保障完成标记、当前持有的充电口。
# 飞机机位与保障能力由第 2 节的区域配置决定，这里只描述飞机自身。
#
# type 与 size 是两套体系：《波次轮转领域》用 A/B 作为任务机型标签，
# 《资源描述1.0》的机位/直升机位适配用「小/大」。这里同时给出两个字段，
# 机位适配查 size，任务输入仍用 type。

AIRCRAFT_SIZE = {'A': '大', 'B': '小'}

AIRCRAFT_INITIAL = {
    'A01': {
        'type': 'A',
        'size': AIRCRAFT_SIZE['A'],
        'power': '270V',
        'pos': 'P1-1',
        'powered': False,
        'fueled': False,
        'armed': False,
        'ins_aligned': False,
        'charge_port': None,
    },
    'A02': {
        'type': 'B',
        'size': AIRCRAFT_SIZE['B'],
        'power': '115V',
        'pos': 'P1-2',
        'powered': False,
        'fueled': False,
        'armed': False,
        'ins_aligned': False,
        'charge_port': None,
    },
    'A03': {
        'type': 'A',
        'size': AIRCRAFT_SIZE['A'],
        'power': '270V',
        'pos': 'P3-1',
        'powered': False,
        'fueled': False,
        'armed': False,
        'ins_aligned': False,
        'charge_port': None,
    },
}

# ---------------------------------------------------------------------------
# 2. 机位（区域）配置
# ---------------------------------------------------------------------------
# 《资源描述1.0》把每个区域写成一个“位置 -> 可执行保障清单”的块。这里把它拆成
# 结构化配置：capabilities 直接照抄原清单里的保障项名称，sources 记录来源设备 ID。
# charge_ports / fuel_ports 用于双向一致性校验，与第 3、4 节的覆盖表互相印证。

REGION_SLOTS = {
    'P1-1': {
        'region': '区域1',
        'capabilities': ('加油', '挂载', '充270V电', '惯导'),
        'charge_ports': ('充电口5',),
        'fuel_ports': ('油口5',),
    },
    'P1-2': {
        'region': '区域1',
        'capabilities': ('加油', '挂载', '充270V电', '惯导'),
        'charge_ports': ('充电口5',),
        'fuel_ports': ('油口5',),
    },
    'P1-3': {
        'region': '区域1',
        'capabilities': ('加油', '挂载', '充270V电', '充115V电', '惯导'),
        'charge_ports': ('充电口6',),
        'fuel_ports': ('油口6',),
    },
    'P1-4': {
        'region': '区域1',
        'capabilities': ('加油', '挂载', '充270V电', '充115V电', '惯导'),
        'charge_ports': ('充电口6',),
        'fuel_ports': ('油口7',),
    },
    'P1-5': {
        'region': '区域1',
        'capabilities': ('加油', '挂载', '充270V电'),
        'charge_ports': ('充电口7',),
        'fuel_ports': ('油口9',),
    },
    'P1-6': {
        'region': '区域1',
        'capabilities': ('加油', '挂载', '充270V电'),
        'charge_ports': ('充电口7',),
        'fuel_ports': ('油口9',),
    },
    'P1-7': {
        'region': '区域1',
        'capabilities': ('加油', '挂载', '充270V电'),
        'charge_ports': ('充电口7',),
        'fuel_ports': ('油口9',),
    },
    'P1-8': {
        'region': '区域1',
        'capabilities': ('加油', '挂载'),
        'charge_ports': (),
        'fuel_ports': ('油口8',),
    },
    'P1-9': {
        'region': '区域1',
        'capabilities': ('加油', '挂载', '充270V电', '充115V电'),
        'charge_ports': ('充电口8',),
        'fuel_ports': ('油口8',),
    },
    'P1-10': {
        'region': '区域1',
        'capabilities': ('加油', '挂载', '充270V电', '充115V电'),
        'charge_ports': ('充电口8',),
        'fuel_ports': ('油口7',),
    },
    'P1-11': {
        'region': '区域1',
        'capabilities': ('加油', '挂载', '充270V电', '充115V电'),
        'charge_ports': ('充电口6',),
        'fuel_ports': ('油口6',),
    },
    'P1-12': {
        'region': '区域1',
        'capabilities': ('加油', '挂载', '充270V电', '充115V电'),
        'charge_ports': ('充电口6',),
        'fuel_ports': ('油口7',),
    },
    'P2-1': {
        'region': '区域2',
        'capabilities': ('加油', '挂载', '充270V电', '惯导'),
        'charge_ports': ('充电口3',),
        'fuel_ports': ('油口3',),
    },
    'P2-2': {
        'region': '区域2',
        'capabilities': ('挂载', '充270V电', '充115V电', '惯导'),
        'charge_ports': ('充电口4',),
        'fuel_ports': (),
    },
    'P2-3': {
        'region': '区域2',
        'capabilities': ('加油', '挂载', '充270V电', '充115V电', '惯导'),
        'charge_ports': ('充电口4',),
        'fuel_ports': ('油口4',),
    },
    'P3-1': {
        'region': '区域3',
        'capabilities': ('加油', '挂载', '充270V电', '充115V电', '惯导'),
        'charge_ports': ('充电口1',),
        'fuel_ports': ('油口1',),
    },
    'P3-2': {
        'region': '区域3',
        'capabilities': ('加油', '挂载', '充270V电', '充115V电', '惯导'),
        'charge_ports': ('充电口1', '充电口2'),
        'fuel_ports': ('油口1', '油口2'),
    },
    'P3-3': {
        'region': '区域3',
        'capabilities': ('加油', '挂载', '充270V电', '惯导'),
        'charge_ports': ('充电口2',),
        'fuel_ports': ('油口2',),
    },
}

# 临时位（无保障能力，只用于降落后暂存）。《资源描述1.0》未单列，按领域稿保留。
TEMP_SLOTS = {
    'TMP-1': {'region': '临时位'},
    'TMP-2': {'region': '临时位'},
}

# 直升机位：适配类型与干涉位置直接取《资源描述1.0》的“直升机位”块。
HELICOPTER_SLOTS = {
    'H1': {'region': '直升机位', 'type_compatible': ('小',), 'interfere': ('P3-3',)},
    'H2': {'region': '直升机位', 'type_compatible': ('小', '大'),
           'interfere': ('P3-2', 'P3-3')},
    'H3': {'region': '直升机位', 'type_compatible': ('大',), 'interfere': ('P3-1', 'C3')},
    'H4': {'region': '直升机位', 'type_compatible': ('大',), 'interfere': ('C3',)},
    'H5': {'region': '直升机位', 'type_compatible': ('小',), 'interfere': ('C3',)},
}

# 降落区：只在降落动作期间占用。
LANDING_AREAS = {
    'LAND_1': {'region': '降落区', 'use_interval': 60},
}

# 起飞准备区：每个准备位容量 1。
TAKEOFF_PREP_AREAS = {
    'T1': {'region': '起飞准备区', 'capacity': 1},
    'T2': {'region': '起飞准备区', 'capacity': 1},
    'T3': {'region': '起飞准备区', 'capacity': 1},
}

# 展翼邻接：[P1-1，P1-2]、[P1-2，P1-3]、[P1-3，P1-4]，[P3-1，P3-2]、[P3-2，P3-3]。
# 原表是“对”的列表，这里转成对称邻接表，方便按单个机位查邻居。
WING_ADJACENCY = {
    'P1-1': ('P1-2',),
    'P1-2': ('P1-1', 'P1-3'),
    'P1-3': ('P1-2', 'P1-4'),
    'P1-4': ('P1-3',),
    'P3-1': ('P3-2',),
    'P3-2': ('P3-1', 'P3-3'),
    'P3-3': ('P3-2',),
}

# 区域互斥：[P1-3，P1-11]、[P1-4，P1-12]。互斥的两位置不能同时被占用。
REGION_EXCLUSIONS = (
    ('P1-3', 'P1-11'),
    ('P1-4', 'P1-12'),
)


# 原地展翼规则（全局默认）。区域1、区域3 的“展翼邻接”与这里一致；
# 区域2 的邻接在《资源描述1.0》里标“待配置”，按默认规则处理（不额外建立邻接）。
WING_SPREAD_RULE = {
    'prefer_in_place': True,
    'allow_when_neighbor_large': ('小', '大'),   # 邻位有大：允许类型=[]
    'allow_when_neighbor_small': ('小', '大'),   # 邻位有小且无大：允许类型=[小]
    'allow_when_neighbor_free': ('小', '大'),    # 邻位均未占用：允许类型=[小、大]
}

# 按《资源描述1.0》原样抄录的三条允许类型，空元组表示“不允许任何类型”。
WING_SPREAD_ALLOWED = {
    'neighbor_large': (),
    'neighbor_small_only': ('小',),
    'neighbor_free': ('小', '大'),
}

# ---------------------------------------------------------------------------
# 3. 油口配置
# ---------------------------------------------------------------------------
# 每个油口按“一条供油通道”登记，容量 1，覆盖位置直接取原表。

FUEL_PORTS = {
    '油口1': {'region': '区域3', 'covered_slots': ('P3-1',), 'capacity': 1},
    '油口2': {'region': '区域3', 'covered_slots': ('P3-2', 'P3-3'), 'capacity': 1},
    '油口3': {'region': '区域2', 'covered_slots': ('P2-1',), 'capacity': 1},
    '油口4': {'region': '区域2', 'covered_slots': ('P2-3',), 'capacity': 1},
    '油口5': {'region': '区域1', 'covered_slots': ('P1-1', 'P1-2'), 'capacity': 1},
    '油口6': {'region': '区域1', 'covered_slots': ('P1-3', 'P1-4', 'P1-11'), 'capacity': 1},
    '油口7': {'region': '区域1', 'covered_slots': ('P1-4', 'P1-10', 'P1-12'), 'capacity': 1},
    '油口8': {'region': '区域1', 'covered_slots': ('P1-7', 'P1-8', 'P1-9'), 'capacity': 1},
    '油口9': {'region': '区域1', 'covered_slots': ('P1-5', 'P1-6', 'P1-7'), 'capacity': 1},
}

# ---------------------------------------------------------------------------
# 4. 充电口配置
# ---------------------------------------------------------------------------
# 《资源描述1.0》的充电口不是“一种电压一条时间轴”，而是按电压规格分别计电缆数。
# ResourceModel 每条时间轴只表示一种数量，因此这里把一个充电口拆成两条资源：
#   充电口6      -> 115V 电缆 2 根（resource_kind='充电桩-115V'）
#   充电口6/270V -> 270V 电缆 4 根（resource_kind='充电桩-270V'）
# 两条资源都写入 state.charge_port_resources[原ID]，由 domain 按电压取对应的那条。
# 这样注册的不是“桩的个数”，而是“每种电压可用电缆数”，与 2.3 节的容量口径一致。

CHARGE_PORTS = {
    '充电口1': {'region': '区域3', 'covered_slots': ('P3-2', 'P3-1'),
                'cables': {'115V': 1, '270V': 2}},
    '充电口2': {'region': '区域3', 'covered_slots': ('P3-3',),
                'cables': {'270V': 2}},
    '充电口3': {'region': '区域2', 'covered_slots': ('P2-1',),
                'cables': {'270V': 2}},
    '充电口4': {'region': '区域2', 'covered_slots': ('P2-2', 'P2-3'),
                'cables': {'115V': 1, '270V': 2}},
    '充电口5': {'region': '区域1', 'covered_slots': ('P1-1', 'P1-2'),
                'cables': {'270V': 2}},
    '充电口6': {'region': '区域1', 'covered_slots': ('P1-3', 'P1-4', 'P1-11', 'P1-12'),
                'cables': {'115V': 2, '270V': 4}},
    '充电口7': {'region': '区域1', 'covered_slots': ('P1-5', 'P1-6', 'P1-7'),
                'cables': {'270V': 4}},
    '充电口8': {'region': '区域1', 'covered_slots': ('P1-9', 'P1-10'),
                'cables': {'115V': 1, '270V': 2}},
}

# 一根 115V 电缆折算两份 270V 供电额度（《资源描述1.0》“资源状态与时间轴”）。
# 当前只登记，不改写时间轴；供电额度联合校验见 domain 中的说明。
POWER_CREDIT_RULE = {'115V_in_270V_units': 2}

# ---------------------------------------------------------------------------
# 5. 牵引车、机库、弹射器
# ---------------------------------------------------------------------------

# 牵引车按类型各自一个资源池，不区分个体（与资源状态维护说明第 2 节一致）。
TUG_POOLS = {
    'TUG_BAR': {'resource_kind': '牵引车-有杆', 'vehicle_type': '有杆',
                'capacity': 9, 'initial_available': 9},
    'TUG_BARLESS': {'resource_kind': '牵引车-无杆', 'vehicle_type': '无杆',
                    'capacity': 3, 'initial_available': 3},
}

# 机库：一个资源池，容量 20。初始在库 0 架，所以可用容量 = 20。
HANGAR_POOL = {
    'HANGAR': {'resource_kind': '机库', 'capacity': 20, 'initial_available': 20},
}

# 弹射器：原表的“使用偏好顺序”写作 C1、C3、C2、C3，第 4 项重复，按 C1、C3、C2 处理。
CATAPULTS = {
    'C1': {'interfere': ('P1-5', 'P1-6', 'P1-8', 'P1-9', 'P1-10'),
           'cooldown': 40, 'min_interval_with_others': 40},
    'C2': {'interfere': ('P1-5', 'P1-6', 'P1-8', 'P1-9'),
           'cooldown': 40, 'min_interval_with_others': 40},
    'C3': {'interfere': ('H3', 'H4'),
           'cooldown': 40, 'min_interval_with_others': 40},
}

CATAPULT_PREFERENCE = ('C1', 'C3', 'C2')


def _reusable(resource_id, resource_kind, capacity, initial_available=None):
    """按可复用资源构造一条“全时域”时间轴，沿用原场景的初始化方式。"""
    available = capacity if initial_available is None else initial_available
    return ResourceModel(
        resource_id,
        resource_kind,
        ResourceType.REUSABLE,
        [(0, 0), (available, HORIZON)],
    )


def _attach(resource, **attributes):
    """把规格标签挂到资源实例上，不进入时间轴。"""
    resource.attributes = dict(attributes)
    return resource


def build_slot_resources(aircraft):
    """构造机位类位置资源。

    位置类资源（机位、直升机位、临时位、降落区、起飞准备区）都按容量 1 登记，
    初始可用量由飞机初始位置决定：有飞机停着的位置可用量为 0。
    """
    occupancy = {}
    for info in aircraft.values():
        occupancy[info['pos']] = occupancy.get(info['pos'], 0) + 1

    resources = {}

    all_slots = {}
    all_slots.update(REGION_SLOTS)
    all_slots.update(TEMP_SLOTS)
    all_slots.update(HELICOPTER_SLOTS)
    all_slots.update(TAKEOFF_PREP_AREAS)

    for slot_id, config in all_slots.items():
        capacity = config.get('capacity', 1)
        occupied = occupancy.get(slot_id, 0)
        if occupied > capacity:
            raise ValueError(f'{slot_id} 初始停放 {occupied} 架，超出容量 {capacity}')
        resource = _reusable(slot_id, '机位', capacity, capacity - occupied)
        _attach(
            resource,
            region=config['region'],
            capabilities=tuple(config.get('capabilities', ())),
            charge_ports=tuple(config.get('charge_ports', ())),
            fuel_ports=tuple(config.get('fuel_ports', ())),
            type_compatible=tuple(config.get('type_compatible', ('小', '大'))),
            interfere=tuple(config.get('interfere', ())),
        )
        resources[slot_id] = resource

    for area_id, config in LANDING_AREAS.items():
        resource = _reusable(area_id, '降落区', 1, 1 - occupancy.get(area_id, 0))
        _attach(resource, region=config['region'],
                use_interval=config['use_interval'],
                interfere=tuple(config.get('interfere', ())))
        resources[area_id] = resource

    return resources


def charge_channel_id(port_id, voltage):
    """充电口在某电压下的时间轴 ID。单电压口沿用原 ID，多电压口加电压后缀。"""
    cables = CHARGE_PORTS[port_id]['cables']
    return port_id if len(cables) == 1 else f'{port_id}/{voltage}'


def build_service_resources():
    """构造油口、充电口（按电压拆条）、牵引车池、机库、弹射器。"""
    resources = {}

    for port_id, config in FUEL_PORTS.items():
        resource = _reusable(port_id, '加油口', config['capacity'])
        _attach(resource, region=config['region'],
                covered_slots=tuple(config['covered_slots']),
                media='同质燃油')
        resources[port_id] = resource

    for port_id, config in CHARGE_PORTS.items():
        covered = tuple(config['covered_slots'])
        for voltage, count in config['cables'].items():
            resource = _reusable(charge_channel_id(port_id, voltage),
                                 f'充电桩-{voltage}', count)
            _attach(resource, region=config['region'], voltage=voltage,
                    port=port_id, covered_slots=covered)
            resources[resource.resource_id] = resource

    for pool_id, config in list(TUG_POOLS.items()) + list(HANGAR_POOL.items()):
        resource = _reusable(pool_id, config['resource_kind'],
                             config['capacity'], config['initial_available'])
        _attach(resource, vehicle_type=config.get('vehicle_type'),
                max_capacity=config['capacity'])
        resources[pool_id] = resource

    for catapult_id, config in CATAPULTS.items():
        resource = _reusable(catapult_id, '弹射器', 1)
        _attach(resource, interfere=tuple(config['interfere']),
                cooldown=config['cooldown'],
                min_interval_with_others=config['min_interval_with_others'])
        resources[catapult_id] = resource

    return resources


def check_config_consistency(slot_resources, service_resources):
    """校验《资源描述1.0》里两侧互相描述的关系是否闭合。

    返回 (errors, warnings)：
    - errors：登记错误（覆盖了未登记/非法机位、声明了能力却没有来源设备），必须修正；
    - warnings：原文档两侧描述不完全一致（机位清单与本机位可用的设备清单有出入），
      按“文档优先”保留原值，仅提示复核。
    """
    errors = []
    warnings = []

    def _channel_ids(port_id):
        return {
            charge_channel_id(port_id, voltage)
            for voltage in CHARGE_PORTS[port_id]['cables']
        }

    def _resource_ids(state_map):
        return set(state_map)

    for port_id, config in CHARGE_PORTS.items():
        covered = set(config['covered_slots'])
        for slot_id in covered:
            slot = slot_resources.get(slot_id)
            if slot is None:
                errors.append(f'{port_id} 覆盖了未登记的机位 {slot_id}')
                continue
            if slot.resource_kind != '机位':
                errors.append(f'{port_id} 覆盖了非机位 {slot_id}')
                continue
        for slot_id, slot in slot_resources.items():
            if slot.resource_kind != '机位':
                continue
            if port_id in slot.attributes['charge_ports'] and slot_id not in covered:
                warnings.append(
                    f'{slot_id} 的保障清单登记了 {port_id}，但《资源描述1.0》的'
                    f'充电口覆盖表中 {port_id} 不含 {slot_id}')

    for port_id, config in FUEL_PORTS.items():
        covered = set(config['covered_slots'])
        for slot_id in covered:
            slot = slot_resources.get(slot_id)
            if slot is None:
                errors.append(f'{port_id} 覆盖了未登记的机位 {slot_id}')
                continue
            if slot.resource_kind != '机位':
                errors.append(f'{port_id} 覆盖了非机位 {slot_id}')
                continue
        for slot_id, slot in slot_resources.items():
            if slot.resource_kind != '机位':
                continue
            if port_id in slot.attributes['fuel_ports'] and slot_id not in covered:
                warnings.append(
                    f'{slot_id} 的保障清单登记了 {port_id}，但《资源描述1.0》的'
                    f'油口覆盖表中 {port_id} 不含 {slot_id}')

    for slot_id, slot in slot_resources.items():
        if slot.resource_kind != '机位':
            continue
        capabilities = slot.attributes.get('capabilities', ())
        for voltage in ('270V', '115V'):
            if f'充{voltage}电' not in capabilities:
                continue
            ok = any(
                service_resources.get(channel_id) is not None
                for port_id in slot.attributes['charge_ports']
                if port_id in CHARGE_PORTS
                for channel_id in _channel_ids(port_id)
                if service_resources[channel_id].attributes['voltage'] == voltage
            )
            if not ok:
                errors.append(f'{slot_id} 声明可用 {voltage}，但它的充电口没有 {voltage} 电缆')
        if '加油' in capabilities and not slot.attributes['fuel_ports']:
            errors.append(f'{slot_id} 声明可加油，但没有登记油口')

    return errors, warnings


# 《资源描述1.0》机位清单与设备覆盖表的两侧出入。文档优先，保留不一致处并在加载时提示。
CONFIG_CONFLICT_NOTES = {
    ('P3-2', '充电口2'): '保障清单写“充270V电（来源：充电口1、充电口2）”，覆盖表只写 充电口2→[P3-3]',
    ('P3-2', '油口1'): '保障清单写“加油（来源：油口1、油口2）”，覆盖表只写 油口1→[P3-1]',
    ('P1-4', '油口6'): '覆盖表写 油口6→[P1-3、P1-4、P1-11]，P1-4 的保障清单只写“来源：油口7”',
    ('P1-7', '油口8'): '覆盖表写 油口8→[P1-7、P1-8、P1-9]，P1-7 的保障清单只写“来源：油口9”',
}


# ---------------------------------------------------------------------------
# 6. 波次轮转任务输入（《波次轮转领域》1.1 节）
# ---------------------------------------------------------------------------
# takeoff_time / landing_time 是“最早时刻”下界，实际时刻由资源时间轴分配。
#
# 规模说明：当前规划器是偏序搜索 + 每步整状态 deepcopy，单波 1 架约 0.05 s、
# 2 架约 17 s、3 架会指数级增长。因此默认配置只放 2 架，3 架以上请用
# `SOLVE_SCALE` 分段提交（每次只解一部分，再把结果时刻作为下一次的输入）。

# 第一条波次：两架飞机做保障—展翼—滑行—起飞，然后各自回场。
WAVE_PLAN = [
    {
        'wave_id': 'W1',
        'support_start': 0,
        'aircraft': [
            {'id': 'A01', 'type': 'A', 'power': '270V',
             'takeoff_time': 7200, 'landing_time': 9000},
            {'id': 'A02', 'type': 'B', 'power': '115V',
             'takeoff_time': 7350, 'landing_time': 9150},
        ],
    },
]

# 三架飞机的完整输入，供分段求解或换成更强的搜索策略时使用。
WAVE_PLAN_FULL = [
    {
        'wave_id': 'W1',
        'support_start': 0,
        'aircraft': [
            {'id': 'A01', 'type': 'A', 'power': '270V',
             'takeoff_time': 7200, 'landing_time': 9000},
            {'id': 'A02', 'type': 'B', 'power': '115V',
             'takeoff_time': 7350, 'landing_time': 9150},
            {'id': 'A03', 'type': 'A', 'power': '270V',
             'takeoff_time': 7500, 'landing_time': 9300},
        ],
    },
]

# 分段规模：None 表示一次解完；给出整数则按该数量分批提交。
SOLVE_SCALE = None

TaskList = [
    {
        'TaskName': 'WaveRotation',
        'Parameters': [WAVE_PLAN],
        'StartTime': 'RT_st',
        'EndTime': 'RT_et',
        'ResourceDemand': {},
    }
]

Constraints_List = [
    TemporalConstraint('RT', 'RT_st', 0),
    TemporalConstraint('RT', 'RT_et', 20000),
]


# ---------------------------------------------------------------------------
# 7. 组装 state
# ---------------------------------------------------------------------------

def build_state(name='case_wave_rotation'):
    """构造一份完整的波次轮转初始状态。"""
    aircraft = {ac: dict(info) for ac, info in AIRCRAFT_INITIAL.items()}

    slot_resources = build_slot_resources(aircraft)
    service_resources = build_service_resources()

    errors, warnings = check_config_consistency(slot_resources, service_resources)
    if errors:
        raise ValueError('资源配置错误：\n' + '\n'.join(errors))

    state = TIR_Pyhop.State(name)
    state.aircraft = aircraft
    state.Resource_List = list(slot_resources.values()) + list(service_resources.values())

    # 位置索引：能停放飞机的位置（机位、临时位、直升机位、起飞准备区、降落区、弹射器）。
    # 油口、充电口不是停放位置，不进这个索引。
    state.position_resources = dict(slot_resources)
    for resource in service_resources.values():
        if resource.resource_kind == '弹射器':
            state.position_resources[resource.resource_id] = resource
    # 机位索引：只含机位（区域位 + 临时位），用于查保障能力。
    state.slot_resources = {
        resource_id: resource for resource_id, resource in slot_resources.items()
        if resource.resource_kind == '机位'
    }
    state.slot_ids = tuple(
        slot_id for slot_id in slot_resources
        if slot_resources[slot_id].resource_kind == '机位'
        and slot_resources[slot_id].attributes['region'] != '临时位'
    )
    state.temp_slot_ids = tuple(slot_id for slot_id in TEMP_SLOTS)
    state.landing_area_ids = tuple(LANDING_AREAS)
    state.catapult_ids = tuple(CATAPULTS)
    state.catapult_preference = CATAPULT_PREFERENCE
    state.takeoff_prep_ids = tuple(TAKEOFF_PREP_AREAS)

    # 服务口索引：按《资源描述1.0》里的原始充电口 ID 查找。
    # 同一个 ID 下可能挂多条时间轴（不同电压），所以值是列表。
    state.charge_port_resources = {}
    for resource in service_resources.values():
        if resource.resource_kind.startswith('充电桩-'):
            state.charge_port_resources.setdefault(
                resource.attributes['port'], []).append(resource)
    state.fuel_port_resources = {
        resource_id: resource for resource_id, resource in service_resources.items()
        if resource.resource_kind == '加油口'
    }
    state.tug_pool_ids = {
        config['vehicle_type']: pool_id for pool_id, config in TUG_POOLS.items()
    }
    state.hangar_pool_id = next(iter(HANGAR_POOL))

    # 位置占用关系（快照）。算子推进时同步维护。
    state.slot_owner = {position_id: None for position_id in state.position_resources}
    for ac, info in aircraft.items():
        if info['pos'] in state.slot_owner:
            state.slot_owner[info['pos']] = ac

    state.wing_adjacency = {slot_id: tuple(neighbors)
                            for slot_id, neighbors in WING_ADJACENCY.items()}
    state.region_exclusions = tuple(REGION_EXCLUSIONS)
    state.wing_spread_allowed = dict(WING_SPREAD_ALLOWED)
    state.wing_spread_rule = dict(WING_SPREAD_RULE)

    for ac, info in aircraft.items():
        if info['pos'] not in state.position_resources:
            raise ValueError(f'{ac} 的初始位置 {info["pos"]} 未登记在位置索引中')

    return state


# 兼容原场景 pfile 的写法：直接给出全局 state。
state = build_state()


# ---------------------------------------------------------------------------
# 8. 运行
# ---------------------------------------------------------------------------

def main():
    from copy import deepcopy

    print('== 飞机初始状态 ==')
    for ac, info in state.aircraft.items():
        print(f"  {ac}  型号={info['type']}  用电={info['power']}  位置={info['pos']}")

    print('\n== 位置资源初始可用量 ==')
    for resource_id in state.position_resources:
        resource = state.position_resources[resource_id]
        available = get_quantity_at_time(resource.quantity_timeline, 0)
        print(f'  {resource_id:<8} {resource.resource_kind}  可用 {available:.0f}')

    print('\n== 服务资源初始可用量 ==')
    for resource in state.Resource_List:
        if resource.resource_kind in ('机位', '降落区'):
            continue
        available = get_quantity_at_time(resource.quantity_timeline, 0)
        print(f'  {resource.resource_id:<16} {resource.resource_kind}  可用 {available:.0f}')

    print('\n== 规划 ==')
    start = time.time()
    result = TIR_Pyhop.plan(deepcopy(state), TaskList, Constraints_List,
                            verbose=int(os.environ.get('PLAN_VERBOSE', '0')))
    cost = time.time() - start
    print('\n** TimeCost: %.4f s' % cost)

    if not result:
        print('规划失败。')
        return

    makespan = utils.get_finished_time(result)
    print('** Makespan: %s' % makespan)

    result_path = os.path.join(case_dir, 'result.txt')
    with open(result_path, 'w', encoding='utf-8') as handle:
        handle.write('** TimeCost: %.4f s\n' % cost)
        handle.write('** Makespan: %s\n' % makespan)
        handle.write('** 资源时间轴 **\n')
        for resource in TIR_Pyhop.FINAL_STATE.Resource_List:
            if len(resource.quantity_timeline) > 2:
                handle.write('** %s : %s\n'
                             % (resource.resource_id, resource.quantity_timeline))
        handle.write('** 动作序列 **\n')
        for item in result:
            handle.write(str(item) + '\n')
    print('结果已写入：', result_path)


if __name__ == '__main__':
    main()
