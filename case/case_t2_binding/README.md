# case_t2_binding —— T2 起飞准备（变量实例化版）

> 状态：**代码已写好，但当前 v2 规划器还不支持 `Var` 实例化，暂不保证跑通。**

## 1. 目的

这个算例用于表达 T2 起飞准备的下一阶段设计：

- 飞机实例列表放在 `state.aircraft_pool` 中，由 domain 读取；
- 顶层分解生成所有飞机的 `TowTransfer` 任务；
- 飞机在任务里已经是具体实例；
- 目标机位 `to` 是变量，等原子动作执行前由规划器实例化；
- 目标机位是否重复不写全局约束，由 `TowTransfer` 的前提条件检查并回溯；
- 临时位出依赖在顶层分解中转成任务开始时间约束。

## 2. 文件

- `domain.py`：顶层分解方法、`TowTransfer` 操作符、`Var` 定义；
- `pfile.py`：飞机、临时位、起飞顺序、目标机位、资源、根任务；
- `README.md`：本说明。

## 3. 输入

### 3.1 飞机与临时位

```python
AIRCRAFT_POOL = [
    {'id': 'A01', 'type': 'A', 'temp_slot': 'P1-1'},
    {'id': 'A02', 'type': 'A', 'temp_slot': 'P1-2'},
    {'id': 'B01', 'type': 'B', 'temp_slot': 'P1-3'},
    {'id': 'B02', 'type': 'B', 'temp_slot': 'P1-4'},
]
```

这个列表放入：

```python
state.aircraft_pool = AIRCRAFT_POOL
```

domain 不再通过任务参数接收飞机列表。

### 3.2 起飞类型顺序

```python
TAKEOFF_TYPE_SEQUENCE = ['A', 'A', 'B', 'B']   # AABB
```

### 3.3 固定目标机位顺序

```python
TAKEOFF_SLOT_SEQUENCE = ['T01', 'T02', 'T03', 'T04']
```

对应关系：

```text
T01 → A
T02 → A
T03 → B
T04 → B
```

也就是飞机去哪个目标机位，就决定了它的起飞顺序。

### 3.4 临时位出依赖

```python
state.temp_slot_exit_deps = {
    'P1-1': (),
    'P1-2': ('P1-1',),
    'P1-3': (),
    'P1-4': ('P1-3',),
}
```

含义：

- A01、B01 可以先出；
- A02 要等 A01 离开；
- B02 要等 B01 离开。

## 4. 顶层分解

`M_TakeoffPreparation` 生成：

```text
TowTransfer(A01, Var(T01, T02))
TowTransfer(A02, Var(T01, T02))
TowTransfer(B01, Var(T03, T04))
TowTransfer(B02, Var(T03, T04))
```

其中：

- `ac` 是具体飞机；
- `to` 是 `Var`，候选值按飞机型号筛选；
- 没有把目标位 `all_different` 写成全局约束；
- 临时位出依赖被转成任务开始时间约束。

## 5. 操作符

`TowTransfer(state, ac, to, ...)`：

- `ac` 已具体；
- `to` 由规划器实例化；
- 起点从 `state.aircraft[ac]['pos']` 读取，不作为参数；
- 前提条件检查：
  - `to` 已实例化；
  - 飞机未被分配；
  - `state.takeoff_slots[to]` 为空；
  - 目标位型号与飞机型号匹配；
- 目标位冲突时返回 `False`，由规划器回溯尝试下一个候选机位。

## 6. 规划器还需要补什么

当前 `htn_planner/TIR_Pyhop.py` 还不支持 `Var` 实例化。后续需要：

1. 允许任务 `Parameters` 中出现 `Var`；
2. 在调用操作符前枚举 `Var.values`；
3. 依据任务里的 `Instantiation` 元数据绑定参数；
4. 绑定失败时回溯，尝试下一个候选值；
5. 支持动态前提条件（目标位已占用时换候选）；
6. 记录当前已选择的机位，避免重复分配。

## 7. 预期结果

如果规划器支持实例化，可能得到：

```text
TowTransfer(A01, T02)
TowTransfer(A02, T01)
TowTransfer(B01, T04)
TowTransfer(B02, T03)
```

此时起飞顺序由目标位决定：

```text
T01 → A02
T02 → A01
T03 → B02
T04 → B01
```

## 8. 当前限制

- 规划器未实现 `Var` 实例化，直接运行会失败；
- 目标机位占用目前记录在 `state.takeoff_slots`，不是资源时间轴；
- 牵引车资源已定义在 `state.Resource_List`，但目标机位选择不依赖资源层；
- 机位干涉只在临时位出依赖中体现，目标位自身依赖后续再补。
