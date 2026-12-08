from process_module.temporal_process import TemporalConstraint
import htn_planner.TIR_Pyhop as GSTIR_Pyhop


def M_大规模回收(state, waves, st=None, et=None, count=0, res=None):
    """大规模回收(波次集合) → 波次回收 ×N"""
    subtasks = []
    constraints = []
    prev_et = None

    for i, wave in enumerate(waves):
        w_st = 'wave%d_st_%d' % (i, count)
        w_et = 'wave%d_et_%d' % (i, count)

        subtasks.append({
            'TaskName': '波次回收',
            'Parameters': [wave],
            'StartTime': w_st,
            'EndTime': w_et,
            'ResourceDemand': {}
        })

        if i == 0:
            constraints.append(TemporalConstraint(w_st, st, 0))
            constraints.append(TemporalConstraint(st, w_st, 0))
        else:
            constraints.append(TemporalConstraint(w_st, prev_et, 0))

        prev_et = w_et

    constraints.append(TemporalConstraint(prev_et, et, 0))
    constraints.append(TemporalConstraint(et, prev_et, 0))
    return subtasks, constraints


def M_波次回收(state, wave, st=None, et=None, count=0, res=None):
    """波次回收(波次) → 着陆布列；有入库任务时再生成入库布列"""
    wave_id = wave['wave_id']

    if not wave['has_inbound']:
        subtasks = [{
            'TaskName': '着陆布列',
            'Parameters': [wave],
            'StartTime': st,
            'EndTime': et,
            'ResourceDemand': {}
        }]
        return subtasks, []

    land_et = 'wave_land_et_%s_%d' % (wave_id, count)
    store_st = 'wave_store_st_%s_%d' % (wave_id, count)

    subtasks = [
        {
            'TaskName': '着陆布列',
            'Parameters': [wave],
            'StartTime': st,
            'EndTime': land_et,
            'ResourceDemand': {}
        },
        {
            'TaskName': '入库布列',
            'Parameters': [wave],
            'StartTime': store_st,
            'EndTime': et,
            'ResourceDemand': {}
        }
    ]

    # 着陆结束后再开始入库布列
    constraints = [TemporalConstraint(store_st, land_et, 0)]
    return subtasks, constraints


def M_着陆布列(state, wave, st=None, et=None, count=0, res=None):
    wave_id = wave['wave_id']
    aircrafts = wave['aircraft']

    subtasks = []
    constraints = []
    last_et = None

    for i, ac in enumerate(aircrafts):
        ac_st = 'ac_rec%d_st_%s_%d' % (i, wave_id, count)
        ac_et = 'ac_rec%d_et_%s_%d' % (i, wave_id, count)

        subtasks.append({
            'TaskName': '飞机回收',
            'Parameters': [ac],
            'StartTime': ac_st,
            'EndTime': ac_et,
            'ResourceDemand': {}
        })

        # landing_time 是最早开始时间，不是固定时刻；
        # 实际开始时间由资源层在着陆区时间轴上选择。
        landing_time = state.aircraft[ac]['landing_time']
        constraints.append(TemporalConstraint(ac_st, 'RT', -landing_time))

        if i == 0:
            constraints.append(TemporalConstraint(ac_st, st, 0))

        last_et = ac_et

    constraints.append(TemporalConstraint(last_et, et, 0))
    constraints.append(TemporalConstraint(et, last_et, 0))
    return subtasks, constraints


def M_飞机回收(state, ac, st=None, et=None, count=0, res=None):
    """飞机回收(飞机) → 降落 → 自行转移"""

    land_st = st
    land_et = 'land_et_%s_%d' % (ac, count)
    transfer_st = 'transfer_st_%s_%d' % (ac, count)
    transfer_et = et

    subtasks = [
        {
            'TaskName': '降落',
            'Parameters': [ac],
            'StartTime': land_st,
            'EndTime': land_et,
            'ResourceDemand': {'着陆区': 1}
        },
        {
            'TaskName': '自行转移',
            # to 由资源层选位后绑定到 Parameters[1]
            'Parameters': [ac, None],
            'StartTime': transfer_st,
            'EndTime': transfer_et,
            'ResourceDemand': {'机位': {'quantity': 1, 'mode': 'select'}},
            'ResourceBinding': {'机位': 1},
            'Duration': 180,
            # 转移开始就占住临时机位，避免转移过程中被其他飞机选走；释放由下一次转移负责
            'ResourceEvents': (
                {'op': 'hold', 'kind': '机位', 'use_selected': True, 'time': 'StartTime'},
            )
        }
    ]
    constraints = [TemporalConstraint(transfer_st, land_et, 0)]

    return subtasks, constraints


def M_入库布列(state, wave, st=None, et=None, count=0, res=None):
    """入库布列(波次) → 牵引转移 → 入库 ×N，按降落逆序"""
    inbound = [
        ac for ac in wave['aircraft']
        if state.aircraft[ac]['inbound']
    ]

    subtasks = []
    constraints = []
    prev_et = None

    for i, ac in enumerate(inbound):
        tow_st = 'tow_st_%d_%s_%d' % (i, ac, count)
        tow_et = 'tow_et_%d_%s_%d' % (i, ac, count)
        enter_st = 'enter_st_%d_%s_%d' % (i, ac, count)
        enter_et = 'enter_et_%d_%s_%d' % (i, ac, count)
        frm = state.aircraft[ac]['target_slot']

        subtasks.append({
            'TaskName': '牵引转移',
            # from = 临时位；to（升降梯实例）由资源层选择后绑定到 Parameters[2]
            'Parameters': [ac, frm, None],
            'StartTime': tow_st,
            'EndTime': tow_et,
            'ResourceDemand': {
                '牵引车': 1,
                # 升降梯只选位，不按 600 秒占用；占用由下面的 hold 从开始时刻负责
                '升降梯': {'quantity': 1, 'mode': 'select'},
            },
            'ResourceBinding': {'升降梯': 2},
            'Duration': 600,
            # 开始牵引时释放临时位，并占住选中的升降梯，直到入库结束
            'ResourceEvents': (
                {'op': 'release', 'kind': '机位', 'id': frm, 'time': 'StartTime'},
                {'op': 'hold', 'kind': '升降梯', 'use_selected': True, 'time': 'StartTime'},
            )
        })
        subtasks.append({
            'TaskName': '入库',
            'Parameters': [ac],
            'StartTime': enter_st,
            'EndTime': enter_et,
            'ResourceDemand': {},
            'Duration': 60,
            # 入库结束释放牵引时选中的升降梯；ID 从算子前状态解析，不进入动作参数
            'ResourceEvents': (
                {'op': 'release', 'kind': '升降梯',
                 'id_from': ('aircraft', ac, 'target_slot'), 'time': 'EndTime'},
            )
        })

        # 牵引结束后再入库
        constraints.append(TemporalConstraint(enter_st, tow_et, 0))

        if i == 0:
            # 第一架入库不早于入库布列开始
            constraints.append(TemporalConstraint(tow_st, st, 0))
        else:
            # 上一架入库结束不晚于下一架牵引开始
            constraints.append(TemporalConstraint(tow_st, prev_et, 0))

        prev_et = enter_et

    # 最后一架入库结束 = 入库布列结束
    constraints.append(TemporalConstraint(prev_et, et, 0))
    constraints.append(TemporalConstraint(et, prev_et, 0))
    return subtasks, constraints


# ---------------------------------------------------------------------------
# 原子操作符
# ---------------------------------------------------------------------------

def 降落(state, ac, st=None, et=None, resource=None):
    """降落：60 秒；占着陆区；飞机到着陆区。"""

    duration = 60
    constraints = [
        TemporalConstraint(st, et, duration),
        TemporalConstraint(et, st, -duration)
    ]
    state.aircraft[ac]['pos'] = '着陆区'
    return state, constraints, duration

# TODO：result结果打印from和to，当前只打印了to，因为from都是着陆区，如('自行转移', 'A02', 'P1-2', 260, 440)
def 自行转移(state, ac, to, st=None, et=None, resource=None):
    """自行转移：从着陆区移动到资源层分配的临时机位。"""
    frm = state.aircraft[ac]['pos']

    if to is None or frm != '着陆区':
        return False, [], 0

    duration = 180
    constraints = [
        TemporalConstraint(st, et, duration),
        TemporalConstraint(et, st, -duration)
    ]

    # 机位可用性由资源时间轴维护，state 只记录飞机当前位置
    state.aircraft[ac]['pos'] = to
    state.aircraft[ac]['target_slot'] = to
    return state, constraints, duration


def 牵引转移(state, ac, frm, to, st=None, et=None, resource=None):
    """牵引转移：从临时机位牵引到升降梯位。"""
    if to is None or state.aircraft[ac]['pos'] != frm:
        return False, [], 0

    duration = 600
    constraints = [
        TemporalConstraint(st, et, duration),
        TemporalConstraint(et, st, -duration)
    ]

    # 临时位释放由 ResourceEvents 在动作开始时完成，这里只更新飞机位置
    state.aircraft[ac]['pos'] = to
    state.aircraft[ac]['target_slot'] = to
    return state, constraints, duration


def 入库(state, ac, st=None, et=None, resource=None):
    """入库：位置改为 HANGAR；升降梯由 ResourceEvents 释放。"""

    if state.aircraft[ac]['pos'] not in getattr(state, 'elevator_ids', ()):
        return False, [], 0

    # 入库实际需要 60 秒，完成后才释放升降梯
    duration = 60
    constraints = [
        TemporalConstraint(st, et, duration),
        TemporalConstraint(et, st, -duration)
    ]

    state.aircraft[ac]['pos'] = 'HANGAR'
    state.aircraft[ac]['target_slot'] = None
    state.aircraft[ac]['hangar_status'] = 'landed'
    return state, constraints, duration


# ---------------------------------------------------------------------------
# 声明
# ---------------------------------------------------------------------------

GSTIR_Pyhop.declare_methods('LargeScaleRecovery', M_大规模回收)
GSTIR_Pyhop.declare_methods('大规模回收', M_大规模回收)
GSTIR_Pyhop.declare_methods('波次回收', M_波次回收)
GSTIR_Pyhop.declare_methods('着陆布列', M_着陆布列)
GSTIR_Pyhop.declare_methods('飞机回收', M_飞机回收)
GSTIR_Pyhop.declare_methods('入库布列', M_入库布列)

GSTIR_Pyhop.declare_operators(降落, 自行转移, 牵引转移, 入库)
