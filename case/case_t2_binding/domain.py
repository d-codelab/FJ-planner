# domain.py —— T2 起飞准备：具体飞机 + 目标机位变量
#
# 本版用于“规划器负责变量实例化”的目标形态。
# 当前 v2 规划器还不支持 Var 实例化，因此这版代码只表达需求，暂不保证可运行。
#
# 设计：
# - 飞机列表放在 state.aircraft_pool 中，方法从状态读取，不写死具体飞机；
# - 顶层方法生成所有飞机的 TowTransfer 任务；
# - 飞机在任务里是具体实例；
# - 目标机位 to 是变量，等到原子动作前由规划器实例化；
# - 目标机位是否重复不写约束，由 TowTransfer 的前提条件检查并回溯；
# - 临时位出依赖在顶层方法里转成时间约束。

from dataclasses import dataclass

from process_module.temporal_process import TemporalConstraint
import htn_planner.TIR_Pyhop as TIR_Pyhop


@dataclass(frozen=True)
class Var:
    """规划器待实例化的变量。"""
    name: str
    values: tuple
    kind: str


def _allowed_slots(ac_type, slot_sequence, slot_type):
    """按飞机型号筛选目标机位候选值。"""
    return tuple(
        slot for slot in slot_sequence
        if slot_type[slot] == ac_type
    )


def _make_slot_var(ac, ac_type, slot_sequence, slot_type):
    """为某架飞机创建目标机位变量；没有候选时返回 None。"""
    values = _allowed_slots(ac_type, slot_sequence, slot_type)
    if not values:
        return None
    return Var(
        name='to_%s' % ac,
        values=values,
        kind='slot',
    )


def _timepoints(ac, count):
    """生成某架飞机转移任务的开始/结束时间点。"""
    return (
        'tow_st_%s_%d' % (ac, count),
        'tow_et_%s_%d' % (ac, count),
    )


def _add_exit_dependency_constraints(state, ac_times, temp_slot_owner, st):
    """把临时位出依赖转成任务开始时间约束。

    - 没有依赖的飞机可以同刻开始；
    - 有依赖的飞机必须等依赖机位的飞机结束。
    """
    constraints = []
    for ac, (ac_st, ac_et, temp_slot) in ac_times.items():
        deps = state.temp_slot_exit_deps.get(temp_slot, ())
        if not deps:
            constraints.append(TemporalConstraint(ac_st, st, 0))
            continue

        for dep_slot in deps:
            dep_ac = temp_slot_owner.get(dep_slot)
            if dep_ac and dep_ac in ac_times:
                dep_st, dep_et, _ = ac_times[dep_ac]
                constraints.append(TemporalConstraint(ac_st, dep_et, 0))
    return constraints


def M_TakeoffPreparation(state, takeoff_type_sequence,
                          st=None, et=None, count=0, res=None):
    """TakeoffPreparation(起飞类型顺序) → TowTransfer ×N

    飞机列表从 state.aircraft_pool 读取，不再作为任务参数传入。
    takeoff_type_sequence 例：['A', 'A', 'B', 'B']。
    """
    aircraft_pool = getattr(state, 'aircraft_pool', ())
    if not aircraft_pool:
        return False, []
    if len(aircraft_pool) != len(takeoff_type_sequence):
        return False, []

    slot_sequence = list(state.takeoff_slot_sequence)
    if len(slot_sequence) != len(takeoff_type_sequence):
        return False, []

    slot_type = dict(zip(slot_sequence, takeoff_type_sequence))
    temp_slot_owner = {
        item['temp_slot']: item['id']
        for item in aircraft_pool
    }

    subtasks = []
    ac_times = {}

    # 1. 为每架具体飞机生成一个转移任务
    for item in aircraft_pool:
        ac = item['id']
        ac_type = item['type']
        temp_slot = item['temp_slot']

        to_var = _make_slot_var(ac, ac_type, slot_sequence, slot_type)
        if to_var is None:
            return False, []

        ac_st, ac_et = _timepoints(ac, count)
        ac_times[ac] = (ac_st, ac_et, temp_slot)
        subtasks.append({
            'TaskName': 'TowTransfer',
            'Parameters': [ac, to_var],
            'StartTime': ac_st,
            'EndTime': ac_et,
            'ResourceDemand': {'Tug': 1},
            # 告诉规划器：Parameters[1] 是待实例化的 slot 变量
            'Instantiation': (
                {
                    'param_index': 1,
                    'variable': to_var,
                    'kind': 'slot',
                    'rule': 'slot_type_match',
                },
            ),
        })

    # 2. 把临时位出依赖和父任务时间窗口转成时态约束
    constraints = []
    constraints += _add_exit_dependency_constraints(
        state, ac_times, temp_slot_owner, st
    )
    for ac_st, ac_et, _ in ac_times.values():
        constraints.append(TemporalConstraint(ac_et, et, 0))

    # 注意：这里不写目标位 all_different 约束。
    # 目标机位是否重复由 TowTransfer 的前提条件检查，冲突时回溯。
    return subtasks, constraints


def TowTransfer(state, ac, to, st=None, et=None, resource=None):
    """牵引转移：ac 是具体飞机，to 由规划器实例化。

    目标位不重复不靠全局约束，靠这里检查 state.takeoff_slots：
    - to 已被占用 → 返回 False，规划器回溯尝试下一个候选机位；
    - to 型号不匹配 → 返回 False。
    """
    if isinstance(to, Var) or to is None:
        return False, [], 0
    if state.aircraft[ac].get('assigned'):
        return False, [], 0
    if to not in state.takeoff_slots:
        return False, [], 0
    if state.takeoff_slots[to] is not None:
        return False, [], 0
    if state.takeoff_slot_types.get(to) != state.aircraft[ac]['type']:
        return False, [], 0

    duration = 600
    constraints = [
        TemporalConstraint(st, et, duration),
        TemporalConstraint(et, st, -duration),
    ]

    state.aircraft[ac]['assigned'] = True
    state.aircraft[ac]['pos'] = to
    state.takeoff_slots[to] = ac
    return state, constraints, duration


# ---------------------------------------------------------------------------
# 声明
# ---------------------------------------------------------------------------

TIR_Pyhop.declare_methods('TakeoffPreparation', M_TakeoffPreparation)
TIR_Pyhop.declare_operators(TowTransfer)
