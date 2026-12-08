# scenario.py 详细说明

本文说明 `scenario.py` 定义了什么、每个 state 字段的含义，以及哪些内容属于场景、哪些属于任务输入。

## 1. 场景 vs 任务输入

| 内容 | 放在哪里 | 说明 |
|---|---|---|
| 飞机型号、供电需求 | `scenario.py` | 场景固定 |
| 保障位/临时位/目标位/升降梯/弹射器/着陆区 | `scenario.py` | 场景固定 |
| 充电桩、加油口、覆盖关系 | `scenario.py` | 场景固定 |
| 牵引车池 | `scenario.py` | 场景固定 |
| 起飞位顺序 | `scenario.py` | 位置本身只有顺序，不绑定机型 |
| 飞机初始位置 | `scenario.py` | 不同任务从不同初始位置开始 |
| T1 波次、降落时间、是否入库 | `task_input.py` | 任务输入 |
| T2 起飞类型顺序 | `task_input.py` | 任务输入；目标位对应机型由它决定 |
| T3 波次、保障开始、起飞/降落时间 | `task_input.py` | 任务输入 |

T2 的目标位**不在场景里写死型号**。场景只给：

```python
TAKEOFF_SLOT_SEQUENCE = ('T01', 'T02', 'T03', 'T04', 'T05', 'T06')
TAKEOFF_ORDER = {
    'T01': 1, 'T02': 2, 'T03': 3,
    'T04': 4, 'T05': 5, 'T06': 6,
}
```

`pfile.py` 根据任务输入：

```python
T2_TAKEOFF_ORDER = ['B', 'B']
```

生成：

```python
state.takeoff_slot_type = {
    'T01': 'B', 'T02': 'B', 'T03': 'B',
    'T04': 'B', 'T05': 'A', 'T06': 'A',
}
```

输入是 `['B','B','B','B','A','A']`，映射自动变成 `T01..T04 -> B, T05..T06 -> A`。

## 2. state.aircraft

`scenario.build_state()` 会构造固定场景部分：

```python
state.aircraft = {
    'A01': {
        'type': 'A',
        'power': '270V',
        'pos': 'S1',
        'inbound': False,
        'landing_time': None,
        'takeoff_time': None,
        'target_slot': None,
        'assigned': False,
        'powered': False,
        'fueled': False,
        'armed': False,
        'ins_aligned': False,
        'charge_pile': None,
    },
}
```

| 字段 | 含义 | T1 | T2 | T3 |
|---|---|---|---|---|
| `type` | 飞机型号 | 用 | 用 | 用 |
| `power` | 供电需求 | 不用 | 不用 | 用 |
| `pos` | 当前所在位置 | 用 | 用 | 用 |
| `inbound` | 是否入库 | 用 | 不用 | 不用 |
| `landing_time` | 降落时间 | 用 | 不用 | 用（任务输入另给） |
| `takeoff_time` | 起飞时间 | 不用 | 不用 | 用（任务输入另给） |
| `target_slot` | 目标机位/升降梯 | 用 | 用 | 不用 |
| `assigned` | 是否已被架次选中 | 不用 | 用 | 不用 |
| `powered` | 是否通电 | 不用 | 不用 | 用 |
| `fueled` | 是否加油完成 | 不用 | 初始为 True | 用 |
| `armed` | 是否挂弹完成 | 不用 | 初始为 True | 用 |
| `ins_aligned` | 惯导是否完成 | 不用 | 初始为 True | 用 |
| `charge_pile` | 当前持有的充电桩 | 不用 | 不用 | 用 |

T1 的 `inbound/landing_time` 在 `pfile.py` 里从 `T1_WAVES` 写回 `state.aircraft`。

## 3. 位置资源

位置资源统一是 `ResourceModel`，`resource_kind` 和 `attributes.role` 决定用途。

### 3.1 保障位 support

```python
SUPPORT_SLOT_SPECS = {
    'S1': {
        'one_stop': True,
        'type_compatible': ('A', 'B'),
        'charge_piles': ('CHG_1', 'CHG_2'),
        'fuel_ports': ('FUEL_1', 'FUEL_2'),
        'depth': 1,
    },
}
```

| 字段 | 含义 |
|---|---|
| `one_stop` | 是否一站式保障位 |
| `type_compatible` | 可保障机型 |
| `charge_piles` | 本机位可接的充电桩 |
| `fuel_ports` | 本机位可接的加油口 |
| `depth` | 深度，T3 排序用 |

### 3.2 临时位 temp

```python
P1-1..P1-8: {'role': 'temp', 'depth': ...}
```

| 字段 | 含义 |
|---|---|
| `role` | `temp` |
| `depth` | 临时位排序 |

T1/T3 的 `SelfTransfer` 目标、T2 初始停放位置都用临时位。

### 3.3 目标起飞位 target

场景只定义：

```python
TAKEOFF_SLOT_SEQUENCE = ('T01', 'T02', 'T03', 'T04', 'T05', 'T06')
TAKEOFF_ORDER = {
    'T01': 1, 'T02': 2, 'T03': 3,
    'T04': 4, 'T05': 5, 'T06': 6,
}
```

资源属性只有：

```python
{'role': 'target', 'depth': 1}
```

**不写死机型**。具体 T01 是 A 还是 B，由 `task_input.T2_TAKEOFF_ORDER` 决定，`pfile.py` 生成 `state.takeoff_slot_type`。

### 3.4 升降梯 elevator

```python
ELEV_1, ELEV_2: {'role': 'elevator'}
```

T1 牵引目标。

### 3.5 着陆区 landing

```python
LAND_1: {'role': 'landing'}
```

T1/T3 降落使用。

### 3.6 弹射器 catapult

```python
CAT_1, CAT_2: {'role': 'catapult'}
```

T3 起飞使用。

## 4. 服务资源

### 4.1 充电桩

```python
CHG_1: {
    'power_capability': ('270V', '115V'),
    'covered_slots': ('S1', 'S2'),
}
```

| 字段 | 含义 |
|---|---|
| `power_capability` | 能提供的供电类型 |
| `covered_slots` | 覆盖哪些机位 |
| 容量 | 当前为 1，一根线 |

### 4.2 加油口

```python
FUEL_1: {'covered_slots': ('S1', 'S2')}
```

油同质，只看覆盖关系；容量 1。

### 4.3 牵引车与机库

```python
TUG_POOL: 容量 2
HANGAR: 容量 20
```

牵引车是池化资源，不区分个体。

## 5. 位置索引

`build_state` 构造：

| 索引 | 内容 |
|---|---|
| `state.Resource_List` | 所有资源对象 |
| `state.slot_resources` | 只放 `resource_kind == '机位'` |
| `state.position_resources` | 机位 + 升降梯 + 着陆区 + 弹射器 |
| `state.slot_owner` | 位置 ID -> 飞机 ID 或 None |
| `state.slot_depth` | 机位 ID -> 深度 |
| `state.slot_ids` | 所有机位 ID |
| `state.temp_slot_ids` | 临时位 ID |
| `state.elevator_ids` | 升降梯 ID |
| `state.catapult_ids` | 弹射器 ID |
| `state.landing_area_ids` | 着陆区 ID |
| `state.charge_pile_resources` | 充电桩 ID -> 资源对象 |
| `state.fuel_port_resources` | 加油口 ID -> 资源对象 |

## 6. 其他 state 字段

| 字段 | 含义 |
|---|---|
| `state.takeoff_slot_sequence` | 目标位顺序 |
| `state.takeoff_order` | 目标位 -> 起飞顺序号 |
| `state.takeoff_slot_type` | 目标位 -> 机型；由任务输入生成，不在 scenario 写死 |
| `state.temp_slot_exit_deps` | T2 临时位出位依赖 |
| `state.slot_entry_deps` | T1 入位依赖（当前为空） |
| `state.slot_exit_deps` | T1 出位依赖（当前为空） |
| `state.slot_mutex_pairs` | T1 互斥机位对（当前为空） |
| `state.slot_neighbors` | T3 展翼邻位关系 |
| `state.wing_spread_table` | T3 展翼约束表 |

## 7. 初始占用

任务相关的初始位置不在这里设置，而由 `state_input.apply_task_state(...)` 写入。`state_input.py` 的 `TASK_STATE_INPUT` 定义每个任务的：

- `initial_positions`：飞机初始位置；
- `aircraft_flags`：T2 初始 `fueled/armed/ins_aligned` 等。

应用时会：

- 设置每架飞机的 `pos`；
- 设置 `slot_owner`；
- 把被占用位置的资源时间轴从 0 开始置为 0。

例如 T3：

```text
A01 -> S1
B01 -> S2
A02 -> S3
B02 -> P1-1
B03 -> P1-2
B04 -> P1-3
B05 -> P1-4
B06 -> P1-5
```

T1 所有飞机初始在 `AIR`；T2 的 8 架飞机按 `B01..B06 -> P1-1..P1-6, A01/A02 -> P1-7/P1-8` 停放。

## 8. 资源选择与时间安排

资源实例由 `Instantiation` 选择；具体时间由算子根据资源时间轴安排：

```python
earliest_resource_start(state, resource, st, duration)
```

Provider 还会按最早可用时间排序，例如 A01 占用 CHG_1 时，A02 会优先选 CHG_2。
