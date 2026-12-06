# htn_planner 说明

本目录是偏序 HTN 规划框架。`TIR_Pyhop.py` 负责搜索调度、递归回溯和分支管理；
业务知识（任务怎么分解、参数怎么取候选）由 domain 提供。

本文记录**实例化候选循环**这一轮改造的内容与遗留 TODO。

---

## 1. 本次改动：实例化候选循环

### 1.1 之前是什么样

`search_operators` 是**单候选直线流程**：

- 每个原子任务只尝试一种参数取值；
- 任何一步失败（前提、时态、资源、事件）都直接 `return False`，交给上层 `seek_plan` 换任务；
- domain 无法告诉规划器"这个参数还有别的候选"。

`case/case_t2_binding` 写好了 `Instantiation` 元数据和 `Var`，但规划器零处读取，
所以算例必然失败。

### 1.2 现在是什么样

```
search_operators
  ├─ _build_candidates(state, task)      # 向 domain 取按偏好排序的候选
  └─ for candidate in candidates:
        _apply_candidate(...)            # 每个候选独立 deepcopy 一次
          ├─ _bind_params                # 绑定 param_index -> 值
          ├─ operator / deal_resources
          ├─ _apply_resource_events
          └─ seek_plan(...)              # 下游失败也返回 False
        └─ 失败且还有下一个候选 -> 换候选；全失败 -> 返回 False 给 seek_plan
```

关键语义：

- **候选本地成功但下游 `seek_plan` 失败，也要回退试下一个候选**，与 `search_methods`
  的备选循环一致。
- 每个候选都从**同一份原始 state** `deepcopy`，失败候选的修改不会泄漏。
- 未声明 `Instantiation` 的任务只有一个空候选 `{}`，执行路径与改造前逐位等价
  （回归算例已验证：动作、时刻、资源时间轴、回溯计数完全一致）。

### 1.3 改动位置

均在 [TIR_Pyhop.py](TIR_Pyhop.py)：

| 内容 | 位置 |
| --- | --- |
| 规则注册表 | `instantiation_rules`、`declare_instantiation_rules`、`get_/reset_instantiation_rules` |
| 候选构造 | `_build_candidates` |
| 参数绑定 | `_bind_params` |
| 单候选执行 | `_apply_candidate` |
| 候选循环 | `search_operators` |
| 统计 | `BACKTRACK_STATS['instantiation']`、`record_instantiation_backtrack` |

---

## 2. 接口契约（planner ↔ domain）

### 2.1 任务上的声明

domain 在子任务里声明哪个参数待实例化：

```python
{
    'TaskName': 'TowTransfer',
    'Parameters': [ac, to_var],
    'StartTime': ...,
    'EndTime': ...,
    'ResourceDemand': {'Tug': 1},
    'Instantiation': (
        {
            'param_index': 1,        # Parameters[1] 待绑定
            'variable': to_var,      # domain 自定义变量，planner 不解释
            'kind': 'slot',          # 仅语义标注
            'rule': 'slot_type_match'  # 用哪条规则取候选
        },
    ),
}
```

- `Candidate` 的内部表示是 `{param_index: value}`。
- 目前**只支持单个 spec**；多个 spec 会抛 `NotImplementedError`。
- 候选只负责**参数绑定**；`Duration` / `ResourceDemand` / `ResourceEvents`
  仍沿用任务上的声明，operator 照常执行。

### 2.2 规则 provider

```python
def provider(state, task, spec):
    """
    state: 尝试该动作之前的原始状态，只读，禁止修改
    task : 任务 dict
    spec : task['Instantiation'] 中的单条声明
    返回 : 按偏好顺序排列的具体值序列（list/tuple）
           None 或空序列 = 没有候选，该动作不可实例化
    """
```

provider 只返回值，不负责 `param_index` 映射；planner 不 import 任何 domain 类型。

### 2.3 注册

```python
import htn_planner.TIR_Pyhop as TIR_Pyhop

def slot_type_match(state, task, spec):
    ac = task['Parameters'][0]
    ac_type = state.aircraft[ac]['type']
    return [s for s in spec['variable'].values
            if state.takeoff_slot_types.get(s) == ac_type
            and state.takeoff_slots.get(s) is None]

TIR_Pyhop.declare_instantiation_rules(slot_type_match=slot_type_match)
```

> `case_t2_binding` 的 domain 目前**尚未注册** `slot_type_match`。
> 在补上之前，直接运行该算例会抛
> `ValueError: instantiation rule 'slot_type_match' is not registered`。
> 避免静默无解。

---

## 3. 失败语义

| 情况 | 行为 |
| --- | --- |
| rule 未注册 / spec 缺 `param_index` / 下标越界 / 多 spec / provider 返回值不可迭代 / 与 `ResourceBinding` 绑定同一下标 | 抛 `ValueError` / `NotImplementedError`（配置错误，不静默） |
| provider 返回 `None` 或空序列 | 无候选，该任务失败并回溯到上层 |
| provider 内部抛异常 | 向上传播，不被吞掉 |
| operator 前提不满足、时长与声明不符、时态不一致、资源无可用区间、资源事件失败 | 换下一个候选 |
| 候选本地成功但下游 `seek_plan` 失败 | 换下一个候选 |
| 所有候选都失败 | 返回 `False`，由 `seek_plan` 换任务 |

`ResourceBinding` 任务缺 `Duration` 现在是 `ValueError`（原先打印后返回 `False`）。

---

## 4. 回溯统计

`plan()` 在 `verbose > 0` 时输出：

```
回溯次数统计：时态=0, 资源=0, 实例化=0, 总计=0
```

- `实例化` 的计数规则：**仅当候选失败且还有下一个可试时 +1**，即"换候选次数"。
- 无 `Instantiation` 的算例恒为 0，可用于回归断言。
- `get_backtrack_stats()` 返回 `temporal / resource / instantiation / total`。
- 统计行格式已变化，若有外部脚本解析旧格式需要同步修改。

---

## 5. TODO

### 5.1 planner 侧（本目录）

- [ ] **多参数实例化**：`_build_candidates` 目前遇到多个 `Instantiation` spec 直接
      `NotImplementedError`。需要做稳定笛卡尔积（第一维最外层，各维保持偏好顺序），
      `Candidate` 的 dict 表示已能承载多键。
- [ ] **资源选位的候选枚举**：`ResourceBinding` 路径仍由 `deal_resources` 确定性
      选一个实例，失败后不能换资源实例，只能换任务。需要资源层提供"下一个候选"接口。
- [ ] **候选剪枝/去重**：目前严格按 provider 返回顺序尝试，不去重、不剪枝。
      候选很多时需要评估性能（每候选一次 `deepcopy`，含 FloydWarshall 距离矩阵）。
- [ ] **候选成功后下游失败的回溯成本**：这是正确性要求，但会产生重复搜索。
      可考虑记录失败前缀，避免同一候选子树被反复展开。
- [ ] **压力测试**：按 `plan.md` 阶段四，设计"100 个任务抢 1 个资源"的算例，
      测搜索深度与回溯耗时。
- [ ] **异常边界**：目前只有配置错误抛异常；operator 自身的异常仍会中断整个规划。
      若希望"某候选抛异常就跳过"，需要显式的 try/except 开关，避免吞掉真实 bug。

### 5.2 依赖其他模块

- [ ] **domain 注册 `slot_type_match`**（第 ① 项）：补上后 `case_t2_binding`
      可直接运行，不再需要测试内桩 provider。
- [ ] **`ResourceEvents` 下沉为 domain 虚拟算子**（`plan.md` 阶段三）：
      删除 `_apply_resource_events`，改为 `hold_slot` / `release_slot` 零时长原子任务。
- [ ] **reserve / occupy / release 语义**（第 ② 项）：当前 `hold` 扣 `[t, ∞)`、
      `release` 无校验，存在超发风险。
- [ ] **干涉联动**：占核心机位时同步扣 C1/C2 时间轴；现有 `slot_group_of` 是
      同 kind 关联组，不是跨 kind 干涉。
- [ ] **资源静态属性**：`ResourceModel` 目前只有数量时间轴，没有 `attributes` 字段，
      机位的型号兼容 / 供电能力（270V / 115V / 两者 / 无）/ 深度无法参与选位过滤。
      `起飞准备领域.md` 已按"带属性的机位资源"设计，但代码未实现。
- [ ] **多维 / 异构容量**：充电口同时有 115V 和 270V 两个电缆池，且"115V 占 2×270V 能力"。
      单个 `quantity_timeline` 只能表达一维，需要多条时间轴或带耦合规则的容量向量。
- [ ] **（潜在）时变模式**：只有当设备存在会持续一段时间、且可用性依赖该模式的"模式"时
      （如 270V ↔ 115V 切换），才需要状态而不只是数量。
- [ ] **时间轴 `systime` 隐患**：`update_timeline(..., inf)` 会把 `systime` 置为
      `inf`，若下游用 `systime` 推最早开始时刻会失效。

---

## 6. 兼容性备注

- 未声明 `Instantiation` 的任务行为与改造前**逐位等价**，回归算例已验证。
- `plan()` 的统计行新增 `实例化=` 字段，解析方需同步。
- `task['Parameters']` 不会被原地修改；绑定后的任务是新 dict。
- `ResourceBinding` 任务缺 `Duration` 从"打印并返回 False"改为抛 `ValueError`。
