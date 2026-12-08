# case_大规模回收 改动与作用总结

## 1. 改造目标

- 机位、升降梯、牵引车都作为**资源时间轴**参与规划，不再由 `state.slot` / `state.slot_owner` 维护可用性；
- 动作只声明 `ResourceDemand`，由资源层选择具体实例、分配可用区间并占用；
- 需要具体实例的资源（机位、升降梯）由资源层**回传选中 ID**，绑定到动作参数，结果中可见；
- 机位和升降梯都在**转移开始时刻**占用，避免转移过程中被其他飞机的操作符搜索选走。

## 2. 文件角色

| 文件 | 作用 |
|---|---|
| `pfile.py`（原 `pile.py`） | 初始状态（只保留飞机状态）、波次输入、资源列表、运行入口、结果输出 |
| `domain.py` | 波次分解、着陆/入库布列方法、降落/自行转移/牵引转移/入库算子 |
| `process_module/resource_process.py` | 资源选择、时间轴占用、`selection` 回传、资源事件 |
| `htn_planner/TIR_Pyhop.py` | 资源绑定流程、`ResourceEvents` 应用、回溯 |
| `result.txt` | 一次运行结果（动作 + 资源时间轴） |

## 3. 关键改动

### 3.1 状态与资源分离（`pfile.py`）

- 业务状态只保留 `state.aircraft`：飞机位置 `pos`、当前目标位 `target_slot`、是否入库 `inbound` 等；
- 删除 `state.slot`、`state.slot_owner`、`state.temp_slot_ids` 的可用性维护；
- 增加只读实例列表 `state.elevator_ids = ("ELEV_1", "ELEV_2")`、`state.temp_slot_ids`；
- 机位可用性完全由资源时间轴保证。

### 3.2 机位资源化

`自行转移` 子任务：

```python
'ResourceDemand': {'机位': {'quantity': 1, 'mode': 'select'}},
'ResourceBinding': {'机位': 1},
'Duration': 180,
'ResourceEvents': (
    {'op': 'hold', 'kind': '机位', 'use_selected': True, 'time': 'StartTime'},
)
```

- 资源层选一个机位，回传 ID，绑定到 `Parameters[1]`；
- 转移开始时 `hold` 该机位，正常回收飞机不再释放；入库飞机由 `牵引转移` 开始时释放；
- 结果中 `自行转移` 会打印实际机位，例如 `('自行转移', 'A01', 'P1-1', 60, 240)`。

### 3.3 升降梯个体化

- 两个容量 1 的实例：`ELEV_1`、`ELEV_2`，kind `升降梯`；
- `牵引转移` 子任务：

```python
'ResourceDemand': {
    '牵引车': 1,
    '升降梯': {'quantity': 1, 'mode': 'select'},
},
'ResourceBinding': {'升降梯': 2},
'Duration': 600,
'ResourceEvents': (
    {'op': 'release', 'kind': '机位', 'id': frm, 'time': 'StartTime'},
    {'op': 'hold', 'kind': '升降梯', 'use_selected': True, 'time': 'StartTime'},
),
```

- 升降梯只选位、不按 600 秒占用；转移开始时 `hold`，直到入库结束；
- 来源临时位在转移开始时释放；
- `入库` 持续 60 秒，结束时用 `id_from=('aircraft', ac, 'target_slot')` 释放牵引时选中的升降梯；该 ID 不进入 `入库` 动作参数；
- 结果中 `牵引转移` 同时打印 from/to，例如 `('牵引转移', 'A02', 'P1-2', 'ELEV_1', 440, 1040)`。

### 3.4 牵引车池化

- 9 台牵引车共用一个资源实例：
  `ResourceModel("牵引车", "牵引车", REUSABLE, [(0,0),(9,inf)])`；
- 需求仍是 `{'牵引车': 1}`，按转移时长实际占用；
- 时间轴在占用时从 9 减到 8，释放后恢复。

### 3.5 资源层与规划器配套

- `deal_resources` 返回 `(constraints, selection)`，`selection = {kind: [选中实例 ID]}`；
- 单/多资源需求都支持 `mode='select'`：只选位、不扣时间轴；
- 绑定路径：`ResourceBinding` 指定 `kind -> Parameters 下标`，`Duration` 用于选位，实际时长必须一致；
- `ResourceEvents` 支持 `hold` / `release`：
  - `use_selected` 取本次绑定选中的实例；
  - `id_from` 从**算子前状态**按 dict/attr 路径解析；
  - 事件时刻取 STN 最早解并钉死；
- 事件在 operator 之后、递归规划其他任务之前写入分支资源副本，失败触发资源回溯。

## 4. 占用时序

```text
转移开始 t0：释放来源机位，hold 目标机位/升降梯
转移结束 t1：目标资源仍被 hold
正常回收飞机：hold 到 inf
入库飞机：升降梯 hold 到“入库”结束再 release
```

- 机位占用从转移开始，而不是到达时；
- 升降梯占用从牵引开始，而不是到达升降梯时；
- 这样转移过程中其他飞机的搜索看到目标资源已不可用。

## 5. 当前运行结果

```text
('降落',     'A01',                    0,    60)
('自行转移', 'A01', 'P1-1',            60,   240)
('降落',     'A02',                    200,  260)
('自行转移', 'A02', 'P1-2',            260,  440)
('牵引转移', 'A02', 'P1-2', 'ELEV_1',  440,  1040)
('入库',     'A02',                    1040, 1100)
Makespan: 1100
```

资源时间轴：

```text
P1-1   : [(0,0),(1,60),(0,inf)]            # 转移开始即占用
P1-2   : [(0,0),(1,260),(0,440),(1,inf)]   # 260 占用，440 牵引离开释放
ELEV_1 : [(0,0),(1,440),(0,1100),(1,inf)]  # 440 hold，1100 入库结束释放
ELEV_2 : [(0,0),(1,inf)]                   # 当前结果未使用
牵引车  : [(0,0),(9,440),(8,1040),(9,inf)]  # 9 台池化，440-1040 占用 1 台
```

## 6. 验证

```bash
cd "d:/HTN规划相关资料/HTN整理资料/TIR-Pyhop"
PYTHONIOENCODING=utf-8 python "test_case/case_大规模回收/pfile.py"
```

- 动作列表与 Makespan 1100；
- 机位/升降梯/牵引车时间轴与上表一致；
- 预占 `ELEV_1` 时资源层应改选 `ELEV_2`，并从 440 开始 hold；
- `case_t1_res` 等旧算例回归结果不变。

## 7. 未做 / 注意

- `M_入库布列` 仍用 `prev_et` 串行化入库飞机，两架升降梯不会在同一波内并发使用；
- `机库` 资源已建（容量 20），但尚未被动作需求使用；
- `mode='select'` 选位时仍按 `Duration` 检查可用区间，检查是保守的；
- 资源层的关联组（`group_of`）能力保留，但本算例当前未定义机位关联组。
