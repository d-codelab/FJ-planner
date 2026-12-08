"""T3 波次轮转领域：方法、操作符、谓词和实例化规则。"""

from dataclasses import dataclass

from process_module.temporal_process import (
    TemporalConstraint,
    get_earliest_can_start_time,
)
import htn_planner.TIR_Pyhop as TIR_Pyhop


@dataclass(frozen=True)
class Var:
    name: str
    values: tuple
    kind: str


# ---------------------------------------------------------------------------
# 通用辅助
# ---------------------------------------------------------------------------

def earliest_resource_start(state, resource, st, duration=1, quantity=1):
    earliest = get_earliest_can_start_time(state.stn, st)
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
        for slot in state.slot_ids
    )


def p_wing_clear_here(state, ac):
    slot = state.aircraft[ac]['pos']
    ac_type = state.aircraft[ac]['type']
    for neighbor in state.slot_neighbors.get(slot, ()):
        other = state.slot_owner.get(neighbor)
        other_type = state.aircraft[other]['type'] if other is not None else None
        if not state.wing_spread_table.get((ac_type, other_type), False):
            return False
    return True


# ---------------------------------------------------------------------------
# 实例化 provider
# ---------------------------------------------------------------------------

def one_stop_slot(state, task, spec):
    ac = spec['args']['aircraft']
    st = task.get('StartTime')
    candidates = [
        slot for slot in state.slot_ids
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
        state.temp_slot_ids,
        key=lambda slot: (
            resource_rank(state, state.slot_resources[slot], st, float('inf')),
            state.slot_depth.get(slot, 0),
        ),
    ))


def support_slot_for_tow(state, task, spec):
    ac = spec['args']['aircraft']
    st = task.get('StartTime')
    candidates = [
        slot for slot in state.slot_ids
        if p_slot_capability_ok(state, ac, slot)
    ]
    return tuple(sorted(candidates, key=lambda slot: (
        resource_rank(state, state.slot_resources[slot], st, float('inf')),
        not p_slot_one_stop(state, slot),
        state.slot_depth.get(slot, 0),
    )))


def charge_pile_for_slot(state, task, spec):
    ac = spec['args']['aircraft']
    slot = state.aircraft[ac]['pos']
    slot_res = state.slot_resources.get(slot)
    if slot_res is None:
        return ()
    st = task.get('StartTime')
    candidates = [
        pile for pile in slot_res.attributes.get('charge_piles', ())
        if p_charge_pile_power_ok(state, ac, pile)
        and slot in state.charge_pile_resources[pile].attributes.get('covered_slots', ())
    ]
    candidates.sort(key=lambda pile: resource_rank(
        state, state.charge_pile_resources[pile], st, duration=float('inf')
    ))
    return tuple(candidates)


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


def free_catapult(state, task, spec):
    st = task.get('StartTime')
    return tuple(sorted(
        state.catapult_ids,
        key=lambda cid: resource_rank(
            state, state.position_resources[cid], st, float('inf')
        ),
    ))


def free_landing_area(state, task, spec):
    st = task.get('StartTime')
    return tuple(sorted(
        state.landing_area_ids,
        key=lambda area: resource_rank(
            state, state.position_resources[area], st, float('inf')
        ),
    ))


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
            'Parameters': [ac, support_var],
            'StartTime': tow_st,
            'EndTime': et,
            'ResourceDemand': {'牵引车': 1},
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
        pile_res = state.charge_pile_resources.get(pile)
        if pile_res is None:
            return False, [], 0
        start = earliest_resource_start(state, pile_res, st, duration=float("inf"))
        if start is None:
            return False, [], 0
        pile_res.update_timeline(start, float('inf'), 1)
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
    duration = 60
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

    duration = 180
    frm_res.update_timeline(start, float('inf'), -1)
    to_res.update_timeline(start, float('inf'), 1)
    state.slot_owner[frm] = None
    state.slot_owner[to] = ac
    state.aircraft[ac]['pos'] = to
    return state, pin_start_end(st, et, start, duration), duration


def TowTransfer(state, ac, to, st=None, et=None, resource=None):
    if to is None:
        return False, [], 0
    if state.aircraft[ac]['charge_pile'] is not None:
        return False, [], 0

    # 目标位是不是起飞准备位决定这次转移是否占用架次
    is_takeoff = p_takeoff_slot(state, to)

    if is_takeoff:
        # T2 起飞调运：检查飞机可出、型号匹配、已保障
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

    duration = 600
    frm_res.update_timeline(start, float('inf'), -1)
    to_res.update_timeline(start, float('inf'), 1)
    state.slot_owner[frm] = None
    state.slot_owner[to] = ac
    state.aircraft[ac]['pos'] = to
    if is_takeoff:
        state.aircraft[ac]['assigned'] = True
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
    end = start + duration
    res.update_timeline(end, float('inf'), -1)
    state.slot_owner[catapult] = None
    state.aircraft[ac]['pos'] = 'AIR'
    state.aircraft[ac]['fueled'] = False
    state.aircraft[ac]['armed'] = False
    state.aircraft[ac]['ins_aligned'] = False
    state.aircraft[ac]['powered'] = False
    state.aircraft[ac]['charge_pile'] = None
    return state, pin_start_end(st, et, start, duration), duration


# ---------------------------------------------------------------------------
# T1 大规模回收
# ---------------------------------------------------------------------------

def p_aircraft_inbound(state, ac):
    return state.aircraft[ac]['inbound']


def p_slot_entry_ok(state, slot):
    deps = state.slot_entry_deps.get(slot, ())
    return all(state.slot_owner.get(dep) is not None for dep in deps)


def p_slot_exit_ok(state, slot):
    deps = state.slot_exit_deps.get(slot, ())
    return all(state.slot_owner.get(dep) is None for dep in deps)


def p_slot_mutex_ok(state, slot):
    for left, right in state.slot_mutex_pairs:
        if slot == left and state.slot_owner.get(right) is not None:
            return False
        if slot == right and state.slot_owner.get(left) is not None:
            return False
    return True


def p_slot_layout_ok(state, slot):
    return (
        p_slot_role(state, slot, 'temp')
        and p_slot_entry_ok(state, slot)
        and p_slot_exit_ok(state, slot)
        and p_slot_mutex_ok(state, slot)
    )


def temp_slot_inner_first(state, task, spec):
    candidates = [
        slot for slot in state.temp_slot_ids
        if p_slot_layout_ok(state, slot)
    ]
    candidates.sort(key=lambda slot: p_slot_depth(state, slot), reverse=True)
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
            'Parameters': [ac, to_var],
            'StartTime': tow_st,
            'EndTime': tow_et,
            'ResourceDemand': {'牵引车': 1},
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
    deps = state.slot_exit_deps.get(slot, ())
    return all(state.slot_owner.get(dep) is None for dep in deps)


def p_outermost(state, ac):
    return p_can_exit(state, ac)


def p_takeoff_slot(state, slot):
    # 含义：目标位置是起飞准备位（role == 'target'）
    resource = state.slot_resources.get(slot)
    return (
        resource is not None
        and resource.attributes.get('role') == 'target'
    )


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
        ac_var = Var('ac_%d' % i, (), 'aircraft')
        to_var = Var('to_%d' % i, (), 'slot')
        tow_st = 'tow_st_%d_%d' % (i, count)
        tow_et = 'tow_et_%d_%d' % (i, count)

        subtasks.append({
            'TaskName': 'TowTransfer',
            'Parameters': [ac_var, to_var],
            'StartTime': tow_st,
            'EndTime': tow_et,
            'ResourceDemand': {'Tug': 1},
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

def p_aircraft_needed(state, ac, type_sequence, index):
    # 含义：这架飞机的型号还在剩余序列里
    return state.aircraft[ac]['type'] in type_sequence[index:]


def p_aircraft_spare(state, ac, type_sequence, index):
    # 含义：这架飞机的型号已经不需要
    return not p_aircraft_needed(state, ac, type_sequence, index)


def p_sideline_slot(state, slot):
    # 含义：目标位置是清障侧位
    return slot in state.sideline_slot_ids


def p_sideline_free(state, slot):
    # 含义：侧位存在且当前空闲
    return p_sideline_slot(state, slot) and p_slot_free(state, slot)


def available_aircraft(state):
    # 含义：还在临时位、未分配、且当前可出位的飞机
    return [
        ac for ac in state.aircraft
        if p_can_exit(state, ac)
        and not p_assigned(state, ac)
        and state.aircraft[ac]['pos'] in state.temp_slot_ids
    ]


def takeoff_slot_for_type(state, task, spec):
    # 含义：型号匹配的起飞目标位候选
    aircraft_type = spec['args']['type']
    slots = [
        slot for slot in state.takeoff_slot_sequence
        if p_target_slot_type(state, slot, aircraft_type)
    ]
    return tuple(sorted(slots, key=lambda slot: p_takeoff_order(state, slot)))


def sideline_slot(state, task, spec):
    # 含义：当前可用的清障侧位候选
    return tuple(
        slot for slot in state.sideline_slot_ids
        if p_sideline_free(state, slot)
    )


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
        move_st = 'takeoff_st_%s_%d' % (ac, count)
        move_et = 'takeoff_et_%s_%d' % (ac, count)
        to_var = Var('to_%s_%d' % (ac, count), (), 'slot')
        move_rule = 'takeoff_slot_for_type'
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
        move_st = 'clear_st_%s_%d' % (ac, count)
        move_et = 'clear_et_%s_%d' % (ac, count)
        to_var = Var('sideline_%s_%d' % (ac, count), (), 'slot')
        move_rule = 'sideline_slot'
        move_args = {}

    next_st = 'process_st_%s_%d' % (ac, count)

    subtasks = [
        {
            'TaskName': 'TowTransfer',
            'Parameters': [ac, to_var],
            'StartTime': move_st,
            'EndTime': move_et,
            'ResourceDemand': {'牵引车': 1},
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
    free_elevator=free_elevator,
    outermost_aircraft=outermost_aircraft,
    target_slot=target_slot,
    takeoff_slot_for_type=takeoff_slot_for_type,
    sideline_slot=sideline_slot,
)
