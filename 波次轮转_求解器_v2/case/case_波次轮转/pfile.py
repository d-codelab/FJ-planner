"""资源状态与时间轴的统一维护层（pfile v2）。

本文件只做三件事，**不含任何业务规则**：

1. **配置**：用一张按“资源类别”组织的配置表，声明所有资源（含飞机）的
   容量、初始状态和规格标签。改配置即可改场景，不用改代码。
2. **建对象**：把配置翻译成 `ResourceModel`，每个实例一条时间轴。
3. **建索引**：把实例按业务常用维度分组，供 domain 按 ID 查。

规则（谁能用哪个油口、展翼能否原地、弹射器怎么选）一律留给 domain。
本文件不判断“该不该”，只回答“有什么、此刻还剩多少”。

--------------------------------------------------------------------------
时间轴口径（与 resource_process.ResourceModel 一致）
--------------------------------------------------------------------------
`quantity_timeline` 是 [(可用量, 时刻), ...]，采用**右端点编码**：

    [(q0, t0), (q1, t1), (q2, t2)]  表示
        [t0, t1) 内可用 q1
        [t1, t2) 内可用 q2

第一个点是起点锚点，它的“可用量”不参与查询。所以初始状态统一写成
`[(0, 0), (initial_available, HORIZON)]`。

可用量恒等于「容量 - 已占用量」，所有占用都通过
`update_timeline(start, end, +n)` 扣减、`update_timeline(start, end, -n)` 归还，
不在别处另行维护计数。
"""

import os
import sys

CASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(os.path.dirname(CASE_DIR))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from htn_planner.TIR_Pyhop import State
from process_module.resource_process import (
    ResourceModel,
    ResourceType,
    get_quantity_at_time,
)


HORIZON = float('inf')
# 持续占用的右端点。不能直接用 inf：update_timeline 用 `t0 < t <= t1` 扫时间轴，
# 传 inf 会把起点锚点 (q, 0) 一起扣掉，导致时刻 0 的可用量被误减。
HOLD_FOREVER = 10 ** 9


# ==========================================================================
# 第 1 节　资源类别的默认设定
# ==========================================================================
# 每一类资源的“默认行为”在这里集中声明，单个实例可用同名键覆盖。
#
#   capacity     默认容量（按容量管理的资源用这个）
#   service      是否服务型资源（油口、充电口这类只被占用、不停飞机）
#   holdable     是否支持“持续占用到显式释放”（通电、停位、在库）
#   unit         可用量单位，仅用于打印
#   initial      默认初始可用量
#   attributes   默认规格标签

RESOURCE_CLASS_DEFAULTS = {
    # ---------------------- 可以停放飞机的位置 ----------------------
    '机位': {
        'capacity': 1, 'service': False, 'holdable': True, 'unit': '个',
        'initial': 1, 'attributes': {},
    },
    '临时位': {
        'capacity': 1, 'service': False, 'holdable': True, 'unit': '个',
        'initial': 1, 'attributes': {},
    },
    '直升机位': {
        'capacity': 1, 'service': False, 'holdable': True, 'unit': '个',
        'initial': 1, 'attributes': {},
    },
    '起飞准备区': {
        'capacity': 1, 'service': False, 'holdable': True, 'unit': '个',
        'initial': 1, 'attributes': {},
    },
    '弹射器': {
        'capacity': 1, 'service': False, 'holdable': True, 'unit': '台',
        'initial': 1, 'attributes': {},
    },
    '降落区': {
        'capacity': 1, 'service': False, 'holdable': True, 'unit': '个',
        'initial': 1, 'attributes': {},
    },
    '升降梯': {
        'capacity': 1, 'service': False, 'holdable': True, 'unit': '部',
        'initial': 1, 'attributes': {},
    },
    # ------------------------- 服务型资源 -------------------------
    '油口': {
        'capacity': 1, 'service': True, 'holdable': False, 'unit': '通道',
        'initial': 1, 'attributes': {},
    },
    '充电口': {
        'capacity': 1, 'service': True, 'holdable': True, 'unit': '根电缆',
        'initial': 1, 'attributes': {},
    },
    # ------------------------- 池化资源 -------------------------
    '牵引车': {
        'capacity': 1, 'service': True, 'holdable': False, 'unit': '台',
        'initial': None,            # None = 默认等于容量
        'attributes': {},
    },
    '机库': {
        'capacity': 20, 'service': True, 'holdable': True, 'unit': '架',
        'initial': None, 'attributes': {},
    },
    # -------------------------- 演练对象 --------------------------
    '飞机': {
        # 飞机的“可用量”表示“闲置”：初始全部可用，被任务占用时扣减
        'capacity': 1, 'service': False, 'holdable': True, 'unit': '架',
        'initial': 1, 'attributes': {},
    },
}


# ==========================================================================
# 第 2 节　资源配置（手动调整区）
# ==========================================================================
# 通用结构：
#
#   资源ID: {
#       'capacity':  可选，覆盖类默认容量
#       'available': 可选，初始可用量；None 表示等于容量
#       'attributes': 规格标签字典，原样挂到资源对象上
#       'group':     可选，实例分组名（写进 state.resource_groups）
#   }
#
# 这里只提供数据，不做解释——解释规则请写在 domain。

# --------------------------------------------------------------------------
# 2.1 区域机位
# --------------------------------------------------------------------------
# attributes 只描述“这台设备是什么”，不描述“它能不能被某架飞机用”：
#   region            所属区域
#   capabilities       该机位具备的保障能力名
#   charge_ports       物理上能接到的充电口 ID
#   fuel_ports         物理上能接到的油口 ID
#   type_compatible    可停放的飞机尺寸
#   one_stop           是否一站式保障位
#   depth              排序用的深度

REGION_SLOTS = {
    # ---------------------------- 区域 3 ----------------------------
    'P3-1': {
        'region': '区域3',
        'capabilities': ('加油', '挂载', '充270V电', '充115V电', '惯导'),
        'charge_ports': ('充电口1',),
        'fuel_ports': ('油口1',),
        'type_compatible': ('小', '大'),
        'one_stop': True, 'depth': 3,
    },
    'P3-2': {
        'region': '区域3',
        'capabilities': ('加油', '挂载', '充270V电', '充115V电', '惯导'),
        'charge_ports': ('充电口1', '充电口2'),
        'fuel_ports': ('油口1', '油口2'),
        'type_compatible': ('小', '大'),
        'one_stop': True, 'depth': 3,
    },
    'P3-3': {
        'region': '区域3',
        'capabilities': ('加油', '挂载', '充270V电', '惯导'),
        'charge_ports': ('充电口2',),
        'fuel_ports': ('油口2',),
        'type_compatible': ('小', '大'),
        'one_stop': True, 'depth': 3,
    },
    # ---------------------------- 区域 2 ----------------------------
    'P2-1': {
        'region': '区域2',
        'capabilities': ('加油', '挂载', '充270V电', '惯导'),
        'charge_ports': ('充电口3',),
        'fuel_ports': ('油口3',),
        'type_compatible': ('小', '大'),
        'one_stop': True, 'depth': 2,
    },
    'P2-2': {
        'region': '区域2',
        'capabilities': ('挂载', '充270V电', '充115V电', '惯导'),
        'charge_ports': ('充电口4',),
        'fuel_ports': (),
        'type_compatible': ('小', '大'),
        'one_stop': True, 'depth': 2,
    },
    'P2-3': {
        'region': '区域2',
        'capabilities': ('加油', '挂载', '充270V电', '充115V电', '惯导'),
        'charge_ports': ('充电口4',),
        'fuel_ports': ('油口4',),
        'type_compatible': ('小', '大'),
        'one_stop': True, 'depth': 2,
    },
    # ---------------------------- 区域 1 ----------------------------
    'P1-1': {
        'region': '区域1',
        'capabilities': ('加油', '挂载', '充270V电', '惯导'),
        'charge_ports': ('充电口5',),
        'fuel_ports': ('油口5',),
        'type_compatible': ('小', '大'),
        'one_stop': True, 'depth': 1,
    },
    'P1-2': {
        'region': '区域1',
        'capabilities': ('加油', '挂载', '充270V电', '惯导'),
        'charge_ports': ('充电口5',),
        'fuel_ports': ('油口5',),
        'type_compatible': ('小', '大'),
        'one_stop': True, 'depth': 1,
    },
    'P1-3': {
        'region': '区域1',
        'capabilities': ('加油', '挂载', '充270V电', '充115V电', '惯导'),
        'charge_ports': ('充电口6',),
        'fuel_ports': ('油口6',),
        'type_compatible': ('小', '大'),
        'one_stop': True, 'depth': 1,
    },
    'P1-4': {
        'region': '区域1',
        'capabilities': ('加油', '挂载', '充270V电', '充115V电', '惯导'),
        'charge_ports': ('充电口6',),
        'fuel_ports': ('油口6', '油口7'),
        'type_compatible': ('小', '大'),
        'one_stop': True, 'depth': 1,
    },
    'P1-5': {
        'region': '区域1',
        'capabilities': ('加油', '挂载', '充270V电'),
        'charge_ports': ('充电口7',),
        'fuel_ports': ('油口9',),
        'type_compatible': ('小', '大'),
        'one_stop': True, 'depth': 1,
    },
    'P1-6': {
        'region': '区域1',
        'capabilities': ('加油', '挂载', '充270V电'),
        'charge_ports': ('充电口7',),
        'fuel_ports': ('油口9',),
        'type_compatible': ('小', '大'),
        'one_stop': True, 'depth': 1,
    },
    'P1-7': {
        'region': '区域1',
        'capabilities': ('加油', '挂载', '充270V电'),
        'charge_ports': ('充电口7',),
        'fuel_ports': ('油口8', '油口9'),
        'type_compatible': ('小', '大'),
        'one_stop': True, 'depth': 1,
    },
    'P1-8': {
        'region': '区域1',
        'capabilities': ('加油', '挂载'),
        'charge_ports': (),
        'fuel_ports': ('油口8',),
        'type_compatible': ('小', '大'),
        'one_stop': True, 'depth': 1,
    },
    'P1-9': {
        'region': '区域1',
        'capabilities': ('加油', '挂载', '充270V电', '充115V电'),
        'charge_ports': ('充电口8',),
        'fuel_ports': ('油口8',),
        'type_compatible': ('小', '大'),
        'one_stop': True, 'depth': 1,
    },
    'P1-10': {
        'region': '区域1',
        'capabilities': ('加油', '挂载', '充270V电', '充115V电'),
        'charge_ports': ('充电口8',),
        'fuel_ports': ('油口7',),
        'type_compatible': ('小', '大'),
        'one_stop': True, 'depth': 1,
    },
    'P1-11': {
        'region': '区域1',
        'capabilities': ('加油', '挂载', '充270V电', '充115V电'),
        'charge_ports': ('充电口6',),
        'fuel_ports': ('油口6',),
        'type_compatible': ('小', '大'),
        'one_stop': True, 'depth': 1,
    },
    'P1-12': {
        'region': '区域1',
        'capabilities': ('加油', '挂载', '充270V电', '充115V电'),
        'charge_ports': ('充电口6',),
        'fuel_ports': ('油口7',),
        'type_compatible': ('小', '大'),
        'one_stop': True, 'depth': 1,
    },
}

# --------------------------------------------------------------------------
# 2.2 临时位 / 直升机位 / 起飞准备区
# --------------------------------------------------------------------------
TEMP_SLOTS = {
    'TMP-1': {'region': '临时位', 'depth': 0},
    'TMP-2': {'region': '临时位', 'depth': 0},
}

HELICOPTER_SLOTS = {
    'H1': {'type_compatible': ('小',), 'depth': 2},
    'H2': {'type_compatible': ('小', '大'), 'depth': 2},
    'H3': {'type_compatible': ('大',), 'depth': 2},
    'H4': {'type_compatible': ('大',), 'depth': 2},
    'H5': {'type_compatible': ('小',), 'depth': 2},
}

TAKEOFF_PREP_SLOTS = {
    'T1': {'depth': 1},
    'T2': {'depth': 1},
    'T3': {'depth': 1},
}

# --------------------------------------------------------------------------
# 2.3 降落区 / 弹射器 / 升降梯
# --------------------------------------------------------------------------
LANDING_AREAS = {
    'LAND_1': {'use_interval': 60},
}

# 弹射器：只写“这台设备是什么”。冷却、间隔、偏好顺序等规则留给 domain
CATAPULTS = {
    'C1': {'interfere_hint': ('P1-5', 'P1-6', 'P1-8', 'P1-9', 'P1-10')},
    'C2': {'interfere_hint': ('P1-5', 'P1-6', 'P1-8', 'P1-9')},
    'C3': {'interfere_hint': ('H3', 'H4')},
}

ELEVATORS = {
    'E1': {'near': ('油口3', '油口4')},
    'E2': {'near': ('油口5', '油口6')},
}

# --------------------------------------------------------------------------
# 2.4 油口
# --------------------------------------------------------------------------
# covered_slots 与机位的 fuel_ports 是同一件事的两种写法，加载时双向校验。
FUEL_PORTS = {
    '油口1': {'region': '区域3', 'covered_slots': ('P3-1', 'P3-2')},
    '油口2': {'region': '区域3', 'covered_slots': ('P3-2', 'P3-3')},
    '油口3': {'region': '区域2', 'covered_slots': ('P2-1',)},
    '油口4': {'region': '区域2', 'covered_slots': ('P2-3',)},
    '油口5': {'region': '区域1', 'covered_slots': ('P1-1', 'P1-2')},
    '油口6': {'region': '区域1', 'covered_slots': ('P1-3', 'P1-4', 'P1-11')},
    '油口7': {'region': '区域1', 'covered_slots': ('P1-4', 'P1-10', 'P1-12')},
    '油口8': {'region': '区域1', 'covered_slots': ('P1-7', 'P1-8', 'P1-9')},
    '油口9': {'region': '区域1', 'covered_slots': ('P1-5', 'P1-6', 'P1-7')},
}

# --------------------------------------------------------------------------
# 2.5 充电口
# --------------------------------------------------------------------------
# 一个充电口可能同时有多种电压。每条电压通道单独一条时间轴：
#   单电压口 → ID 沿用原名（如「充电口2」）
#   多电压口 → ID 加电压后缀（如「充电口1/270V」「充电口1/115V」）
# 这样“115V 有 1 根、270V 有 2 根”才能各自被独立占用。
CHARGE_PORTS = {
    '充电口1': {'region': '区域3', 'cables': {'115V': 1, '270V': 2},
                'covered_slots': ('P3-1', 'P3-2')},
    '充电口2': {'region': '区域3', 'cables': {'270V': 2},
                'covered_slots': ('P3-2', 'P3-3')},
    '充电口3': {'region': '区域2', 'cables': {'270V': 2},
                'covered_slots': ('P2-1',)},
    '充电口4': {'region': '区域2', 'cables': {'115V': 1, '270V': 2},
                'covered_slots': ('P2-2', 'P2-3')},
    '充电口5': {'region': '区域1', 'cables': {'270V': 2},
                'covered_slots': ('P1-1', 'P1-2')},
    '充电口6': {'region': '区域1', 'cables': {'115V': 2, '270V': 4},
                'covered_slots': ('P1-3', 'P1-4', 'P1-11', 'P1-12')},
    '充电口7': {'region': '区域1', 'cables': {'270V': 4},
                'covered_slots': ('P1-5', 'P1-6', 'P1-7')},
    '充电口8': {'region': '区域1', 'cables': {'115V': 1, '270V': 2},
                'covered_slots': ('P1-9', 'P1-10')},
}

# --------------------------------------------------------------------------
# 2.6 牵引车 / 机库
# --------------------------------------------------------------------------
TUG_POOLS = {
    'TUG_BAR': {'vehicle_type': '有杆', 'capacity': 9},
    'TUG_BARLESS': {'vehicle_type': '无杆', 'capacity': 3},
}

HANGAR = {
    'HANGAR': {'capacity': 20},
}

# --------------------------------------------------------------------------
# 2.7 飞机（演练对象）
# --------------------------------------------------------------------------
# 飞机与其它资源唯一的区别：它的“可用量”表示“闲置”，被占用表示“正在执行任务/保障”。
# size 与 type 是两套口径：type 用 A/B（任务输入），size 用 小/大（机位适配）。
AIRCRAFT_SIZE = {'A': '大', 'B': '小'}

AIRCRAFT = {
    'A01': {'type': 'A', 'size': AIRCRAFT_SIZE['A'], 'power': '270V', 'pos': 'P1-1'},
    'A02': {'type': 'B', 'size': AIRCRAFT_SIZE['B'], 'power': '115V', 'pos': 'P1-2'},
    'A03': {'type': 'A', 'size': AIRCRAFT_SIZE['A'], 'power': '270V', 'pos': 'P3-1'},
}

# 飞机上随动作变化、但不进时间轴的状态字段及初值。
AIRCRAFT_STATE_INITIAL = {
    'powered': False,
    'fueled': False,
    'armed': False,
    'ins_aligned': False,
    'charge_port': None,
    'state': '待命',
}


# ==========================================================================
# 第 3 节　汇总成一张总表
# ==========================================================================

def charge_channel_id(port_id, voltage):
    """充电口在某电压下的时间轴 ID。"""
    cables = CHARGE_PORTS[port_id]['cables']
    if len(cables) == 1:
        return port_id
    return '%s/%s' % (port_id, voltage)


def build_resource_config():
    """把分段的配置合并成 {资源ID: 配置}，只做结构校验，不判断业务规则。"""
    config = {}

    def add(resource_id, kind, **extra):
        if resource_id in config:
            raise ValueError('资源 ID 重复：%s' % resource_id)
        entry = {'kind': kind}
        entry.update(extra)
        config[resource_id] = entry

    for slot_id, attrs in REGION_SLOTS.items():
        add(slot_id, '机位', attributes=dict(attrs))
    for slot_id, attrs in TEMP_SLOTS.items():
        add(slot_id, '临时位', attributes=dict(attrs))
    for slot_id, attrs in HELICOPTER_SLOTS.items():
        add(slot_id, '直升机位', attributes=dict(attrs))
    for slot_id, attrs in TAKEOFF_PREP_SLOTS.items():
        add(slot_id, '起飞准备区', attributes=dict(attrs))
    for area_id, attrs in LANDING_AREAS.items():
        add(area_id, '降落区', attributes=dict(attrs))
    for cid, attrs in CATAPULTS.items():
        add(cid, '弹射器', attributes=dict(attrs))
    for eid, attrs in ELEVATORS.items():
        add(eid, '升降梯', attributes=dict(attrs))
    for pid, attrs in FUEL_PORTS.items():
        add(pid, '油口', attributes=dict(attrs))
    for pid, attrs in CHARGE_PORTS.items():
        for voltage, count in attrs['cables'].items():
            add(charge_channel_id(pid, voltage), '充电口', capacity=count,
                attributes={'port': pid, 'voltage': voltage,
                            'region': attrs['region'],
                            'covered_slots': tuple(attrs['covered_slots'])})
    for pool_id, attrs in TUG_POOLS.items():
        add(pool_id, '牵引车', capacity=attrs['capacity'],
            attributes={'vehicle_type': attrs['vehicle_type']})
    for pool_id, attrs in HANGAR.items():
        add(pool_id, '机库', capacity=attrs['capacity'],
            attributes={'max_capacity': attrs['capacity']})
    for ac, attrs in AIRCRAFT.items():
        merged = dict(attrs)
        merged.update(AIRCRAFT_STATE_INITIAL)
        add(ac, '飞机', attributes=merged)

    return config


# ==========================================================================
# 第 4 节　建资源对象与时间轴
# ==========================================================================

def class_default(kind, key):
    if kind not in RESOURCE_CLASS_DEFAULTS:
        raise KeyError(
            '资源类别 %r 未在 RESOURCE_CLASS_DEFAULTS 中登记；新增类别请先在那里加一条。'
            % kind)
    return RESOURCE_CLASS_DEFAULTS[kind][key]


def initial_timeline(available, capacity):
    """构造初始时间轴：[(0, 0), (available, HORIZON)]。"""
    if not 0 <= available <= capacity:
        raise ValueError('初始可用量 %r 超出容量 %r' % (available, capacity))
    return [(0, 0), (available, HORIZON)]


def build_resource(entry, resource_id):
    """把一条配置翻译成 ResourceModel。只做格式转换，不解释语义。"""
    kind = entry['kind']
    capacity = entry.get('capacity', class_default(kind, 'capacity'))
    available = entry.get('available')
    if available is None:
        available = capacity

    resource = ResourceModel(
        resource_id=resource_id,
        resource_kind=kind,
        resource_type=ResourceType.REUSABLE,
        quantity_timeline=initial_timeline(available, capacity),
    )
    # ResourceModel 本身不保存容量，只保存可用量，这里补一份
    resource.capacity = capacity
    resource.unit = class_default(kind, 'unit')
    resource.is_service = class_default(kind, 'service')
    resource.holdable = class_default(kind, 'holdable')

    attributes = dict(class_default(kind, 'attributes'))
    attributes.update(entry.get('attributes') or {})
    resource.attributes = attributes
    return resource


def build_resources(config):
    """批量构建 {资源ID: ResourceModel}。"""
    return {rid: build_resource(entry, rid) for rid, entry in config.items()}


# ==========================================================================
# 第 5 节　初始占用：飞机停在机位上
# ==========================================================================
# 飞机初始位置与机位初始可用量是同一件事的两面。配置里只写飞机的 pos，
# 这里统一换算成对机位的占用，避免两处手改不一致。

def apply_initial_occupancy(resources):
    """按飞机的初始位置扣减对应位置的可用量，并记录占用方。

    初始占用时刻记 0，并写入位置账本，这样第一次转移时能正常释放起点。
    """
    ledger = {}
    for rid in sorted(resources):
        resource = resources[rid]
        if resource.resource_kind != '飞机':
            continue
        pos = resource.attributes.get('pos')
        if pos is None or pos not in resources:
            raise ValueError('飞机 %s 的初始位置 %r 未登记为资源' % (rid, pos))
        target = resources[pos]
        if target.resource_kind == '飞机':
            raise ValueError('飞机 %s 不能停在飞机 %s 上' % (rid, pos))
        if get_quantity_at_time(target.quantity_timeline, 0) < 1:
            raise ValueError('%s 初始可用量为 0，无法停放 %s' % (pos, rid))
        # 位置被占：可用量扣减 1，并记录占用方与占用时刻
        target.update_timeline(0, HORIZON, 1)
        target.attributes['occupied_by'] = rid
        ledger[pos] = {'aircraft': rid, 'start': 0}
    return ledger


# ==========================================================================
# 第 6 节　索引：按业务常用维度分组
# ==========================================================================
# 只分组、不筛选判断。domain 需要什么维度就取什么索引。

# 能停放飞机的资源类别
POSITION_KINDS = ('机位', '临时位', '直升机位', '起飞准备区', '降落区', '弹射器', '升降梯')


def build_indexes(resources):
    """生成 state 上的各类索引，全部引用同一批资源对象。"""
    index = {}

    by_kind = {}
    for rid, resource in resources.items():
        by_kind.setdefault(resource.resource_kind, {})[rid] = resource
    index['by_kind'] = by_kind

    index['position_resources'] = {
        rid: r for rid, r in resources.items() if r.resource_kind in POSITION_KINDS
    }
    index['slot_resources'] = dict(by_kind.get('机位', {}))
    index['service_resources'] = {
        rid: r for rid, r in resources.items() if r.is_service
    }

    charge_ports = {}
    for rid, resource in by_kind.get('充电口', {}).items():
        charge_ports.setdefault(resource.attributes['port'], []).append(resource)
    index['charge_port_resources'] = charge_ports

    index['fuel_port_resources'] = dict(by_kind.get('油口', {}))
    index['aircraft_resources'] = dict(by_kind.get('飞机', {}))

    regions = {}
    for rid, resource in by_kind.get('机位', {}).items():
        regions.setdefault(resource.attributes.get('region'), []).append(resource)
    index['slots_by_region'] = regions

    # 位置占用表：位置 ID -> 当前停放的飞机 ID
    index['slot_owner'] = {
        rid: resource.attributes.get('occupied_by')
        for rid, resource in index['position_resources'].items()
    }

    # ---- ID 集合：只按类别罗列，不表达任何偏好顺序 ----
    # 偏好顺序（哪个先用）属于规则，由 domain 自己维护。
    index['temp_slot_ids'] = tuple(by_kind.get('临时位', {}))
    index['elevator_ids'] = tuple(by_kind.get('升降梯', {}))
    index['catapult_ids'] = tuple(by_kind.get('弹射器', {}))
    index['landing_area_ids'] = tuple(by_kind.get('降落区', {}))
    index['takeoff_prep_ids'] = tuple(by_kind.get('起飞准备区', {}))
    index['helicopter_slot_ids'] = tuple(by_kind.get('直升机位', {}))
    index['region_slot_ids'] = tuple(by_kind.get('机位', {}))
    index['all_position_ids'] = tuple(index['position_resources'])

    # 牵引车池：按类型索引
    index['tug_pool_ids'] = {
        resource.attributes.get('vehicle_type'): rid
        for rid, resource in by_kind.get('牵引车', {}).items()
    }
    index['hangar_pool_ids'] = tuple(by_kind.get('机库', {}))

    return index


# ==========================================================================
# 第 7 节　组装 state
# ==========================================================================

def build_state(name='wave_rotation'):
    """构造一份可直接交给规划器的 state。"""
    config = build_resource_config()
    resources = build_resources(config)
    initial_ledger = apply_initial_occupancy(resources)

    state = State(name)
    state.Resource_List = list(resources.values())
    state.resource_by_id = resources
    state.resource_config = config          # 配置原文，供 domain 只读查询
    state.resource_id_list = tuple(resources)
    state.position_ledger = dict(initial_ledger)   # 位置占用账本

    for key, value in build_indexes(resources).items():
        setattr(state, key, value)

    # 飞机字典：从资源对象派生快照，供算子按 dict 读写
    state.aircraft = {}
    for rid, resource in state.aircraft_resources.items():
        snapshot = dict(resource.attributes)
        snapshot.pop('occupied_by', None)
        state.aircraft[rid] = snapshot

    return state


# ==========================================================================
# 第 8 节　通用读写工具（供 domain 调用）
# ==========================================================================
# 这些函数只做程序性操作（占用/归还/查询），不含“该不该”的判断。

def availability(resource, at_time=0):
    """某资源在指定时刻的可用量。"""
    return get_quantity_at_time(resource.quantity_timeline, at_time)


def occupy_interval(resource, start, end, quantity=1):
    """区间占用：[start, end) 内扣减 quantity，到点自动归还。"""
    resource.update_timeline(start, end, quantity)


def hold(resource, start, quantity=1):
    """持续占用：从 start 起扣减，直到显式 release。"""
    resource.update_timeline(start, HOLD_FOREVER, quantity)


def release(resource, start, quantity=1):
    """释放持续占用：从 start 起归还。"""
    resource.update_timeline(start, HOLD_FOREVER, -quantity)


# ---- 位置占用账本 ----
# 时间轴本身只记数量，不记“这次占用是谁在什么时候拿的”。于是会出现这样的情况：
#
#   飞机 A01 先被规划了「降落 -> 转入 P1-3」（占用时刻 9060），
#   随后才被规划「从 P1-3 滑向弹射器」（释放时刻 3690）。
#
# 由于算子读的是同一个 pos，后一个动作会去释放 P1-3，而占用要到 9060 才发生，
# 结果 P1-3 在 9060 之后可用量变成 2 —— 超过容量 1。
#
# 账本记下每次 hold 的 (资源ID, 占用方, 占用时刻)，release 时先核对再归还，
# 保证「先有占用、后有释放」，且释放时刻不早于占用时刻。

def _ledger(state):
    ledger = getattr(state, 'position_ledger', None)
    if ledger is None:
        ledger = {}
        state.position_ledger = ledger
    return ledger


def claim_position(state, position_id, aircraft_id, start):
    """登记一次位置占用，并写入时间轴。"""
    resource = state.position_resources[position_id]
    hold(resource, start, 1)
    _ledger(state)[position_id] = {'aircraft': aircraft_id, 'start': start}
    state.slot_owner[position_id] = aircraft_id


def release_position(state, position_id, start, aircraft_id=None):
    """释放一次位置占用。

    只有满足下列条件才真正归还，否则返回 False 且不改时间轴：
    1. 该位置确实有一条占用记录；
    2. 占用记录属于这架飞机（给了 aircraft_id 时）；
    3. 释放时刻不早于占用时刻。

    这三点合起来，杜绝了“对没占过的位置做释放”导致的超容量。
    """
    ledger = _ledger(state)
    record = ledger.get(position_id)
    if record is None:
        return False
    if aircraft_id is not None and record['aircraft'] != aircraft_id:
        return False
    if record['start'] is not None and start < record['start']:
        return False

    resource = state.position_resources[position_id]
    release(resource, start, 1)
    ledger.pop(position_id, None)
    state.slot_owner[position_id] = None
    return True


def position_holder(state, position_id):
    """当前占用该位置的飞机 ID；未占用返回 None。"""
    record = _ledger(state).get(position_id)
    return record['aircraft'] if record else None


def move_aircraft(state, aircraft_id, to_position, start):
    """把飞机从当前位置转到目标位置：起点归还、目标占用。

    只改时间轴与占用表，不判断转移是否合法；合法性由 domain 在校验后调用。
    起点释放走 release_position，没占过就不归还（避免超容量）。
    """
    ac_resource = state.aircraft_resources[aircraft_id]
    from_position = ac_resource.attributes.get('pos')

    if from_position is not None and from_position in state.position_resources:
        release_position(state, from_position, start, aircraft_id)

    claim_position(state, to_position, aircraft_id, start)

    ac_resource.attributes['pos'] = to_position
    state.aircraft[aircraft_id]['pos'] = to_position
    return from_position, to_position


# ---- 飞机状态时间轴 ----
# 飞机的时间轴记录“此刻是否在忙”：可用量 1 = 闲置，0 = 正在执行某个动作/任务。
#
# 写时间轴分两步，原因是算子执行时 EndTime 的时刻还没被 STN 固定：
#
#   第 1 步（算子内）mark_aircraft_state：只记状态名、开始时刻、结束时间节点名。
#   第 2 步（规划结束后）fill_aircraft_state_ends：按最终 STN 解出结束时刻，
#                       把整段 [start, end) 一次性写入飞机时间轴。
#
# 这样时间轴与状态日志的区间严格一致，且不需要在算子内猜 EndTime。

def mark_aircraft_state(state, aircraft_id, state_name, start_time, end_node=None):
    """算子内登记一次状态变更（只记，不写时间轴）。"""
    log = getattr(state, 'aircraft_state_log', None)
    if log is None:
        log = []
        state.aircraft_state_log = log
    log.append({
        'aircraft': aircraft_id,
        'state': state_name,
        'start': start_time,
        'end_node': end_node,
        'end': None,
    })
    state.aircraft[aircraft_id]['state'] = state_name


def fill_aircraft_state_ends(state, solution=None):
    """规划结束后：把每条状态的结束时刻解出来，并写进飞机时间轴。

    solution 是 `find_earliest_solution()` 的返回（节点 -> 时刻）。缺省时从
    state.stn 自行求解。写入后时间轴才真正反映“什么时候在忙”。
    返回写入了多少条。
    """
    log = getattr(state, 'aircraft_state_log', None) or []
    if not log:
        return 0

    if solution is None:
        solution = state.stn.find_earliest_solution()

    written = 0
    for entry in log:
        if entry['end'] is not None:
            continue
        end_node = entry.get('end_node')
        end_time = solution.get(end_node) if end_node is not None else None
        if end_time is None or end_time == float('-inf') or end_time == HORIZON:
            continue
        entry['end'] = end_time
        start_time = entry['start']
        if end_time > start_time:
            resource = state.aircraft_resources[entry['aircraft']]
            occupy_interval(resource, start_time, end_time, 1)
            written += 1
    return written


def aircraft_state_at(state, aircraft_id, at_time):
    """某时刻飞机在执行什么。优先查状态日志（含状态名），查不到回落到时间轴。"""
    log = getattr(state, 'aircraft_state_log', None) or []
    for entry in log:
        if entry['aircraft'] != aircraft_id:
            continue
        end = entry['end']
        if entry['start'] <= at_time and (end is None or at_time < end):
            return entry['state']
    return '待命' if not aircraft_busy(state, aircraft_id, at_time) else '执行任务'


def aircraft_busy(state, aircraft_id, at_time):
    """某时刻飞机是否在忙（时间轴可用量为 0）。"""
    resource = state.aircraft_resources[aircraft_id]
    return availability(resource, at_time) < 1


def snapshot(state):
    """导出当前所有资源的可用量表，用于回放与比对。"""
    return {rid: list(resource.quantity_timeline)
            for rid, resource in state.resource_by_id.items()}


def resource_report(state, at_time=None):
    """汇总一份可读的资源状态表。

    at_time 给定时只报该时刻的可用量；否则报初始值。
    """
    rows = []
    for rid in state.resource_id_list:
        resource = state.resource_by_id[rid]
        moment = 0 if at_time is None else at_time
        rows.append({
            'id': rid,
            'kind': resource.resource_kind,
            'available': availability(resource, moment),
            'capacity': resource.capacity,
            'unit': resource.unit,
            'owner': resource.attributes.get('occupied_by'),
        })
    return rows


def playback(state, at_time):
    """回放某个时刻的完整状态：各资源可用量 + 各飞机位置与状态。"""
    result = {
        'time': at_time,
        'resources': {
            rid: availability(resource, at_time)
            for rid, resource in state.resource_by_id.items()
        },
        'aircraft': {},
    }
    for ac in state.aircraft_resources:
        resource = state.aircraft_resources[ac]
        result['aircraft'][ac] = {
            'pos': resource.attributes.get('pos'),
            'state': aircraft_state_at(state, ac, at_time),
            'busy': aircraft_busy(state, ac, at_time),
        }
    return result


# ==========================================================================
# 第 9 节　结构自检（只查结构，不查业务规则）
# ==========================================================================

def check_structure(state):
    """检查容量区间、索引同一性、覆盖关系双向闭合、初始位置。返回问题列表。"""
    problems = []

    # 1. 容量区间
    for rid, resource in state.resource_by_id.items():
        for quantity, moment in resource.quantity_timeline:
            if quantity < 0:
                problems.append('%s 在 %g 可用量为负' % (rid, moment))
            elif quantity > resource.capacity:
                problems.append('%s 在 %g 可用量超过容量 %g'
                                % (rid, moment, resource.capacity))

    # 2. 索引引用同一批对象
    for name in ('position_resources', 'slot_resources', 'service_resources',
                 'fuel_port_resources', 'aircraft_resources'):
        for rid, resource in getattr(state, name).items():
            if state.resource_by_id.get(rid) is not resource:
                problems.append('%s[%s] 不是主表中的同一个对象' % (name, rid))
    for port_id, channels in state.charge_port_resources.items():
        for channel in channels:
            if state.resource_by_id.get(channel.resource_id) is not channel:
                problems.append('充电口 %s 的通道 %s 不在主表'
                                % (port_id, channel.resource_id))

    # 3. 机位 → 油口/充电口 覆盖闭合
    for rid, slot in state.slot_resources.items():
        for port_id in slot.attributes.get('fuel_ports', ()):
            port = state.resource_by_id.get(port_id)
            if port is None:
                problems.append('%s 引用了未登记油口 %s' % (rid, port_id))
            elif rid not in port.attributes.get('covered_slots', ()):
                problems.append('%s 登记了油口 %s，但该油口覆盖表不含它' % (rid, port_id))
        for port_id in slot.attributes.get('charge_ports', ()):
            channels = state.charge_port_resources.get(port_id)
            if not channels:
                problems.append('%s 引用了未登记充电口 %s' % (rid, port_id))
                continue
            for channel in channels:
                if rid not in channel.attributes.get('covered_slots', ()):
                    problems.append('%s 登记了充电口 %s，但 %s 覆盖表不含它'
                                    % (rid, port_id, channel.resource_id))

    # 4. 油口/充电口 → 机位 覆盖闭合
    for port_id, port in state.fuel_port_resources.items():
        for slot_id in port.attributes.get('covered_slots', ()):
            slot = state.slot_resources.get(slot_id)
            if slot is None:
                problems.append('油口 %s 覆盖了未登记机位 %s' % (port_id, slot_id))
            elif port_id not in slot.attributes.get('fuel_ports', ()):
                problems.append('油口 %s 覆盖 %s，但该机位未登记此油口' % (port_id, slot_id))

    for port_id, channels in state.charge_port_resources.items():
        for channel in channels:
            for slot_id in channel.attributes.get('covered_slots', ()):
                slot = state.slot_resources.get(slot_id)
                if slot is None:
                    problems.append('%s 覆盖了未登记机位 %s'
                                    % (channel.resource_id, slot_id))
                elif port_id not in slot.attributes.get('charge_ports', ()):
                    problems.append('%s 覆盖 %s，但该机位未登记此充电口'
                                    % (channel.resource_id, slot_id))

    # 5. 飞机初始位置
    for ac, info in state.aircraft.items():
        pos = info.get('pos')
        if pos not in state.position_resources:
            problems.append('飞机 %s 的初始位置 %r 不是位置资源' % (ac, pos))

    return problems


# ==========================================================================
# 第 10 节　命令行自检
# ==========================================================================

def main():
    state = build_state()

    counts = {}
    for resource in state.Resource_List:
        counts[resource.resource_kind] = counts.get(resource.resource_kind, 0) + 1

    print('== 资源总览 ==')
    print('  实例总数 %d' % len(state.Resource_List))
    for kind, count in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
        print('  %-8s %3d' % (kind, count))

    print('\n== 飞机初始状态 ==')
    for ac, info in state.aircraft.items():
        print("  %s  型号=%s  尺寸=%s  用电=%s  位置=%s  状态=%s"
              % (ac, info['type'], info['size'], info['power'], info['pos'], info['state']))

    print('\n== 位置资源（可用量 / 容量 / 占用方） ==')
    for rid, resource in state.position_resources.items():
        owner = state.slot_owner.get(rid) or '-'
        print('  %-8s %-6s %2.0f/%-2.0f   %s'
              % (rid, resource.resource_kind, availability(resource, 0),
                 resource.capacity, owner))

    print('\n== 服务资源（可用量 / 容量） ==')
    for rid, resource in state.service_resources.items():
        print('  %-16s %-6s %2.0f/%-2.0f'
              % (rid, resource.resource_kind, availability(resource, 0),
                 resource.capacity))

    problems = check_structure(state)
    print('\n== 结构自检 ==')
    if problems:
        for item in problems:
            print('  [x]', item)
        return 1
    print('  通过：容量区间、索引同一性、覆盖双向闭合、初始位置均正常')
    return 0


def solve_and_report(plan, constraints=None, horizon=20000, names=None, verbose=0):
    """标准调用范式：建状态 -> 规划 -> 回填飞机状态 -> 输出资源状态。

    其它场景复用本文件时，照这个函数的样子调用即可：
    只需要提供 plan（任务列表）和 constraints（初始时态约束），
    资源怎么建、状态怎么记都由本文件负责。
    """
    import htn_planner.TIR_Pyhop as TIR_Pyhop
    from process_module.temporal_process import TemporalConstraint

    if constraints is None:
        constraints = [
            TemporalConstraint('RT', 'RT_st', 0),
            TemporalConstraint('RT', 'RT_et', horizon),
        ]
    if names is None:
        names = {
            'root': 'WaveRotation',
            'start': 'RT_st',
            'end': 'RT_et',
        }

    state = build_state()
    tasks = [{
        'TaskName': names['root'],
        'Parameters': [plan],
        'StartTime': names['start'],
        'EndTime': names['end'],
        'ResourceDemand': {},
    }]

    result = TIR_Pyhop.plan(state, tasks, constraints, verbose=verbose)
    if not result:
        return None

    final = TIR_Pyhop.FINAL_STATE
    fill_aircraft_state_ends(final)

    makespan = max(action[-1] for action in result)
    print('\n== 规划结果 ==')
    print('  动作数 %d，Makespan %g' % (len(result), makespan))

    print('\n== 飞机状态带 ==')
    for ac in final.aircraft_resources:
        resource = final.aircraft_resources[ac]
        print('  %s %s' % (ac, resource.quantity_timeline))

    print('\n== 各资源最终时间轴（只列发生变化的） ==')
    for rid in final.resource_id_list:
        resource = final.resource_by_id[rid]
        if len(resource.quantity_timeline) > 2:
            print('  %-16s %s' % (rid, resource.quantity_timeline))

    write_result(result, final)
    return result


def write_result(actions, state, path=None):
    """把动作序列和资源时间轴写到 result.txt，供 check_plan.py 读取。"""
    if path is None:
        path = os.path.join(CASE_DIR, 'result.txt')
    lines = ['** Plan Solution **']
    for action in actions:
        lines.append(repr(action))
    lines.append('** TimeCost: (见控制台) **')
    lines.append('max_finish_time:  %g' % max(a[-1] for a in actions))
    lines.append('')
    lines.append('** 资源时间轴 **')
    for rid in state.resource_id_list:
        resource = state.resource_by_id[rid]
        if len(resource.quantity_timeline) > 2:
            lines.append('** %s : %s' % (rid, resource.quantity_timeline))
    with open(path, 'w', encoding='utf-8') as handle:
        handle.write('\n'.join(lines) + '\n')
    print('\n结果已写入：', path)


if __name__ == '__main__':
    sys.exit(main())
