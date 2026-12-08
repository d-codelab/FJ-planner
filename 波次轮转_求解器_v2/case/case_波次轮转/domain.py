"""T3 波次轮转：单机保障—起飞链路与降落后回收。

设计稿见《波次轮转领域.md》。本文件在不修改规划器、资源模块和时态模块的前提下，
只使用它们的公开接口：

- 资源占用统一写 `ResourceModel.update_timeline()`，不依赖 `ResourceEvents`；
- `state.aircraft` 只记对象自身状态（位置、保障完成标记、持有的充电口）；
- 位置占用关系由 `state.slot_owner` 维护，与资源时间轴同步；
- 候选实例（机位/充电口/油口/弹射器/降落区）在方法分解时按当前状态推导，
  算子内再按开始时刻复核，不满足则返回 False 交给规划器回溯。

**pfile v2 起，资源“是什么”由 pfile 提供，“能不能用 / 先选谁”全部在本文件**。
第 2 节 `RESOURCE_RULES` 集中放规则，后续补充规则只改那里。

与设计稿的差异（受当前规划器接口限制）：
1. 当前 `TIR_Pyhop` 没有 `Instantiation` 规则表，所以候选不用 `Var` 声明，
   而是用确定性规则直接算出单个最优候选（按偏好排序后取第一个）。
2. 因此“换候选”不会在同一任务内枚举，只能靠上层偏序回溯换任务顺序。
"""

from dataclasses import dataclass

from process_module.resource_process import get_quantity_at_time
from process_module.temporal_process import (
    TemporalConstraint,
    get_earliest_can_start_time,
)
import htn_planner.TIR_Pyhop as TIR_Pyhop


def _pfile():
    """延迟导入 pfile。

    pfile 导入时会 import domain 完成方法/操作符声明，这里反向 import 会形成循环，
    所以放到函数里按需取。
    """
    import pfile
    return pfile


INF = float('inf')

# 持续占用（充电口）的右端点。
# 资源模块的 update_timeline 用 `start < t <= end` 遍历时间轴：把 end 传成 inf 会连
# 时间轴第一个锚点 (q, 0) 一起扣掉，导致时刻 0 的可用量被误减。改为传入一个大而有限的
# 全时域端点，效果等价于“持续占用到计划期结束”，且不触碰 0 时刻锚点。
HOLD_END = 10 ** 9

# 动作时长（秒）。降落区使用间隔 60s 已作为降落区资源容量体现。
DURATION = {
    'Refuel': 1200,
    'SetPower': 30,
    'Arm': 600,
    'AlignINS': 1800,
    'SpreadWings': 0,
    'Land': 60,
    'SelfTransfer': 180,
    'TowTransfer': 600,
    'Takeoff': 60,
}

# 牵引车按需选型：短距（临时位→保障位）用无杆，其余用有杆。当前统一按有杆登记。
DEFAULT_TUG_TYPE = '有杆'


# ==========================================================================
# 2. 资源规则区（pfile v2 起规则集中在这里）
# ==========================================================================
# pfile 只声明资源“是什么”（ID、类别、容量、覆盖关系、能力标签），
# 这里声明资源“怎么用”。后续补充规则只改这一段。

RESOURCE_RULES = {
    # ---- 展翼：按邻位占用查允许表 ----
    # 原表：P1-1～P1-4 一条链，P3-1～P3-3 一条链；区域2 标“待配置”，按无邻位处理。
    'wing_adjacency': {
        'P1-1': ('P1-2',),
        'P1-2': ('P1-1', 'P1-3'),
        'P1-3': ('P1-2', 'P1-4'),
        'P1-4': ('P1-3',),
        'P3-1': ('P3-2',),
        'P3-2': ('P3-1', 'P3-3'),
        'P3-3': ('P3-2',),
    },
    # 邻位情况下允许原地展翼的飞机尺寸。空元组表示不允许任何尺寸。
    'wing_spread_allowed': {
        'neighbor_large': (),          # 邻位有大
        'neighbor_small_only': ('小',),  # 邻位有小且无大
        'neighbor_free': ('小', '大'),   # 邻位均未占用（含无邻位）
    },
    # ---- 区域互斥：两个位置不能同时被占 ----
    'region_exclusions': (
        ('P1-3', 'P1-11'),
        ('P1-4', 'P1-12'),
    ),
    # ---- 弹射器偏好顺序：按此顺序取第一个可用 ----
    'catapult_preference': ('C1', 'C3', 'C2'),
    # ---- 弹射器冷却与相互间隔（秒）----
    'catapult_cooldown': 40,
    'catapult_min_interval_with_others': 40,
    # ---- 机位排序偏好：一站式保障位优先，其次区域小、位置靠前 ----
    'slot_priority': ('one_stop', 'depth', 'region'),
}


def rules(state):
    """取本次规划用的规则表。

    优先读 state 上注入的覆盖版本（便于按场景切换规则），否则用本文件默认。
    """
    override = getattr(state, 'resource_rules', None)
    return override or RESOURCE_RULES


@dataclass(frozen=True)
class Var:
    """待实例化变量。保留名称与类型标注，便于和设计稿对照。"""
    name: str
    values: tuple
    kind: str


# ---------------------------------------------------------------------------
# 1. 基础查询
# ---------------------------------------------------------------------------

def _available(resource, at_time):
    """资源在指定时刻的可用量。"""
    return get_quantity_at_time(resource.quantity_timeline, at_time)


def _claimed(resource, at_time):
    """资源在指定时刻是否已被占用（可用量 < 1）。"""
    return _available(resource, at_time) < 1


def _earliest(stn, node):
    """STN 中某时间点的最早时刻；不可达返回 inf。"""
    return get_earliest_can_start_time(stn, node)


def _slot_ids_with_region(state):
    """所有可保障机位（排除临时位）。"""
    return tuple(
        slot_id for slot_id, resource in state.slot_resources.items()
        if resource.attributes.get('region') != '临时位'
    )


def _capable(resource, capability):
    """机位是否具备某项保障能力。"""
    if resource is None:
        return False
    return capability in resource.attributes.get('capabilities', ())


def _charge_channels(state, slot, voltage):
    """机位在该电压下可用的充电通道资源（本机位 × 充电口覆盖关系的交集）。"""
    channels = []
    slot_resource = state.slot_resources.get(slot)
    if slot_resource is None:
        return channels
    for port_id in slot_resource.attributes.get('charge_ports', ()):
        for channel in state.charge_port_resources.get(port_id, ()):
            if channel.attributes['voltage'] != voltage:
                continue
            if slot not in channel.attributes.get('covered_slots', ()):
                continue
            channels.append(channel)
    return channels


def _fuel_ports(state, slot):
    """机位可用的油口资源。"""
    ports = []
    slot_resource = state.slot_resources.get(slot)
    if slot_resource is None:
        return ports
    for port_id in slot_resource.attributes.get('fuel_ports', ()):
        port = state.fuel_port_resources.get(port_id)
        if port is None:
            continue
        if slot not in port.attributes.get('covered_slots', ()):
            continue
        ports.append(port)
    return ports


# ---------------------------------------------------------------------------
# 2. 谓词（按《波次轮转领域》第 3 节）
# ---------------------------------------------------------------------------

def p_aircraft_at(state, ac, slot):
    return state.aircraft[ac]['pos'] == slot


def p_slot_free(state, slot):
    return state.slot_owner.get(slot) is None


def p_slot_capable(state, slot, ac):
    """机位能保障这架飞机：型号兼容、加油/充电/惯导能力齐全。"""
    resource = state.slot_resources.get(slot)
    if resource is None:
        return False
    info = state.aircraft[ac]
    # 机位适配按「小/大」体系比对（《资源描述1.0》），不是任务里的 A/B 标签
    if info.get('size') not in resource.attributes.get('type_compatible', ()):
        return False
    if '挂载' not in resource.attributes.get('capabilities', ()):
        return False
    if '加油' in resource.attributes.get('capabilities', ()) and not _fuel_ports(state, slot):
        return False
    if f"充{info['power']}电" in resource.attributes.get('capabilities', ()) \
            and not _charge_channels(state, slot, info['power']):
        return False
    # 惯导要求本机位有可用充电通道
    if not _charge_channels(state, slot, info['power']):
        return False
    return True


def p_neighbor_types(state, slot, ac):
    """相邻机位上的飞机尺寸列表（小/大）；空位记为 None。"""
    result = []
    for neighbor in rules(state)['wing_adjacency'].get(slot, ()):
        other = state.slot_owner.get(neighbor)
        result.append(None if other is None else state.aircraft[other].get('size'))
    return result


def p_wing_clear_here(state, ac):
    """按邻位占用关系查展翼允许表，判断能否原地展翼。"""
    slot = state.aircraft[ac]['pos']
    if slot not in rules(state)['wing_adjacency']:
        # 没有登记邻接关系的位置（含区域2、临时位），按“无邻位”处理
        return True
    allowed = rules(state)['wing_spread_allowed']
    ac_size = state.aircraft[ac].get('size')
    types = p_neighbor_types(state, slot, ac)
    if not types or all(item is None for item in types):
        return ac_size in allowed['neighbor_free']
    if any(item == '大' for item in types):
        return ac_size in allowed['neighbor_large']
    return ac_size in allowed['neighbor_small_only']


def p_excluded(state, slot, at_time=None):
    """位置是否与已占用位置构成区域互斥。"""
    for left, right in rules(state)['region_exclusions']:
        if slot not in (left, right):
            continue
        other = right if slot == left else left
        if at_time is None:
            if state.slot_owner.get(other) is not None:
                return True
        else:
            resource = state.position_resources.get(other)
            if resource is not None and _claimed(resource, at_time):
                return True
    return False


def _resource_by_id(state, resource_id):
    """按 ID 从资源主表取资源对象；找不到返回 None。"""
    for resource in state.Resource_List:
        if resource.resource_id == resource_id:
            return resource
    return None


def p_takeoff_fit(state, catapult, ac):
    """弹射器干涉位置是否被占用：被占用则飞机进不去。"""
    resource = _resource_by_id(state, catapult)
    if resource is None:
        return False
    interfere = resource.attributes.get('interfere') \
        or resource.attributes.get('interfere_hint') or ()
    for position in interfere:
        if state.slot_owner.get(position) is not None:
            return False
    return True


# ---------------------------------------------------------------------------
# 3. 候选推导（确定性单候选）
# ---------------------------------------------------------------------------

def _slot_order(state, slots, ac=None):
    """机位排序：保障能力更全的在前，其次区域序号、位置序号。"""
    def key(slot_id):
        resource = state.slot_resources[slot_id]
        capability_count = -len(resource.attributes.get('capabilities', ()))
        region = resource.attributes.get('region', '')
        prefix, _, suffix = slot_id.rpartition('-')
        return (capability_count, region, prefix, int(suffix) if suffix.isdigit() else 0)
    return sorted(slots, key=key)


def choose_one_stop_slot(state, ac):
    """降落后直接去的一站式保障位：空闲、型号兼容、能力齐全。"""
    candidates = [
        slot for slot in _slot_ids_with_region(state)
        if p_slot_free(state, slot)
        and not p_excluded(state, slot)
        and p_slot_capable(state, slot, ac)
    ]
    if not candidates:
        return None
    return _slot_order(state, candidates, ac)[0]


def choose_temp_slot(state, ac):
    """临时位：空闲即可。"""
    candidates = [slot for slot in state.temp_slot_ids if p_slot_free(state, slot)]
    if not candidates:
        return None
    return candidates[0]


def choose_support_slot(state, ac, exclude=()):
    """牵引目标保障位：空闲、能力齐全、不在一站式位以外优先。"""
    candidates = [
        slot for slot in _slot_ids_with_region(state)
        if slot not in exclude
        and p_slot_free(state, slot)
        and not p_excluded(state, slot)
        and p_slot_capable(state, slot, ac)
    ]
    if not candidates:
        return None
    return _slot_order(state, candidates, ac)[0]


def choose_charge_channel(state, ac, at_time):
    """按电压选最早有可用电缆的充电通道。"""
    slot = state.aircraft[ac]['pos']
    voltage = state.aircraft[ac]['power']
    best = None
    for channel in _charge_channels(state, slot, voltage):
        if _available(channel, at_time) < 1:
            continue
        if best is None or _available(channel, at_time) > _available(best, at_time):
            best = channel
    return best


def choose_fuel_port(state, ac, at_time):
    """选最早有可用通道的油口。"""
    slot = state.aircraft[ac]['pos']
    best = None
    for port in _fuel_ports(state, slot):
        if _available(port, at_time) < 1:
            continue
        if best is None or _available(port, at_time) > _available(best, at_time):
            best = port
    return best


def choose_landing_area(state, at_time):
    """选最早可用的降落区。"""
    best = None
    for area_id in state.landing_area_ids:
        area = state.position_resources[area_id]
        if _claimed(area, at_time):
            continue
        if best is None:
            best = area_id
    return best


def choose_catapult(state, ac, at_time):
    """按偏好顺序选空闲且干涉位置未被占用的弹射器。"""
    for catapult in rules(state)['catapult_preference']:
        if state.slot_owner.get(catapult) is not None:
            continue
        resource = _resource_by_id(state, catapult)
        if resource is None or _claimed(resource, at_time):
            continue
        if not p_takeoff_fit(state, catapult, ac):
            continue
        return catapult
    return None


# ---------------------------------------------------------------------------
# 4. 资源写入辅助
# ---------------------------------------------------------------------------
# 时间轴的读写统一委托给 pfile 的通用工具，避免占用/归还逻辑出现两套实现。

def _occupy(resource, start, duration):
    """区间占用：在 [start, start+duration) 内扣减 1。"""
    _pfile().occupy_interval(resource, start, start + duration, 1)


def _hold(resource, start):
    """持续占用：从 start 起扣减 1，直到显式释放。"""
    _pfile().hold(resource, start, 1)


def _release(resource, start):
    """释放持续占用：从 start 起加回 1。"""
    _pfile().release(resource, start, 1)


def _claim_slot(state, slot, ac):
    """位置占用：写占用方。"""
    state.slot_owner[slot] = ac


def _free_slot(state, slot):
    """位置释放：清占用方。"""
    state.slot_owner[slot] = None


def _mark_aircraft(state, ac, state_name, start, end=None):
    """登记飞机在执行某动作期间的状态。

    飞机的时间轴可用量 1 = 闲置、0 = 在忙，由 pfile 维护；
    这里只负责“这个动作是加油 / 挂载 / 转移…”，不关心时间轴的实现。

    只在算子内记状态名和开始时刻：此时 EndTime 的时刻还没被 STN 固定
    （时长约束是算子自己返回的），直接查会得到 -inf。结束时刻由
    `pfile.fill_aircraft_state_ends()` 在规划结束后按最终 STN 回填。
    """
    start_time = _earliest(state.stn, start)
    if start_time == INF:
        return
    _pfile().mark_aircraft_state(state, ac, state_name, start_time, end_node=end)


def _time_constraints(st, et, duration):
    """固定时长的上下界约束；时间点非法时跳过，避免非法节点污染 STN。"""
    if not _is_node(st) or not _is_node(et):
        return []
    return [
        TemporalConstraint(st, et, duration),
        TemporalConstraint(et, st, -duration),
    ]


def _is_node(value):
    """是否为合法的时间点标识（非空且可哈希；dict/list 会被当参数误传，必须排除）。"""
    if value is None or value == 'RT':
        return value == 'RT'
    return isinstance(value, (str, int))


def _anchor(node, lower=0):
    """把时间点锚到不早于 RT+lower。

    `find_earliest_solution` 用 `-distance[node][RT]` 作为最早时刻，所以一个时间点
    至少要保证“它到 RT”可达，否则最早时刻是 -inf。这里只加 node→RT 这一条下界边：
    加 RT→node 会额外引入上界，与任务时长约束叠加后容易形成负环。
    lower=0 表示不早于计划原点。
    """
    if not _is_node(node):
        return []
    return [TemporalConstraint(node, 'RT', -lower)]


def _link(node, target, value=0):
    """节点到目标时刻的约束；node 或 target 不是合法时间点时跳过。

    规划器调用方法时 st / et 可能是 None，也可能被上层误传成参数字典。若把它们当
    时间点写进 STN，距离矩阵会出现非法节点并被其它节点经它可达，整个网络的最早
    时刻都会被污染。所有约束统一经这里过滤。
    """
    if not _is_node(node) or not _is_node(target):
        return []
    return [TemporalConstraint(node, target, value)]


def _link_to_rt(node, value=0):
    """节点到 RT 的约束；node 不是合法时间点时跳过。"""
    if not _is_node(node):
        return []
    return [TemporalConstraint(node, 'RT', value)]


# ---------------------------------------------------------------------------
# 5. 分解方法
# ---------------------------------------------------------------------------

def M_WaveRotation(state, wave_plan, st=None, et=None, count=0, res=None):
    """WaveRotation(wave_plan) -> Wave ×N。波次之间不强制串行。"""
    if not wave_plan:
        return False, []

    subtasks = []
    constraints = []
    prev_recovery = {}

    for wave in wave_plan:
        wave_id = wave['wave_id']
        w_st = 'wave_st_%s_%d' % (wave_id, count)
        w_et = 'wave_et_%s_%d' % (wave_id, count)

        subtasks.append({
            'TaskName': 'Wave',
            'Parameters': [wave, dict(prev_recovery)],
            'StartTime': w_st,
            'EndTime': w_et,
            'ResourceDemand': {},
        })

        constraints.append(TemporalConstraint(w_st, st, 0))
        constraints.append(TemporalConstraint(et, w_et, 0))
        # 波次起止时刻都要能连到 RT，否则最早时刻不可解
        constraints.extend(_anchor(w_st))
        constraints.extend(_anchor(w_et))

        for item in wave['aircraft']:
            prev_recovery[item['id']] = 'recover_et_%s_%s' % (wave_id, item['id'])

    return subtasks, constraints


def M_Wave(state, wave, prev_recovery, st=None, et=None, count=0, res=None):
    """Wave(wave) -> 每架飞机的回收链路 + 起飞链路。

    子任务顺序有意把 RecoverAircraft 放在 AircraftLaunchCycle 前面：规划器按
    `subtasks + remaining_tasks` 的顺序做偏序尝试，而回收链路只有 landing_time
    下界、不受其它任务约束，先展开它不会影响起飞链路的自由度；反过来先展开
    起飞链路，保障动作会在时刻 0 抢在降落之前占位，形成「先保障、后回场」的死锁。
    """
    wave_id = wave['wave_id']
    support_start = wave.get('support_start', 0)

    subtasks = []
    constraints = []

    for item in wave['aircraft']:
        ac = item['id']
        launch_st = 'launch_st_%s_%s_%d' % (wave_id, ac, count)
        launch_et = 'launch_et_%s_%s_%d' % (wave_id, ac, count)
        recover_st = 'recover_st_%s_%s_%d' % (wave_id, ac, count)
        recover_et = 'recover_et_%s_%s' % (wave_id, ac)

        subtasks.append({
            'TaskName': 'RecoverAircraft',
            'Parameters': [ac, item['landing_time']],
            'StartTime': recover_st,
            'EndTime': recover_et,
            'ResourceDemand': {},
        })
        subtasks.append({
            'TaskName': 'AircraftLaunchCycle',
            'Parameters': [ac, wave_id, item['takeoff_time']],
            'StartTime': launch_st,
            'EndTime': launch_et,
            'ResourceDemand': {},
        })

        # 起飞链路不早于波次开始，也不早于本波保障开始
        constraints.extend(_link(launch_st, st, 0))
        constraints.extend(_link_to_rt(launch_st, -support_start))
        # 同一架飞机：先起飞，后回收。用“起飞结束”而不是“链路结束”作前序，
        # 否则规划器必须先规划完整条回收链路才能推进起飞，偏序会被锁死。
        constraints.extend(_link(recover_st, 'takeoff_et_%s_%s_%d' % (wave_id, ac, count), 0))
        # 降落时间只作为最早时间
        constraints.extend(_link_to_rt(recover_st, -item['landing_time']))
        # 跨波次复用：本波起飞不早于上一波回收结束
        if ac in prev_recovery:
            constraints.extend(_link(launch_st, prev_recovery[ac], 0))
        constraints.extend(_link(et, launch_et, 0))
        constraints.extend(_link(et, recover_et, 0))
        # 只锚入口：出口时刻通过链路传播即可解出，给出口加下界会与内部时长约束冲突
        constraints.extend(_anchor(launch_st))
        constraints.extend(_anchor(recover_st))

    return subtasks, constraints


def M_AircraftLaunchCycle(state, ac, wave_id, takeoff_time,
                          st=None, et=None, count=0, res=None):
    """AircraftLaunchCycle(ac) -> 保障 → 展翼 → 滑行 → 起飞。"""
    tag = '%s_%s' % (wave_id, ac)
    nodes = {
        step: ('%s_st_%s_%d' % (step, tag, count), '%s_et_%s_%d' % (step, tag, count))
        for step in ('refuel', 'off1', 'arm', 'on', 'ins', 'off2', 'wing', 'move', 'takeoff')
    }

    def times(step):
        return nodes[step]

    # 滑行目标的意图写在对象快照上：算子拿不到 task 字典，只能从 state 读取。
    # 方法收到的 branch_state 是独立副本，写这里不会污染其它分支。
    state.aircraft[ac]['transfer_target'] = 'catapult'

    subtasks = [
        {'TaskName': 'Refuel', 'Parameters': [ac],
         'StartTime': times('refuel')[0], 'EndTime': times('refuel')[1],
         'ResourceDemand': {}},
        {'TaskName': 'SetPower', 'Parameters': [ac, 'off', None],
         'StartTime': times('off1')[0], 'EndTime': times('off1')[1],
         'ResourceDemand': {}},
        {'TaskName': 'Arm', 'Parameters': [ac],
         'StartTime': times('arm')[0], 'EndTime': times('arm')[1],
         'ResourceDemand': {}},
        {'TaskName': 'SetPower', 'Parameters': [ac, 'on', None],
         'StartTime': times('on')[0], 'EndTime': times('on')[1],
         'ResourceDemand': {}},
        {'TaskName': 'AlignINS', 'Parameters': [ac],
         'StartTime': times('ins')[0], 'EndTime': times('ins')[1],
         'ResourceDemand': {}},
        {'TaskName': 'SetPower', 'Parameters': [ac, 'off', None],
         'StartTime': times('off2')[0], 'EndTime': times('off2')[1],
         'ResourceDemand': {}},
        {'TaskName': 'SpreadWings', 'Parameters': [ac],
         'StartTime': times('wing')[0], 'EndTime': times('wing')[1],
         'ResourceDemand': {}},
        {'TaskName': 'SelfTransfer', 'Parameters': [ac, None],
         'StartTime': times('move')[0], 'EndTime': times('move')[1],
         'ResourceDemand': {},
         # 起飞链路的滑行目标是弹射器（顶层字段，不放进 ResourceDemand）
         'TransferTarget': 'catapult'},
        {'TaskName': 'Takeoff', 'Parameters': [ac],
         'StartTime': times('takeoff')[0], 'EndTime': times('takeoff')[1],
         'ResourceDemand': {}},
    ]

    order = ('refuel', 'off1', 'arm', 'on', 'ins', 'off2', 'wing', 'move', 'takeoff')
    constraints = []
    # 只锚链路入口。内部每个点都由前后时长约束传播出确定值；
    # 给中间点/出口再加“不早于 0”的下界，会与 takeoff_time 这类上界叠加成负环。
    constraints.extend(_anchor(nodes['refuel'][0]))
    constraints.extend(_link(nodes['refuel'][0], st, 0))
    constraints.extend(_link(st, nodes['refuel'][0], 0))
    for previous, current in zip(order, order[1:]):
        constraints.extend(_link(nodes[current][0], nodes[previous][1], 0))
    constraints.extend(_link_to_rt(nodes['takeoff'][0], -takeoff_time))
    constraints.extend(_link(nodes['takeoff'][1], et, 0))
    constraints.extend(_link(et, nodes['takeoff'][1], 0))

    return subtasks, constraints


def M_RecoverAircraft(state, ac, landing_time, st=None, et=None, count=0, res=None):
    """RecoverAircraft(ac) -> Land → TransferAfterLanding。"""
    land_et = 'land_et_%s_%d' % (ac, count)
    transfer_st = 'transfer_st_%s_%d' % (ac, count)

    subtasks = [
        {'TaskName': 'Land', 'Parameters': [ac, None],
         'StartTime': st, 'EndTime': land_et, 'ResourceDemand': {}},
        {'TaskName': 'TransferAfterLanding', 'Parameters': [ac],
         'StartTime': transfer_st, 'EndTime': et, 'ResourceDemand': {}},
    ]
    constraints = []
    constraints.extend(_link_to_rt(st, -landing_time))
    constraints.extend(_link(transfer_st, land_et, 0))
    # 只锚入口：land_et / et 由链路时长传播解出
    constraints.extend(_anchor(st))
    return subtasks, constraints


def M_TransferAfterLanding(state, ac, st=None, et=None, count=0, res=None):
    """降落后的转移：一站式位可用则直达，否则经临时位牵引到保障位。

    分支在方法分解时判断；算子内会按开始时刻再复核一次，不满足则回溯换路径。
    分支由算子自己复核而不是方法单方面决定：方法只给出“先试哪种”，算子再验一次。
    """
    # 两条路径都提交，优先“一站式直达”，失败后由偏序回溯退到“临时位 + 牵引”。
    state.aircraft[ac]['transfer_target'] = 'slot'
    one_stop = [{
        'TaskName': 'SelfTransfer',
        'Parameters': [ac, None],
        'StartTime': st,
        'EndTime': et,
        'ResourceDemand': {},
    }]
    if choose_one_stop_slot(state, ac) is not None:
        return one_stop, _anchor(st)

    temp_et = 'temp_et_%s_%d' % (ac, count)
    tow_st = 'tow_st_%s_%d' % (ac, count)

    state.aircraft[ac]['transfer_target'] = 'temp'
    subtasks = [
        {'TaskName': 'SelfTransfer', 'Parameters': [ac, None],
         'StartTime': st, 'EndTime': temp_et,
         'ResourceDemand': {}},
        {'TaskName': 'TowTransfer', 'Parameters': [ac, None],
         'StartTime': tow_st, 'EndTime': et, 'ResourceDemand': {}},
    ]
    constraints = _link(tow_st, temp_et, 0)
    constraints.extend(_anchor(st))
    return subtasks, constraints


# ---------------------------------------------------------------------------
# 6. 操作符
# ---------------------------------------------------------------------------

def Refuel(state, ac, st=None, et=None, resource=None):
    """加油：占用一个油口通道，动作期间有效。

    签名必须与任务声明的 Parameters 一一对应（Parameters=[ac]），多写一个参数会让
    规划器把 StartTime 当成该参数、把 EndTime 当成 st，导致时间点整体错位。
    """
    slot = state.aircraft[ac]['pos']
    if not _capable(state.slot_resources.get(slot), '加油'):
        return False, [], 0

    start = _earliest(state.stn, st)
    if start == INF:
        return False, [], 0

    port = choose_fuel_port(state, ac, start)
    if port is None:
        return False, [], 0

    duration = DURATION['Refuel']
    _occupy(port, start, duration)
    _mark_aircraft(state, ac, '加油', st, et)
    state.aircraft[ac]['fueled'] = True
    state.aircraft[ac]['fuel_port'] = port.resource_id
    return state, _time_constraints(st, et, duration), duration


def SetPower(state, ac, mode, pile=None, st=None, et=None, resource=None):
    """通电/断电。on 占一条本电压通道直到 off；off 释放飞机持有的通道。"""
    if mode not in ('on', 'off'):
        return False, [], 0

    start = _earliest(state.stn, st)
    if start == INF:
        return False, [], 0

    duration = DURATION['SetPower']
    info = state.aircraft[ac]

    if mode == 'on':
        if info['powered']:
            return False, [], 0
        channel = choose_charge_channel(state, ac, start)
        if channel is None:
            return False, [], 0
        _hold(channel, start)
        _mark_aircraft(state, ac, '充电', st, et)
        info['powered'] = True
        info['charge_port'] = channel.resource_id
        return state, _time_constraints(st, et, duration), duration

    # off：没有持有的通道也算成功（方案树里有一道“确认断电”）
    held = info['charge_port']
    if held is not None:
        channel = next(
            (res for res in state.Resource_List if res.resource_id == held), None)
        if channel is not None:
            _release(channel, start)
    _mark_aircraft(state, ac, '充电', st, et)
    info['powered'] = False
    info['charge_port'] = None
    return state, _time_constraints(st, et, duration), duration


def Arm(state, ac, st=None, et=None, resource=None):
    """挂弹：必须未通电。"""
    info = state.aircraft[ac]
    if info['powered']:
        return False, [], 0
    slot = info['pos']
    if not _capable(state.slot_resources.get(slot), '挂载'):
        return False, [], 0

    duration = DURATION['Arm']
    _mark_aircraft(state, ac, '挂载', st, et)
    info['armed'] = True
    return state, _time_constraints(st, et, duration), duration


def AlignINS(state, ac, st=None, et=None, resource=None):
    """惯导：必须通电且持有充电通道。"""
    info = state.aircraft[ac]
    if not info['powered'] or info['charge_port'] is None:
        return False, [], 0
    slot = info['pos']
    if not _capable(state.slot_resources.get(slot), '惯导'):
        return False, [], 0

    duration = DURATION['AlignINS']
    _mark_aircraft(state, ac, '惯导', st, et)
    info['ins_aligned'] = True
    return state, _time_constraints(st, et, duration), duration


def SpreadWings(state, ac, st=None, et=None, resource=None):
    """展翼标记：按邻位占用决定原地或滑行，零时长。"""
    in_place = p_wing_clear_here(state, ac)
    state.aircraft[ac]['wing_mode'] = 'in_place' if in_place else 'taxi'
    state.aircraft[ac]['wings_spread'] = True
    return state, [TemporalConstraint(st, et, 0), TemporalConstraint(et, st, 0)], 0


def Land(state, ac, area, st=None, et=None, resource=None):
    """降落：占一个降落区，飞机落到该区。"""
    start = _earliest(state.stn, st)
    if start == INF:
        return False, [], 0

    area_id = choose_landing_area(state, start)
    if area_id is None:
        return False, [], 0

    area_resource = state.position_resources[area_id]
    duration = DURATION['Land']
    _occupy(area_resource, start, duration)
    _claim_slot(state, area_id, ac)
    _mark_aircraft(state, ac, '转移', st, et)
    info = state.aircraft[ac]
    info['pos'] = area_id
    info['powered'] = False
    info['fueled'] = False
    info['armed'] = False
    info['ins_aligned'] = False
    info['wings_spread'] = False
    return state, _time_constraints(st, et, duration), duration


def _transfer(state, ac, to, st, et, duration, kind):
    """转移的公共部分：起点释放、目标从开始时刻占用、占用方改写。"""
    info = state.aircraft[ac]
    if info['charge_port'] is not None:
        return None

    frm = info['pos']
    if to is None or to == frm:
        return None
    if frm not in state.position_resources or to not in state.position_resources:
        return None

    start = _earliest(state.stn, st)
    if start == INF:
        return None

    to_resource = state.position_resources[to]
    if _claimed(to_resource, start):
        return None
    if p_excluded(state, to, start):
        return None
    # 目标是保障位时校验保障能力；临时位只要求能停放（设计稿：临时位不具备保障能力）
    if to in state.slot_resources:
        is_temp = state.slot_resources[to].attributes.get('region') == '临时位'
        if not is_temp and not p_slot_capable(state, to, ac):
            return None

    # 起点释放：走 pfile 的账本校验。
    # 不能无条件 release —— 搜索顺序与时间顺序不一致时，飞机的 pos 可能指向
    # “将来才占用”的位置，无条件释放会让该位置可用量超过容量。
    # release_position 只在“确实占用过、且释放不早于占用”时才归还。
    frm_resource = state.position_resources[frm]
    if frm_resource.resource_kind == '降落区':
        # 降落区在 Land 里按区间占用、到期自然归还，这里不再释放
        _free_slot(state, frm)
    else:
        _pfile().release_position(state, frm, start, ac)
    # 目标位置从转移开始时刻就占用（设计稿第 7 条）
    _pfile().claim_position(state, to, ac, start)
    info['pos'] = to
    info['last_transfer'] = kind
    _mark_aircraft(state, ac, '转移', st, et)
    return start


def SelfTransfer(state, ac, to, st=None, et=None, resource=None):
    """自行转移。

    目标位由任务的第三人称参数 `to` 决定；`to` 为 None 时按 `state.aircraft[ac]['transfer_target']`
    读取方法在分解时给出的意向（'catapult' / 'slot'），不会自己改判语义。
    这样同一个算子不会被“降落转移”复用成“去弹射器”。
    """
    info = state.aircraft[ac]
    start = _earliest(state.stn, st)

    if to is None:
        if start == INF:
            return False, [], 0
        intent = info.get('transfer_target') or 'slot'
        if intent == 'catapult':
            to = choose_catapult(state, ac, start)
        elif intent == 'temp':
            to = choose_temp_slot(state, ac)
        else:
            to = choose_one_stop_slot(state, ac) or choose_temp_slot(state, ac)
        if to is None:
            return False, [], 0

    duration = DURATION['SelfTransfer']
    result = _transfer(state, ac, to, st, et, duration, 'self')
    if result is None:
        return False, [], 0
    return state, _time_constraints(st, et, duration), duration


def TowTransfer(state, ac, to, st=None, et=None, resource=None):
    """牵引转移：额外占一台有杆牵引车。"""
    start = _earliest(state.stn, st)
    if start == INF:
        return False, [], 0

    if to is None:
        # 牵引目标是保障位；不用额外排除任何机位（临时位不是保障位，天然不在候选里）
        to = choose_support_slot(state, ac)
    if to is None:
        return False, [], 0

    tug = state.Resource_List and next(
        (res for res in state.Resource_List
         if res.resource_id == state.tug_pool_ids.get(DEFAULT_TUG_TYPE)), None)
    if tug is None or _claimed(tug, start):
        return False, [], 0

    duration = DURATION['TowTransfer']
    result = _transfer(state, ac, to, st, et, duration, 'tow')
    if result is None:
        return False, [], 0

    _occupy(tug, start, duration)
    return state, _time_constraints(st, et, duration), duration


def Takeoff(state, ac, st=None, et=None, resource=None):
    """起飞：飞机已在弹射器上，起飞结束释放弹射器。"""
    info = state.aircraft[ac]
    catapult = info['pos']
    if catapult not in state.catapult_ids:
        return False, [], 0
    if state.slot_owner.get(catapult) != ac:
        return False, [], 0
    if info['charge_port'] is not None:
        return False, [], 0

    start = _earliest(state.stn, st)
    if start == INF:
        return False, [], 0

    duration = DURATION['Takeoff']
    cooldown = state.position_resources[catapult].attributes.get(
        'cooldown', rules(state)['catapult_cooldown'])
    # 弹射器在起飞链路里从 SelfTransfer 起持续占用，起飞结束释放这一次占用；
    # 释放后再补一段冷却区间（同样占用弹射器），冷却结束自动到期。
    _release(state.position_resources[catapult], start + duration)
    if cooldown:
        _occupy(state.position_resources[catapult], start + duration, cooldown)
    _free_slot(state, catapult)
    _mark_aircraft(state, ac, '执行任务', st, et)

    info['pos'] = 'AIR'
    info['fueled'] = False
    info['armed'] = False
    info['ins_aligned'] = False
    info['powered'] = False
    info['charge_port'] = None
    info['wing_mode'] = None
    info['wings_spread'] = False
    return state, _time_constraints(st, et, duration), duration


# ---------------------------------------------------------------------------
# 7. 声明
# ---------------------------------------------------------------------------

TIR_Pyhop.declare_methods('WaveRotation', M_WaveRotation)
TIR_Pyhop.declare_methods('Wave', M_Wave)
TIR_Pyhop.declare_methods('AircraftLaunchCycle', M_AircraftLaunchCycle)
TIR_Pyhop.declare_methods('RecoverAircraft', M_RecoverAircraft)
TIR_Pyhop.declare_methods('TransferAfterLanding', M_TransferAfterLanding)

TIR_Pyhop.declare_operators(
    Refuel, SetPower, Arm, AlignINS,
    SpreadWings, Land, SelfTransfer, TowTransfer, Takeoff,
)
