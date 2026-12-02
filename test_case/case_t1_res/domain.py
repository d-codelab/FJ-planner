# domain_t1.py —— T1 大规模回收（3 波 × 4 架，每波 1 架入库）
# 使用 TIR_Pyhop 的偏序 + STN + 资源接口。
#
# 本版为可执行简化版：
#   - 所有飞机降落后先自行滑到舰首临时位；
#   - 入库飞机再由牵引车拖到升降梯位，执行入库动作后位置改为 HANGAR 并释放升降梯；
#   - 机位分配先用固定字段表示（每架飞机在 state 里带 temp_slot / elevator_slot），
#     后续再替换为资源层的位置分配服务。
#
# TemporalConstraint(a, b, w) 语义：t_b - t_a <= w。

from process_module.temporal_process import TemporalConstraint
import htn_planner.TIR_Pyhop as TIR_Pyhop

LANDING_ZONE = "着陆区"
ELEVATOR_ID = "ELEV_1"


def _slot_free(state, slot):
    return state.slot.get((slot,)) == "free"


def _slot_owned(state, slot, ac):
    return state.slot_owner.get((slot,)) == ac


def _slot_available(state, slot, ac):
    return _slot_free(state, slot) or _slot_owned(state, slot, ac)


def _take_slot(state, slot, ac, status):
    state.slot[(slot,)] = status
    state.slot_owner[(slot,)] = ac


def _free_slot(state, slot):
    state.slot[(slot,)] = "free"
    state.slot_owner[(slot,)] = None


def find_free_slot(state, aircraft_id, kind):
    """按本算例资源规则选择第一个可用机位；找不到返回 None。

    kind='temp'：在 P1-1..P1-12 中选，要求候选空闲、进依赖已占用、
    出依赖空闲、区域互斥对另一侧空闲。
    kind='elevator'：返回 ELEV_1。
    """
    if kind == "elevator":
        return ELEVATOR_ID if state.slot.get((ELEVATOR_ID,)) == "free" else None

    mutex_pairs = state.slot_mutex_pairs

    for slot_id in state.temp_slot_ids:
        if state.slot.get((slot_id,)) != "free":
            continue

        entry_deps = state.slot_entry_dependencies.get((slot_id,), ())
        if any(state.slot.get((dep,)) != "occupied" for dep in entry_deps):
            continue

        exit_deps = state.slot_exit_dependencies.get((slot_id,), ())
        if any(state.slot.get((dep,)) != "free" for dep in exit_deps):
            continue

        blocked = False
        for left, right in mutex_pairs:
            if slot_id == left and state.slot.get((right,)) != "free":
                blocked = True
            if slot_id == right and state.slot.get((left,)) != "free":
                blocked = True
        if blocked:
            continue

        return slot_id
    return None


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------

def _eq(a, b):
    """a == b"""
    return [TemporalConstraint(a, b, 0), TemporalConstraint(b, a, 0)]


def _before(a_end, b_start):
    """a_end <= b_start"""
    return [TemporalConstraint(b_start, a_end, 0)]


def _fixed(timepoint, value):
    """timepoint == value"""
    return [TemporalConstraint('RT', timepoint, value),
            TemporalConstraint(timepoint, 'RT', -value)]


def _wave_aircrafts(state, wave):
    """按飞机自己的 landing_time 排序；时间相同保持输入列表顺序。

    是否入库不再影响降落顺序；入库飞机只是在着陆后多一步牵引入库。
    """
    aircrafts = state.waves[wave]['aircraft']
    return sorted(aircrafts, key=lambda ac: state.aircraft[ac]['landing_time'])


def _inbound_aircrafts(state, wave):
    inbound = [ac for ac in state.waves[wave]['aircraft']
               if state.aircraft[ac]['inbound']]
    return sorted(inbound, key=lambda ac: state.aircraft[ac]['landing_time'])


# ---------------------------------------------------------------------------
# 复合任务分解方法
# ---------------------------------------------------------------------------

def m_large_scale_recovery(state, wave_set, st=None, et=None, count=0, res=None):
    """LargeScaleRecovery(波次集合) → RecoverByWaves(波次集合)"""
    waves = state.wave_order
    if not waves:
        return False, []

    subtasks = [{'TaskName': 'RecoverByWaves',
                 'Parameters': [wave_set],
                 'StartTime': st,
                 'EndTime': et,
                 'ResourceDemand': {}}]
    return subtasks, []


def m_recover_by_waves(state, wave_set, st=None, et=None, count=0, res=None):
    """RecoverByWaves(波次集合)
       → Wave(W1) → Wave(W2) → Wave(W3)
       → WaveHangar(W1) / WaveHangar(W2) / WaveHangar(W3)

    Wave 只负责降落；WaveHangar 是入库尾部，允许和后续波次的降落重叠。
    波次之间的串行约束只作用在 Wave 上，不再等入库牵引结束。
    """
    waves = state.wave_order
    if not waves:
        return False, []

    subtasks = []
    constraints = []
    wave_ends = []
    prev_wave_et = None

    for i, wave in enumerate(waves):
        w_st = 'wave%d_st_%d' % (i, count)
        w_et = 'wave%d_et_%d' % (i, count)
        subtasks.append({'TaskName': 'Wave',
                         'Parameters': [wave],
                         'StartTime': w_st,
                         'EndTime': w_et,
                         'ResourceDemand': {}})
        if i == 0:
            constraints += _eq(w_st, st)
        else:
            constraints += _before(prev_wave_et, w_st)
        prev_wave_et = w_et
        wave_ends.append((wave, w_st, w_et))

    # 每个 Wave 的结束都不晚于父任务结束
    for _, _, w_et in wave_ends:
        constraints += _before(w_et, et)

    # 入库尾部：每波一个，跨波次也串行使用升降梯/牵引车
    prev_hangar_et = None
    for i, (wave, w_st, w_et) in enumerate(wave_ends):
        if not state.waves[wave]['has_inbound']:
            continue
        h_st = 'hangar%d_st_%d' % (i, count)
        h_et = 'hangar%d_et_%d' % (i, count)
        subtasks.append({'TaskName': 'WaveHangar',
                         'Parameters': [wave],
                         'StartTime': h_st,
                         'EndTime': h_et,
                         'ResourceDemand': {}})
        constraints += _before(w_et, h_st)
        if prev_hangar_et is not None:
            constraints += _before(prev_hangar_et, h_st)
        prev_hangar_et = h_et
        constraints += _before(h_et, et)
        # 入库尾部最多与下一波降落重叠，必须赶在下下波降落前结束
        if i + 2 < len(wave_ends):
            constraints += _before(h_et, wave_ends[i + 2][1])

    return subtasks, constraints


def m_wave_recovery(state, wave, st=None, et=None, count=0, res=None):
    """Wave —— 只生成着陆布列；入库尾部拆到 WaveHangar。"""
    subtasks = [{'TaskName': 'GenerateLandingArrangement',
                 'Parameters': [wave],
                 'StartTime': st,
                 'EndTime': et,
                 'ResourceDemand': {}}]
    return subtasks, []


def m_wave_hangar(state, wave, st=None, et=None, count=0, res=None):
    """WaveHangar —— 有入库任务时生成入库后布列；允许与后续波次降落重叠。"""
    if not state.waves[wave]['has_inbound']:
        return False, []
    subtasks = [{'TaskName': 'GenerateStoreArrangement',
                 'Parameters': [wave],
                 'StartTime': st,
                 'EndTime': et,
                 'ResourceDemand': {}}]
    return subtasks, []


def m_generate_landing_bulie(state, wave, st=None, et=None, count=0, res=None):
    """GenerateLandingArrangement(波次)
       → AircraftRecovery(飞机i) ×N
       每架开始 = 飞机自己的 landing_time；上一架结束 <= 下一架开始。"""
    aircrafts = _wave_aircrafts(state, wave)
    if not aircrafts:
        return False, []

    subtasks = []
    constraints = []
    prev_et = None
    first_st = None
    for i, ac in enumerate(aircrafts):
        ac_st = 'ac_rec%d_st_%s_%d' % (i, wave, count)
        ac_et = 'ac_rec%d_et_%s_%d' % (i, wave, count)
        subtasks.append({'TaskName': 'AircraftRecovery',
                         'Parameters': [ac],
                         'StartTime': ac_st,
                         'EndTime': ac_et,
                         'ResourceDemand': {}})
        # 固定开始时刻取飞机自己的 landing_time
        constraints += _fixed(ac_st, state.aircraft[ac]['landing_time'])
        if i == 0:
            constraints += _eq(ac_st, st)
            first_st = ac_st
        else:
            constraints += _before(prev_et, ac_st)
        prev_et = ac_et

    constraints += _eq(prev_et, et)
    return subtasks, constraints


def m_aircraft_recovery(state, ac, st=None, et=None, count=0, res=None):
    """AircraftRecovery(飞机) → Land + ReserveSlot + Transfer(目的=降落)"""
    if state.aircraft[ac]['pos'] != 'AIR':
        return False, []

    temp_slot = find_free_slot(state, ac, 'temp')
    if not temp_slot:
        return False, []

    land_st = st
    land_et = 'land_et_%s_%d' % (state.aircraft[ac]['wave'], count)
    reserve_st = 'reserve_st_%s_%d' % (state.aircraft[ac]['wave'], count)
    reserve_et = 'reserve_et_%s_%d' % (state.aircraft[ac]['wave'], count)
    transfer_st = 'transfer_st_%s_%d' % (state.aircraft[ac]['wave'], count)
    transfer_et = et

    subtasks = [
        {'TaskName': 'Land',
         'Parameters': [ac, LANDING_ZONE],
         'StartTime': land_st,
         'EndTime': land_et,
         'ResourceDemand': {'着陆区': 1}},
        {'TaskName': 'ReserveSlot',
         'Parameters': [ac, temp_slot],
         'StartTime': reserve_st,
         'EndTime': reserve_et,
         'ResourceDemand': {}},
        {'TaskName': 'Transfer',
         'Parameters': [ac, LANDING_ZONE, temp_slot, 'landing'],
         'StartTime': transfer_st,
         'EndTime': transfer_et,
         'ResourceDemand': {}},
    ]
    constraints = []
    constraints += _eq(land_st, st)
    constraints += _before(land_et, reserve_st)
    constraints += _before(reserve_et, transfer_st)
    constraints += _eq(transfer_et, et)
    return subtasks, constraints


def m_transfer_self(state, ac, frm, to, purpose, st=None, et=None, count=0, res=None):
    """Transfer —— 目的=landing：自行转移到资源层返回的临时位。"""
    if purpose != 'landing':
        return False, []
    if state.aircraft[ac]['pos'] != frm:
        return False, []
    if state.aircraft[ac].get('target_slot') != to:
        return False, []
    if not _slot_available(state, to, ac):
        return False, []

    subtasks = [{'TaskName': 'SelfTransfer',
                 'Parameters': [ac, frm, to],
                 'StartTime': st,
                 'EndTime': et,
                 'ResourceDemand': {}}]
    return subtasks, []


def m_transfer_tow(state, ac, frm, to, purpose, st=None, et=None, count=0, res=None):
    """Transfer —— 目的=hangar：牵引转移到资源层返回的升降梯位。"""
    if purpose != 'hangar':
        return False, []
    if state.aircraft[ac]['pos'] != frm:
        return False, []
    if state.aircraft[ac].get('target_slot') != to:
        return False, []
    if not _slot_available(state, to, ac):
        return False, []

    subtasks = [{'TaskName': 'TowTransfer',
                 'Parameters': [ac, frm, to],
                 'StartTime': st,
                 'EndTime': et,
                 'ResourceDemand': {'牵引车': 1}}]
    return subtasks, []


def m_generate_store_bulie(state, wave, st=None, et=None, count=0, res=None):
    """GenerateStoreArrangement(波次)
       → HangarEntry(Hn) → ... → HangarEntry(H1)，按降落逆序。"""
    inbound = list(reversed(_inbound_aircrafts(state, wave)))
    if not inbound:
        return False, []

    subtasks = []
    constraints = []
    prev_et = None
    for j, ac in enumerate(inbound):
        h_st = 'store%d_st_%s_%d' % (j, wave, count)
        h_et = 'store%d_et_%s_%d' % (j, wave, count)
        subtasks.append({'TaskName': 'HangarEntry',
                         'Parameters': [ac],
                         'StartTime': h_st,
                         'EndTime': h_et,
                         'ResourceDemand': {}})
        if j == 0:
            constraints += _eq(h_st, st)
        else:
            constraints += _before(prev_et, h_st)
        prev_et = h_et

    constraints += _eq(prev_et, et)
    return subtasks, constraints


def m_hangar_entry(state, ac, st=None, et=None, count=0, res=None):
    """HangarEntry(飞机) → ReserveSlot(升降梯) → Transfer(牵引) → EnterHangar"""
    frm = state.aircraft[ac]['pos']
    if frm not in state.temp_slot_ids:
        return False, []
    exit_deps = state.slot_exit_dependencies.get((frm,), ())
    if any(state.slot.get((dep,)) != "free" for dep in exit_deps):
        return False, []

    elevator_slot = find_free_slot(state, ac, 'elevator')
    if not elevator_slot:
        return False, []

    reserve_st = st
    reserve_et = 'reserve_elev_st_%s_%d' % (state.aircraft[ac]['wave'], count)
    tow_st = 'tow_st_%s_%d' % (state.aircraft[ac]['wave'], count)
    tow_et = 'tow_et_%s_%d' % (state.aircraft[ac]['wave'], count)
    enter_st = 'enter_st_%s_%d' % (state.aircraft[ac]['wave'], count)
    enter_et = et

    subtasks = [
        {'TaskName': 'ReserveSlot',
         'Parameters': [ac, elevator_slot],
         'StartTime': reserve_st,
         'EndTime': reserve_et,
         'ResourceDemand': {}},
        {'TaskName': 'Transfer',
         'Parameters': [ac, frm, elevator_slot, 'hangar'],
         'StartTime': tow_st,
         'EndTime': tow_et,
         'ResourceDemand': {}},
        {'TaskName': 'EnterHangar',
         'Parameters': [ac],
         'StartTime': enter_st,
         'EndTime': enter_et,
         'ResourceDemand': {}},
    ]
    constraints = []
    constraints += _eq(reserve_st, st)
    constraints += _before(reserve_et, tow_st)
    constraints += _before(tow_et, enter_st)
    constraints += _eq(enter_et, et)
    return subtasks, constraints


# ---------------------------------------------------------------------------
# 原子操作符
# ---------------------------------------------------------------------------

def ReserveSlot(state, ac, slot, st=None, et=None, resource=None):
    """占位决策：为飞机预留一个空闲机位，记录 target_slot。"""
    if not _slot_available(state, slot, ac):
        return False, [], 0

    duration = 0
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    _take_slot(state, slot, ac, "reserved")
    state.aircraft[ac]['target_slot'] = slot
    return state, constraints, duration


def Land(state, ac, area, st=None, et=None, resource=None):
    """降落：60 秒；占着陆区；飞机到着陆区。"""
    if state.aircraft[ac]['pos'] != 'AIR':
        return False, [], 0
    zone = state.landing_zone[(area,)]
    if zone.get('status') != 'free':
        return False, [], 0

    duration = 60
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    state.aircraft[ac]['pos'] = area
    state.landing_zone[(area,)] = {'status': 'occupied', 'occupied_by': ac}
    return state, constraints, duration


def _leave_position(state, ac, frm):
    if frm in state.temp_slot_ids or frm == ELEVATOR_ID:
        if _slot_owned(state, frm, ac) or state.slot.get((frm,)) == "occupied":
            _free_slot(state, frm)
    elif frm == LANDING_ZONE:
        zone = state.landing_zone.get((frm,), {})
        if zone.get('occupied_by') == ac:
            state.landing_zone[(frm,)] = {'status': 'free', 'occupied_by': None}


def SelfTransfer(state, ac, frm, to, st=None, et=None, resource=None):
    """自行转移：飞机从 frm 到 to。"""
    if state.aircraft[ac]['pos'] != frm:
        return False, [], 0
    if not _slot_available(state, to, ac):
        return False, [], 0

    duration = state.move_time.get(('self', frm, to), 180)
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    _leave_position(state, ac, frm)
    state.aircraft[ac]['pos'] = to
    _take_slot(state, to, ac, "occupied")
    return state, constraints, duration


def TowTransfer(state, ac, frm, to, st=None, et=None, resource=None):
    """牵引转移：飞机从 frm 到 to，占用牵引车。"""
    if state.aircraft[ac]['pos'] != frm:
        return False, [], 0
    if not _slot_available(state, to, ac):
        return False, [], 0

    duration = state.move_time.get(('tow', frm, to), 600)
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    _leave_position(state, ac, frm)
    state.aircraft[ac]['pos'] = to
    _take_slot(state, to, ac, "occupied")
    return state, constraints, duration


def EnterHangar(state, ac, st=None, et=None, resource=None):
    """入库动作：位置改为 HANGAR，释放升降梯位。"""
    if state.aircraft[ac]['pos'] != ELEVATOR_ID:
        return False, [], 0
    if not _slot_owned(state, ELEVATOR_ID, ac) and state.slot.get((ELEVATOR_ID,)) != "occupied":
        return False, [], 0

    duration = 0
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    _free_slot(state, ELEVATOR_ID)
    state.aircraft[ac]['pos'] = 'HANGAR'
    state.aircraft[ac]['target_slot'] = None
    state.aircraft[ac]['hangar_status'] = 'landed'
    return state, constraints, duration


# ---------------------------------------------------------------------------
# 声明
# ---------------------------------------------------------------------------

TIR_Pyhop.declare_methods('LargeScaleRecovery', m_large_scale_recovery)
TIR_Pyhop.declare_methods('RecoverByWaves', m_recover_by_waves)
TIR_Pyhop.declare_methods('Wave', m_wave_recovery)
TIR_Pyhop.declare_methods('WaveHangar', m_wave_hangar)
TIR_Pyhop.declare_methods('GenerateLandingArrangement', m_generate_landing_bulie)
TIR_Pyhop.declare_methods('AircraftRecovery', m_aircraft_recovery)
TIR_Pyhop.declare_methods('Transfer', m_transfer_self, m_transfer_tow)
TIR_Pyhop.declare_methods('GenerateStoreArrangement', m_generate_store_bulie)
TIR_Pyhop.declare_methods('HangarEntry', m_hangar_entry)

TIR_Pyhop.declare_operators(ReserveSlot, Land, SelfTransfer, TowTransfer, EnterHangar)
