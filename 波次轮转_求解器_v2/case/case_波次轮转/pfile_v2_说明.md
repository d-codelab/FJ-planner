# pfile v2 逐段说明

本文逐段解释 `pfile.py`（v2）在做什么，重点是**资源状态与时间轴怎么维护**，
以及怎样让资源状态部分保持相对固定、配置方便手改、规则全部剥离。

- 代码：`pfile.py`（约 990 行）、`domain.py`（约 970 行）
- 示例：`run_demo.py`（一次完整调用的最小写法）
- 校验：`check_pfile.py`（资源结构）、`check_plan.py`（规划结果）
- v1 备份：`_backup_v1/`

---

## 一、整体分层

```
┌─────────────────────────────────────────────────────────┐
│ domain.py      业务规则：任务怎么分解、什么条件下能做什么  │
│                （展翼邻接、区域互斥、弹射器偏好…都在这里）  │
└────────────────────────┬────────────────────────────────┘
                         │ 只调用下列接口
┌────────────────────────▼────────────────────────────────┐
│ pfile.py       资源事实：有什么资源、容量多少、此刻剩多少   │
│                不含任何“该不该”的判断                      │
└────────────────────────┬────────────────────────────────┘
                         │
┌────────────────────────▼────────────────────────────────┐
│ process_module / htn_planner   原封不动                   │
└─────────────────────────────────────────────────────────┘
```

一句话概括职责：

| 层 | 回答的问题 | 变化频率 |
|---|---|---|
| `pfile` | 有什么资源、多少容量、初始怎么样 | 低（改配置，不改代码） |
| `domain` | 谁能用谁、按什么顺序、什么条件成立 | 高（持续补规则） |

上一版（v1）把展翼邻接表、区域互斥、弹射器偏好顺序都写在 `pfile` 里，
这是把规则混进了事实层。v2 全部搬到 `domain.py` 的 `RESOURCE_RULES`。

---

## 二、时间轴口径（先理解这个，后面全通）

`ResourceModel.quantity_timeline` 是 `[(可用量, 时刻), ...]`，采用**右端点编码**：

```
[(q0, t0), (q1, t1), (q2, t2)]
       └─ 表示 [t0, t1) 内可用 q1
                    [t1, t2) 内可用 q2
```

第一个点是**起点锚点**，它的“可用量”不参与查询。所以初始状态统一写成：

```python
[(0, 0), (initial_available, HORIZON)]   # [0, HORIZON) 内可用 initial_available
```

两条铁律：

1. **可用量 = 容量 − 已占用量**，不在别处另存计数。
2. 所有占用都通过 `update_timeline(start, end, +n)` 扣减、`(start, end, -n)` 归还。

### 为什么 `HOLD_FOREVER = 10**9` 而不是 `inf`

`update_timeline` 内部用 `start < t <= end` 扫时间轴。如果 `end` 传 `inf`，
它会连起点锚点 `(q, 0)` 一起扣减，导致**时刻 0 的可用量被误减**。

```python
# 传 inf：时刻 0 的可用量被误扣
[(0, 0), (1, inf)]  --hold@0,inf-->  [(0, 0), (0, inf)]   # t=0 变成 0，错

# 传 10**9：不碰锚点
[(0, 0), (1, inf)]  --hold@0,1e9-->  [(0, 0), (0, 1e9), (1, inf)]   # 对
```

这是 v1 就踩过的坑，v2 把它固定在常量里并写进注释。

---

## 三、逐段说明

### 第 0 段　文件头与路径（第 1–46 行）

```python
CASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(os.path.dirname(CASE_DIR))
```

把项目根目录加进 `sys.path`，保证在任何目录下运行都能 import 到
`htn_planner` 和 `process_module`。这样 pfile 可以被别的场景直接 import 复用。

**注意**：v2 **不再** `import domain`。v1 在 pfile 里 import domain 是为了自动注册方法与算子，
但那让 pfile 依赖业务层，违反分层。现在由调用方显式 `import domain`（见 `run_demo.py`）。

---

### 第 1 段　资源类别的默认设定 `RESOURCE_CLASS_DEFAULTS`（第 64–120 行）

这是“按类别泛化”的核心。每一类资源在这里声明默认行为：

```python
RESOURCE_CLASS_DEFAULTS = {
    '机位': {
        'capacity': 1,       # 默认容量
        'service': False,    # 不是服务型资源（可以停飞机）
        'holdable': True,    # 支持持续占用到显式释放
        'unit': '个',        # 打印用
        'initial': 1,        # 默认初始可用量
        'attributes': {},    # 默认规格标签
    },
    ...
}
```

当前登记了 12 类：

| 类别 | capacity | service | holdable | 说明 |
|---|---|---|---|---|
| 机位 / 临时位 / 直升机位 / 起飞准备区 | 1 | False | True | 可停放飞机 |
| 弹射器 / 降落区 | 1 | False | True | 可停放飞机 |
| 升降梯 | 1 | False | True | 可停放飞机，能转运 |
| 油口 | 1 | True | False | 只被占用，不停飞机 |
| 充电口 | 1 | True | True | 只被占用；按电缆计容量 |
| 牵引车 | 1 | True | False | 池化，容量即台数 |
| 机库 | 20 | True | True | 池化 |
| 飞机 | 1 | False | True | 可用量 1 = 闲置 |

**新增一类资源只需要两步**：在这里加一条默认设定，然后在第 2 节加配置。
不需要改任何构建代码。

`service` 决定它进不进 `service_resources`（服务口类索引），
`holdable` 标记它是否会出现“持续占用到显式释放”的写法。

---

### 第 2 段　资源配置 `REGION_SLOTS` 等（第 122–420 行，手动调整区）

这是**你日常要改的地方**。按设备族分成 7 小块，最后合并成一张总表。

#### 2.1 区域机位 `REGION_SLOTS`

```python
'P3-2': {
    'region': '区域3',
    'capabilities': ('加油', '挂载', '充270V电', '充115V电', '惯导'),
    'charge_ports': ('充电口1', '充电口2'),
    'fuel_ports': ('油口1', '油口2'),
    'type_compatible': ('小', '大'),
    'one_stop': True, 'depth': 3,
},
```

这里只写**“这台设备是什么”**：

- `capabilities`：本机位具备哪些保障能力
- `charge_ports` / `fuel_ports`：物理上能接到哪些服务口
- `type_compatible`：能停什么尺寸的飞机
- `one_stop` / `depth`：属性标签，供 domain 排序时参考

**不写**“能不能给某架飞机用”。那属于规则，在 domain 里判断。

#### 2.2 临时位 / 直升机位 / 起飞准备区

```python
TEMP_SLOTS = {'TMP-1': {'region': '临时位', 'depth': 0}, ...}
```

临时位只有 `region` 和 `depth`，没有 `capabilities`——按设计稿它本就不具保障能力。
不写就是空，不需要额外标记。

#### 2.3 降落区 / 弹射器 / 升降梯

```python
CATAPULTS = {
    'C1': {'interfere_hint': ('P1-5', 'P1-6', 'P1-8', 'P1-9', 'P1-10')},
}
ELEVATORS = {
    'E1': {'near': ('油口3', '油口4')},
}
```

弹射器只留了 `interfere_hint`（干涉位置提示），这是设备自身的物理属性。
**冷却 40s、相互间隔、偏好顺序 C1→C3→C2 全部搬到 domain** —— 那些是调度规则，不是设备属性。

#### 2.4 油口 `FUEL_PORTS`

```python
'油口1': {'region': '区域3', 'covered_slots': ('P3-1', 'P3-2')},
```

`covered_slots` 和机位的 `fuel_ports` 是同一件事的两种写法。保留双向描述便于人工核
对（从油口查覆盖哪些机位、从机位查能用哪些油口），加载时**双向校验**，不一致会报错。

#### 2.5 充电口 `CHARGE_PORTS`（最需要理解的一段）

```python
'充电口1': {'region': '区域3', 'cables': {'115V': 1, '270V': 2},
            'covered_slots': ('P3-1', 'P3-2')},
```

一个充电口可能同时有 115V 和 270V 两种电缆，数量还不同。
而 `ResourceModel` **一条时间轴只能表示一种数量**。所以这里按电压**拆成多条时间轴**：

| 原始充电口 | 拆分出的时间轴 ID | 容量 |
|---|---|---|
| 充电口1（115V×1，270V×2） | `充电口1/115V`、`充电口1/270V` | 1 根、2 根 |
| 充电口2（270V×2，只有一种） | `充电口2` | 2 根 |

ID 规则在 `charge_channel_id()` 里：

```python
def charge_channel_id(port_id, voltage):
    if len(cables) == 1:
        return port_id                 # 单电压口沿用原 ID
    return '%s/%s' % (port_id, voltage) # 多电压口加后缀
```

这样“115V 用掉 1 根不影响 270V 还剩 2 根”，与《资源描述1.0》
“每根电缆单独维护其时间轴”完全对应。

查回原始充电口：`state.charge_port_resources['充电口1']` 返回两条通道的列表。

#### 2.6 牵引车 / 机库

```python
TUG_POOLS = {'TUG_BAR': {'vehicle_type': '有杆', 'capacity': 9}, ...}
HANGAR = {'HANGAR': {'capacity': 20}}
```

池化资源：一个 ID 一条时间轴，容量即数量。不区分个体。

#### 2.7 飞机 `AIRCRAFT`

```python
'A01': {'type': 'A', 'size': '大', 'power': '270V', 'pos': 'P1-1'},
```

注意 `type` 和 `size` 是两套口径：`type` 用 A/B（任务输入），`size` 用 小/大（机位适配）。
`AIRCRAFT_SIZE` 做映射。

`AIRCRAFT_STATE_INITIAL` 是飞机上随动作变化、但**不进时间轴**的字段
（`powered` / `fueled` / `armed` / `ins_aligned` / `charge_port` / `state`）。

---

### 第 3 段　汇总成一张总表 `build_resource_config()`（第 429 行）

把 2.1–2.7 的七块配置合并成 `{资源ID: 配置}`，过程中：

- 统一补上 `kind` 字段
- 充电口按电压拆条
- 飞机合并初始状态字段
- **检查 ID 唯一性**（重复直接报错）

这一步只做格式整合，不做任何语义解释。

---

### 第 4 段　建资源对象与时间轴（第 488 行起）

```python
def initial_timeline(available, capacity):
    if not 0 <= available <= capacity:
        raise ValueError(...)
    return [(0, 0), (available, HORIZON)]

def build_resource(entry, resource_id):
    kind = entry['kind']
    capacity = entry.get('capacity', class_default(kind, 'capacity'))
    available = entry.get('available') or capacity
    resource = ResourceModel(resource_id, kind, ResourceType.REUSABLE,
                             initial_timeline(available, capacity))
    resource.capacity = capacity            # 补容量（ResourceModel 不自带）
    resource.unit = class_default(kind, 'unit')
    resource.is_service = class_default(kind, 'service')
    resource.holdable = class_default(kind, 'holdable')
    resource.attributes = {...}
    return resource
```

三个细节：

1. **容量单独存一份**。`ResourceModel` 只保存可用量时间轴，不保存容量。
   不补这一份，后面就无法判断“可用量是否超过容量”。
2. **默认值来自类别表**，单实例可用同名键覆盖。
3. 所有资源统一 `ResourceType.REUSABLE`——因为这里的“可用量”模型对消耗型也够用，
   且原模块的 `_update_timeline_consumable` 语义不同，暂不引入。

---

### 第 5 段　初始占用 `apply_initial_occupancy()`（第 532 行）

```python
def apply_initial_occupancy(resources):
    for rid in sorted(resources):
        resource = resources[rid]
        if resource.resource_kind != '飞机':
            continue
        pos = resource.attributes.get('pos')
        target = resources[pos]
        if get_quantity_at_time(target.quantity_timeline, 0) < 1:
            raise ValueError('%s 初始可用量为 0，无法停放 %s' % (pos, rid))
        target.update_timeline(0, HORIZON, 1)     # 位置被占：可用量 -1
        target.attributes['occupied_by'] = rid
```

**这是 v2 的一个关键设计**：配置里只写飞机的 `pos`，
机位的初始可用量由这里自动推导。

好处是消除了“飞机说停在 P1-1，但 P1-1 配置写可用量 1”这类两处手改不一致的问题。
v1 需要人肉保证两边一致。

---

### 第 6 段　索引 `build_indexes()`（第 560 行）

```python
def build_indexes(resources):
    return {
        'by_kind': ...,                 # 按类别分
        'position_resources': ...,      # 能停放飞机的（7 类）
        'slot_resources': ...,          # 只含「机位」
        'service_resources': ...,       # 服务型（油口/充电口/牵引车/机库）
        'charge_port_resources': ...,   # 原始充电口 ID -> 通道列表
        'fuel_port_resources': ...,     # 油口
        'aircraft_resources': ...,      # 飞机
        'slots_by_region': ...,         # 按区域分机位
        'slot_owner': ...,              # 位置 -> 当前停放的飞机
        'temp_slot_ids': ...,           # 各类 ID 集合（无序，只罗列）
        'elevator_ids': ...,
        'catapult_ids': ...,
        'landing_area_ids': ...,
        'takeoff_prep_ids': ...,
        'helicopter_slot_ids': ...,
        'region_slot_ids': ...,
        'all_position_ids': ...,
        'tug_pool_ids': ...,            # 牵引车类型 -> 池 ID
        'hangar_pool_ids': ...,
    }
```

**关键点：索引只分组，不排序、不筛选。**

v1 里 `state.catapult_preference = ('C1', 'C3', 'C2')` 是偏好顺序——
那是规则，v2 移到了 domain。pfile 只提供 `catapult_ids`（无序集合）。

所有索引都引用**同一批资源对象**（不是拷贝），所以对索引里对象的修改会反映到主表，
`check_pfile.py` 专门校验这一点。

---

### 第 7 段　组装 state `build_state()`（第 621 行）

```python
def build_state(name='wave_rotation'):
    config = build_resource_config()
    resources = build_resources(config)
    apply_initial_occupancy(resources)

    state = State(name)
    state.Resource_List = list(resources.values())
    state.resource_by_id = resources
    state.resource_config = config       # 配置原文，供 domain 只读查询
    state.resource_id_list = tuple(resources)
    for key, value in build_indexes(resources).items():
        setattr(state, key, value)
    # 飞机字典：从资源对象派生快照
    state.aircraft = {...}
    return state
```

规划器只认 `state.Resource_List`。其它字段都是给 domain 用的**视图**。

`state.aircraft` 是从飞机资源对象派生的 dict 快照，保留这个写法是为了兼容
按 dict 读写飞机属性的算子习惯。

---

### 第 8 段　通用读写工具（第 651 行起，这是 domain 要用的接口）

```python
availability(resource, at_time)          # 查可用量
occupy_interval(resource, start, end)    # 区间占用，到点自动归还
hold(resource, start)                    # 持续占用，直到 release
release(resource, start)                 # 释放持续占用
move_aircraft(state, ac, to, start)      # 飞机换位：起点归还、目标占用
snapshot(state)                          # 导出全部可用量
resource_report(state, at_time)          # 可读状态表
playback(state, at_time)                 # 回放某时刻的完整状态
```

这些函数**只做程序性操作**，不含“该不该”的判断。domain 负责先校验前提，再调用它们。

---

### 第 9 段　结构自检 `check_structure()`（第 819 行）

只查结构，不查业务规则：

1. 可用量不超过容量、不为负
2. 索引引用的是同一批对象
3. 机位 ↔ 油口/充电口 覆盖双向闭合
4. 飞机初始位置是有效位置资源

`check_pfile.py` 在这个基础上又加了“与《资源描述1.0》逐项对账”和“两次构造互不影响”。

---

### 第 10 段　标准调用范式 `solve_and_report()`（第 935 行）

这是**其它业务场景复用时最该看的一段**：

```python
def solve_and_report(plan, constraints=None, horizon=20000, names=None):
    state = build_state()                       # 1. 建资源
    tasks = [{'TaskName': names['root'], ...}]   # 2. 组任务
    result = TIR_Pyhop.plan(state, tasks, constraints)  # 3. 规划
    fill_aircraft_state_ends(TIR_Pyhop.FINAL_STATE)     # 4. 回填飞机状态
    ...                                          # 5. 打印资源状态
```

复用要点：**只需要提供 plan 和 constraints**，资源怎么建、状态怎么记全由 pfile 负责。

---

## 四、飞机状态时间轴（v2 新增，重点；第 704–790 行）

《资源描述1.0》要求“飞机也有状态和时间轴”。这里采用**两段式**写法，
原因是算子执行时 `EndTime` 的时刻还没被 STN 固定（时长约束是算子自己返回的）。

### 第 1 步：算子内只记开始

```python
def _mark_aircraft(state, ac, state_name, start, end=None):
    start_time = _earliest(state.stn, start)
    _pfile().mark_aircraft_state(state, ac, state_name, start_time, end_node=end)
```

只记：飞机 ID、状态名、开始时刻、结束节点名。

### 第 2 步：规划结束后统一回填

```python
def fill_aircraft_state_ends(state, solution=None):
    solution = solution or state.stn.find_earliest_solution()
    for entry in state.aircraft_state_log:
        end_time = solution.get(entry['end_node'])
        entry['end'] = end_time
        occupy_interval(resource, entry['start'], end_time, 1)
```

### 效果

A01 跑完一条完整链路后，时间轴是：

```
A01 [(0, 0), (0, 3870), (1, 7200), (0, 7260), (1, 9000), (0, 9240), (1, inf)]
        │        │          │           │          │           │          │
        0      3870        7200        7260       9000        9240        inf
      开始保障  保障+滑行完  开始起飞    起飞完     开始降落    回收完
      （忙）   （待命）     （忙）     （待命）    （忙）      （待命）
```

配套日志：

```
转移     9000 ~ 9060    （降落进场）
转移     9060 ~ 9240    （回场转移）
加油        0 ~ 1200
充电     1200 ~ 1230
挂载     1230 ~ 1830
充电     1830 ~ 1860
惯导     1860 ~ 3660
充电     3660 ~ 3690
转移     3690 ~ 3870    （滑向弹射器）
执行任务   7200 ~ 7260    （起飞）
```

查询接口：

```python
pfile.aircraft_state_at(state, 'A01', 1500)   # -> '挂载'
pfile.aircraft_busy(state, 'A01', 5000)       # -> False（待命）
pfile.playback(state, 3700)                   # -> 全部资源可用量 + 各机位置与状态
```

**设计取舍**：状态名（加油/挂载）不进时间轴，时间轴只表达“此刻是否在忙”。
原因是时间轴一条只能表示一个数量，塞不下状态枚举。状态名单独记在
`state.aircraft_state_log`，两者用区间对齐。

---

## 五、规则剥离（从 pfile 搬到了 domain）

v2 在 `domain.py` 第 2 节新增 `RESOURCE_RULES`，集中放所有资源使用规则：

```python
RESOURCE_RULES = {
    # 展翼：邻位关系 + 允许表
    'wing_adjacency': {
        'P1-1': ('P1-2',), 'P1-2': ('P1-1', 'P1-3'), ...
        'P3-1': ('P3-2',), ...
    },
    'wing_spread_allowed': {
        'neighbor_large': (),            # 邻位有大 → 不允许
        'neighbor_small_only': ('小',),  # 邻位有小 → 只允许小
        'neighbor_free': ('小', '大'),   # 邻位空 → 都允许
    },
    # 区域互斥
    'region_exclusions': (('P1-3', 'P1-11'), ('P1-4', 'P1-12')),
    # 弹射器
    'catapult_preference': ('C1', 'C3', 'C2'),
    'catapult_cooldown': 40,
    'catapult_min_interval_with_others': 40,
    # 机位排序偏好
    'slot_priority': ('one_stop', 'depth', 'region'),
}
```

domain 里通过 `rules(state)` 读取，支持按场景覆盖：

```python
def rules(state):
    return getattr(state, 'resource_rules', None) or RESOURCE_RULES
```

所以想给某个场景换一套规则，不用改代码：

```python
state = pfile.build_state()
state.resource_rules = {**domain.RESOURCE_RULES, 'catapult_cooldown': 60}
```

**后续补规则就改 `RESOURCE_RULES` 这一段**，pfile 完全不用动。

---

## 六、v1 → v2 的变化对照

| 项目 | v1 | v2 |
|---|---|---|
| 职责分层 | pfile 混入规则 | pfile 只留事实，规则全在 domain |
| 新增资源类别 | 改构建代码 | 只加配置 |
| 飞机时间轴 | 无 | 有（两段式写入） |
| 机位初始可用量 | 手写 | 由飞机 `pos` 自动推导 |
| 规则修改 | 要改 pfile | 只改 `RESOURCE_RULES` |
| 充电口 | 按电压拆条（同名逻辑分散） | 统一 `charge_channel_id()` + 类别表 |
| 资源写入 | domain 直接 `update_timeline` | domain 调 pfile 工具函数 |
| pfile 是否 import domain | 是（自动注册） | 否（调用方显式导入） |

**行为等价性已验证**：1 架 11 动作 / 0.1 s，2 架 22 动作 / 21.5 s / Makespan 9390，
与 v1 完全一致。

---

## 七、怎么手改配置

### 场景 1：加一个机位

在 `REGION_SLOTS` 加一条即可：

```python
'P1-13': {
    'region': '区域1',
    'capabilities': ('加油', '挂载', '充270V电'),
    'charge_ports': ('充电口7',),      # 注意：必须同时把 P1-13 加进充电口7 的 covered_slots
    'fuel_ports': ('油口9',),          # 同理
    'type_compatible': ('小', '大'),
    'one_stop': True, 'depth': 1,
},
```

如果忘了改覆盖表，`check_pfile.py` 会报“机位登记了油口/充电口，但覆盖表不含它”。

### 场景 2：改一个充电口的电缆数

```python
'充电口6': {'region': '区域1', 'cables': {'115V': 2, '270V': 6}, ...},
```

只需改这个数字，时间轴容量自动变成 6 根。

### 场景 3：加一架飞机

```python
'A04': {'type': 'B', 'size': '小', 'power': '115V', 'pos': 'P1-5'},
```

对应机位 `P1-5` 的可用量会自动变成 0，并记录占用方。

### 场景 4：加一类新资源（例如“保障班组”）

1. 在 `RESOURCE_CLASS_DEFAULTS` 加：

```python
'保障班组': {
    'capacity': 3, 'service': True, 'holdable': False, 'unit': '组',
    'initial': None, 'attributes': {},
},
```

2. 在第 2 节加配置：

```python
SUPPORT_TEAMS = {
    'TEAM_A': {'capacity': 3},
}
```

3. 在 `build_resource_config()` 里加两行：

```python
for tid, attrs in SUPPORT_TEAMS.items():
    add(tid, '保障班组', capacity=attrs['capacity'], attributes=dict(attrs))
```

之后 `state.by_kind['保障班组']`、`state.service_resources` 里都能查到它，
不需要碰其他任何代码。

---

## 八、运行方式

```powershell
cd case\case_波次轮转

python -B pfile.py          # 只建资源，打印资源清单 + 结构自检
python -B check_pfile.py    # 资源结构校验 + 与文档对账
python -B run_demo.py       # 跑一次完整规划，输出飞机状态带与资源时间轴
```

`run_demo.py` 是最小调用示例，其它业务场景照抄它即可：

```python
import domain   # 必须先导入，完成方法与算子声明
import pfile

pfile.solve_and_report(MY_PLAN)
```

---

## 八点五、位置占用账本（修掉一个超容量的隐蔽 bug）

### 现象

某些机位的时间轴出现可用量 2，但容量只有 1：

```
P1-3  [(0, 0), (1, 3690), (2, 9060), (1, inf)]
                          ↑ 9060 之后可用量变成 2
```

### 原因：搜索顺序与时间顺序不一致

规划器按偏序搜索，**先规划的任务不一定是时间上更早的任务**。这一版里：

1. 先规划 `Land@9000` 和 `SelfTransfer@9060`（降落回场），A01 的 `pos` 变成 P1-3，
   P1-3 在 9060 被占用；
2. 后规划 `SelfTransfer@3690`（滑向弹射器），它读到的 `pos` 也是 P1-3，
   于是对 P1-3 做了一次释放 —— **但这次释放的时刻 3690 早于占用的时刻 9060**。

结果 P1-3 被“提前归还”了一份，9060 之后可用量变成 2。

更本质的问题：`_transfer` 原来是无条件 `_release(frm, start)`。
飞机 `pos` 只说明“当前这个字段指向哪个位置”，不代表“这个位置在这个时刻真的被占着”。

### 修法：引入位置占用账本

时间轴只记数量，不记“这次占用是谁、什么时候拿的”。所以加一份账本：

```python
state.position_ledger = {
    'P1-3': {'aircraft': 'A01', 'start': 9060},
}
```

配套两个函数（`pfile.py`）：

```python
def claim_position(state, position_id, aircraft_id, start):
    """登记一次占用，并写入时间轴。"""
    hold(state.position_resources[position_id], start, 1)
    state.position_ledger[position_id] = {'aircraft': aircraft_id, 'start': start}

def release_position(state, position_id, start, aircraft_id=None):
    """只有满足三个条件才真正归还：
       1. 账本里有这条占用记录；
       2. 记录属于这架飞机；
       3. 释放时刻不早于占用时刻。
       否则返回 False，时间轴不动。
    """
```

`move_aircraft()` 和 `domain._transfer()` 都改成走这两个函数。

### 效果

| | 修复前 | 修复后 |
|---|---|---|
| P1-3 时间轴 | `[(0,0),(1,3690),(2,9060),(1,inf)]` | `[(0,0),(1,9060),(0,1e9),(1,inf)]` |
| 2 架飞机耗时 | 21.5 s | **0.2 s** |
| 动作数与 Makespan | 22 / 9390 | 22 / 9390（不变） |

耗时下降百倍是附带收益：错误状态让搜索反复回溯，修掉后搜索空间小了很多。

### 校验脚本已加这条检查

`check_plan.py` 的 `check_capacity_overflow()` 会拿时间轴里的可用量与配置的容量对比，
超出容量直接报错。以后这类“凭空多归还”的问题会被立刻发现，
不会等到肉眼看时间轴才察觉。

---

## 九、当前限制

1. **持续占用的右端点固定为 `10**9`**。计划期超过这个值时需调整 `HOLD_FOREVER`。
   实际不会遇到，因为只是为了让 `update_timeline` 不碰 0 时刻锚点。
2. **充电口的“供电额度共享”未实现**。《资源描述1.0》提到“一根 115V 占两份 270V 额度”，
   当前 115V 和 270V 是两条独立时间轴，没有联合校验。这属于规则，应在 domain 里实现。
3. **飞机状态只记“忙/闲 + 状态名”**。如果要做严格的“同一时刻只能有一个状态”，
   需要支持同一架飞机的多个状态区间重叠检查——目前由规划器保证任务串行，
   时间轴不会重叠。
4. **机库只建了时间轴，入库/出库动作还没接入**。domain 里 `Takeoff` 只改飞机状态，
   没有扣减机库容量。这是下一步要补的（属于规则层）。
5. **牵引车按类型池化，不区分个体**。若将来要指定具体车辆，需要改成逐台实例。
6. **`ResourceType.CONSUMABLE` 未使用**。当前全部按 `REUSABLE` 处理。

---

## 十、下一步建议

按优先级：

1. **补 domain 的机库与升降梯规则**：入库扣机库容量、升降梯作为机位的选用规则。
2. **把 `RESOURCE_RULES` 拆成独立文件**（如 `resource_rules.py`），
   与 `domain.py` 的分解方法分开维护，规则变多时更好管。
3. **供电额度联合校验**：实现“1 根 115V = 2 份 270V”的共享额度。
4. **状态回放导出**：把 `playback()` 的结果输出成 CSV/JSON，供演练界面按时刻回放。
