# domain.py —— T2 起飞准备：具体飞机 + 目标机位变量
#
# 本版用于“规划器负责变量实例化”的目标形态。
# 当前 v2 规划器还不支持 Var 实例化，因此这版代码只表达需求，暂不保证可运行。
#
# 设计：
# - 飞机只保留 state.aircraft 一份，方法从状态读取，不写死具体飞机；
# - 顶层方法生成所有飞机的 TowTransfer 任务；
# - 飞机在任务里是具体实例；
# - 目标机位 to 是变量，等到原子动作前由规划器实例化；
# - 目标机位是否重复不写约束，由 TowTransfer 的前提条件检查并回溯；
# - 临时位出依赖在顶层方法里转成时间约束。

import json
import os
import random
from dataclasses import dataclass

from process_module.temporal_process import (
    TemporalConstraint,
    get_earliest_can_start_time,
)
from process_module.resource_process import get_quantity_at_time
import htn_planner.TIR_Pyhop as TIR_Pyhop


@dataclass(frozen=True)
class Var:
    """规划器待实例化的变量。"""
    name: str
    values: tuple
    kind: str


def build_slot_type(resource_list):
    """解析“机位 → 型号”。pfile 调用后放入 state。"""
    return {
        resource.resource_id: resource.attributes['type']
        for resource in resource_list
        if resource.resource_kind == '机位'
        and resource.attributes.get('role') == 'target'
    }


def build_slot_resources(resource_list):
    """解析“机位 ID → 资源对象”，供 TowTransfer 查询。"""
    return {
        resource.resource_id: resource
        for resource in resource_list
        if resource.resource_kind == '机位'
    }


def build_slot_owner(aircraft, slot_ids):
    """解析全局“停机位 → 飞机”关系，空位为 None。"""
    owner = {slot: None for slot in slot_ids}
    for ac, info in aircraft.items():
        owner[info['pos']] = ac
    return owner


def _load_rules():
    path = os.path.join(os.path.dirname(__file__), 'rules.json')
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)


RULES = _load_rules()


def _slot_value(state, slot, field):
    """读取机位的一个规则字段。"""
    if field == 'available':
        return state.slot_owner.get(slot) is None
    if field == 'order':
        return state.takeoff_slot_sequence.index(slot)

    resource = state.slot_resources.get(slot)
    if resource is None:
        return None
    return resource.attributes.get(field)


def _match(value, op, expected):
    if op == 'eq':
        return value == expected
    if op == 'ne':
        return value != expected
    if op == 'in':
        return value in expected
    if op == 'not_none':
        return value is not None
    raise ValueError('unknown rule operator: %r' % op)


def _make_rule_provider(config):
    """把 JSON 规则配置转成规划器需要的 provider。"""
    def provider(state, task, spec):
        variable = spec.get('variable')
        if variable is None:
            return ()

        values = list(variable.values)

        for item in config.get('filters', ()):
            values = [
                slot for slot in values
                if _match(
                    _slot_value(state, slot, item['field']),
                    item['op'],
                    item.get('value'),
                )
            ]

        # 后面的 sort 优先级更高，所以反向应用
        for item in reversed(config.get('sort', ())):
            values.sort(
                key=lambda slot: _slot_value(state, slot, item['field']),
                reverse=item.get('order') == 'desc',
            )

        if config.get('shuffle'):
            random.shuffle(values)

        limit = config.get('limit')
        if limit is not None:
            values = values[:limit]

        return tuple(values)

    return provider


def slot_type_match(state, task, spec):
    """兼容旧规则名：默认使用 JSON 中的 default_rule。"""
    rule_name = RULES.get('default_rule')
    config = RULES['rules'][rule_name]
    return _make_rule_provider(config)(state, task, spec)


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


def _add_exit_dependency_constraints(state, ac_times, slot_owner, st):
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
            dep_ac = slot_owner.get(dep_slot)
            if dep_ac and dep_ac in ac_times:
                dep_st, dep_et, _ = ac_times[dep_ac]
                constraints.append(TemporalConstraint(ac_st, dep_et, 0))
    return constraints


def M_TakeoffPreparation(state, takeoff_type_sequence,
                          st=None, et=None, count=0, res=None):
    """TakeoffPreparation(起飞类型顺序) → TowTransfer ×N

    飞机列表从 state.aircraft 读取，不再单独维护 aircraft_pool。
    takeoff_type_sequence 例：['A', 'A', 'B', 'B']。
    """
    aircraft_pool = [
        {
            'id': ac,
            'type': info['type'],
            'temp_slot': info['pos'],
        }
        for ac, info in state.aircraft.items()
    ]
    if not aircraft_pool:
        return False, []
    if len(aircraft_pool) != len(takeoff_type_sequence):
        return False, []

    slot_sequence = list(state.takeoff_slot_sequence)
    if len(slot_sequence) != len(takeoff_type_sequence):
        return False, []

    # 机位型号、全局停机位占用都在 pfile 中解析后放进 state
    slot_type = state.takeoff_slot_type
    slot_owner = state.slot_owner

    subtasks = []
    ac_times = {}
    slot_rule = getattr(state, 'slot_rule', RULES.get('default_rule'))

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
                    'rule': slot_rule,
                },
            ),
        })

    # 2. 把临时位出依赖和父任务时间窗口转成时态约束
    constraints = []
    constraints += _add_exit_dependency_constraints(
        state, ac_times, slot_owner, st
    )
    for ac_st, ac_et, _ in ac_times.values():
        constraints.append(TemporalConstraint(ac_et, et, 0))

    # 注意：这里不写目标位 all_different 约束。
    # 目标机位是否重复由 TowTransfer 的前提条件检查，冲突时回溯。
    return subtasks, constraints


def TowTransfer(state, ac, to, st=None, et=None, resource=None):
    """牵引转移：ac 是具体飞机，to 由规划器实例化。

    目标位不重复不靠全局约束，靠这里检查目标机位资源的数量时间轴：
    - to 已占用（时间轴数量不足）→ 返回 False，规划器回溯换候选机位；
    - to 型号不匹配 → 返回 False。
    """
    if isinstance(to, Var) or to is None:
        return False, [], 0
    if state.aircraft[ac].get('assigned'):
        return False, [], 0

    slot_res = state.slot_resources.get(to)
    if slot_res is None:
        return False, [], 0
    if slot_res.attributes.get('type') != state.aircraft[ac]['type']:
        return False, [], 0

    start = get_earliest_can_start_time(state.stn, st)
    if start == float('inf'):
        return False, [], 0
    if get_quantity_at_time(slot_res.quantity_timeline, start) < 1:
        return False, [], 0

    duration = 600
    constraints = [
        TemporalConstraint(st, et, duration),
        TemporalConstraint(et, st, -duration),
    ]

    frm = state.aircraft[ac]['pos']
    frm_res = state.slot_resources.get(frm)
    if frm_res is None:
        return False, [], 0

    # 开始时释放当前机位，占用目标机位
    frm_res.update_timeline(start, float('inf'), -1)
    slot_res.update_timeline(start, float('inf'), 1)

    state.aircraft[ac]['assigned'] = True
    state.aircraft[ac]['pos'] = to
    state.slot_owner[frm] = None
    state.slot_owner[to] = ac
    return state, constraints, duration


# ---------------------------------------------------------------------------
# 声明
# ---------------------------------------------------------------------------

TIR_Pyhop.declare_methods('TakeoffPreparation', M_TakeoffPreparation)
TIR_Pyhop.declare_operators(TowTransfer)

# 把 JSON 里声明的所有实例化规则注册给规划器
for _rule_name, _config in RULES['rules'].items():
    TIR_Pyhop.declare_instantiation_rules(
        **{_rule_name: _make_rule_provider(_config)}
    )
