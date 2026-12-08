# case_unified_t123 —— T1/T2/T3 统一 case

这个 case 把三个任务放在同一个 `domain.py` 里：

- **T1 大规模回收**：`LargeScaleRecovery`
- **T2 起飞准备**：`TakeoffPreparation`
- **T3 波次轮转**：`WaveRotation`

通过 `TASK_TYPE` 选择本次规划的任务。

## 1. 文件

| 文件 | 作用 |
|---|---|
| `scenario.py` | 固定场景输入：飞机、位置、资源、覆盖关系 |
| `task_input.py` | 任务输入：T1 波次、T2 起飞顺序、T3 飞行计划 |
| `domain.py` | T1/T2/T3 的谓词、provider、方法、操作符 |
| `pfile.py` | 启动文件：构造 state，选择根任务，调用规划器 |
| `resource_rules.py` | 规则加载：读 `rules/*.json`，做结构校验，供 domain 查询 |
| `rules/` | **规则配置目录**：进/出依赖、发车位、转场位、回收区、展翼、服务资源 |
| `rules/README.md` | 规则文件字段说明与修改方法 |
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

### 2.2 任务输入 `task_input.py`

任务输入只放飞行计划/起飞顺序：

```python
T1_WAVES = [...]          # 波次、降落时间、是否入库
T2_TAKEOFF_ORDER = ['B', 'B']
T3_WAVE_PLAN = [...]      # 波次、保障开始、起飞/降落时间
```

不再把机位、资源、覆盖关系放进任务输入。

## 3. pfile 启动

修改 `pfile.py` 顶部：

```python
TASK_TYPE = 'T1'   # 或 T2 / T3
```

然后运行：

```bash
python pfile.py
```

`pfile.py` 根据 `TASK_TYPE`：

- 从 `scenario.build_state(task_type)` 构造 state；
- 从 `task_input` 取任务参数；
- 生成根任务 `LargeScaleRecovery` / `TakeoffPreparation` / `WaveRotation`；
- 调用规划器。

T1 还会在 pfile 里把 `T1_WAVES` 的 `inbound/landing_time` 写进 `state.aircraft`；飞行计划本身仍只在任务输入里。

## 4. 当前运行状态

| 任务 | 状态 | 说明 |
|---|---|---|
| T1 | 待解决 | 按文档重构后规划超时；根因疑为中转链与保障位重叠，等规则补齐后处理 |
| T3 | 可运行 | 保障链、起飞、降落、回收；Makespan 7240 |
| T2 | 规划器暂不支持 | `ac` 和 `to` 需要两个 `Instantiation` spec |

T2 运行时会提示：

```text
multiple Instantiation specs are not supported yet
```

## 5. 规划器限制

1. 一个任务只支持一个 `Instantiation` spec；
2. T2 的 `ac` 和 `to` 需要两个 spec，当前未实现；
3. 多 spec 的顺序绑定/笛卡尔积未实现；
4. T3 的一站式位仍按方法分解时当前状态判断是否空闲；
5. `Refuel` 和 `Arm` 当前是固定顺序，实际应互斥、可换序；
6. `ResourceBinding` 已不再使用，资源实例由 `Instantiation` 选择。

## 6. T2 的 check_pre

T2 不再使用单独的 `check_pre` 函数。  
方法里直接调用谓词：

```python
if not p_demand_feasible(state, takeoff_type_sequence):
    return False, []
if not p_slot_count_ok(state, len(takeoff_type_sequence)):
    return False, []
if not p_slots_feasible(state, takeoff_type_sequence):
    return False, []
```

和 T1/T3 的方法/操作符写法保持一致。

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

这样 A01 占用 CHG_1 时，A02 会优先尝试 CHG_2、FUEL_2、CAT_2，而不是排在 CHG_1 后面等待。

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
PLAN_VERBOSE=2 python case/case_unified_t123/pfile.py
```
