# case_t2_z3 —— 用 Z3 作为统一时空约束引擎的起飞准备算例

本算例把 `case_t2_binding` 的场景数据搬到 Z3 上，演示：

- HTN 分解（`TakeoffPreparation → TowTransfer ×N`）保持不动；
- 时间、机位互斥、牵引车容量、机位干涉统一进一个 Z3 `Solver`；
- 与 HTN 的 DFS 对齐：分支 `push()`、失败 `pop()`，成功分支保留；
- 搜索收敛后用 `Optimize` 在固定分配上做偏好优化。

它是一个**独立算例**，不依赖也不修改 `htn_planner/TIR_Pyhop.py`、`temporal_process.py`、`resource_process.py`。

## 依赖

```bash
pip install z3-solver
```

## 运行

```bash
cd "2.剥离stn和htn/2.剥离stn和htn"

# 带示例干涉（默认：增量 Solver 找可行分配，Optimize 定时间）
python case/case_t2_z3/pfile.py

# 关闭干涉，观察基础排程
python case/case_t2_z3/pfile.py --no-interference

# 只看增量 Solver 的原始可行模型（不做优化，时间可能不紧凑）
python case/case_t2_z3/pfile.py --raw
```

## 目录

| 文件 | 作用 |
| --- | --- |
| `data.py` | 场景数据：飞机、机位型号/深度、临时位出依赖、牵引车容量、干涉关系、偏好定义 |
| `domain.py` | HTN 分解（`decompose`）与候选 provider（`candidates`，按机位深度从近到远） |
| `z3_engine.py` | 增量 Z3 引擎：时间变量、结构性先后、单位容量、共享容量、干涉、Optimize |
| `planner.py` | 最小 HTN 搜索：逐任务枚举候选，`push` / `check` / 递归 / 失败 `pop` |
| `pfile.py` | 入口与结果打印 |

## 建模要点

### 时间

每个任务一对 `Int` 变量 `S_<key>` / `E_<key>`：

```python
S >= 0, E <= HORIZON, E == S + duration
```

结构性先后（临时位出依赖）直接写成 `E[before] <= S[after]`。

### 机位：单位容量两两析取

同一机位上的两个任务不能重叠：

```python
Or(E[a] <= S[b], E[b] <= S[a])
```

### 牵引车：共享容量事件点检查

负载只在任务开始/结束处变化，所以在每个任务的开始时刻检查并发数：

```python
Sum([If(And(S[j] <= S[k], S[k] < E[j]), 1, 0) for j in pool]) <= capacity
```

### 干涉

干涉被建模成**外侧占用与内侧任务的 no-overlap**，与机位互斥同一机制：

```python
Or(E[outer] <= S[inner], E[inner] <= S[outer])
```

`INTERFERENCE = {'T01': ('T02',), 'T03': ('T04',)}` 是示例关系（`case_t2_binding` 本身没有 C1/C2 数据），可用 `--no-interference` 关闭。

### 偏好

- **最近机位**：由 `domain.candidates` 按 `SLOT_DEPTH` 从近到远返回，HTN 优先尝试近的；
- **外侧优先 / makespan**：默认在找到可行分配后用 Z3 `Optimize` 定时间，`minimize(makespan)` + `add_soft(S[outer] <= S[inner])`；`--raw` 可查看未优化的原始可行模型（`Solver.check()` 只保证可行，不保证紧凑）。

## 预期结果

**带干涉（默认）**：机位在 T01/T02、T03/T04 两两互斥，且出依赖形成
`A01 → A02 → B02` 的链，makespan 为 1800：

```text
A01  P1-1 -> T03  [   0,  600)
B01  P1-2 -> T01  [ 600, 1200)
A02  P1-3 -> T04  [ 600, 1200)
B02  P1-4 -> T02  [1200, 1800)
```

**关闭干涉**：两组可并行，makespan 为 1200：

```text
A01  P1-1 -> T03  [   0,  600)
A02  P1-3 -> T04  [   0,  600)
B01  P1-2 -> T01  [ 600, 1200)
B02  P1-4 -> T02  [ 600, 1200)
```

（具体分配可能随候选顺序略有差异，以上为按深度优先的典型结果。）

## 与现有框架的关系

- `temporal_process.py` / `resource_process.py` 在本算例中**不参与求解**；它们仍是原框架的快速启发式与展示工具。
- 本算例展示的是 `plan.md` 里"Instantiation + 约束引擎"的另一种落地方式：HTN 负责分解与候选，Z3 负责可行性判定与终局优化。
- 若要接回 `TIR_Pyhop`，把 `planner.solve` 的 `push/assign/check/pop` 嵌入 `search_operators` / `search_methods`，并用 `model_times` 替换 `find_earliest_solution` 即可。

## 已知限制

- 任务顺序固定为 `decompose` 返回的顺序；未实现完整的偏序 `is_eligible` 调度（Z3 的先后约束仍保证正确性）。
- 干涉关系是示例数据，不是 `case_t2_binding` 的真实 C1/C2 规则。
- 未接入路径规划与 `ResourceBinding`。
- `--optimize` 只优化固定机位分配，不改变分配本身；若要 Z3 同时选机位，可把 `SLOT` 做成 `Int` 变量并加条件互斥约束。
