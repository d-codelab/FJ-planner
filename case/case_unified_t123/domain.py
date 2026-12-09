"""T3 波次轮转领域：方法、操作符、谓词和实例化规则。

资源规则从 rules/ 目录下的 JSON 读取（见 resource_rules.py），
外部改 JSON 即可调整筛选条件，无需改代码。
"""

import os
from dataclasses import dataclass

from process_module.temporal_process import (
    TemporalConstraint,
    get_earliest_can_start_time,
)
import htn_planner.TIR_Pyhop as TIR_Pyhop
import resource_rules
from path_service import MoveRequest, PathReservation, PositionOccupancy


RULES = resource_rules.get_rules()


@dataclass(frozen=True)
class Var:
    name: str
    values: tuple
    kind: str


# ---------------------------------------------------------------------------
# 通用辅助
# ---------------------------------------------------------------------------

def active_slots(state):
    """本任务可用的工位集合。

    资源规则尚未配置完整时，全量工位会让候选数过多、搜索空间爆炸。
    scenario 按任务给出 state.active_slot_ids，这里统一取用；
    若未给出则退回全量 slot_ids。
    """
    ids = getattr(state, 'active_slot_ids', None)
    if ids is None:
        return tuple(state.slot_ids)
    return tuple(ids)


def active_temp_slots(state):
    """本任务可用的中转位，限定在 active_slots 内。"""
    active = set(active_slots(state))
    return tuple(slot for slot in state.temp_slot_ids if slot in active)


def earliest_resource_start(state, resource, st, duration=1, quantity=1):
    if isinstance(st, str):
        earliest = get_earliest_can_start_time(state.stn, st)
    else:
        earliest = st
    if earliest == float('inf'):
        return None
    window = resource.calculate_available_time(quantity, duration, earliest)
    if not window:
        return None
    return window[0]


def pin_start_end(st, et, start, duration):
    return [
        TemporalConstraint(st, 'RT', -start),
        TemporalConstraint('RT', st, start),
        TemporalConstraint(st, et, duration),
        TemporalConstraint(et, st, -duration),
    ]


def resource_rank(state, resource, st, duration=1):
    """候选排序键：最早可用时间越早越靠前。"""
    start = earliest_resource_start(state, resource, st, duration=duration)
    if start is None:
        return (1, float('inf'), resource.resource_id)
    return (0, start, resource.resource_id)


def earliest_joint_start(state, requirements, st):
    """多个资源同时可用的最早时间。

    requirements: [(resource, quantity, duration), ...]
    duration=0 表示只要求该时刻可用，duration=inf 表示要求从开始后一直可用。
    """
    if isinstance(st, str):
        current = get_earliest_can_start_time(state.stn, st)
    else:
        current = st
    if current == float('inf'):
        return None
    for _ in range(64):
        candidate = current
        for resource, quantity, duration in requirements:
            if resource is None:
                return None
            start = earliest_resource_start(
                state, resource, candidate,
                duration=duration, quantity=quantity,
            )
            if start is None:
                return None
            if start > candidate:
                candidate = start
        if abs(candidate - current) < 1e-9:
            return candidate
        current = candidate
    return None


# ---------------------------------------------------------------------------
# 路径层调用
# ---------------------------------------------------------------------------

def _wing_state(state, ac):
    info = state.aircraft[ac]
    return 'spread' if info.get('wing_mode') else 'folded'


def _occupied_positions(state):
    out = []
    for pos, owner in getattr(state, 'slot_owner', {}).items():
        if owner is None:
            continue
        info = state.aircraft[owner]
        out.append(PositionOccupancy(
            position_id=pos,
            aircraft_id=owner,
            aircraft_type=info.get('type'),
            aircraft_size=info.get('type'),
            wing_state=_wing_state(state, owner),
            heading=None,
        ))
    return tuple(out)


def _existing_path_reservations(state):
    out = []
    for segment_id, items in getattr(state, 'path_reservations', {}).items():
        for item in items:
            out.append(PathReservation(
                request_id=item['request_id'],
                segment_id=segment_id,
                start=float(item['start']),
                end=float(item['end']),
                move_mode=item['move_mode'],
                aircraft_id=item['aircraft_id'],
                footprint=tuple(item.get('footprint', ())),
            ))
    return tuple(out)


def _build_move_request(state, ac, move_mode, from_pos, to_pos, start, st):
    info = state.aircraft[ac]
    request_id = '%s:%s:%s->%s:%s' % (
        getattr(state, 'task_type', 'T'), ac, from_pos, to_pos, st,
    )
    return MoveRequest(
        request_id=request_id,
        layout_version=getattr(state, 'layout_version', 'deck_v1'),
        move_mode=move_mode,
        from_pos=from_pos,
        to_pos=to_pos,
        aircraft_id=ac,
        aircraft_type=info.get('type', ''),
        aircraft_size=info.get('type', ''),
        wing_state=_wing_state(state, ac),
        earliest_start=float(start),
        tug_type='TUG_BAR' if move_mode == 'tow' else None,
        tug_count=1 if move_mode == 'tow' else 0,
        occupied_positions=_occupied_positions(state),
        path_reservations=_existing_path_reservations(state),
    )


def _commit_path_reservations(state, request, result):
    for segment in result.segments:
        state.path_reservations.setdefault(segment.segment_id, []).append({
            'request_id': request.request_id,
            'start': segment.enter_time,
            'end': segment.exit_time,
            'move_mode': request.move_mode,
            'aircraft_id': request.aircraft_id,
            'footprint': tuple(segment.footprint),
        })


def estimate_move_duration(state, ac, move_mode, from_pos, to_pos, start, st):
    """调用路径层；不可行返回 None。

    第一版只消费 duration；segments 写入 state.path_reservations，
    为后续路径冲突检查保留。
    """
    service = getattr(state, 'path_service', None)
    if service is None:
        return {'self': 180.0, 'tow': 600.0}.get(move_mode)

    request = _build_move_request(
        state, ac, move_mode, from_pos, to_pos, start, st,
    )
    result = service.estimate(request)

    if not result.feasible:
        return None
    if not result.path:
        raise ValueError('path service returned empty path for %s' % request.request_id)
    if result.duration <= 0:
        raise ValueError('path service returned non-positive duration for %s'
                         % request.request_id)
    if result.earliest_start is not None and result.earliest_start > start + 1e-9:
        return None

    _commit_path_reservations(state, request, result)
    return float(result.duration)


# ---------------------------------------------------------------------------
# 谓词
# ---------------------------------------------------------------------------

def p_aircraft_at(state, ac, pos):
    return state.aircraft[ac]['pos'] == pos


def p_aircraft_type(state, ac, aircraft_type):
    return state.aircraft[ac]['type'] == aircraft_type


def p_powered(state, ac):
    return state.aircraft[ac]['powered']


def p_not_powered(state, ac):
    return not p_powered(state, ac)


def p_fueled(state, ac):
    return state.aircraft[ac]['fueled']


def p_armed(state, ac):
    return state.aircraft[ac]['armed']


def p_ins_aligned(state, ac):
    return state.aircraft[ac]['ins_aligned']


def p_slot_free(state, pos):
    return state.slot_owner.get(pos) is None


def p_slot_role(state, pos, role):
    resource = state.position_resources.get(pos)
    return resource is not None and resource.attributes.get('role') == role


def p_slot_depth(state, slot):
    return state.slot_depth.get(slot, 0)


def p_slot_one_stop(state, slot):
    resource = state.slot_resources.get(slot)
    return resource is not None and resource.attributes.get('one_stop', False)


def p_slot_type_ok(state, ac, slot):
    resource = state.slot_resources.get(slot)
    if resource is None:
        return False
    compatible = resource.attributes.get('type_compatible')
    return not compatible or state.aircraft[ac]['type'] in compatible


def p_charge_pile_power_ok(state, ac, pile):
    resource = state.charge_pile_resources.get(pile)
    return (
        resource is not None
        and state.aircraft[ac]['power'] in resource.attributes.get('power_capability', ())
    )


# ---------------------------------------------------------------------------
# 充电额度共享：同一物理充电口内的各电压电缆共用一份供电额度
# ---------------------------------------------------------------------------

def _quantity_at(timeline, moment):
    """查询某时刻的可用量（右端点编码）。"""
    from process_module.resource_process import get_quantity_at_time
    return get_quantity_at_time(timeline, moment)


def _cable_count(res):
    """该实例的总电缆根数。

    优先读属性里的 cable_count；时间轴只记当前可用量，一旦有事占用
    就无法从中反推总容量，所以不能靠扫描时间轴获得。
    """
    valued = res.attributes.get('cable_count')
    if valued is not None:
        return float(valued)
    # 兜底：从时间轴取最大值（仅在从未占用时正确）
    return max((q for q, _ in res.quantity_timeline), default=0)


def _voltage_of(res):
    return (res.attributes.get('power_capability') or ('270V',))[0]


def port_quota_total(state, port_id):
    """物理口总额度：各成员根数按 cost_per_cable 折算后相加。

    CHG_P6 = [CHG_6_270(4 根 x1), CHG_6_115(2 根 x2)] -> 4 + 4 = 8
    """
    total = 0.0
    for pile_id in RULES.charge_quota_ports().get(port_id, ()):
        res = state.charge_pile_resources.get(pile_id)
        if res is None:
            continue
        total += _cable_count(res) * RULES.charge_quota_cost(_voltage_of(res))
    return total


def port_quota_used(state, port_id, moment):
    """物理口在某一时刻已占用的额度。

    时间轴记的是"当前可用量"，所以已占用 = 总根数 - 当前可用量。
    注意每个实例要各自比较自己的总量，不能拿总和去减，
    否则多次占用时会把不同实例的空闲量混在一起。
    """
    used = 0.0
    for pile_id in RULES.charge_quota_ports().get(port_id, ()):
        res = state.charge_pile_resources.get(pile_id)
        if res is None:
            continue
        cost = RULES.charge_quota_cost(_voltage_of(res))
        total_cables = _cable_count(res)
        available = _quantity_at(res.quantity_timeline, moment)
        used += (total_cables - available) * cost
    return used


def p_charge_quota_ok(state, ac, pile, moment=None):
    """共享额度校验：该物理口剩余额度是否够本机接入。

    规则来自 rules/service_resource.json 的 charge_quota。
    未启用、或该口未登记分组时直接放行。
    """
    if not RULES.charge_quota_enabled():
        return True
    port = RULES.charge_port_of(pile)
    if port is None:
        return True

    total = port_quota_total(state, port)
    if total <= 0:
        return False
    if moment is None:
        moment = get_earliest_can_start_time(state.stn, 'RT')
        if moment == float('inf'):
            return False
    need = RULES.charge_quota_cost(state.aircraft[ac]['power'])
    return (port_quota_used(state, port, moment) + need) <= total


def charge_requirements(state, ac, pile):
    """按飞机电压返回充电所需资源。

    270V:
      - 物理 270V 电缆可用；
      - 同物理口下所有 115V 电缆从开始起空闲；
      - 115V 互斥锁至少剩 1 个名额。
    115V:
      - 物理 115V 电缆可用；
      - 115V 互斥锁满容量。
    共享额度由 p_charge_quota_ok 在最终开始时刻校验。
    """
    voltage = state.aircraft[ac]['power']
    cable = state.charge_pile_resources.get(pile)
    if cable is None:
        return voltage, None, []

    requirements = [(cable, 1, float('inf'))]
    port = RULES.charge_port_of(pile)
    lock = state.charge_lock_resources.get(port) if port is not None else None

    if RULES.voltage_exclusion_enabled() and lock is not None:
        if voltage == '270V':
            for member in RULES.charge_quota_ports().get(port, ()):
                member_res = state.charge_pile_resources.get(member)
                if member_res is not None and _voltage_of(member_res) == '115V':
                    requirements.append((member_res, 1, float('inf')))
            requirements.append((lock, 1, 1))
        elif voltage == '115V':
            requirements.append((lock, RULES.voltage_lock_capacity(), 1))

    return voltage, cable, requirements


def charge_start(state, ac, pile, st):
    """充电可开始时间：电缆、电压互斥锁、共享额度同时满足。"""
    voltage, cable, requirements = charge_requirements(state, ac, pile)
    if cable is None or not requirements:
        return None
    start = earliest_joint_start(state, requirements, st)
    if start is None:
        return None
    if not p_charge_quota_ok(state, ac, pile, start):
        return None
    return start


def p_slot_power_ok(state, ac, slot):
    resource = state.slot_resources.get(slot)
    if resource is None:
        return False
    return any(
        p_charge_pile_power_ok(state, ac, pile)
        for pile in resource.attributes.get('charge_piles', ())
    )


def p_slot_fuel_ok(state, slot):
    resource = state.slot_resources.get(slot)
    return resource is not None and bool(resource.attributes.get('fuel_ports'))


def p_slot_support_ok(state, ac, slot):
    return (
        p_slot_free(state, slot)
        and p_slot_type_ok(state, ac, slot)
        and p_slot_power_ok(state, ac, slot)
        and p_slot_fuel_ok(state, slot)
    )


def p_slot_capability_ok(state, ac, slot):
    return (
        p_slot_type_ok(state, ac, slot)
        and p_slot_power_ok(state, ac, slot)
        and p_slot_fuel_ok(state, slot)
    )


def p_slot_charge_pile(state, slot, pile):
    slot_res = state.slot_resources.get(slot)
    pile_res = state.charge_pile_resources.get(pile)
    return (
        slot_res is not None
        and pile_res is not None
        and pile in slot_res.attributes.get('charge_piles', ())
        and slot in pile_res.attributes.get('covered_slots', ())
    )


def p_slot_fuel_port(state, slot, port):
    slot_res = state.slot_resources.get(slot)
    port_res = state.fuel_port_resources.get(port)
    return (
        slot_res is not None
        and port_res is not None
        and port in slot_res.attributes.get('fuel_ports', ())
        and slot in port_res.attributes.get('covered_slots', ())
    )


def p_one_stop_available(state, ac):
    return any(
        p_slot_one_stop(state, slot) and p_slot_support_ok(state, ac, slot)
        for slot in active_slots(state)
    )


def neighbor_types(state, slot):
    """收集邻位上已停放单元的型号，用于展翼判定。"""
    types = set()
    for neighbor in RULES.wing_neighbors(slot):
        other = state.slot_owner.get(neighbor)
        if other is not None:
            types.add(state.aircraft[other]['type'])
    return types


def p_wing_clear_here(state, ac):
    """能否原地展翼。规则来自 rules/wing_spread.json。"""
    slot = state.aircraft[ac]['pos']
    ac_type = state.aircraft[ac]['type']
    allowed = RULES.wing_allowed_types(neighbor_types(state, slot))
    return ac_type in allowed


# ---------------------------------------------------------------------------
# 实例化 provider
# ---------------------------------------------------------------------------

def one_stop_slot(state, task, spec):
    ac = spec['args']['aircraft']
    st = task.get('StartTime')
    candidates = [
        slot for slot in active_slots(state)
        if p_slot_one_stop(state, slot)
        and p_slot_support_ok(state, ac, slot)
    ]
    return tuple(sorted(candidates, key=lambda slot: (
        resource_rank(state, state.slot_resources[slot], st, float('inf')),
        state.slot_depth.get(slot, 0),
    )))


def temp_slot(state, task, spec):
    st = task.get('StartTime')
    return tuple(sorted(
        active_temp_slots(state),
        key=lambda slot: (
            resource_rank(state, state.slot_resources[slot], st, float('inf')),
            state.slot_depth.get(slot, 0),
        ),
    ))


def support_slot_for_tow(state, task, spec):
    ac = spec['args']['aircraft']
    st = task.get('StartTime')
    candidates = [
        slot for slot in active_slots(state)
        if p_slot_capability_ok(state, ac, slot)
    ]
    return tuple(sorted(candidates, key=lambda slot: (
        resource_rank(state, state.slot_resources[slot], st, float('inf')),
        not p_slot_one_stop(state, slot),
        state.slot_depth.get(slot, 0),
    )))


def charge_pile_for_slot(state, task, spec):
    """充电口候选：电压匹配 + 覆盖关系 + 电压互斥 + 共享额度够。

    只在最终可开始时间校验共享额度，避免额度不足的口被反复尝试。
    """
    ac = spec['args']['aircraft']
    slot = state.aircraft[ac]['pos']
    slot_res = state.slot_resources.get(slot)
    if slot_res is None:
        return ()
    st = task.get('StartTime')

    ranked = []
    for pile in slot_res.attributes.get('charge_piles', ()):
        if not p_charge_pile_power_ok(state, ac, pile):
            continue
        if slot not in state.charge_pile_resources[pile].attributes.get('covered_slots', ()):
            continue
        start = charge_start(state, ac, pile, st)
        if start is None:
            continue
        ranked.append((start, pile))

    ranked.sort()
    return tuple(pile for _, pile in ranked)


def fuel_port_for_slot(state, task, spec):
    ac = spec['args']['aircraft']
    slot = state.aircraft[ac]['pos']
    slot_res = state.slot_resources.get(slot)
    if slot_res is None:
        return ()
    st = task.get('StartTime')
    candidates = [
        port for port in slot_res.attributes.get('fuel_ports', ())
        if slot in state.fuel_port_resources[port].attributes.get('covered_slots', ())
    ]
    candidates.sort(key=lambda port: resource_rank(
        state, state.fuel_port_resources[port], st, duration=1200
    ))
    return tuple(candidates)


def p_catapult_clear(state, catapult_id):
    """干涉位置被占用时发车位不可用。规则来自 rules/catapult.json。"""
    for slot in RULES.catapult_interference(catapult_id):
        if state.slot_owner.get(slot) is not None:
            return False
    return True


def p_landing_area_clear(state, area_id):
    """干涉位置被占用时回收区不可用。规则来自 rules/landing_area.json。"""
    for slot in RULES.landing_interference(area_id):
        if state.slot_owner.get(slot) is not None:
            return False
    return True


def p_transfer_slot_ok(state, slot, ac):
    """转场位筛选：型号适配 + 干涉位置未被占用。规则来自 rules/transfer_slot.json。"""
    if not RULES.transfer_compatible(slot, state.aircraft[ac]['type']):
        return False
    for other in RULES.transfer_interference(slot):
        if state.slot_owner.get(other) is not None:
            return False
    return True


def _catapult_use_index(state, catapult_id):
    """该发车位已被使用的次数，用于取偏好序列中的位置。"""
    return int(getattr(state, 'catapult_use_count', {}).get(catapult_id, 0))


def free_catapult(state, task, spec):
    """发车位候选：先按规则做初步筛选，再按偏好顺序和时间排序。

    筛选顺序：
    1. 干涉位置被占用的直接排除；
    2. 偏好序列给出的首选位排到最前；
    3. 其余按最早可用时间、再按 id 排序。
    """
    st = task.get('StartTime')
    usable = [
        cid for cid in state.catapult_ids
        if p_catapult_clear(state, cid)
    ]
    if not usable:
        return ()

    preferred = set()
    for cid in usable:
        target = RULES.catapult_preference(cid, _catapult_use_index(state, cid))
        if target is not None:
            preferred.add(target)

    def key(cid):
        rank = resource_rank(state, state.position_resources[cid], st, float('inf'))
        return (0 if cid in preferred else 1, rank)

    return tuple(sorted(usable, key=key))


def free_landing_area(state, task, spec):
    st = task.get('StartTime')
    usable = [
        area for area in state.landing_area_ids
        if p_landing_area_clear(state, area)
    ]
    usable.sort(key=lambda area: resource_rank(
        state, state.position_resources[area], st, float('inf')
    ))
    return tuple(usable)


# ---------------------------------------------------------------------------
# 方法
# ---------------------------------------------------------------------------

def M_WaveRotation(state, wave_plan, st=None, et=None, count=0, res=None):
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

        for item in wave['aircraft']:
            ac = item['id']
            prev_recovery[ac] = 'recover_et_%s_%s' % (wave_id, ac)

    return subtasks, constraints


def M_Wave(state, wave, prev_recovery, st=None, et=None, count=0, res=None):
    wave_id = wave['wave_id']
    support_start = wave['support_start']
    subtasks = []
    constraints = []

    for item in wave['aircraft']:
        ac = item['id']
        launch_st = 'launch_st_%s_%s_%d' % (wave_id, ac, count)
        launch_et = 'launch_et_%s_%s_%d' % (wave_id, ac, count)
        recover_st = 'recover_st_%s_%s_%d' % (wave_id, ac, count)
        recover_et = 'recover_et_%s_%s' % (wave_id, ac)

        subtasks.append({
            'TaskName': 'AircraftLaunchCycle',
            'Parameters': [ac, wave_id, item['takeoff_time']],
            'StartTime': launch_st,
            'EndTime': launch_et,
            'ResourceDemand': {},
        })
        subtasks.append({
            'TaskName': 'RecoverAircraft',
            'Parameters': [ac, item['landing_time']],
            'StartTime': recover_st,
            'EndTime': recover_et,
            'ResourceDemand': {},
        })

        constraints.append(TemporalConstraint(launch_st, st, 0))
        constraints.append(TemporalConstraint(launch_st, 'RT', -support_start))
        constraints.append(TemporalConstraint(recover_st, launch_et, 0))
        constraints.append(TemporalConstraint(recover_st, 'RT', -item['landing_time']))
        if ac in prev_recovery:
            constraints.append(TemporalConstraint(launch_st, prev_recovery[ac], 0))
        constraints.append(TemporalConstraint(et, launch_et, 0))
        constraints.append(TemporalConstraint(et, recover_et, 0))

    return subtasks, constraints


def M_AircraftLaunchCycle(state, ac, wave_id, takeoff_time,
                          st=None, et=None, count=0, res=None):
    tag = '%s_%s' % (wave_id, ac)

    charge_st = 'charge_st_%s_%d' % (tag, count)
    charge_et = 'charge_et_%s_%d' % (tag, count)
    refuel_st = 'refuel_st_%s_%d' % (tag, count)
    refuel_et = 'refuel_et_%s_%d' % (tag, count)
    off1_st = 'off1_st_%s_%d' % (tag, count)
    off1_et = 'off1_et_%s_%d' % (tag, count)
    arm_st = 'arm_st_%s_%d' % (tag, count)
    arm_et = 'arm_et_%s_%d' % (tag, count)
    on_st = 'on_st_%s_%d' % (tag, count)
    on_et = 'on_et_%s_%d' % (tag, count)
    ins_st = 'ins_st_%s_%d' % (tag, count)
    ins_et = 'ins_et_%s_%d' % (tag, count)
    off2_st = 'off2_st_%s_%d' % (tag, count)
    off2_et = 'off2_et_%s_%d' % (tag, count)
    wing_st = 'wing_st_%s_%d' % (tag, count)
    wing_et = 'wing_et_%s_%d' % (tag, count)
    move_st = 'move_st_%s_%d' % (tag, count)
    move_et = 'move_et_%s_%d' % (tag, count)
    takeoff_st = 'takeoff_st_%s_%d' % (tag, count)
    takeoff_et = 'takeoff_et_%s_%d' % (tag, count)

    fuel_port_var = Var('fuel_port_%s_%d' % (tag, count), (), 'fuel_port')
    pre_pile_var = Var('pre_pile_%s_%d' % (tag, count), (), 'charge_pile')
    pile_var = Var('pile_%s_%d' % (tag, count), (), 'charge_pile')
    catapult_var = Var('catapult_%s_%d' % (tag, count), (), 'catapult')

    subtasks = [
        {
            'TaskName': 'SetPower',
            'Parameters': [ac, 'on', pre_pile_var],
            'StartTime': charge_st,
            'EndTime': charge_et,
            'ResourceDemand': {},
            'Instantiation': (
                {
                    'param_index': 2,
                    'variable': pre_pile_var,
                    'kind': 'charge_pile',
                    'rule': 'charge_pile_for_slot',
                    'args': {'aircraft': ac},
                },
            ),
        },
        {
            'TaskName': 'Refuel',
            'Parameters': [ac, fuel_port_var],
            'StartTime': refuel_st,
            'EndTime': refuel_et,
            'ResourceDemand': {},
            'Instantiation': (
                {
                    'param_index': 1,
                    'variable': fuel_port_var,
                    'kind': 'fuel_port',
                    'rule': 'fuel_port_for_slot',
                    'args': {'aircraft': ac},
                },
            ),
        },
        {
            'TaskName': 'SetPower',
            'Parameters': [ac, 'off', None],
            'StartTime': off1_st,
            'EndTime': off1_et,
            'ResourceDemand': {},
        },
        {
            'TaskName': 'Arm',
            'Parameters': [ac],
            'StartTime': arm_st,
            'EndTime': arm_et,
            'ResourceDemand': {},
        },
        {
            'TaskName': 'SetPower',
            'Parameters': [ac, 'on', pile_var],
            'StartTime': on_st,
            'EndTime': on_et,
            'ResourceDemand': {},
            'Instantiation': (
                {
                    'param_index': 2,
                    'variable': pile_var,
                    'kind': 'charge_pile',
                    'rule': 'charge_pile_for_slot',
                    'args': {'aircraft': ac},
                },
            ),
        },
        {
            'TaskName': 'AlignINS',
            'Parameters': [ac],
            'StartTime': ins_st,
            'EndTime': ins_et,
            'ResourceDemand': {},
        },
        {
            'TaskName': 'SetPower',
            'Parameters': [ac, 'off', None],
            'StartTime': off2_st,
            'EndTime': off2_et,
            'ResourceDemand': {},
        },
        {
            'TaskName': 'SpreadWings',
            'Parameters': [ac],
            'StartTime': wing_st,
            'EndTime': wing_et,
            'ResourceDemand': {},
        },
        {
            'TaskName': 'SelfTransfer',
            'Parameters': [ac, catapult_var],
            'StartTime': move_st,
            'EndTime': move_et,
            'ResourceDemand': {},
            'Instantiation': (
                {
                    'param_index': 1,
                    'variable': catapult_var,
                    'kind': 'catapult',
                    'rule': 'free_catapult',
                },
            ),
        },
        {
            'TaskName': 'Takeoff',
            'Parameters': [ac],
            'StartTime': takeoff_st,
            'EndTime': takeoff_et,
            'ResourceDemand': {},
        },
    ]

    constraints = [
        TemporalConstraint(charge_st, st, 0),
        TemporalConstraint(st, charge_st, 0),
        TemporalConstraint(refuel_st, charge_et, 0),
        TemporalConstraint(off1_st, refuel_et, 0),
        TemporalConstraint(arm_st, off1_et, 0),
        TemporalConstraint(on_st, arm_et, 0),
        TemporalConstraint(ins_st, on_et, 0),
        TemporalConstraint(off2_st, ins_et, 0),
        TemporalConstraint(wing_st, off2_et, 0),
        TemporalConstraint(move_st, wing_et, 0),
        TemporalConstraint(takeoff_st, move_et, 0),
        TemporalConstraint(takeoff_st, 'RT', -takeoff_time),
        TemporalConstraint(takeoff_et, et, 0),
        TemporalConstraint(et, takeoff_et, 0),
    ]
    return subtasks, constraints


def M_RecoverAircraft(state, ac, landing_time,
                      st=None, et=None, count=0, res=None):
    area_var = Var('area_%s_%d' % (ac, count), state.landing_area_ids, 'landing_area')
    land_et = 'land_et_%s_%d' % (ac, count)
    transfer_st = 'transfer_st_%s_%d' % (ac, count)

    subtasks = [
        {
            'TaskName': 'Land',
            'Parameters': [ac, area_var],
            'StartTime': st,
            'EndTime': land_et,
            'ResourceDemand': {},
            'Instantiation': (
                {
                    'param_index': 1,
                    'variable': area_var,
                    'kind': 'landing_area',
                    'rule': 'free_landing_area',
                },
            ),
        },
        {
            'TaskName': 'TransferAfterLanding',
            'Parameters': [ac],
            'StartTime': transfer_st,
            'EndTime': et,
            'ResourceDemand': {},
        },
    ]

    constraints = [
        TemporalConstraint(st, 'RT', -landing_time),
        TemporalConstraint(transfer_st, land_et, 0),
    ]
    return subtasks, constraints


def M_TransferAfterLanding(state, ac, st=None, et=None, count=0, res=None):
    if p_one_stop_available(state, ac):
        slot_var = Var('one_stop_%s_%d' % (ac, count), (), 'slot')
        subtasks = [{
            'TaskName': 'SelfTransfer',
            'Parameters': [ac, slot_var],
            'StartTime': st,
            'EndTime': et,
            'ResourceDemand': {},
            'Instantiation': (
                {
                    'param_index': 1,
                    'variable': slot_var,
                    'kind': 'slot',
                    'rule': 'one_stop_slot',
                    'args': {'aircraft': ac},
                },
            ),
        }]
        return subtasks, []

    temp_var = Var('temp_%s_%d' % (ac, count), (), 'slot')
    support_var = Var('support_%s_%d' % (ac, count), (), 'slot')
    temp_et = 'temp_et_%s_%d' % (ac, count)
    tow_st = 'tow_st_%s_%d' % (ac, count)

    subtasks = [
        {
            'TaskName': 'SelfTransfer',
            'Parameters': [ac, temp_var],
            'StartTime': st,
            'EndTime': temp_et,
            'ResourceDemand': {},
            'Instantiation': (
                {
                    'param_index': 1,
                    'variable': temp_var,
                    'kind': 'slot',
                    'rule': 'temp_slot',
                    'args': {'aircraft': ac},
                },
            ),
        },
        {
            'TaskName': 'TowTransfer',
            'Parameters': [ac, support_var, None],
            'StartTime': tow_st,
            'EndTime': et,
            'ResourceDemand': {'牵引设备': 1},
            'Instantiation': (
                {
                    'param_index': 1,
                    'variable': support_var,
                    'kind': 'slot',
                    'rule': 'support_slot_for_tow',
                    'args': {'aircraft': ac},
                },
            ),
        },
    ]

    constraints = [TemporalConstraint(tow_st, temp_et, 0)]
    return subtasks, constraints


# ---------------------------------------------------------------------------
# 操作符
# ---------------------------------------------------------------------------

def Refuel(state, ac, fuel_port, st=None, et=None, resource=None):
    if fuel_port is None:
        return False, [], 0
    slot = state.aircraft[ac]['pos']
    if not p_slot_fuel_port(state, slot, fuel_port):
        return False, [], 0
    port_res = state.fuel_port_resources.get(fuel_port)
    if port_res is None:
        return False, [], 0

    duration = 1200
    start = earliest_resource_start(state, port_res, st, duration=duration)
    if start is None:
        return False, [], 0
    port_res.update_timeline(start, start + duration, 1)
    state.aircraft[ac]['fueled'] = True
    return state, pin_start_end(st, et, start, duration), duration


def SetPower(state, ac, mode, pile=None, st=None, et=None, resource=None):
    if mode not in ('on', 'off'):
        return False, [], 0
    duration = 30

    if mode == 'on':
        if pile is None:
            return False, [], 0
        slot = state.aircraft[ac]['pos']
        if not p_slot_charge_pile(state, slot, pile):
            return False, [], 0
        if not p_charge_pile_power_ok(state, ac, pile):
            return False, [], 0

        voltage, cable, requirements = charge_requirements(state, ac, pile)
        if cable is None or not requirements:
            return False, [], 0

        start = charge_start(state, ac, pile, st)
        if start is None:
            return False, [], 0

        cable.update_timeline(start, float('inf'), 1)
        if voltage == '270V' and RULES.voltage_exclusion_enabled():
            port = RULES.charge_port_of(pile)
            lock = state.charge_lock_resources.get(port) if port is not None else None
            if lock is not None:
                lock.update_timeline(start, float('inf'), 1)

        state.aircraft[ac]['powered'] = True
        state.aircraft[ac]['charge_pile'] = pile
        return state, pin_start_end(st, et, start, duration), duration

    start = get_earliest_can_start_time(state.stn, st)
    if start == float('inf'):
        return False, [], 0
    state.aircraft[ac]['powered'] = False
    pile = state.aircraft[ac]['charge_pile']
    if pile is not None:
        pile_res = state.charge_pile_resources[pile]
        pile_res.update_timeline(start, float('inf'), -1)
        if (state.aircraft[ac]['power'] == '270V'
                and RULES.voltage_exclusion_enabled()):
            port = RULES.charge_port_of(pile)
            lock = state.charge_lock_resources.get(port) if port is not None else None
            if lock is not None:
                lock.update_timeline(start, float('inf'), -1)
        state.aircraft[ac]['charge_pile'] = None
    return state, pin_start_end(st, et, start, duration), duration


def Arm(state, ac, st=None, et=None, resource=None):
    if state.aircraft[ac]['powered']:
        return False, [], 0
    duration = 600
    start = get_earliest_can_start_time(state.stn, st)
    if start == float('inf'):
        return False, [], 0
    state.aircraft[ac]['armed'] = True
    return state, pin_start_end(st, et, start, duration), duration


def AlignINS(state, ac, st=None, et=None, resource=None):
    if not state.aircraft[ac]['powered']:
        return False, [], 0
    if state.aircraft[ac]['charge_pile'] is None:
        return False, [], 0
    duration = 1800
    start = get_earliest_can_start_time(state.stn, st)
    if start == float('inf'):
        return False, [], 0
    state.aircraft[ac]['ins_aligned'] = True
    return state, pin_start_end(st, et, start, duration), duration


def SpreadWings(state, ac, st=None, et=None, resource=None):
    mode = 'in_place' if p_wing_clear_here(state, ac) else 'taxi'
    state.aircraft[ac]['wing_mode'] = mode
    start = get_earliest_can_start_time(state.stn, st)
    if start == float('inf'):
        return False, [], 0
    return state, pin_start_end(st, et, start, 0), 0


def Land(state, ac, area, st=None, et=None, resource=None):
    if area is None:
        return False, [], 0
    area_res = state.position_resources.get(area)
    if area_res is None:
        return False, [], 0
    # 干涉判断与占用时长来自 rules/landing_area.json
    if not p_landing_area_clear(state, area):
        return False, [], 0
    duration = RULES.landing_duration(area)
    start = earliest_resource_start(state, area_res, st, duration=float("inf"))
    if start is None:
        return False, [], 0
    area_res.update_timeline(start, float('inf'), 1)
    state.slot_owner[area] = ac
    state.aircraft[ac]['pos'] = area
    return state, pin_start_end(st, et, start, duration), duration


def SelfTransfer(state, ac, to, st=None, et=None, resource=None):
    if to is None:
        return False, [], 0
    if state.aircraft[ac]['charge_pile'] is not None:
        return False, [], 0

    frm = state.aircraft[ac]['pos']
    frm_res = state.position_resources.get(frm)
    to_res = state.position_resources.get(to)
    if frm_res is None or to_res is None:
        return False, [], 0

    start = earliest_resource_start(state, to_res, st, duration=float("inf"))
    if start is None:
        return False, [], 0

    duration = estimate_move_duration(
        state, ac, 'self', frm, to, start, st,
    )
    if duration is None:
        return False, [], 0

    frm_res.update_timeline(start, float('inf'), -1)
    to_res.update_timeline(start, float('inf'), 1)
    state.slot_owner[frm] = None
    state.slot_owner[to] = ac
    state.aircraft[ac]['pos'] = to
    return state, pin_start_end(st, et, start, duration), duration


def TowTransfer(state, ac, to, sortie_id=None, st=None, et=None, resource=None):
    if to is None:
        return False, [], 0
    if state.aircraft[ac]['charge_pile'] is not None:
        return False, [], 0

    # T2 调运：额外检查飞机是否可出、型号是否匹配、是否已保障
    if sortie_id is not None:
        if p_assigned(state, ac):
            return False, [], 0
        if not p_can_exit(state, ac):
            return False, [], 0
        if not p_type_match(state, ac, to):
            return False, [], 0
        if not (p_fueled(state, ac) and p_armed(state, ac) and p_ins_aligned(state, ac)):
            return False, [], 0

    frm = state.aircraft[ac]['pos']
    frm_res = state.position_resources.get(frm)
    to_res = state.position_resources.get(to)
    if frm_res is None or to_res is None:
        return False, [], 0

    start = earliest_resource_start(state, to_res, st, duration=float("inf"))
    if start is None:
        return False, [], 0

    duration = estimate_move_duration(
        state, ac, 'tow', frm, to, start, st,
    )
    if duration is None:
        return False, [], 0

    frm_res.update_timeline(start, float('inf'), -1)
    to_res.update_timeline(start, float('inf'), 1)
    state.slot_owner[frm] = None
    state.slot_owner[to] = ac
    state.aircraft[ac]['pos'] = to
    if sortie_id is not None:
        state.aircraft[ac]['assigned'] = True
        if sortie_id in state.sorties:
            state.sorties[sortie_id]['aircraft'] = ac
    return state, pin_start_end(st, et, start, duration), duration


def Takeoff(state, ac, st=None, et=None, resource=None):
    catapult = state.aircraft[ac]['pos']
    if catapult not in state.catapult_ids:
        return False, [], 0
    if state.slot_owner.get(catapult) != ac:
        return False, [], 0
    if state.aircraft[ac]['charge_pile'] is not None:
        return False, [], 0

    res = state.position_resources.get(catapult)
    if res is None:
        return False, [], 0

    duration = 60
    start = get_earliest_can_start_time(state.stn, st)
    if start == float('inf'):
        return False, [], 0

    # 冷却与间隔：规则来自 rules/catapult.json
    # SelfTransfer 已经把发车位占为"飞机停在这里"，这里先归还这一份，
    # 再单独登记冷却占用，两者不能重叠，否则同一段会被扣两次。
    cooldown = max(RULES.catapult_cooldown(catapult), 0)
    separation = max(RULES.catapult_separation(catapult), 0)
    hold = duration + max(cooldown, separation)

    end = start + duration
    res.update_timeline(start, float('inf'), -1)     # 归还飞机占位
    res.update_timeline(start, start + hold, 1)      # 登记冷却占用

    state.slot_owner[catapult] = None
    state.aircraft[ac]['pos'] = 'AIR'
    state.aircraft[ac]['fueled'] = False
    state.aircraft[ac]['armed'] = False
    state.aircraft[ac]['ins_aligned'] = False
    state.aircraft[ac]['powered'] = False
    state.aircraft[ac]['charge_pile'] = None

    counts = getattr(state, 'catapult_use_count', None)
    if counts is None:
        counts = {}
        state.catapult_use_count = counts
    counts[catapult] = int(counts.get(catapult, 0)) + 1

    return state, pin_start_end(st, et, start, duration), duration


# ---------------------------------------------------------------------------
# T1 大规模回收
# ---------------------------------------------------------------------------

def p_aircraft_inbound(state, ac):
    return state.aircraft[ac]['inbound']


def p_slot_entry_ok(state, slot):
    """进依赖：前置工位必须已被占用。规则来自 rules/slot_dependencies.json。"""
    deps = RULES.entry_deps(slot)
    return all(state.slot_owner.get(dep) is not None for dep in deps)


def p_slot_exit_ok(state, slot):
    """出依赖：前置工位必须全部空闲。规则来自 rules/slot_dependencies.json。"""
    deps = RULES.exit_deps(slot)
    return all(state.slot_owner.get(dep) is None for dep in deps)


def p_slot_mutex_ok(state, slot):
    """区域互斥：互斥工位任一被占用，本工位即不可用。"""
    for partner in RULES.mutex_partners(slot):
        if state.slot_owner.get(partner) is not None:
            return False
    return True


def p_slot_is_temp(state, slot):
    """工位可兼任中转位：role 为 temp，或属性 is_temp 为真。"""
    resource = state.position_resources.get(slot)
    if resource is None:
        return False
    if resource.attributes.get('role') == 'temp':
        return True
    return bool(resource.attributes.get('is_temp', False))


def p_slot_layout_ok(state, slot):
    return (
        p_slot_is_temp(state, slot)
        and p_slot_entry_ok(state, slot)
        and p_slot_exit_ok(state, slot)
        and p_slot_mutex_ok(state, slot)
    )


def temp_slot_inner_first(state, task, spec):
    """中转位候选：按规则初筛后，优先深度大的（内侧）。

    筛掉的候选：
    - 进依赖不满足（前置工位还没被占用）
    - 出依赖不满足（前置工位还被占着）
    - 区域互斥冲突
    - 不兼任中转位
    """
    candidates = [
        slot for slot in active_temp_slots(state)
        if p_slot_layout_ok(state, slot)
    ]
    candidates.sort(key=lambda slot: p_slot_depth(state, slot), reverse=True)
    return tuple(candidates)


def transfer_slot_for_unit(state, task, spec):
    """转场位候选：按型号适配与干涉规则初筛。"""
    ac = spec['args']['aircraft']
    st = task.get('StartTime')
    ids = getattr(state, 'transfer_slot_ids', ())
    candidates = [s for s in ids if p_transfer_slot_ok(state, s, ac)]
    candidates.sort(key=lambda s: resource_rank(
        state, state.position_resources[s], st, float('inf')
    ))
    return tuple(candidates)


def free_elevator(state, task, spec):
    return tuple(state.elevator_ids)


def M_LargeScaleRecovery(state, waves, st=None, et=None, count=0, res=None):
    if not waves:
        return False, []

    subtasks = []
    constraints = []
    prev_et = None

    for i, wave in enumerate(waves):
        wave_id = wave['wave_id']
        w_st = 'wave_st_%s_%d' % (wave_id, count)
        w_et = 'wave_et_%s_%d' % (wave_id, count)

        subtasks.append({
            'TaskName': 'WaveRecovery',
            'Parameters': [wave],
            'StartTime': w_st,
            'EndTime': w_et,
            'ResourceDemand': {},
        })

        if i == 0:
            constraints.append(TemporalConstraint(w_st, st, 0))
            constraints.append(TemporalConstraint(st, w_st, 0))
        else:
            constraints.append(TemporalConstraint(w_st, prev_et, 0))

        prev_et = w_et

    constraints.append(TemporalConstraint(et, prev_et, 0))
    constraints.append(TemporalConstraint(prev_et, et, 0))
    return subtasks, constraints


def M_WaveRecovery(state, wave, st=None, et=None, count=0, res=None):
    if not wave.get('aircraft'):
        return False, []

    wave_id = wave['wave_id']
    has_inbound = wave.get('has_inbound')
    if has_inbound is None:
        has_inbound = any(item['inbound'] for item in wave['aircraft'])

    if not has_inbound:
        return [{
            'TaskName': 'LandingColumn',
            'Parameters': [wave],
            'StartTime': st,
            'EndTime': et,
            'ResourceDemand': {},
        }], []

    land_et = 'wave_land_et_%s_%d' % (wave_id, count)
    store_st = 'wave_store_st_%s_%d' % (wave_id, count)

    subtasks = [
        {
            'TaskName': 'LandingColumn',
            'Parameters': [wave],
            'StartTime': st,
            'EndTime': land_et,
            'ResourceDemand': {},
        },
        {
            'TaskName': 'InboundColumn',
            'Parameters': [wave],
            'StartTime': store_st,
            'EndTime': et,
            'ResourceDemand': {},
        },
    ]
    constraints = [TemporalConstraint(store_st, land_et, 0)]
    return subtasks, constraints


def M_LandingColumn(state, wave, st=None, et=None, count=0, res=None):
    aircraft = sorted(
        wave['aircraft'],
        key=lambda item: (item['landing_time'], item['id']),
    )
    if not aircraft:
        return False, []

    for item in aircraft:
        if not p_aircraft_at(state, item['id'], 'AIR'):
            return False, []

    subtasks = []
    constraints = []
    last_et = None

    for item in aircraft:
        ac = item['id']
        ac_st = 'ac_rec_st_%s_%d' % (ac, count)
        ac_et = 'ac_rec_et_%s_%d' % (ac, count)

        subtasks.append({
            'TaskName': 'AircraftRecovery',
            'Parameters': [ac],
            'StartTime': ac_st,
            'EndTime': ac_et,
            'ResourceDemand': {},
        })
        constraints.append(TemporalConstraint(ac_st, 'RT', -item['landing_time']))
        constraints.append(TemporalConstraint(ac_st, st, 0))
        constraints.append(TemporalConstraint(et, ac_et, 0))
        last_et = ac_et

    constraints.append(TemporalConstraint(last_et, et, 0))
    return subtasks, constraints


def M_AircraftRecovery(state, ac, st=None, et=None, count=0, res=None):
    if not p_aircraft_at(state, ac, 'AIR'):
        return False, []

    slot_var = Var('slot_%s_%d' % (ac, count), (), 'slot')
    land_et = 'land_et_%s_%d' % (ac, count)
    transfer_st = 'transfer_st_%s_%d' % (ac, count)

    subtasks = [
        {
            'TaskName': 'Land',
            'Parameters': [ac, 'LAND_1'],
            'StartTime': st,
            'EndTime': land_et,
            'ResourceDemand': {},
        },
        {
            'TaskName': 'SelfTransfer',
            'Parameters': [ac, slot_var],
            'StartTime': transfer_st,
            'EndTime': et,
            'ResourceDemand': {},
            'Instantiation': (
                {
                    'param_index': 1,
                    'variable': slot_var,
                    'kind': 'slot',
                    'rule': 'temp_slot_inner_first',
                },
            ),
        },
    ]
    return subtasks, [TemporalConstraint(transfer_st, land_et, 0)]


def M_InboundColumn(state, wave, st=None, et=None, count=0, res=None):
    inbound = [item for item in wave['aircraft'] if item['inbound']]
    inbound.reverse()
    if not inbound:
        return False, []

    for item in inbound:
        if not p_aircraft_inbound(state, item['id']):
            return False, []

    subtasks = []
    constraints = []
    prev_et = None

    for i, item in enumerate(inbound):
        ac = item['id']
        to_var = Var('elevator_%s_%d' % (ac, count), (), 'position')
        tow_st = 'tow_st_%s_%d' % (ac, count)
        tow_et = 'tow_et_%s_%d' % (ac, count)
        enter_st = 'enter_st_%s_%d' % (ac, count)
        enter_et = 'enter_et_%s_%d' % (ac, count)

        subtasks.append({
            'TaskName': 'TowTransfer',
            'Parameters': [ac, to_var, None],
            'StartTime': tow_st,
            'EndTime': tow_et,
            'ResourceDemand': {'牵引设备': 1},
            'Instantiation': (
                {
                    'param_index': 1,
                    'variable': to_var,
                    'kind': 'position',
                    'rule': 'free_elevator',
                },
            ),
        })
        subtasks.append({
            'TaskName': 'EnterHangar',
            'Parameters': [ac],
            'StartTime': enter_st,
            'EndTime': enter_et,
            'ResourceDemand': {},
        })
        constraints.append(TemporalConstraint(enter_st, tow_et, 0))
        if i == 0:
            constraints.append(TemporalConstraint(tow_st, st, 0))
        else:
            constraints.append(TemporalConstraint(tow_st, prev_et, 0))
        prev_et = enter_et

    constraints.append(TemporalConstraint(et, prev_et, 0))
    constraints.append(TemporalConstraint(prev_et, et, 0))
    return subtasks, constraints


def EnterHangar(state, ac, st=None, et=None, resource=None):
    pos = state.aircraft[ac]['pos']
    if not p_slot_role(state, pos, 'elevator'):
        return False, [], 0
    res = state.position_resources.get(pos)
    if res is None:
        return False, [], 0
    duration = 60
    start = get_earliest_can_start_time(state.stn, st)
    if start == float('inf'):
        return False, [], 0
    end = start + duration
    res.update_timeline(end, float('inf'), -1)
    state.slot_owner[pos] = None
    state.aircraft[ac]['pos'] = 'HANGAR'
    state.aircraft[ac]['target_slot'] = None
    return state, pin_start_end(st, et, start, duration), duration


# ---------------------------------------------------------------------------
# T2 起飞准备
# ---------------------------------------------------------------------------

def p_assigned(state, ac):
    return state.aircraft[ac].get('assigned', False)


def p_not_assigned(state, ac):
    return not p_assigned(state, ac)


def p_can_exit(state, ac):
    slot = state.aircraft[ac]['pos']
    deps = RULES.exit_deps(slot)
    return all(state.slot_owner.get(dep) is None for dep in deps)


def p_outermost(state, ac):
    return p_can_exit(state, ac)


def p_aircraft_needed(state, ac, type_sequence, index):
    return state.aircraft[ac]['type'] in type_sequence[index:]


def p_aircraft_spare(state, ac, type_sequence, index):
    return not p_aircraft_needed(state, ac, type_sequence, index)


def p_target_slot_type(state, slot, aircraft_type):
    return state.takeoff_slot_type.get(slot) == aircraft_type


def p_takeoff_order(state, slot):
    return state.takeoff_order[slot]


def p_type_match(state, ac, to):
    return state.takeoff_slot_type.get(to) == state.aircraft[ac]['type']


def p_slots_feasible(state, takeoff_type_sequence):
    from collections import Counter
    need = Counter(takeoff_type_sequence)
    free = Counter()
    for slot in state.takeoff_slot_sequence:
        if not p_slot_free(state, slot):
            continue
        aircraft_type = state.takeoff_slot_type.get(slot)
        if aircraft_type is not None:
            free[aircraft_type] += 1
    return all(free[t] >= n for t, n in need.items())


def p_demand_feasible(state, takeoff_type_sequence):
    from collections import Counter
    need = Counter(takeoff_type_sequence)
    have = Counter(
        info['type'] for info in state.aircraft.values()
        if not info.get('assigned', False)
    )
    return all(have[t] >= n for t, n in need.items())


def p_slot_count_ok(state, demand_count):
    return len(state.takeoff_slot_sequence) >= demand_count


def outermost_aircraft(state, task, spec):
    aircraft_type = spec['args']['type']
    return tuple(
        ac for ac in state.aircraft
        if state.aircraft[ac]['type'] == aircraft_type
        and not p_assigned(state, ac)
        and p_outermost(state, ac)
    )


def target_slot(state, task, spec):
    aircraft_type = spec['args']['type']
    slots = [
        slot for slot in state.takeoff_slot_sequence
        if p_target_slot_type(state, slot, aircraft_type)
    ]
    return tuple(sorted(slots, key=lambda slot: p_takeoff_order(state, slot)))


def M_TakeoffPreparation(state, takeoff_type_sequence,
                         st=None, et=None, count=0, res=None):
    if not p_demand_feasible(state, takeoff_type_sequence):
        return False, []
    if not p_slot_count_ok(state, len(takeoff_type_sequence)):
        return False, []
    if not p_slots_feasible(state, takeoff_type_sequence):
        return False, []

    subtasks = []
    constraints = []

    for i, aircraft_type in enumerate(takeoff_type_sequence):
        sortie_id = 'S%02d' % (i + 1)
        ac_var = Var('ac_%d' % i, (), 'aircraft')
        to_var = Var('to_%d' % i, (), 'slot')
        tow_st = 'tow_st_%d_%d' % (i, count)
        tow_et = 'tow_et_%d_%d' % (i, count)

        subtasks.append({
            'TaskName': 'TowTransfer',
            'Parameters': [ac_var, to_var, sortie_id],
            'StartTime': tow_st,
            'EndTime': tow_et,
            'ResourceDemand': {'牵引设备': 1},
            'Instantiation': (
                {
                    'param_index': 0,
                    'variable': ac_var,
                    'kind': 'aircraft',
                    'rule': 'outermost_aircraft',
                    'args': {'type': aircraft_type},
                },
                {
                    'param_index': 1,
                    'variable': to_var,
                    'kind': 'slot',
                    'rule': 'target_slot',
                    'args': {'type': aircraft_type},
                },
            ),
        })
        constraints.append(TemporalConstraint(tow_st, st, 0))
        constraints.append(TemporalConstraint(tow_et, et, 0))

    return subtasks, constraints


# ---------------------------------------------------------------------------
# T2 递归机位扫描
# ---------------------------------------------------------------------------

def available_aircraft(state):
    """还在可出位工位、未分配、且当前可出位的飞机。"""
    active = set(active_slots(state))
    return [
        ac for ac in state.aircraft
        if p_can_exit(state, ac)
        and not p_assigned(state, ac)
        and state.aircraft[ac]['pos'] in active
    ]


def M_TakeoffPreparationRecursive(state, type_sequence,
                                   st=None, et=None, count=0, res=None):
    if len(state.takeoff_slot_sequence) < len(type_sequence):
        return False, []
    if not p_demand_feasible(state, type_sequence):
        return False, []
    if not p_slots_feasible(state, type_sequence):
        return False, []

    for i, aircraft_type in enumerate(type_sequence):
        slot = state.takeoff_slot_sequence[i]
        if not p_target_slot_type(state, slot, aircraft_type):
            return False, []

    return [{
        'TaskName': 'ProcessAvailable',
        'Parameters': [type_sequence, 0],
        'StartTime': st,
        'EndTime': et,
        'ResourceDemand': {},
    }], []


def M_ProcessAvailable(state, type_sequence, index,
                       st=None, et=None, count=0, res=None):
    if index >= len(type_sequence):
        return [], [
            TemporalConstraint(st, et, 0),
            TemporalConstraint(et, st, 0),
        ]

    available = available_aircraft(state)
    if not available:
        return False, []

    next_type = type_sequence[index]
    needed = [
        ac for ac in available
        if p_aircraft_type(state, ac, next_type)
    ]

    if needed:
        ac = needed[0]
        next_index = index + 1
        sortie_id = 'S%02d' % (index + 1)
        move_st = 'takeoff_st_%s_%d' % (ac, count)
        move_et = 'takeoff_et_%s_%d' % (ac, count)
        to_var = Var('to_%s_%d' % (ac, count), (), 'slot')
        move_rule = 'target_slot'
        move_args = {'type': next_type}
    else:
        spare = [
            ac for ac in available
            if p_aircraft_spare(state, ac, type_sequence, index)
        ]
        if not spare:
            return False, []

        ac = spare[0]
        next_index = index
        sortie_id = None
        move_st = 'clear_st_%s_%d' % (ac, count)
        move_et = 'clear_et_%s_%d' % (ac, count)
        to_var = Var('clear_%s_%d' % (ac, count), (), 'position')
        move_rule = 'transfer_slot_for_unit'
        move_args = {'aircraft': ac}

    next_st = 'process_st_%s_%d' % (ac, count)

    subtasks = [
        {
            'TaskName': 'TowTransfer',
            'Parameters': [ac, to_var, sortie_id],
            'StartTime': move_st,
            'EndTime': move_et,
            'ResourceDemand': {'牵引设备': 1},
            'Instantiation': (
                {
                    'param_index': 1,
                    'variable': to_var,
                    'kind': 'slot',
                    'rule': move_rule,
                    'args': move_args,
                },
            ),
        },
        {
            'TaskName': 'ProcessAvailable',
            'Parameters': [type_sequence, next_index],
            'StartTime': next_st,
            'EndTime': et,
            'ResourceDemand': {},
        },
    ]

    constraints = [
        TemporalConstraint(next_st, move_et, 0),
        TemporalConstraint(move_st, st, 0),
        TemporalConstraint(st, move_st, 0),
    ]
    return subtasks, constraints


# ---------------------------------------------------------------------------
# 声明
# ---------------------------------------------------------------------------

TIR_Pyhop.declare_methods('LargeScaleRecovery', M_LargeScaleRecovery)
TIR_Pyhop.declare_methods('WaveRecovery', M_WaveRecovery)
TIR_Pyhop.declare_methods('LandingColumn', M_LandingColumn)
TIR_Pyhop.declare_methods('AircraftRecovery', M_AircraftRecovery)
TIR_Pyhop.declare_methods('InboundColumn', M_InboundColumn)

TIR_Pyhop.declare_methods('TakeoffPreparation', M_TakeoffPreparationRecursive)
TIR_Pyhop.declare_methods('ProcessAvailable', M_ProcessAvailable)

TIR_Pyhop.declare_methods('WaveRotation', M_WaveRotation)
TIR_Pyhop.declare_methods('Wave', M_Wave)
TIR_Pyhop.declare_methods('AircraftLaunchCycle', M_AircraftLaunchCycle)
TIR_Pyhop.declare_methods('RecoverAircraft', M_RecoverAircraft)
TIR_Pyhop.declare_methods('TransferAfterLanding', M_TransferAfterLanding)

TIR_Pyhop.declare_operators(
    Refuel, SetPower, Arm, AlignINS,
    SpreadWings, Land, SelfTransfer, TowTransfer, Takeoff, EnterHangar,
)

TIR_Pyhop.declare_instantiation_rules(
    one_stop_slot=one_stop_slot,
    temp_slot=temp_slot,
    support_slot_for_tow=support_slot_for_tow,
    charge_pile_for_slot=charge_pile_for_slot,
    fuel_port_for_slot=fuel_port_for_slot,
    free_catapult=free_catapult,
    free_landing_area=free_landing_area,
    temp_slot_inner_first=temp_slot_inner_first,
    transfer_slot_for_unit=transfer_slot_for_unit,
    free_elevator=free_elevator,
    outermost_aircraft=outermost_aircraft,
    target_slot=target_slot,
)
