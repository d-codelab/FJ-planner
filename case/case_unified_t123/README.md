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
| `state_input.py` | 每个任务需要重新配置的 state：初始位置、T1 inbound、T2 保障状态/机型映射等 |
| `domain.py` | T1/T2/T3 的谓词、provider、方法、操作符 |
| `pfile.py` | 启动文件：构造 state，选择根任务，调用规划器 |
| `README.md` | 输入说明、运行方式、限制 |
| `README_scenario.md` | scenario.py 中 state 和资源字段的详细说明 |
| `T2_blocker_closure.md` | T2 深位飞机 blocker 闭包/清障分解方案与代码 |
| `T2_slot_scan_while.md` | T2 机位扫描 while 版分解方案与统一转移操作符 |
| `T2_slot_scan_recursive.md` | T2 机位扫描递归 HTN 版：ProcessAvailable 递归分解 |

## 2. 场景输入 vs 任务输入

### 2.1 场景输入 `scenario.py`

场景相对固定，包括：

- 飞机型号、供电需求；
- 保障位 S1/S2/S3；
- 临时位 P1-1..P1-8；
- T2 目标位 T01..T06；场景只定义位置和起飞顺序，不写死每个位对应的机型
- T2 清障侧位 P2-1/P2-2
- 升降梯 ELEV_1/ELEV_2；
- 弹射器 CAT_1/CAT_2；
- 着陆区 LAND_1；
- 充电桩 CHG_1/CHG_2；
- 加油口 FUEL_1/FUEL_2；
- 牵引车池；
- 机位依赖、覆盖关系、展翼约束。

不同任务初始位置由 `state_input.py` 的 `TASK_STATE_INPUT` 指定：

```python
'T1': 所有飞机在 AIR
'T2': 飞机在临时位
'T3': 飞机在保障位
```

### 2.2 任务输入 `task_input.py`

任务输入只放飞行计划/起飞顺序：

```python
T1_WAVES = [...]          # 波次、降落时间、是否入库
T2_TAKEOFF_ORDER = ['B', 'B', 'B', 'B', 'A', 'A']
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

- 从 `scenario.build_state()` 构造固定场景 state；
- 调用 `state_input.apply_task_state(...)` 写入任务相关 state；
- 从 `task_input` 取任务参数；
- 生成根任务 `LargeScaleRecovery` / `TakeoffPreparation` / `WaveRotation`；
- 调用规划器。

T1 的 `inbound/landing_time` 由 `state_input.apply_task_state(...)` 写进 `state.aircraft`；飞行计划本身仍只在任务输入里。

## 4. 当前运行状态

| 任务 | 状态 | 说明 |
|---|---|---|
| T1 | 可运行 | 降落、临时位、升降梯、机库 |
| T2 | 可运行 | 8 架飞机、6 个架次清障递归分解 |
| T3 | 可运行 | 保障链、起飞、降落、回收 |

T2 使用 `ProcessAvailable(type_sequence, index)` 递归分解；
`to` 目标位是原子任务的 `Instantiation` 变量，当前规划器支持单参数实例化。

## 5. 规划器限制

1. 一个任务仍然只支持一个 `Instantiation` spec；T2 的 `to` 是单参数变量，因此可用；
2. 方法级变量实例化仍未实现，T2 的飞机选择是确定性的；
3. T3 的一站式位仍按方法分解时当前状态判断是否空闲；
4. `Refuel` 和 `Arm` 当前是固定顺序，实际应互斥、可换序；
5. `ResourceBinding` 已不再使用，资源实例由 `Instantiation` 选择。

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
