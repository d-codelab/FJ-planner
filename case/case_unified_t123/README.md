# case_unified_t123 —— T1/T2/T3 统一 case

这个 case 把三个任务放在同一个 `domain.py` 里：

- **T1 大规模回收**：`LargeScaleRecovery`
- **T2 起飞准备**：`TakeoffPreparation`
- **T3 波次轮转**：`WaveRotation`

通过 `pfile.py` 顶部的 `TASK_TYPE` 选择本次规划的任务。

---

## 1. 文件

| 文件 | 作用 |
|---|---|
| `scenario.py` | 固定场景输入：飞机、位置、资源、覆盖关系 |
| `deck_map.py` | 甲板编辑器 map JSON -> 归一化 DeckScene |
| `scenario_map.py` | 根据 DeckScene 构造 state |
| `task_input.py` | 任务输入：T1 波次、T2 起飞顺序、T3 飞行计划 |
| `state_input.py` | 每个任务需要重新配置的 state：初始位置、active slots、T1/T3 时间字段等 |
| `domain.py` | T1/T2/T3 的谓词、provider、方法、操作符 |
| `pfile.py` | 启动文件：构造 state，选择根任务，调用规划器 |
| `path_service.py` | 路径层接口壳子：固定时长 + 简单可达判断 |
| `路径层接口设计.md` | 路径层接口契约与 A 方案说明 |
| `README.md` | 本文件 |
| `README_MAP_IMPORT.md` | 甲板地图导入与规则生成说明 |
| `T2_slot_scan_recursive.md` | T2 机位扫描递归 HTN 版设计与代码 |
| `T2_slot_scan_while.md` | T2 机位扫描 while 早期稿（sortie 已废弃） |
| `T2_blocker_closure.md` | T2 blocker 闭包早期稿（sortie 已废弃） |

---

## 2. 输入划分

| 内容 | 放在哪里 | 说明 |
|---|---|---|
| 飞机型号、供电需求 | `scenario.py` | 场景固定 |
| 保障位/临时位/目标位/升降梯/弹射器/着陆区 | `scenario.py` | 场景固定 |
| 充电桩、加油口、覆盖关系 | `scenario.py` | 场景固定 |
| 牵引车池 | `scenario.py` | 场景固定 |
| 起飞位顺序 | `scenario.py` | 位置只有顺序，不绑定机型 |
| 飞机初始位置、active slots | `state_input.py` | 任务相关 state |
| T1 波次、降落时间、是否入库 | `task_input.py` | 任务输入 |
| T2 起飞类型顺序 | `task_input.py` | 任务输入；目标位型号由它决定 |
| T3 波次、保障开始、起飞/降落时间 | `task_input.py` | 任务输入 |

---

## 3. 场景 state

### 3.1 飞机状态

`scenario.build_state()` 构造共用飞机骨架：

```python
state.aircraft = {
    'A01': {
        'type': 'A',
        'power': '270V',
        'pos': 'AIR',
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
| `fueled` | 是否加油完成 | 不用 | 不检查 | 用 |
| `armed` | 是否挂弹完成 | 不用 | 不检查 | 用 |
| `ins_aligned` | 惯导是否完成 | 不用 | 不检查 | 用 |
| `charge_pile` | 当前持有的充电桩 | 不用 | 不用 | 用 |

T1 的 `inbound/landing_time` 和 T2/T3 的时间字段由 `state_input.apply_task_state(...)` 写入。

### 3.2 位置资源

位置资源统一是 `ResourceModel`，`resource_kind` / `attributes.role` 决定用途。

#### 保障位 support

```python
SUPPORT_SLOT_SPECS = {
    'S1': {
        'one_stop': True,
        'type_compatible': ('A', 'B'),
        'charge_piles': ('CHG_1', 'CHG_2'),
        'fuel_ports': ('FUEL_1', 'FUEL_2'),
    },
}
```

| 字段 | 含义 |
|---|---|
| `one_stop` | 一站式保障位 |
| `type_compatible` | 可保障机型 |
| `charge_piles` | 本机位可接的充电桩 |
| `fuel_ports` | 本机位可接的加油口 |

#### 临时位 temp

```text
P1-1..P1-8: role='temp'
```

T1/T3 的 `SelfTransfer` 目标、T2 初始停放位置都用临时位。

#### 目标起飞位 target

场景只定义位置和顺序：

```python
TAKEOFF_SLOT_SEQUENCE = ('T01', 'T02', 'T03', 'T04', 'T05', 'T06')
TAKEOFF_ORDER = {
    'T01': 1, 'T02': 2, 'T03': 3,
    'T04': 4, 'T05': 5, 'T06': 6,
}
```

资源属性只有：

```python
{'role': 'target'}
```

**不写死机型**。具体 T01 是 A 还是 B，由任务输入决定：

```python
T2_TAKEOFF_ORDER = ['B', 'B', 'B', 'B', 'A', 'A']
```

生成：

```python
state.takeoff_slot_type = {
    'T01': 'B', 'T02': 'B', 'T03': 'B',
    'T04': 'B', 'T05': 'A', 'T06': 'A',
}
```

#### 清障侧位

```text
P2-1 / P2-2: role='sideline'
```

T2 非起飞转移使用。

#### 其他位置

```text
ELEV_1 / ELEV_2: role='elevator'    # T1 牵引目标
LAND_1:          role='landing'     # T1/T3 降落
CAT_1 / CAT_2:   role='catapult'    # T3 起飞
```

### 3.3 服务资源

#### 充电桩

物理口按电压拆成独立实例，容量取电缆根数：

```python
CHG_6_270: {
    'power_capability': ('270V',),
    'covered_slots': ('P1-3', 'P1-4', 'P1-11', 'P1-12'),
    'cable_count': 4,
}
CHG_6_115: {
    'power_capability': ('115V',),
    'covered_slots': ('P1-3', 'P1-4', 'P1-11', 'P1-12'),
    'cable_count': 2,
}
```

| 字段 | 含义 |
|---|---|
| `power_capability` | 能提供的供电类型 |
| `covered_slots` | 覆盖哪些机位 |
| `cable_count` | 该电压组的电缆根数 |

同一物理口内 115V 组与 270V 组互斥，组内多根电缆可并行；归组见
`rules/service_resource.json` 的 `charge_group.physical_ports`。

#### 加油口

```python
FUEL_1: {'covered_slots': ('S1', 'S2')}
```

油同质，只看覆盖关系；容量 1。

#### 牵引车与机库

```text
TUG_POOL: 容量 2
HANGAR:   容量 20
```

### 3.4 位置索引

| 索引 | 内容 |
|---|---|
| `state.Resource_List` | 所有资源对象 |
| `state.slot_resources` | 机位资源 |
| `state.position_resources` | 机位 + 升降梯 + 着陆区 + 弹射器 |
| `state.slot_owner` | 位置 ID -> 飞机 ID 或 None |
| `state.slot_ids` | 所有机位 ID |
| `state.temp_slot_ids` | 临时位 ID |
| `state.elevator_ids` | 升降梯 ID |
| `state.catapult_ids` | 弹射器 ID |
| `state.landing_area_ids` | 着陆区 ID |
| `state.charge_pile_resources` | 充电桩 ID -> 资源对象 |
| `state.fuel_port_resources` | 加油口 ID -> 资源对象 |

### 3.5 其他 state 字段

| 字段 | 含义 |
|---|---|
| `state.takeoff_slot_sequence` | 目标位顺序 |
| `state.takeoff_order` | 目标位 -> 起飞顺序号 |
| `state.takeoff_slot_type` | 目标位 -> 机型，由任务输入生成 |
| `state.temp_slot_exit_deps` | T2 临时位出位依赖 |
| `state.slot_entry_deps` | T1 入位依赖（当前为空） |
| `state.slot_exit_deps` | T1/T2 出位依赖（T2 使用） |
| `state.slot_mutex_pairs` | T1 互斥机位对（当前为空） |
| `state.slot_neighbors` | T3 展翼邻位关系 |
| `state.wing_spread_table` | T3 展翼约束表 |

### 3.6 初始占用

`state_input.apply_task_state(...)` 根据 `TASK_STATE_INPUT` 设置：

- 每架飞机的初始位置；
- T1 的 `inbound/landing_time`；
- T2 的目标位机型映射；
- T3 的起飞/降落时间；
- `slot_owner` 和初始占用时间轴。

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

T1 所有飞机初始在 `AIR`；  
T2 的 8 架飞机按 `B01..B06 -> P1-1..P1-6, A01/A02 -> P1-7/P1-8` 停放。

---

## 4. 任务输入

```python
T1_WAVES = [...]          # 波次、降落时间、是否入库
T2_TAKEOFF_ORDER = ['B', 'B', 'B', 'B', 'A', 'A']
T3_WAVE_PLAN = [...]      # 波次、保障开始、起飞/降落时间
```

T1/T3 的飞行计划只包含飞机 ID、时间、inbound 等；机型和供电需求由场景决定。

---

## 5. T2 递归清障

顶层任务：

```text
TakeoffPreparation(type_sequence)
└── ProcessAvailable(type_sequence, index)
```

递归逻辑：

- 当前可用飞机满足 `type_sequence[index]`：生成起飞转移，`index+1`；
- 没有可用需求飞机，但有 spare 飞机：生成清障转移，`index` 不变；
- `index == len(type_sequence)`：结束。

清障和起飞统一使用：

```text
TowTransfer(ac, to)
```

- 目标是起飞准备位：起飞转移，设置 `assigned=True`；
- 目标不是起飞准备位：普通转移/清障，不占架次；
- 不再使用 `sortie_id` / `state.sorties`；
- 规划结果不输出 sortie 字段。

目标位 `to` 是变量：

- B 型候选：T01..T04；
- A 型候选：T05..T06；
- 清障候选：P2-1/P2-2。

示例结果：

```text
B01 -> T01
B02 -> T02
B03 -> T03
B04 -> T04
B05 -> P2-1
B06 -> P2-2
A01 -> T05
A02 -> T06
```

共 8 个原子任务。

---

## 6. 运行

修改 `pfile.py` 顶部：

```python
TASK_TYPE = 'T1'   # 或 T2 / T3
```

然后：

```bash
python pfile.py
```

可选：

```bash
PLAN_VERBOSE=2 python pfile.py
```

---

## 7. 当前运行状态

| 任务 | 状态 | 说明 |
|---|---|---|
| T1 | 可运行 | 降落、临时位、升降梯、机库 |
| T2 | 可运行 | 8 架飞机、6 个架次，递归清障 |
| T3 | 可运行 | 保障链、起飞、降落、回收 |

T2 规划结果为 8 个 `TowTransfer`：

```text
4 个 B 起飞
2 个 B 清障
2 个 A 起飞
```

---

## 8. 规划器限制

1. 一个任务只支持一个 `Instantiation` spec；
2. 方法级变量实例化未实现，T2 的飞机 `ac` 仍是确定性选择；
3. T2 的 `to` 是原子任务变量，当前规划器支持单参数实例化；
4. T3 的一站式位仍按方法分解时当前状态判断；
5. `ResourceBinding` 未使用；
6. `ResourceEvents` 已移除，资源效果直接写在算子里。

---

## 9. 尚未解决

### 充电桩多电压容量

已实现：充电口按电压拆分实例，同一物理口内 115V 组与 270V 组互斥，组内电缆可并行。

### 降落与转移互斥

当前尚未实现“有飞机降落时所有飞机都不能牵引转移”的全局互斥。

- 没有 `DECK_MOVE_LOCK`；
- 没有 `LandBefore` / `LandAfter` 两段式降落；
- 降落区间和转移区间仍可能重叠。

后续可选：

- 增加全局 `DECK_MOVE_LOCK` 资源；
- 或给所有降落和转移加时间互斥约束；
- 再用状态标志做补充检查。

### depth 已删除

机位 `depth` 属性和 `state.slot_depth` 已删除。  
机位候选现在只依赖干涉关系、容量和能力，不再按深度排序。

---

### 本分支额外改动：资源规则外置

> 以下内容为本地合并分支新增，远端 `feature/unified-t2-recursive` 没有。

资源规则默认从甲板地图的 tags/attributes 生成：

```text
deck_map.rules_from_scene(scene)
  -> resource_rules.ResourceRules
```

`SCENARIO_SOURCE=legacy` 时，才使用下面的 `rules/*.json` 作为旧版回退。

| 文件 | 管什么 |
|---|---|
| `rules/slot_dependencies.json` | 工位进/出依赖、离开顺序组、区域互斥、展翼邻接 |
| `rules/catapult.json` | 发车位干涉位置、冷却、间隔、跨区域使用偏好 |
| `rules/transfer_slot.json` | 转场位适配类型、干涉位置 |
| `rules/landing_area.json` | 回收区使用间隔、干涉位置、占用时长 |
| `rules/wing_spread.json` | 原地展翼判定表 |
| `rules/service_resource.json` | 充电电压组互斥、升降通道转运 |

改 JSON 即生效，详见 `rules/README.md`。

新增文件：

| 文件 | 作用 |
|---|---|
| `resource_rules.py` | 规则加载、结构校验、只读查询接口 |
| `rules/` | 规则配置目录 |

### 本分支额外改动：机位 temp 标签

每个机位带 `temp` 属性，表示是否为临时停机位：

| 机位 | temp | 说明 |
|---|---|---|
| `P1-1`~`P1-4` | `false` | 一站式保障位 |
| `P1-5`~`P1-12` | **`true`** | 临时停机位 |
| `P2-1`~`P2-3` | `false` | 区域 2 |
| `P3-1`~`P3-3` | `false` | 区域 3 |

### 本分支额外改动：不设独立起飞准备位

`TAKEOFF_SLOT_SEQUENCE` 为空。T2 的转运目标是**能提供保障的非临时机位**
（`P1-1`~`P1-4`、`P2-1`~`P2-3`、`P3-1`~`P3-3`），按一站式保障位优先、
供电适配次之排序。单元从临时位转出后临时位腾空，出依赖链自然流转。

完整改动记录见 `README_UPDATE.md`。

## 路径层接口壳子

`path_service.py` 当前提供 `FixedPathService`：

- `SelfTransfer` 固定 180 秒；
- `TowTransfer` 固定 600 秒；
- 不做真实几何路径计算；
- 默认所有 `from/to` 可达；
- 可用 `unreachable_pairs` 配置不可达点对，测试回溯。

`SelfTransfer` / `TowTransfer` 会构造 `MoveRequest`，调用：

```python
state.path_service.estimate(request)
```

规划器当前只消费 `feasible` 和 `duration`，并把返回的 `segments` 写入：

```python
state.path_reservations
```

路径预留随 `state` 深拷贝和回溯自动回滚。

完整接口契约见 [`路径层接口设计.md`](路径层接口设计.md)。


## 12. 甲板地图导入

`scenario.py` 默认从甲板编辑器生成的 `*.map*.json` 构造场景。

```bash
# 默认：读取 case 目录下最新的 *.map*.json
python pfile.py

# 回退旧的手写场景
SCENARIO_SOURCE=legacy python pfile.py
```

读取链路：

```text
福建舰.map*.json
  -> deck_map.load_deck_map()
  -> DeckScene
  -> scenario_map.build_state_from_scene()
  -> state
```

当前地图导入结果：

```text
机位 41 个：P1-1..P1-25、P2-1..P2-8、P3-1..P3-8
临时位 18 个：P1-8..P1-25
一站式位 7 个：P1-1..P1-7
起飞位：C1/C2/C3
升降梯：E1/E2
降落区：LAND_1（地图名“降落区”，正常飞机唯一降落目的地）
油口：oil-1..oil-13
充电口：chg-1..chg-11，拆成 270V/115V 实例
H1~H5：直升机位，暂不参与固定翼规划
```

当前地图场景已可运行：

| 任务 | Makespan |
|---|---:|
| T1 | 1800 |
| T2 | 3600 |
| T3 | 7240 |

默认规则来源也是甲板地图：

```text
福建舰.map*.json
  -> deck_map.rules_from_scene()
  -> resource_rules.ResourceRules
  -> domain.RULES
```

`rules/*.json` 保留作 legacy 回退；`SCENARIO_SOURCE=legacy` 时使用旧规则文件。


## 结果文件

可视化结果统一写入：

```text
result/
```

按任务固定命名：

```text
result/gantt_T1.png
result/gantt_T2.png
result/gantt_T3.png
result/briefing_T1.txt
result/briefing_T2.txt
result/briefing_T3.txt
```
