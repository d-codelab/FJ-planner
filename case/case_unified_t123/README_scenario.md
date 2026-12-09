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
| T1 波次、降落时间、是否入库 | `inputs/t1.py` | 任务输入 |
| T2 起飞类型顺序 | `inputs/t2.py` | 任务输入；目标位对应机型由它决定 |
| T3 波次、保障开始、起飞/降落时间 | `inputs/t3.py` | 任务输入 |

T2 的目标位**不在场景里写死型号**。场景只给：

```python
TAKEOFF_SLOT_SEQUENCE = ('T01', 'T02')
TAKEOFF_ORDER = {'T01': 1, 'T02': 2}
```

`pfile.py` 根据任务输入：

```python
T2_TAKEOFF_ORDER = ['B', 'B']
```

生成：

```python
state.takeoff_slot_type = {
    'T01': 'B',
    'T02': 'B',
}
```

如果输入改成 `['A', 'B']`，映射自动变成 `T01 -> A, T02 -> B`。

## 2. state.aircraft

`scenario.build_state(task_type)` 会构造：

```python
state.aircraft = {
    'A01': {
        'type': 'A',
        'power': '270V',
        'pos': 'P1-3',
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
    'P1-3': {
        'one_stop': True,
        'type_compatible': ('A', 'B'),
        'charge_piles': ('CHG_6_270', 'CHG_6_115'),
        'fuel_ports': ('OIL_6',),
        'depth': 3,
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
P1-1..P1-6: {'role': 'temp', 'depth': ...}
```

| 字段 | 含义 |
|---|---|
| `role` | `temp` |
| `depth` | 临时位排序 |

T1/T3 的 `SelfTransfer` 目标、T2 初始停放位置都用临时位。

### 3.3 目标起飞位 target

场景只定义：

```python
TAKEOFF_SLOT_SEQUENCE = ('T01', 'T02')
TAKEOFF_ORDER = {'T01': 1, 'T02': 2}
```

资源属性只有：

```python
{'role': 'target', 'depth': 1}
```

**不写死机型**。具体 T01 是 A 还是 B，由 `inputs/t2.py` 的 `TAKEOFF_ORDER` 决定，`pfile.py` 生成 `state.takeoff_slot_type`。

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

### 4.1 充电口

充电口按电压拆成独立实例，容量取电缆根数：

```python
CHG_6_270: {'power_kind': '270V', 'cable_count': 4, 'covered_slots': (...)}
CHG_6_115: {'power_kind': '115V', 'cable_count': 2, 'covered_slots': (...)}
```

| 字段 | 含义 |
|---|---|
| `power_kind` | 该实例的电压 |
| `cable_count` | 物理电缆根数，即该实例容量 |
| `covered_slots` | 覆盖哪些工位 |

同一物理口下的 270V/115V 实例共用一份供电额度，并额外有一把 115V 互斥锁。
详见 [`rules/README.md`](rules/README.md) 第 7 节。

### 4.2 加油口

```python
OIL_1: {'covered_slots': ('P3-1', 'P3-2')}
```

油同质，只看覆盖关系；容量 1。

### 4.3 牵引设备与缓冲库

```python
TUG_BAR: 容量 9
TUG_BARLESS: 容量 3
HANGAR: 容量 20
```

牵引设备是池化资源，不区分个体。

## 5. 位置索引

`build_state` 构造：

| 索引 | 内容 |
|---|---|
| `state.Resource_List` | 所有资源对象 |
| `state.slot_resources` | 工位 + 目标位 |
| `state.position_resources` | 工位 + 目标位 + 升降通道 + 回收区 + 发车位 + 转场位 |
| `state.slot_owner` | 位置 ID -> 飞机 ID 或 None |
| `state.slot_depth` | 工位 ID -> 深度 |
| `state.slot_ids` | 所有工位/目标位 ID |
| `state.active_slot_ids` | 本任务参与规划的工位 |
| `state.temp_slot_ids` | 可兼任中转位的工位 |
| `state.one_stop_slot_ids` | 一站式保障位 |
| `state.elevator_ids` | 升降通道 ID |
| `state.catapult_ids` | 发车位 ID |
| `state.landing_area_ids` | 回收区 ID |
| `state.transfer_slot_ids` | 转场位 ID |
| `state.charge_pile_resources` | 充电实例 ID -> 资源对象 |
| `state.charge_lock_resources` | 物理充电口 ID -> 115V 互斥锁 |
| `state.path_service` | 路径层服务（当前为 FixedPathService） |
| `state.path_reservations` | 路段 ID -> 已提交的路径预留 |
| `state.layout_version` | 路径层布局版本 |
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
| `state.sorties` | T2 架次表，pfile 根据起飞顺序初始化 |

## 7. 初始占用

`build_state` 最后会根据 `INITIAL_POSITIONS[task_type]`：

- 设置每架飞机的 `pos`；
- 设置 `slot_owner`；
- 把被占用位置的资源时间轴从 0 开始置为 0。

例如 T3：

```text
A01 -> P1-5
B01 -> P1-3
A02 -> P1-7
A03 -> P1-4
A04 -> P1-8
```

T3 里 115V 单元（`B01`、`A03`）必须停在有 115V 供电的工位上。区域 1 中
只有 `P1-3`、`P1-4`（`CHG_6_115`）和 `P1-9`、`P1-10`（`CHG_8_115`）支持 115V，
若把 115V 单元放到纯 270V 的工位上，规划会因找不到充电口而超时。

T1 所有飞机初始在 `AIR`；T2 在临时位。

## 8. 资源选择与时间安排

资源实例由 `Instantiation` 选择；具体时间由算子根据资源时间轴安排：

```python
earliest_resource_start(state, resource, st, duration)
```

Provider 还会按最早可用时间排序，例如 A01 占用 CHG_7 时，A02 会优先选其他充电实例。

## 9. 按《资源描述 1.0》重构后的配置

场景已从简化版本切换为文档定义的规模，配置内容如下。

### 9.1 工位（18 个，容量均为 1）

| 分区 | 工位 |
|---|---|
| 区域 1 | `P1-1` … `P1-12` |
| 区域 2 | `P2-1` … `P2-3` |
| 区域 3 | `P3-1` … `P3-3` |

每个工位带这些属性：

| 字段 | 含义 |
|---|---|
| `one_stop` | 是否一站式保障位；**只有 `P1-1`～`P1-4` 为 `True`** |
| `services` | 保障能力，取 `fuel` / `load` / `power_270` / `power_115` / `align` |
| `fuel_ports` | 可接入的能源接口 A |
| `charge_piles` | 可接入的能源接口 B（按电压拆分的实例） |
| `depth` | 排序深度 |
| `zone` | 所属分区 |
| `is_temp` | 是否兼任中转位 |

起飞准备区的 `T1`、`T2`、`T3` 三个机位**不配置**。

### 9.2 能源接口

| 类型 | 实例 | 说明 |
|---|---|---|
| 能源接口 A | `OIL_1` … `OIL_9` | 每个容量 1，按 `covered_slots` 供给 |
| 能源接口 B | 12 个实例 | 8 个物理口按电压拆分，容量 = 电缆根数 |

能源接口 B 的拆分方式：`CHG_1_270` / `CHG_1_115` / `CHG_2` / `CHG_3` / `CHG_4_270` /
`CHG_4_115` / `CHG_5` / `CHG_6_270` / `CHG_6_115` / `CHG_7` / `CHG_8_270` / `CHG_8_115`。
合计 270V 20 根、115V 5 根，与文档一致。

**额度共享**：文档要求「一根 115V 电缆占两份 270V 额度」，已通过
`rules/service_resource.json` 的 `physical_ports` 接入：把按电压拆分的实例归回
同一个物理口，同组成员共用一份额度。例如 `CHG_P6` 的额度是
4 根 270V × 1 + 2 根 115V × 2 = 8。详见 [`rules/README.md`](rules/README.md) 第 7 节。

**电压互斥**：同一物理口下还有一把 115V 互斥锁。270V 占用时锁减 1，
115V 必须等锁满容量才能接入。锁资源由 `scenario.py` 创建，规则在
`rules/service_resource.json` 的 `voltage_exclusion`。

### 9.3 其他资源

| 类型 | 实例 | 容量 |
|---|---|---|
| 发车位 | `C1`、`C2`、`C3` | 各 1 |
| 回收区 | `LAND_1` | 1 |
| 升降通道 | `ELEV_1`、`ELEV_2` | 各 1 |
| 牵引设备 | `TUG_BAR`（9）、`TUG_BARLESS`（3） | 按类型池化 |
| 缓冲库 | `HANGAR` | 20 |

### 9.4 相邻关系

| 分区 | 相邻对 |
|---|---|
| 区域 1 | `P1-1`↔`P1-2`、`P1-2`↔`P1-3`、`P1-3`↔`P1-4` |
| 区域 2 | `P2-1`↔`P2-2`、`P2-2`↔`P2-3` |
| 区域 3 | `P3-1`↔`P3-2`、`P3-2`↔`P3-3` |

### 9.5 本任务可用工位（`ACTIVE_SLOT_IDS`）

规则尚未补齐，18 个工位全部参与候选会让偏序搜索空间爆炸，因此按任务限定
参与规划的工位。**这只影响搜索范围，不改变资源定义**：所有工位仍在
`Resource_List` 里，容量、覆盖关系、相邻关系按文档保留。

| 任务 | 可用工位 | 状态 |
|---|---|---|
| T3 | `P1-1` … `P1-12` | 跑通，Makespan 7240 |
| T2 | `P1-1` … `P1-8` | 跑通，Makespan 1200 |
| T1 | `P1-1` … `P1-8` | 跑通，Makespan 1800 |

规则补齐后可放开为全量 `SLOT_IDS_ALL`。

### 9.6 T1 运行结果

T1 当前可运行：4 架单元降落，转到工位，再经升降通道入库。
此前超时的一个原因是 `ResourceDemand` 使用了不存在的资源种类（`牵引车`），
而实际牵引资源种类是 `牵引设备`；修正后 T1 通过。

### 9.7 规则预留

进/出依赖、区域互斥、发车位、转场位、回收区、充电额度等规则已通过
`rules/*.json` 接入；展翼判定表仍保留，待规则文档补齐后启用。
