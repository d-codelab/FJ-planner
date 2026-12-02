# domain.py —— T1 大规模HS（回收）
# 仿照 TIR_Pyhop 的 method / operator 函数签名
# TemporalConstraint(A, B, delta) 按示例语义理解为：B - A <= delta

from process_module.temporal_process import TemporalConstraint
import htn_planner.TIR_Pyhop as TIR_Pyhop


def wave_of(state, ac, default=0):
    """返回飞机 ac 所属的波次编号，用于生成唯一的时间节点名。

    波次归属来自 state.wave_aircrafts[(wave,)]（与 m_generate_landing_bulie 一致）。
    找不到时返回 default；名称唯一性由全局 count 保证，wave 仅作可读前缀。
    """
    for (wave,), aircrafts in getattr(state, 'wave_aircrafts', {}).items():
        if ac in aircrafts:
            return wave
    return default


# ============================================================
# 一、复合任务的分解方法
# ============================================================

def m_large_scale_recovery(state, wave_set, st=None, et=None, count=0, res=None):
    """大规模回收(波次集合) → RecoverByWaves(波次集合)"""
    if not wave_set:
        return False, []
    subtasks = [{'TaskName': 'RecoverByWaves',
                 'Parameters': [wave_set],
                 'StartTime': st,
                 'EndTime': et,
                 'ResourceDemand': {}}]
    constraints = []
    return subtasks, constraints


def m_recover_by_waves(state, wave_set, st=None, et=None, count=0, res=None):
    """RecoverByWaves(波次集合) → Wave(w1) → Wave(w2) → ...
       波次间有序：波次k结束布列作为波次k+1初始布列"""
    if not wave_set:
        return False, []
    subtasks = []
    constraints = []
    prev_et = None
    for i, wave in enumerate(wave_set):
        w_st = 'wave%d_st_%d' % (i, count)
        w_et = 'wave%d_et_%d' % (i, count)
        subtasks.append({'TaskName': 'Wave',
                         'Parameters': [wave],
                         'StartTime': w_st,
                         'EndTime': w_et,
                         'ResourceDemand': {}})
        if i == 0:
            # 第一个波次开始 = 父任务开始
            constraints.append(TemporalConstraint(w_st, st, 0))
        else:
            # 前一波次结束 = 当前波次开始
            constraints.append(TemporalConstraint(prev_et, w_st, 0))
        prev_et = w_et
    # 最后一个波次结束 = 父任务结束
    constraints.append(TemporalConstraint(prev_et, et, 0))
    return subtasks, constraints


def m_wave_no_store(state, wave, st=None, et=None, count=0, res=None):
    """Wave(波次) —— 方法：无入库任务
       → GenerateLandingArrangement(波次)；着陆布列覆盖整个波次区间"""
    if state.wave_has_store.get((wave,)) == False:
        subtasks = [{'TaskName': 'GenerateLandingArrangement',
                     'Parameters': [wave],
                     'StartTime': st,
                     'EndTime': et,
                     'ResourceDemand': {}}]
        constraints = []
        return subtasks, constraints
    return False, []


def m_wave_with_store(state, wave, st=None, et=None, count=0, res=None):
    """Wave(波次) —— 方法：有入库任务
       → GenerateLandingArrangement(波次) → GenerateStoreArrangement(波次)
       着陆布列结束 = 入库后布列开始"""
    if state.wave_has_store.get((wave,)) == True:
        land_st = st
        land_et = 'land_et_%d' % count
        store_st = land_et
        store_et = et
        subtasks = [
            {'TaskName': 'GenerateLandingArrangement',
             'Parameters': [wave],
             'StartTime': land_st,
             'EndTime': land_et,
             'ResourceDemand': {}},
            {'TaskName': 'GenerateStoreArrangement',
             'Parameters': [wave],
             'StartTime': store_st,
             'EndTime': store_et,
             'ResourceDemand': {}}
        ]
        constraints = []
        return subtasks, constraints
    return False, []


def m_generate_landing_bulie(state, wave, st=None, et=None, count=0, res=None):
    """GenerateLandingArrangement(波次) → AircraftRecovery(飞机1) → AircraftRecovery(飞机2) → ...
       第1架开始 = 父开始 + T；相邻两架开始间隔 Δt；父结束 = 最后一架结束。
       飞机列表按“正常回收在前、入库在后；同类型内部按列表顺序”预先排好，
       存放在 state.wave_aircrafts[(wave,)] 中。"""
    aircrafts = state.wave_aircrafts.get((wave,))
    if not aircrafts:
        return False, []
    T = state.wave_T.get((wave,), 0)
    dt = state.wave_dt.get((wave,), 10)
    subtasks = []
    constraints = []
    prev_st = None
    prev_et = None
    for i, ac in enumerate(aircrafts):
        ac_st = 'ac_rec%d_st_%d_%d' % (i, wave, count)
        ac_et = 'ac_rec%d_et_%d_%d' % (i, wave, count)
        subtasks.append({'TaskName': 'AircraftRecovery',
                         'Parameters': [ac],
                         'StartTime': ac_st,
                         'EndTime': ac_et,
                         'ResourceDemand': {}})
        if i == 0:
            # 第1架开始 = 父开始 + T
            constraints.append(TemporalConstraint(st, ac_st, T))
        else:
            # 相邻两架开始间隔 Δt
            constraints.append(TemporalConstraint(prev_st, ac_st, dt))
        prev_st = ac_st
        prev_et = ac_et
    # 父结束 = 最后一架结束
    constraints.append(TemporalConstraint(prev_et, et, 0))
    return subtasks, constraints


def m_generate_store_bulie(state, wave, st=None, et=None, count=0, res=None):
    """GenerateStoreArrangement(波次)
       → TransferToSlot(Hn, 临时停机位, 升降梯机位) → ... → TransferToSlot(H1, ...)
       Hn 开始 = 父开始；Hj 完成 = Hj-1 开始（串行近似）；
       父结束 = H1 结束。入库飞机列表存放在 state.wave_store_aircrafts[(wave,)]，
       按着陆顺序编号为 [H1, H2, ..., Hn]，分解时逆序执行。"""
    store_aircrafts = state.wave_store_aircrafts.get((wave,))
    if not store_aircrafts:
        return False, []
    subtasks = []
    constraints = []
    prev_et = None
    ordered = list(reversed(store_aircrafts))  # Hn 先，H1 后
    for j, ac in enumerate(ordered):
        ac_st = 'store%d_st_%d_%d' % (j, wave, count)
        ac_et = 'store%d_et_%d_%d' % (j, wave, count)
        subtasks.append({'TaskName': 'TransferToSlot',
                         'Parameters': [ac, '临时停机位', '升降梯机位'],
                         'StartTime': ac_st,
                         'EndTime': ac_et,
                         'ResourceDemand': {}})
        if j == 0:
            # Hn 开始 = 父开始
            constraints.append(TemporalConstraint(st, ac_st, 0))
        else:
            # Hj 开始 = Hj-1 结束（串行近似）
            constraints.append(TemporalConstraint(prev_et, ac_st, 0))
        prev_et = ac_et
    # 父结束 = H1 结束
    constraints.append(TemporalConstraint(prev_et, et, 0))
    return subtasks, constraints


def m_aircraft_recovery_idle(state, ac, st=None, et=None, count=0, res=None):
    """AircraftRecovery(飞机) —— 方法：着陆区空闲
       → Land(飞机, 着陆区) → TransferToSlot(飞机, 着陆区, 临时停机位)"""
    zone = '着陆区'
    zone_status = state.landing_zone.get((zone,), {}).get('status')
    if zone_status == 'free':
        land_st = st
        land_et = 'land_et_%d_%d' % (wave_of(state, ac), count)
        move_st = land_et
        move_et = et
        subtasks = [
            {'TaskName': 'Land',
             'Parameters': [ac, zone],
             'StartTime': land_st,
             'EndTime': land_et,
             'ResourceDemand': {'阻拦索': 1}},
            {'TaskName': 'TransferToSlot',
             'Parameters': [ac, zone, '临时停机位'],
             'StartTime': move_st,
             'EndTime': move_et,
             'ResourceDemand': {}}
        ]
        constraints = []
        return subtasks, constraints
    return False, []


def m_aircraft_recovery_busy(state, ac, st=None, et=None, count=0, res=None):
    """AircraftRecovery(飞机) —— 方法：着陆区不空闲
       → ClearLandingZone(着陆区) → Land(飞机, 着陆区) → TransferToSlot(飞机, 着陆区, 临时停机位)"""
    zone = '着陆区'
    zone_status = state.landing_zone.get((zone,), {}).get('status')
    if zone_status != 'free':
        clear_st = st
        clear_et = 'clear_et_%d_%d' % (wave_of(state, ac), count)
        land_st = clear_et
        land_et = 'land_et_%d_%d' % (wave_of(state, ac), count)
        move_st = land_et
        move_et = et
        subtasks = [
            {'TaskName': 'ClearLandingZone',
             'Parameters': [zone],
             'StartTime': clear_st,
             'EndTime': clear_et,
             'ResourceDemand': {}},
            {'TaskName': 'Land',
             'Parameters': [ac, zone],
             'StartTime': land_st,
             'EndTime': land_et,
             'ResourceDemand': {'阻拦索': 1}},
            {'TaskName': 'TransferToSlot',
             'Parameters': [ac, zone, '临时停机位'],
             'StartTime': move_st,
             'EndTime': move_et,
             'ResourceDemand': {}}
        ]
        constraints = []
        return subtasks, constraints
    return False, []


def m_clear_landing_zone_move(state, zone, st=None, et=None, count=0, res=None):
    """ClearLandingZone(着陆区) —— 方法：移走占用飞机
       前提：占用飞机可移动（已降落、不在空中）
       → TransferToSlot(占用飞机, 着陆区, 临时停机位)"""
    info = state.landing_zone.get((zone,), {})
    blocking_ac = info.get('occupied_by')
    if blocking_ac is not None and state.airborne.get((blocking_ac,)) == False:
        subtasks = [{'TaskName': 'TransferToSlot',
                     'Parameters': [blocking_ac, zone, '临时停机位'],
                     'StartTime': st,
                     'EndTime': et,
                     'ResourceDemand': {}}]
        constraints = []
        return subtasks, constraints
    return False, []


def m_clear_landing_zone_wait(state, zone, st=None, et=None, count=0, res=None):
    """ClearLandingZone(着陆区) —— 方法：等待着陆区空闲
       前提：占用飞机正在着陆/滑行，不能移走
       → WaitLandingZoneFree(着陆区)"""
    info = state.landing_zone.get((zone,), {})
    blocking_ac = info.get('occupied_by')
    if blocking_ac is not None and state.airborne.get((blocking_ac,)) == True:
        subtasks = [{'TaskName': 'WaitLandingZoneFree',
                     'Parameters': [zone],
                     'StartTime': st,
                     'EndTime': et,
                     'ResourceDemand': {}}]
        constraints = []
        return subtasks, constraints
    return False, []


# ============================================================
# 二、原子任务的操作符定义
# ============================================================

def Land(state, ac, zone, st=None, et=None, resource=None):
    """Land(飞机, 着陆区)：持续 60s，资源需求 阻拦索 ×1
       效果：飞机位置 = 着陆区；着陆区被占用；飞机不再在空中"""
    if state.airborne.get((ac,)) == True and \
       state.landing_zone.get((zone,), {}).get('status') == 'free':
        duration = 60
        constraints = [TemporalConstraint(st, et, duration),
                       TemporalConstraint(et, st, -duration)]
        state.airborne[(ac,)] = False
        state.position[(ac,)] = zone
        state.landing_zone[(zone,)] = {'status': 'occupied',
                                       'occupied_by': ac}
        return state, constraints, duration
    return False, [], 0


def TransferToSlot(state, ac, frm, to, st=None, et=None, resource=None):
    """TransferToSlot(飞机, From, To)：持续时间 F(From, To)
       前提：飞机位置 = From；To 空闲；路径可达(From, To)
       效果：飞机位置 = To；From 释放；To 占用"""
    if state.position.get((ac,)) == frm and \
       state.slot.get((to,), 'free') == 'free':
        duration = state.move_time.get((frm, to), 10)
        constraints = [TemporalConstraint(st, et, duration),
                       TemporalConstraint(et, st, -duration)]
        state.position[(ac,)] = to
        state.slot[(to,)] = 'occupied'
        if state.slot.get((frm,)) == 'occupied':
            state.slot[(frm,)] = 'free'
        if frm == '着陆区':
            state.landing_zone[(frm,)] = {'status': 'free',
                                          'occupied_by': None}
        return state, constraints, duration
    return False, [], 0


def WaitLandingZoneFree(state, zone, st=None, et=None, resource=None):
    """WaitLandingZoneFree(着陆区)：持续时间不定，由占用者结束时刻决定
       前提：着陆区 = 不空闲
       效果：着陆区 = 空闲"""
    if state.landing_zone.get((zone,), {}).get('status') != 'free':
        duration = state.wait_time.get((zone,), 0)
        constraints = [TemporalConstraint(st, et, duration),
                       TemporalConstraint(et, st, -duration)]
        state.landing_zone[(zone,)] = {'status': 'free',
                                       'occupied_by': None}
        return state, constraints, duration
    return False, [], 0


def OccupyElevatorSlot(state, ac, slot, st=None, et=None, resource=None):
    """OccupyElevatorSlot(飞机, 升降梯机位)：持续时间 = 落库占用时间
       前提：飞机位置 = 升降梯机位
       效果：飞机入库状态 = 已落库"""
    if state.position.get((ac,)) == slot and \
       state.slot.get((slot,)) == 'occupied':
        duration = state.occupy_time.get((ac,), 10)
        constraints = [TemporalConstraint(st, et, duration),
                       TemporalConstraint(et, st, -duration)]
        state.store_status[(ac,)] = 'unloaded'
        return state, constraints, duration
    return False, [], 0


# ============================================================
# 三、声明
# ============================================================

TIR_Pyhop.declare_methods('LargeScaleRecovery', m_large_scale_recovery)
TIR_Pyhop.declare_methods('RecoverByWaves', m_recover_by_waves)
TIR_Pyhop.declare_methods('Wave', m_wave_no_store, m_wave_with_store)
TIR_Pyhop.declare_methods('GenerateLandingArrangement', m_generate_landing_bulie)
TIR_Pyhop.declare_methods('GenerateStoreArrangement', m_generate_store_bulie)
TIR_Pyhop.declare_methods('AircraftRecovery',
                           m_aircraft_recovery_idle,
                           m_aircraft_recovery_busy)
TIR_Pyhop.declare_methods('ClearLandingZone',
                           m_clear_landing_zone_move,
                           m_clear_landing_zone_wait)

TIR_Pyhop.declare_operators(Land,
                            TransferToSlot,
                            WaitLandingZoneFree,
                            OccupyElevatorSlot)