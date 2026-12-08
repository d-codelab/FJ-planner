# T2 机位扫描的递归 HTN 版（type_sequence + index）

这一版把 `pending` 去掉，改成：

```text
ProcessAvailable(type_sequence, index)
```

- `type_sequence`：原始起飞类型序列，不复制；
- `index`：当前处理到第几个架次；
- 起飞成功：`index + 1`；
- 清障：`index` 不变；
- `index == len(type_sequence)`：完成。

`TakeoffPreparation` 仍然是顶层任务，负责校验输入并生成 `ProcessAvailable(type_sequence, 0)`。

---

## 1. 输入

```python
TAKEOFF_TYPE_SEQUENCE = ['B', 'B', 'B', 'B', 'A', 'A']

TAKEOFF_SLOT_SEQUENCE = ('T01', 'T02', 'T03', 'T04', 'T05', 'T06')
TAKEOFF_ORDER = {
    'T01': 1, 'T02': 2, 'T03': 3,
    'T04': 4, 'T05': 5, 'T06': 6,
}

SIDELINE_SLOT_IDS = ('P2-1', 'P2-2')

SLOT_EXIT_DEPS = {
    'P1-1': (),
    'P1-2': ('P1-1',),
    'P1-3': ('P1-2',),
    'P1-4': ('P1-3',),
    'P1-5': ('P1-4',),
    'P1-6': ('P1-5',),
    'P1-7': ('P1-6',),
    'P1-8': ('P1-7',),
}
```

目标位只有起飞顺序，不写死型号；  
型号由 `TAKEOFF_TYPE_SEQUENCE` 决定：

```python
state.takeoff_slot_type = {
    'T01': 'B', 'T02': 'B', 'T03': 'B',
    'T04': 'B', 'T05': 'A', 'T06': 'A',
}
```

---

## 2. 谓词层

```python
def p_aircraft_at(state, ac, pos):
    """含义：飞机当前在指定位置。"""
    return state.aircraft[ac]['pos'] == pos


def p_aircraft_type(state, ac, aircraft_type):
    """含义：飞机型号匹配。"""
    return state.aircraft[ac]['type'] == aircraft_type


def p_assigned(state, ac):
    """含义：飞机已经被某个架次占用。"""
    return state.aircraft[ac].get('assigned', False)


def p_prepared(state, ac):
    """含义：起飞前加油、挂弹、惯导都已完成。"""
    info = state.aircraft[ac]
    return info['fueled'] and info['armed'] and info['ins_aligned']


def p_slot_free(state, pos):
    """含义：位置当前没有飞机占用。"""
    return state.slot_owner.get(pos) is None


def p_position_exists(state, pos):
    """含义：位置是场景里登记过的位置资源。"""
    return pos in state.position_resources


def p_sideline_slot(state, slot):
    """含义：位置属于清障侧位。"""
    return slot in state.sideline_slot_ids


def p_sideline_free(state, slot):
    """含义：侧位存在且当前空闲。"""
    return p_sideline_slot(state, slot) and p_slot_free(state, slot)


def p_can_exit(state, ac):
    """含义：飞机当前所在机位的出位依赖已经满足。"""
    pos = state.aircraft[ac]['pos']
    deps = state.slot_exit_deps.get(pos, ())
    return all(p_slot_free(state, dep) for dep in deps)


def p_aircraft_needed(state, ac, type_sequence, index):
    """含义：这架飞机的型号还在剩余序列里。"""
    return state.aircraft[ac]['type'] in type_sequence[index:]


def p_aircraft_spare(state, ac, type_sequence, index):
    """含义：这架飞机的型号已经不需要，或者本来就不在任务里。"""
    return not p_aircraft_needed(state, ac, type_sequence, index)


def p_takeoff_slot(state, slot):
    """含义：目标位置是起飞准备位（role == 'target'）。"""
    resource = state.slot_resources.get(slot)
    return (
        resource is not None
        and resource.attributes.get('role') == 'target'
    )


def p_target_slot_type(state, slot, aircraft_type):
    """含义：目标起飞位在当前任务输入下对应这个型号。"""
    return state.takeoff_slot_type.get(slot) == aircraft_type


def p_target_instantiated(to):
    """含义：目标位置已经由任务生成出来。"""
    return to is not None


def p_takeoff_ready(state, ac, to, aircraft_type):
    """含义：飞机可以执行起飞转移。"""
    return (
        p_aircraft_type(state, ac, aircraft_type)
        and not p_assigned(state, ac)
        and p_can_exit(state, ac)
        and p_prepared(state, ac)
        and p_target_slot_type(state, to, aircraft_type)
    )


def p_clear_ready(state, ac, to, aircraft_type):
    """含义：飞机可以执行清障转移。"""
    return (
        p_aircraft_type(state, ac, aircraft_type)
        and p_can_exit(state, ac)
        and p_sideline_slot(state, to)
    )
```

---

## 3. 顶层方法

`TakeoffPreparation` 是用户目标；它做输入检查并生成递归任务。

```python
from process_module.temporal_process import TemporalConstraint


def M_TakeoffPreparationRecursive(state, type_sequence,
                                   st=None, et=None, count=0, res=None):
    # pre: 目标位数量足够
    if len(state.takeoff_slot_sequence) < len(type_sequence):
        return False, []

    # pre: 飞机池类型数量足够
    if not p_demand_feasible(state, type_sequence):
        return False, []

    # pre: 每个目标位的型号映射与输入一致
    for i, aircraft_type in enumerate(type_sequence):
        slot = state.takeoff_slot_sequence[i]
        if not p_target_slot_type(state, slot, aircraft_type):
            return False, []

    subtasks = [{
        'TaskName': 'ProcessAvailable',
        'Parameters': [type_sequence, 0],
        'StartTime': st,
        'EndTime': et,
        'ResourceDemand': {},
    }]

    return subtasks, []
```

`ProcessAvailable` 是内部递归任务，不是顶层任务；  
顶层任务负责校验和初始化，递归任务负责“处理一架，再处理下一架”。

---

## 4. 递归任务 ProcessAvailable

```python
from dataclasses import dataclass


@dataclass(frozen=True)
class Var:
    name: str
    values: tuple
    kind: str


def available_aircraft(state):
    """含义：当前所有可以出位的飞机。"""
    return [
        ac for ac in state.aircraft
        if p_can_exit(state, ac)
    ]


def takeoff_slot_for_type(state, task, spec):
    """含义：型号匹配的起飞目标位候选。"""
    aircraft_type = spec['args']['type']
    slots = [
        slot for slot in state.takeoff_slot_sequence
        if p_target_slot_type(state, slot, aircraft_type)
    ]
    return tuple(sorted(slots, key=lambda slot: p_takeoff_order(state, slot)))


def sideline_slot(state, task, spec):
    """含义：当前可用的清障侧位候选。"""
    return tuple(
        slot for slot in state.sideline_slot_ids
        if p_sideline_free(state, slot)
    )


def M_ProcessAvailable(state, type_sequence, index,
                       st=None, et=None, count=0, res=None):
    """每轮处理一架飞机；起飞时 index+1，清障时 index 不变。"""

    # 基例：所有架次完成
    if index >= len(type_sequence):
        return [], [
            TemporalConstraint(st, et, 0),
            TemporalConstraint(et, st, 0),
        ]

    available = available_aircraft(state)
    if not available:
        return False, []

    next_type = type_sequence[index]

    # 1. 当前架次需要的型号，是否存在 available 飞机
    needed = [
        ac for ac in available
        if p_aircraft_type(state, ac, next_type)
    ]

    if needed:
        ac = needed[0]
        next_index = index + 1
        move_st = 'takeoff_st_%s_%d' % (ac, count)
        move_et = 'takeoff_et_%s_%d' % (ac, count)

        to_var = Var(
            'to_%s_%d' % (ac, count), (), 'slot'
        )
        move_rule = 'takeoff_slot_for_type'
        move_args = {'type': next_type}
    else:
        # 2. 没有可用需求飞机，找一架“需求已满足/多余”的飞机清障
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

        to_var = Var(
            'sideline_%s_%d' % (ac, count), (), 'slot'
        )
        move_rule = 'sideline_slot'
        move_args = {}

    next_st = 'process_st_%s_%d' % (ac, count)

    subtasks = [
        {
            'TaskName': 'TowTransfer',
            'Parameters': [
                ac,
                to_var,
                state.aircraft[ac]['type'],
            ],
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

    # 递归任务必须在本次转移之后执行，
    # 下一层才能看到更新后的 slot_owner / aircraft.pos。
    constraints = [
        TemporalConstraint(next_st, move_et, 0),
        TemporalConstraint(move_st, st, 0),
        TemporalConstraint(st, move_st, 0),
    ]

    return subtasks, constraints
```

---

## 5. 统一转移操作符

```python
def TowTransfer(state, ac, to, aircraft_type=None,
                     st=None, et=None, resource=None):
    """起飞转移和清障转移共用一个操作符。"""
    if not p_target_instantiated(to):
        return False, [], 0
    if aircraft_type is None:
        aircraft_type = state.aircraft[ac]['type']

    frm = state.aircraft[ac]['pos']
    if not p_position_exists(state, frm) or not p_position_exists(state, to):
        return False, [], 0

    is_takeoff = p_takeoff_slot(state, to)

    if is_takeoff:
        if not p_takeoff_ready(state, ac, to, aircraft_type):
            return False, [], 0
    else:
        if not p_clear_ready(state, ac, to, aircraft_type):
            return False, [], 0

    frm_res = state.position_resources[frm]
    to_res = state.position_resources[to]

    start = earliest_resource_start(
        state, to_res, st, duration=float('inf')
    )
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
```

---

## 6. 任务树

### 6.1 初始

```text
TakeoffPreparation(['B','B','B','B','A','A'])
└── ProcessAvailable(['B','B','B','B','A','A'], 0)
```

### 6.2 B01 起飞

```text
ProcessAvailable(sequence, 0)
├── TowTransfer(B01, ?to(B), B)   # 候选 T01..T04
└── ProcessAvailable(sequence, 1)
```

### 6.3 B02 起飞

```text
ProcessAvailable(sequence, 1)
├── TowTransfer(B02, ?to(B), B)   # 剩余 B 目标位
└── ProcessAvailable(sequence, 2)
```

### 6.4 B04 之后

此时 `index=4`，`next_type='A'`，但 available 是 B05、B06：

```text
ProcessAvailable(sequence, 4)
├── TowTransfer(B05, ?sideline, B)  # 清障，目标侧位
└── ProcessAvailable(sequence, 4)
    ├── TowTransfer(B06, ?sideline, B)  # 清障，目标侧位
    └── ProcessAvailable(sequence, 4)
        ├── TowTransfer(A01, ?to(A), A)   # 候选 T05..T06
        └── ProcessAvailable(sequence, 5)
            ├── TowTransfer(A02, ?to(A), A)   # 剩余 A 目标位
            └── ProcessAvailable(sequence, 6)
```

`index=6` 时基例返回，不再生成子任务。

最终原子任务还是 8 个：

```text
B01 T01
B02 T02
B03 T03
B04 T04
B05 P2-1
B06 P2-2
A01 T05
A02 T06
```

---

## 7. 递归为什么能工作

`M_ProcessAvailable` 每次生成：

```text
本次 TowTransfer
下一次 ProcessAvailable
```

并约束：

```text
ProcessAvailable_next.st >= TowTransfer.et
```

所以规划器必须：

1. 先执行本次转移；
2. 再分解下一层 `ProcessAvailable`；
3. 下一层看到更新后的 `slot_owner` / `aircraft.pos`；
4. 重新计算 available。

---

## 8. 现有规划器支持吗

这个版本**基本能被当前规划器支持**，原因是：

- `ProcessAvailable` 只是普通复合任务，递归注册即可；
- `type_sequence` 和 `index` 是普通参数，不需要方法级 `Instantiation`；
- 飞机选择在方法里用确定性的 `needed[0]` / `spare[0]`，不需要额外 assignment 动作；
- `to` 是原子任务的 `Instantiation` 变量，当前规划器支持单参数实例化；
- `TowTransfer` 是普通操作符；
- `TemporalConstraint` 和偏序执行都是现有能力。

需要注意：

1. 当前规划器不支持方法级变量实例化，所以飞机选择是确定性的；  
   如果第一架候选失败，不会自动尝试下一架。
2. 递归链是串行的，因为 `ProcessAvailable_next.st >= Transfer_et`；  
   后续可以只保留实际干涉约束来并行。
3. 当前只处理 `type_sequence[index]` 的型号；  
   如果前面的型号被挡、后面的型号可用，本版会先走清障分支。
4. 侧位只检查空闲，没有检查是否再次挡路。
5. 需要把 `ProcessAvailable` 注册为方法，把 `TowTransfer` 注册为操作符。

---

## 9. 和 while 版的区别

while 版：

```text
M_TakeoffPreparationScan
├── 循环 8 次
├── 用 sim_pos/sim_owner 模拟移动
└── 一次性生成 8 个任务
```

递归版：

```text
TakeoffPreparation
└── ProcessAvailable
    ├── TowTransfer
    └── ProcessAvailable
        ├── TowTransfer
        └── ProcessAvailable
            ...
```

递归版更接近 HTN：

- 顶层任务做输入检查；
- 递归任务逐层分解；
- 每层根据当前 state 选择起飞或清障；
- 时态约束按层生成；
- 不再维护 `pending` 副本。
