# case_t2_binding —— T2 起飞准备（变量实例化版）

> 状态：**当前 refactor-dev 规划器已支持 Instantiation 候选循环；本算例已注册 `slot_type_match` 规则，可以运行。**

## 1. 目的

这个算例用于表达 T2 起飞准备的下一阶段设计：

- 飞机只保留 `state.aircraft` 一份，不再单独维护 `aircraft_pool`；
- 顶层分解生成所有飞机的 `TowTransfer` 任务；
- 飞机在任务里已经是具体实例；
- 目标机位 `to` 是变量，等原子动作执行前由规划器实例化；
- 临时停机位和目标机位都作为资源，用资源时间轴统一维护占用；
- 目标机位是否重复不写全局约束，由 `TowTransfer` 检查目标位资源时间轴并回溯；
- 转移时同时释放当前机位、占用目标机位。
- 临时位出依赖在顶层分解中转成任务开始时间约束。

## 2. 文件

- `domain.py`：顶层分解方法、`TowTransfer` 操作符、`Var` 定义；
- `pfile.py`：飞机、临时位、起飞顺序、目标机位资源、根任务；
- `README.md`：本说明。

## 3. 输入

### 3.1 飞机与临时位

飞机只保留一份状态：

```python
state.aircraft = {
    'A01': {'type': 'A', 'pos': 'P1-1', 'assigned': False},
    'A02': {'type': 'A', 'pos': 'P1-2', 'assigned': False},
    'B01': {'type': 'B', 'pos': 'P1-3', 'assigned': False},
    'B02': {'type': 'B', 'pos': 'P1-4', 'assigned': False},
}
```

不再额外定义 `AIRCRAFT_POOL` / `state.aircraft_pool`。domain 从 `state.aircraft` 直接读取飞机列表。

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

### 3.5 统一机位资源

临时停机位和目标机位都作为 `机位` 资源：

```python
slot_t01 = _reusable('T01', '机位', 1)
slot_t01.attributes = {'role': 'target', 'type': 'A', 'depth': 1}

slot_t02 = _reusable('T02', '机位', 1)
slot_t02.attributes = {'role': 'target', 'type': 'A', 'depth': 2}

slot_t03 = _reusable('T03', '机位', 1)
slot_t03.attributes = {'role': 'target', 'type': 'B', 'depth': 3}

slot_t04 = _reusable('T04', '机位', 1)
slot_t04.attributes = {'role': 'target', 'type': 'B', 'depth': 4}

temp_p11 = ResourceModel('P1-1', '机位', ResourceType.REUSABLE, [(0,0),(0,inf)])
temp_p11.attributes = {'role': 'temp', 'depth': 1}

temp_p12 = ResourceModel('P1-2', '机位', ResourceType.REUSABLE, [(0,0),(0,inf)])
temp_p12.attributes = {'role': 'temp', 'depth': 2}

temp_p13 = ResourceModel('P1-3', '机位', ResourceType.REUSABLE, [(0,0),(0,inf)])
temp_p13.attributes = {'role': 'temp', 'depth': 3}

temp_p14 = ResourceModel('P1-4', '机位', ResourceType.REUSABLE, [(0,0),(0,inf)])
temp_p14.attributes = {'role': 'temp', 'depth': 4}

state.Resource_List = [
    _reusable('TUG1', 'Tug', 2),
    slot_t01, slot_t02, slot_t03, slot_t04,
    temp_p11, temp_p12, temp_p13, temp_p14,
]
```

每个机位：

- `resource_kind='机位'`；
- 容量 1；
- `attributes.role` 区分 `target` / `temp`；
- 目标位有 `attributes.type`，用于机型匹配；
- 所有位都有 `attributes.depth`；
- 占用通过 `quantity_timeline` 维护；
- 临时位初始被飞机占用，初始数量为 0；目标位初始数量为 1。

**机位深度**是一个序号属性：

- 数值越小，表示机位越靠外、越接近出库/滑行通道；
- 数值越大，表示机位越深、越靠里；
- 它不直接表示时间，也不直接表示距离，而是给资源层/规划器做优先级排序用；
- 例如先安排浅位、后安排深位，或者浅位优先给先起飞的飞机。

### 3.6 机位时间轴规则

`ResourceModel.quantity_timeline` 的格式是：

```text
[(数量, 时间点), ...]
```

采用右端点编码：

```text
区间 [t_i, t_{i+1}) 的可用数量 = q_{i+1}
```

初始时间轴：

```python
[(0, 0), (1, inf)]
```

表示：

- 从 0 到无穷，可用数量为 1；
- 第一个 `(0,0)` 是起点占位，不表示 0 时刻资源为 0。

`TowTransfer` 占用机位时调用：

```python
slot_res.update_timeline(start, inf, 1)
```

规则是：

1. 在 `start` 处插入时间点；
2. 对 `start < t <= inf` 的所有时间点数量减 1；
3. 删除相邻数量相同的冗余时间点；
4. 之后该机位从 `start` 开始数量变成 0，表示被占用；
5. 如果 `start` 时数量已经为 0，说明机位已被占用，`TowTransfer` 返回失败并回溯。

### 3.7 全局停机位索引

`pfile.py` 调用 domain 提供的解析函数，把结果放进 state：

```python
state.all_slot_ids = tuple(state.temp_slot_ids) + tuple(TAKEOFF_SLOT_SEQUENCE)

state.takeoff_slot_type = domain.build_slot_type(state.Resource_List)
state.slot_resources = domain.build_slot_resources(state.Resource_List)
state.slot_owner = domain.build_slot_owner(
    state.aircraft, state.all_slot_ids
)
```

三个索引的作用：

- `takeoff_slot_type`：`{机位 ID: 型号}`；
- `slot_resources`：`{机位 ID: ResourceModel 对象}`；
- `slot_owner`：全局停机位停放关系，临时位和目标位都包括，空位为 `None`。

例如：

```python
state.slot_owner = {
    'P1-1': 'A01',
    'P1-2': 'A02',
    'P1-3': 'B01',
    'P1-4': 'B02',
    'T01': None,
    'T02': None,
    'T03': None,
    'T04': None,
}
```

`TowTransfer` 里的：

```python
slot_res = state.slot_resources.get(to)
```

**不是重新选机位**，而是：

```text
规划器已经把 to 实例化成 'T02'
算子用 'T02' 找到对应的 ResourceModel 对象
然后检查/更新该资源的时间轴
```

这和：

```python
ac = 'A01'
state.aircraft['A01']
```

是同一个道理：ID 由规划器绑定，算子用 ID 查对象。

### 3.8 占用从动作开始还是结束

当前 `TowTransfer` 是在**动作开始时**占用目标机位：

```python
start = get_earliest_can_start_time(state.stn, st)
slot_res.update_timeline(start, inf, 1)
```

- `st` 是动作开始时间点；
- 时间轴从 `start` 开始变为 0；
- 一直占用到无穷，不会在动作 600 秒结束后自动释放。

如果以后要改成“动作结束后才占用”，应使用 `et`：

```python
end = get_earliest_can_start_time(state.stn, et)
slot_res.update_timeline(end, inf, 1)
```

如果只想在动作持续期间占用：

```python
slot_res.update_timeline(start, end, 1)
```

当前 T2 的目标位是调运后持续停放，所以采用 `start, inf`。

## 4. 顶层分解

`M_TakeoffPreparation` 从 `state.aircraft` 读取飞机，生成：

```text
TowTransfer(A01, Var(T01, T02))
TowTransfer(A02, Var(T01, T02))
TowTransfer(B01, Var(T03, T04))
TowTransfer(B02, Var(T03, T04))
```

其中：

- `ac` 是具体飞机；
- `to` 是 `Var`，候选值按飞机型号从目标机位资源中筛选；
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
  - 能找到对应的机位资源；
  - 机位资源属性中的型号与飞机型号匹配；
  - 机位资源在任务开始时刻数量 >= 1；
  - 当前机位资源存在；
- 目标位冲突时返回 `False`，由规划器回溯尝试下一个候选机位；
- 成功时：
  - 当前机位 `update_timeline(start, inf, -1)`，释放当前机位；
  - 目标机位 `update_timeline(start, inf, 1)`，占用目标机位。

## 6. 规划器实例化规则

当前规划器已经支持：

1. 任务 `Parameters` 中出现 `Var`；
2. 读取任务 `Instantiation` 元数据；
3. 通过注册的规则生成候选；
4. 逐个候选尝试，失败后换下一个；
5. 候选绑定参数后再调用操作符。

domain 注册了：

```python
def slot_type_match(state, task, spec):
    ac = task['Parameters'][0]
    ac_type = state.aircraft[ac]['type']
    return tuple(
        slot for slot in state.takeoff_slot_sequence
        if state.takeoff_slot_type.get(slot) == ac_type
    )

TIR_Pyhop.declare_instantiation_rules(
    slot_type_match=slot_type_match
)
```

规划器对 `TowTransfer` 的第 1 个参数生成候选：

```text
A01 → T01, T02
A02 → T01, T02
B01 → T03, T04
B02 → T03, T04
```

如果候选目标位已被占用，`TowTransfer` 返回失败，规划器换下一个候选。

## 7. 当前运行结果

当前实际运行结果：

```text
('TowTransfer', 'A01', 'T01', 0, 600)
('TowTransfer', 'A02', 'T02', 600, 1200)
('TowTransfer', 'B01', 'T03', 0, 600)
('TowTransfer', 'B02', 'T04', 600, 1200)
```

目标位决定起飞顺序：

```text
T01 → A01
T02 → A02
T03 → B01
T04 → B02
```

A02 和 B02 分别晚 600 秒开始，是因为：

```text
A02 的临时位 P1-2 依赖 P1-1
B02 的临时位 P1-4 依赖 P1-3
```

## 8. 当前限制

- 目标机位已经是资源，但占用目前由 `TowTransfer` 手动更新资源时间轴，还不是完整的 `ResourceDemand` / `ResourceEvents` 链路；
- 目标机位选择由规划器变量实例化完成，不是资源层按属性选位；
- 临时位和目标位都已经是资源，但初始临时位占用和转移释放仍由 `TowTransfer` 手动写时间轴；
- 临时位出依赖仍通过 `state.temp_slot_exit_deps` 表达；
- 机位属性目前只包含型号和深度，保障能力等后续再补。
