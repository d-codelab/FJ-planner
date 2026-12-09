# case_unified_t123 —— T1/T2/T3 统一 case

这个 case 把三个任务放在同一个 `domain.py` 里：

- **T1 大规模回收**：`LargeScaleRecovery`
- **T2 起飞准备**：`TakeoffPreparation`
- **T3 波次轮转**：`WaveRotation`

通过 `TASK_TYPE` 选择本次规划的任务，也可以用环境变量覆盖：
`TASK_TYPE=T2 python pfile.py`。

## 1. 文件

| 文件 | 作用 |
|---|---|
| `scenario.py` | 固定场景输入：飞机、位置、资源、覆盖关系 |
| `inputs/t1.py` | T1 任务输入：波次、降落时间、入库 |
| `inputs/t2.py` | T2 任务输入：起飞顺序、目标位机型映射 |
| `inputs/t3.py` | T3 任务输入：波次、起飞/降落时间 |
| `domain.py` | T1/T2/T3 的谓词、provider、方法、操作符 |
| `pfile.py` | 启动文件：加载任务输入、构造 state、调用规划器、导出结果 |
| `path_service.py` | 路径层接口壳子：固定时长 + 简单可达判断 |
| `resource_rules.py` | 规则加载：读 `rules/*.json`，做结构校验，供 domain 查询 |
| `rules/` | **规则配置目录**：进/出依赖、发车位、转场位、回收区、展翼、服务资源 |
| `rules/README.md` | 规则文件字段说明与修改方法 |
| `report/gantt.py` | 读取 `result.json` 生成甘特图 |
| `report/briefing.py` | 读取 `result.json` 生成简令 |
| `README.md` | 输入说明、运行方式、限制 |
| `README_scenario.md` | scenario.py 中 state 和资源字段的详细说明 |

规则不写在代码里：`rules/` 下按类别拆成 6 个 JSON，外部单独改某个文件即可生效，
详见 [`rules/README.md`](rules/README.md)。

## 2. 场景输入 vs 任务输入

### 2.1 场景输入 `scenario.py`

场景相对固定，包括（按《资源描述 1.0》配置）：

- 飞机型号、供电需求；
- 工位 P1-1..P1-12 / P2-1..P2-3 / P3-1..P3-3，共 18 个；
  `P1-1`～`P1-4` 为 one-stop 保障位，其余为普通工位；
- T2 目标位 T01/T02；场景只定义位置和起飞顺序，不写死每个位对应的机型；
- 升降梯 ELEV_1/ELEV_2；
- 发车位 C1/C2/C3；
- 回收区 LAND_1；
- 能源接口 A（油口）OIL_1..OIL_9；
- 能源接口 B（充电口）12 个实例，8 个物理口按电压拆分；
- 每个物理充电口一把 115V 互斥锁，270V 与 115V 互斥；
- 牵引设备 TUG_BAR（9）/ TUG_BARLESS（3）；
- 缓冲库 HANGAR（20）；
- 相邻关系、覆盖关系。

起飞准备区的 T1/T2/T3 三个机位按需求不配置。
展翼约束等规则表保留但未启用，等规则文档补齐后接入。

不同任务初始位置由 `INITIAL_POSITIONS` 指定：

```python
'T1': 所有飞机在 AIR
'T2': 飞机在工位 P1-1..P1-5
'T3': 飞机在工位 P1-3..P1-8（115V 单元须落在有 115V 供电的工位）
```

### 2.2 任务输入

三个任务分别配置，不再共用 `task_input.py`：

```python
# inputs/t1.py
TASK_TYPE = 'T1'
ROOT_TASK = 'LargeScaleRecovery'
WAVES = [...]             # 波次、降落时间、是否入库

# inputs/t2.py
TASK_TYPE = 'T2'
ROOT_TASK = 'TakeoffPreparation'
TAKEOFF_ORDER = ['B', 'B']

# inputs/t3.py
TASK_TYPE = 'T3'
ROOT_TASK = 'WaveRotation'
WAVE_PLAN = [...]         # 波次、保障开始、起飞/降落时间
```

每个输入文件提供 `PARAMETERS` 和 `apply_state(state)`。
`apply_state` 只写任务相关字段，不重复定义场景资源。

## 3. pfile 启动

修改 `pfile.py` 顶部，或直接用环境变量：

```bash
TASK_TYPE=T1 python pfile.py
TASK_TYPE=T2 python pfile.py
TASK_TYPE=T3 python pfile.py
```

`pfile.py` 根据 `TASK_TYPE`：

- 从 `inputs/tN.py` 加载任务输入；
- 从 `scenario.build_state(task_type)` 构造 state；
- 调用输入模块的 `apply_state(state)`；
- 生成根任务并调用规划器；
- 导出 `output/result_TN.json` 和 `output/result.json`。

## 4. 当前运行状态

| 任务 | 状态 | 说明 |
|---|---|---|
| T1 | 可运行 | 4 架单元回收、中转、升降通道、入库；Makespan 1800 |
| T2 | 可运行 | 递归扫描，2 个 B 型起飞目标；Makespan 1200 |
| T3 | 可运行 | 保障链、充电电压互斥、起飞、降落、回收；Makespan 7240 |

T2 使用递归任务：

```text
TakeoffPreparation(type_sequence)
└── ProcessAvailable(type_sequence, index)
```

## 5. 规划器限制

1. 一个任务只支持一个 `Instantiation` spec；
2. 多 spec 的顺序绑定/笛卡尔积未实现；
3. T2 已改为递归 `ProcessAvailable`，不再需要同时实例化 `ac` 和 `to`；
4. T3 的一站式位仍按方法分解时当前状态判断是否空闲；
5. `Refuel` 和 `Arm` 当前是固定顺序，实际应互斥、可换序；
6. `ResourceBinding` 已不再使用，资源实例由 `Instantiation` 选择。

## 6. T2 递归清障

`ProcessAvailable` 每轮处理一架：

- 当前可用飞机型号匹配 `type_sequence[index]`：生成起飞转移，`index + 1`；
- 没有可用需求飞机，但有 spare：生成转场/清障转移，`index` 不变；
- `index == len(type_sequence)`：结束。

起飞转移使用 `target_slot`，清障转移使用 `transfer_slot_for_unit`。
飞机选择仍是确定性的 `needed[0]` / `spare[0]`。

## 7. 资源调度

原子操作符不再因为“当前资源不可用”直接返回失败，而是：

```python
start = earliest_resource_start(state, resource, st, duration)
```

内部调用：

```python
resource.calculate_available_time(...)
```

取任务最早开始时间和资源最早可用时间的较大者，再用 `pin_start_end` 把动作开始/结束固定到该时间。

当前 provider 还会按“最早可用时间”排序候选：

```python
resource_rank(state, resource, st, duration)
```

这样 A01 占用 CHG_7 时，A02 会优先尝试其他充电口/电压实例，而不是排在 CHG_7 后面等待。

当前已用于：

- T1：`Land`、`SelfTransfer`、`TowTransfer`
- T2：`TowTransfer`
- T3：`Refuel`、`SetPower`、`Land`、`SelfTransfer`、`TowTransfer`

## 8. 运行

```bash
cd FJ-planner
python case/case_unified_t123/pfile.py
```

任务类型在 `pfile.py` 顶部修改：

```python
TASK_TYPE = 'T1'   # 或 T2 / T3
```

可加：

```bash
PLAN_VERBOSE=2 TASK_TYPE=T3 python pfile.py
```

## 9. 充电共享额度与电压互斥

`rules/service_resource.json` 里有两层规则：

### 9.1 共享额度 `charge_quota`

同一物理充电口的 270V/115V 实例共用一份供电额度：

```text
总额度 = Σ(成员电缆根数 × cost_per_cable)
已占用 = Σ((根数 - 当前可用量) × cost_per_cable)
```

目前 `270V` 成本 1，`115V` 成本 2。
例如 `CHG_P6 = 4 根 270V + 2 根 115V`，总额度为 `4×1 + 2×2 = 8`。

### 9.2 电压互斥 `voltage_exclusion`

每个物理充电口还有一把 115V 互斥锁：

- 270V 动作占用 270V 电缆，同时对锁占 1 个名额；
- 270V 动作要求同口下所有 115V 电缆从开始起空闲；
- 115V 动作要求锁满容量，才允许占用 115V 电缆；
- 多个 270V 可以并行预留，115V 等所有 270V 释放。

锁容量由 `voltage_exclusion.lock_capacity` 配置，默认 100。
如果不需要电压互斥，把 `enabled` 改成 `false` 即可。

## 10. 甘特图与简令

`pfile.py` 会导出：

```text
output/result_T1.json
output/result_T2.json
output/result_T3.json
output/result.json      # 最近一次
```

两个后处理程序只读取结果 JSON，不导入领域和规划器：

```bash
python report/gantt.py
python report/briefing.py
```

输出：

```text
output/gantt.html
output/briefing.html
output/briefing.md
```

## 11. 路径层接口壳子

`path_service.py` 提供 `FixedPathService`：

- `SelfTransfer` 固定 180 秒；
- `TowTransfer` 固定 600 秒；
- 不做真实几何路径计算；
- 默认所有 `from/to` 都可达；
- 可以通过 `unreachable_pairs` 人为配置不可达点对，测试回溯。

规划器在 `SelfTransfer` / `TowTransfer` 中构造 `MoveRequest`：

```text
from/to、机型、模式、展翼状态、牵引车、
当前占用、已有路径预留、布局版本、最早开始时间
```

路径层返回：

```text
feasible、duration、path、segments
```

规划器第一版只消费 `feasible` 和 `duration`，  
并把 `segments` 写入 `state.path_reservations`，回溯时随 state 回滚。

`state.path_service`、`state.path_reservations`、`state.layout_version` 在
`scenario.build_state()` 中初始化。

详细接口契约见：

```text
车辆出入库规划/统一领域/路径层接口设计.md
```
