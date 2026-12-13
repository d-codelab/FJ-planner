# 本次更新说明

本版在 `case_unified_t123` 上完成了 T2 递归清障方案，并保证 T1/T2/T3 可运行。

## 1. T2 改为递归分解

`TakeoffPreparation` 现在只做输入检查，然后生成：

```text
ProcessAvailable(type_sequence, index)
```

递归处理逻辑：

- 当前可用飞机满足 `type_sequence[index]`：生成起飞转移，`index + 1`；
- 没有可用需求飞机、但有 spare 飞机：生成清障转移，`index` 不变；
- `index == len(type_sequence)`：结束。

## 2. 目标位 `to` 使用变量

`TowTransfer` 任务的目标位置由规划器实例化：

- 起飞位候选：`takeoff_slot_for_type`；
- 清障侧位候选：`sideline_slot`。

B 型架次可以在多个 B 型目标位中选择，A 型同理。

## 3. 移除 sortie_id / state.sorties

转移是否算起飞架次，只看目标位置：

```python
is_takeoff = p_takeoff_slot(state, to)
```

- 目标是起飞准备位：设置 `assigned=True`；
- 目标不是起飞准备位：普通转移/清障，不占架次；
- 规划结果不再输出 sortie 字段。

## 4. 场景扩展

为了支持 8 架飞机、6 个架次：

- 飞机：A01/A02 + B01..B06；
- 临时位：P1-1..P1-8；
- 目标位：T01..T06；
- 清障侧位：P2-1/P2-2。

T2 输入：

```python
T2_TAKEOFF_ORDER = ['B', 'B', 'B', 'B', 'A', 'A']
```

## 5. 运行结果

T2 实际生成 8 个原子任务：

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

T1、T3 也已在当前场景下运行通过。

## 6. 规划器适配

- 递归复合任务：当前规划器支持；
- `type_sequence` / `index`：普通参数；
- `to`：原子任务上的 `Instantiation`，当前规划器支持单参数实例化；
- 不使用 `ResourceBinding`；
- 不使用 `ResourceEvents`；资源效果直接写在算子里。

## 7. 仍存在的限制

- 飞机 `ac` 仍然是方法内确定性选择，不会自动尝试下一架候选；
- 递归链当前串行；
- 侧位只检查空闲，没有检查是否再次挡路；
- T3 的一站式位仍按方法分解时当前状态判断。

---

# 合并版更新（2026-12-09）

本版把 `refactor-dev` 的资源处理能力与 T2 递归清障方案合并到同一个 case。

## 1. 沿用 refactor-dev 的资源定义

`scenario.py` 按《资源描述 1.0》配置，共 55 项资源：

| 类别 | 内容 |
|---|---|
| 工位 | `P1-1`…`P1-12`、`P2-1`…`P2-3`、`P3-1`…`P3-3`，共 18 个 |
| `one_stop` | 仅 `P1-1`～`P1-4` 为 `True` |
| 能源接口 A | `OIL_1`…`OIL_9`，容量各 1 |
| 能源接口 B | 8 个物理口按电压拆成 12 个实例，270V 20 根、115V 5 根 |
| 发车位 | `C1`、`C2`、`C3` |
| 回收区 | `LAND_1` |
| 升降梯 | `ELEV_1`、`ELEV_2` |
| 转场位 | `H1`…`H5` |
| 牵引设备 | `TUG_BAR`(9)、`TUG_BARLESS`(3) |
| 缓冲库 | `HANGAR`(20) |

## 2. 规则外置

资源规则不写在代码里，全部由 `rules/*.json` 提供，`resource_rules.py` 加载：

| 文件 | 管什么 |
|---|---|
| `slot_dependencies.json` | 工位进/出依赖、离开顺序组、区域互斥、展翼邻接 |
| `catapult.json` | 发车位干涉位置、冷却、间隔、跨区域使用偏好 |
| `transfer_slot.json` | 转场位适配类型、干涉位置 |
| `landing_area.json` | 回收区使用间隔、干涉位置、占用时长 |
| `wing_spread.json` | 原地展翼判定表 |
| `service_resource.json` | 充电电压组互斥、升降通道转运 |

改 JSON 即生效，详见 [`rules/README.md`](rules/README.md)。

## 3. 保留 T2 递归清障

`TakeoffPreparation` 仍是递归分解：

```text
ProcessAvailable(type_sequence, index)
```

- 当前可用单元满足 `type_sequence[index]`：生成起飞转移，`index + 1`；
- 无可用需求单元但有 spare：生成清障转移，`index` 不变；
- `index == len(type_sequence)`：结束。

目标位由规划器实例化：起飞位用 `takeoff_slot_for_type`，清障侧位用 `sideline_slot`。
`TowTransfer` 不再传 `sortie_id`，改为按目标位判断是否占架次。

## 4. 任务态由 state_input.py 接手

`scenario.build_state()` 只建固定场景，单元初始都在 `AIR`。
任务相关的部分由 `state_input.apply_task_state()` 落地：

| 内容 | 说明 |
|---|---|
| 初始位置 | 每架单元在本任务中的起点 |
| `active_slots` | 本任务参与规划的工位范围 |
| `aircraft_flags` | T2 的初始保障状态 |
| 飞行计划写回 | T1 的 `inbound`/`landing_time`、T3 的起飞降落时刻 |

## 5. 三个任务的布局安排

工位出依赖决定了出位顺序，布局要保证任一时刻都有可出位的单元。

| 任务 | 布局要点 |
|---|---|
| T1 | 全部在 `AIR`，回收后落到 `P1-1`～`P1-8` |
| T2 | 只放出依赖为空的工位（`P1-1`～`P1-4`、`P1-9`～`P1-12`），避免被链式依赖卡死 |
| T3 | 3 架参与波次，B 型落在有 115V 供电的工位（`P1-3`、`P1-4`、`P1-9`、`P1-10`） |

## 6. 运行结果

| 任务 | Makespan | 耗时 |
|---|---|---|
| T1 | 1800 | 0.05 s |
| T2 | 3600 | 0.03 s |
| T3 | 7240 | 0.59 s |

T2 实际排出 6 个架次：

```text
B01 -> T01
B02 -> T02
B03 -> T03
B04 -> T04
A01 -> T05
A02 -> T06
```

三个任务的资源时间轴均无超容量占用（可用量始终 >= 0）。

## 7. 合并时修掉的问题

| 问题 | 原因 | 修法 |
|---|---|---|
| `TowTransfer` 参数过多 | 合并后签名去掉了 `sortie_id`，调用点还传 `None` | 去掉多余的第三个参数 |
| T2 秒失败 `no available resource slot` | `ResourceDemand` 写 `'牵引车'`，资源 kind 是 `'牵引设备'` | 统一为 `'牵引设备'` |
| T2 候选反复失败 | `takeoff_slot_for_type` 没排除已占用的位 | 加 `p_slot_free` 过滤 |
| `available_aircraft` 返回空 | 单元停在 `P1-11`、`P1-12`，不在 `temp_slot_ids` 里 | 把 `P1-9`～`P1-12` 纳入 T2 的 `active_slots` |
| `p_can_exit` 读不到依赖 | 仍在读 `state.temp_slot_exit_deps` | 改读规则 `RULES.exit_deps` |

## 8. 仍存在的限制

- 飞机 `ac` 仍是方法内确定性选择，不会自动尝试下一架候选；
- 递归链当前串行；
- 侧位只检查空闲，没有检查是否再次挡路；
- T3 的一站式位仍按方法分解时当前状态判断。

---

# 机位标签与起飞准备位修正（2026-12-09）

按甲板示意图修正机位定义。

## 1. 新增 temp 标签

每个机位都带 `temp` 属性，统一表示"是否临时停机位"：

| 取值 | 含义 |
|---|---|
| `true` | 临时停机位，可承接中转停放 |
| `false` | 不是临时停机位，不承接中转 |

按示意图，只有 **`P1-5`~`P1-12`** 为 `true`，其余全部为 `false`：

| 机位 | temp | 说明 |
|---|---|---|
| `P1-1`~`P1-4` | `false` | 一站式保障位，非临时位 |
| `P1-5`~`P1-12` | **`true`** | 临时停机位 |
| `P2-1`~`P2-3` | `false` | 区域 2 工位 |
| `P3-1`~`P3-3` | `false` | 区域 3 工位 |
| `T1`/`T2`/`T3` | `false` | 起飞准备位 |

判定统一走 `p_slot_is_temp()`：

```python
def p_slot_is_temp(state, slot):
    resource = state.position_resources.get(slot)
    if resource is None:
        return False
    if resource.attributes.get('role') == 'target':
        return False
    return bool(resource.attributes.get('temp', False))
```

原来的 `is_temp` 属性已改名为 `temp`，避免与 role 语义混淆。

## 2. 删除多余的 T01~T06

之前为了实现 6 个架次，额外创建了 `T01`~`T06` 六个资源，**这是错误的**。

按示意图，起飞准备位只有 **`T1`、`T2`、`T3` 三个**：

```python
TAKEOFF_SLOT_SEQUENCE = ('T1', 'T2', 'T3')
TAKEOFF_ORDER = {'T1': 1, 'T2': 2, 'T3': 3}
```

`T01`~`T06` 已全部删除，资源总数由 59 降为 56。

## 3. T2 相应调整为 3 个架次

起飞准备位只有 3 个，T2 的架次需求随之改为 3：

```python
T2_TAKEOFF_ORDER = ['B', 'B', 'A']
```

初始布局把要出位的单元放在不被依赖卡住的工位：

| 单元 | 初始位置 |
|---|---|
| `B01` | `P1-5` |
| `B02` | `P1-6` |
| `A01` | `P1-1` |

## 4. 运行结果

| 任务 | Makespan | 耗时 |
|---|---|---|
| T1 | 1800 | 0.05 s |
| T2 | 1800 | 0.02 s |
| T3 | 7240 | 0.52 s |

T2 实际排出 3 个架次：

```text
B02 -> T1
B01 -> T2
A02 -> T3
```

三个任务的资源时间轴均无超容量占用。

## 5. T1 的临时位收紧

`T1` 只用到 `P1-1`~`P1-8`，其中 `temp=true` 的只有 `P1-5`~`P1-8` 四个。
4 架单元降落后正好各占一个，规划仍可完成（Makespan 1800）。

---

# 取消独立起飞准备位（2026-12-09 修订）

## 1. 背景

上一版把 `T01`~`T06` 改成了 `T1`/`T2`/`T3` 三个起飞准备位，这个理解不对。

经确认：**T2 里的 `T01`~`T06` 本质上就是临时停机位**，和 `P1-5`~`P1-12`
性质完全相同。因此不需要任何独立的 `T` 位。

## 2. 改动

### 起飞准备位全部删除

```python
TAKEOFF_SLOT_SEQUENCE = ()
TAKEOFF_ORDER = {}
```

`T01`~`T06`、`T1`/`T2`/`T3` 都不再创建。资源总数由 56 降为 **53**。

### 临时停机位 = 转移目标

`p_takeoff_slot()` 改为直接判定临时停机位：

```python
def p_takeoff_slot(state, slot):
    return p_slot_is_temp(state, slot)
```

`takeoff_slot_for_type()` 的候选来自 `temp_slot_ids`，并逐位校验
`p_slot_layout_ok`（进依赖 + 出依赖 + 区域互斥）与 `p_slot_free`：

```python
slots = [
    slot for slot in state.temp_slot_ids
    if p_slot_layout_ok(state, slot) and p_slot_free(state, slot)
]
return tuple(sorted(slots, key=lambda slot: p_slot_depth(state, slot)))
```

### 进入顺序由规则决定

`rules/slot_dependencies.json` 里 `P1` 区的进依赖构成了完整的进入链：

| 临时位 | 进依赖 | 含义 |
|---|---|---|
| `P1-5` | 无 | 可先进 |
| `P1-6` | `P1-5` | `P1-5` 占了才能进 |
| `P1-7` | `P1-6` | 依次 |
| `P1-8` | `P1-7` | |
| `P1-9` | `P1-8` | |
| `P1-10` | `P1-9` | |
| `P1-11` | 无 | 自由 |
| `P1-12` | 无 | 自由 |

### 清理废弃谓词

不再使用的 `p_target_slot_type`、`p_takeoff_order`、`p_slots_feasible`、
`p_slot_count_ok`、`target_slot` 已删除。`p_type_match` 改为判定临时位。

## 3. T2 恢复为 6 个架次

```python
T2_TAKEOFF_ORDER = ['B', 'B', 'B', 'B', 'A', 'A']
```

初始布局只占 `P1-9`、`P1-10`（出依赖为空，可先出位），
其余 6 个临时位留空供架次按进依赖链落位。

## 4. 运行结果

| 任务 | Makespan | 耗时 |
|---|---|---|
| T1 | 1800 | 0.05 s |
| T2 | 3600 | 0.03 s |
| T3 | 7240 | 0.52 s |

T2 实际排出 6 个架次，严格按进依赖链落位：

```text
B01 -> P1-5
B02 -> P1-6
B03 -> P1-7
B04 -> P1-8
A01 -> P1-9
A02 -> P1-10
```

三个任务的资源时间轴均无超容量占用。

## 5. 机位最终清单

| 机位 | temp | 说明 |
|---|---|---|
| `P1-1`~`P1-4` | `false` | 一站式保障位 |
| `P1-5`~`P1-12` | **`true`** | 临时停机位，T2 的转移目标 |
| `P2-1`~`P2-3` | `false` | 区域 2 |
| `P3-1`~`P3-3` | `false` | 区域 3 |

共 18 个机位，无任何 `T` 位。

---

# T2 转运目标修正：落到区域 2/3 普通机位（2026-12-09）

## 1. 之前为什么失败

上一版把 T2 的转运目标设成了**临时停机位本身**，即"从一个临时位转到另一个临时位"。

8 架全部停在 `P1-5`~`P1-12` 时，8 个临时位全被占满，任何单元出位都找不到空的
落地目标，规划直接失败。

**这不是规则没接入**——出位判断本身是正确的：

```text
P1-9  停 B05  出依赖 无   可出=True   ← 规则生效
P1-10 停 B06  出依赖 无   可出=True   ← 规则生效
P1-11 停 A01  出依赖 无   可出=True
P1-12 停 A02  出依赖 无   可出=True
```

问题在于**给转运任务设错了目标集合**：目标位被占满，出位的单元无处可落。

## 2. 修正后的转运语义

T2 的单元从临时停机位转出后，落到**区域 2/3 的普通机位**：

| 角色 | 机位 |
|---|---|
| 出位起点 | `P1-5`~`P1-12`（`temp=true`） |
| 转运落点 | `P2-1`~`P2-3`、`P3-1`~`P3-3`（`temp=false`） |

这样临时位在单元转出后真正腾空，出依赖链自然流转：

```text
P1-9、P1-10 先出（出依赖为空）
  -> P1-8 的前置变可用 -> P1-8 出
  -> P1-7 出 -> P1-6 出 -> P1-5 出
```

## 3. 代码改动

### 新增转运目标判定

```python
def p_transfer_target(state, slot):
    """转运目标是区域 2/3 的普通机位。"""
    resource = state.slot_resources.get(slot)
    if resource is None:
        return False
    if resource.attributes.get('temp'):
        return False
    return resource.attributes.get('zone') in ('P2', 'P3')
```

### 拆分依赖校验

原来 `p_slot_layout_ok` 内含 `p_slot_is_temp` 判断，导致普通机位一律校验失败。
现在拆成两层：

```python
def p_slot_deps_ok(state, slot):
    """只校验进/出依赖与区域互斥，不限机位类型。"""
    return (p_slot_entry_ok(state, slot)
            and p_slot_exit_ok(state, slot)
            and p_slot_mutex_ok(state, slot))

def p_slot_layout_ok(state, slot):
    """临时停机位的完整校验：必须是临时位，且依赖满足。"""
    return p_slot_is_temp(state, slot) and p_slot_deps_ok(state, slot)
```

转运目标候选改用 `p_slot_deps_ok`，从而能筛出区域 2/3 的机位。

### TowTransfer 判定同步

```python
# 目标是转运目标机位时，这次转移算一个架次
is_takeoff = p_transfer_target(state, to)
```

## 4. 验证：8 架全铺临时位也能跑通

初始状态：8 架全部停在 `P1-5`~`P1-12`（满铺），`active_slots` 含 14 个机位。

实际规划结果：

```text
B05 (P1-9)  -> P2-3   出依赖为空，先出
B06 (P1-10) -> P2-2   出依赖为空，先出
B04 (P1-8)  -> P2-1   P1-9/P1-10 腾空后前置可用
B02 (P1-6)  -> P3-3   P1-8 腾空后前置可用
A01 (P1-11) -> P3-2
A02 (P1-12) -> P3-1
```

流转链完整走通，Makespan 3600。

## 5. 三个任务运行结果

| 任务 | Makespan | 耗时 |
|---|---|---|
| T1 | 1800 | 0.05 s |
| T2 | 3600 | 0.21 s |
| T3 | 7240 | 0.51 s |

三个任务的资源时间轴均无超容量占用。

## 6. 机位角色小结

| 区域 | 机位 | temp | 在 T2 中的角色 |
|---|---|---|---|
| 区域 1 保障位 | `P1-1`~`P1-4` | `false` | 不参与 |
| 区域 1 临时位 | `P1-5`~`P1-12` | **`true`** | 出位起点 |
| 区域 2 | `P2-1`~`P2-3` | `false` | 转运落点 |
| 区域 3 | `P3-1`~`P3-3` | `false` | 转运落点 |

---

# 转运目标扩到全部保障位（2026-12-09 再修订）

## 1. 上一版的限制

上一版把转运候选收窄到「区域 2/3 的普通机位」，理由是"临时位转出后要有落点"。
但这把**区域 1 的保障位 `P1-1`~`P1-4` 排除在外**了，搜索范围过窄。

而 `P1-1`~`P1-4` 恰恰是保障能力最强的机位（`one_stop=True`，四项服务齐全），
理应优先作为转运落点。

## 2. 修正后的判定

转运任务的本质是：**把单元从临时停机位，转到能提供保障的非临时机位**。
所以判定只看两条，不限定区域：

```python
def p_transfer_target(state, slot):
    resource = state.slot_resources.get(slot)
    if resource is None:
        return False
    if resource.attributes.get('temp'):
        return False                      # 排除临时停机位
    return bool(resource.attributes.get('services'))  # 必须能提供保障
```

候选覆盖 10 个机位：

| 区域 | 机位 | one_stop | 保障能力 |
|---|---|---|---|
| 区域 1 | `P1-1`、`P1-2` | `True` | 加油/装载/270V/校准 |
| 区域 1 | `P1-3`、`P1-4` | `True` | 加油/装载/270V/115V/校准 |
| 区域 2 | `P2-1` | `False` | 加油/装载/270V/校准 |
| 区域 2 | `P2-2` | `False` | 装载/270V/115V/校准 |
| 区域 2 | `P2-3` | `False` | 加油/装载/270V/115V/校准 |
| 区域 3 | `P3-1`、`P3-2` | `False` | 加油/装载/270V/115V/校准 |
| 区域 3 | `P3-3` | `False` | 加油/装载/270V/校准 |

## 3. 候选排序

不按区域硬排，而是按保障优先级：

```python
def key(slot):
    one_stop  = 0 if attrs.get('one_stop') else 1
    power_ok  = 0 if 能提供该单元所需电压 else 1
    return (one_stop, power_ok, 深度)
```

1. **一站式保障位优先**：`P1-1`~`P1-4` 排在其他位前面；
2. **再按供电适配**：能提供该单元所需电压（A 型 270V / B 型 115V）的优先；
3. **最后按深度**：同层内编号小的优先。

用电电压取自 `state.aircraft[ac]['power']`，不在代码里写死型号映射。

依赖与互斥仍由 `rules/slot_dependencies.json` 约束。
例如 `P1-3`/`P1-4` 与 `P1-11`/`P1-12` 互斥：初始时 `P1-11`、`P1-12` 被占，
这两个位不可选；等它们腾空后自动变为可选。

## 4. 运行结果

| 任务 | Makespan | 耗时 |
|---|---|---|
| T1 | 1800 | 0.05 s |
| T2 | 3600 | 0.03 s |
| T3 | 7240 | 0.52 s |

T2 实际落点，一站式保障位被优先使用：

```text
B05 (P1-9)  -> P1-1   一站式保障位
B06 (P1-10) -> P1-2   一站式保障位
B04 (P1-8)  -> P2-2
B02 (P1-6)  -> P3-1
A01 (P1-11) -> P2-1
A02 (P1-12) -> P1-3   P1-11 腾空后互斥解除，改用一站式位
```

最后一个架次落到 `P1-3`，说明区域互斥是动态生效的：
开始时 `P1-11` 占着 `P1-3` 的互斥位，`P1-3` 不可选；`P1-11` 的 A01 转出后，
互斥解除，`P1-3` 立刻进入候选。

三个任务的资源时间轴均无超容量占用。

---

# 与远端 feature/unified-t2-recursive 对齐（2026-12-09）

远端分支最新提交 `ae1806a refactor: 合并 README 并移除机位 depth`
做了两件事，本地已同步。

## 1. README 已替换为远端版本

`README.md` 直接采用远端最新版（397 行），它已经把原来的
`README_scenario.md`、`README_UPDATE.md` 内容合并进来。

原文提到的「depth 已删除」：

> 机位 `depth` 属性和 `state.slot_depth` 已删除。
> 机位候选现在只依赖干涉关系、容量和能力，不再按深度排序。

## 2. 代码移除 depth

| 文件 | 改动 |
|---|---|
| `scenario.py` | 删除 18 个工位 spec 里的 `'depth'`；删除 `state.slot_depth` |
| `domain.py` | 删除 `p_slot_depth()`；`one_stop_slot`、`temp_slot`、`support_slot_for_tow` 排序键去掉 depth；`temp_slot_inner_first` 改为按最早可用时间排序；`takeoff_slot_for_type` 排序末位改为槽位名 |

## 3. 删除过时的 README_scenario.md

远端 `ae1806a` 已把 `README_scenario.md` 合并进 `README.md` 并删除该文件。
本地这份还是旧版内容（描述 `S1`/`S2`/`S3`、`T01`~`T06` 的老配置，
与当前 18 工位布局完全不符），已一并删除。

## 4. 注意：本文档上文的历史章节

本文档是按时间顺序记录的，前面章节里出现的 `p_slot_depth(...)`、
`TAKEOFF_SLOT_SEQUENCE = ('T1','T2','T3')`、`temp_slot_ids` 等写法，
反映的是**当时那一步**的状态，已被后续章节覆盖。
**以当前代码和 `README.md` 为准**。

## 5. 验证结果

移除 depth 后三个算例结果不变：

| 任务 | Makespan | 耗时 |
|---|---|---|
| T1 | 1800 | 0.05 s |
| T2 | 3600 | 0.03 s |
| T3 | 7240 | 0.52 s |

三个任务的资源时间轴均无超容量占用。
