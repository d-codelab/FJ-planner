# case_unified_t123 —— 甲板地图驱动的 T1/T2/T3 统一算例

本 case 使用甲板编辑器导出的 map JSON 作为船场景和规则来源。

- **T1 大规模回收**：`LargeScaleRecovery`
- **T2 起飞准备**：`TakeoffPreparation`
- **T3 波次轮转**：`WaveRotation`

---

## 1. 目录结构

```text
case_unified_t123/
  README.md                 本文件
  scenario.py               公共船场景入口
  deck_map.py               map JSON -> DeckScene / 规则
  scenario_map.py           DeckScene -> planner state
  resource_rules.py         地图规则对象
  domain.py                 T1/T2/T3 谓词、provider、方法、操作符
  path_service.py           路径层接口壳子
  pfile.py                  启动文件
  task_input.py             T1/T2/T3 飞行计划/起飞顺序
  takeoff_order.py          T2 最终布列 -> 起飞顺序后处理
  state_input.py            任务初始位置和时间字段
  tools/
    report_viewer.html      浏览器端结果查看器（导入 JSON 生成甘特图和简令）
    check_fields.py         检查 domain 与 scenario 字段名是否一致
    result_io.py            旧版 Python 结果读取脚本（可选，pfile 不再调用）
    gantt.py                旧版 Python 甘特图命令行（可选）
    briefing.py             旧版 Python 简令命令行（可选）
    gantt_render.py         旧版 Python 甘特图绘制
    briefing_render.py      旧版 Python 简令文本构建
  map/
    福建舰.map.json          甲板编辑器导出的地图
  editor/
    甲板编辑器V9.4.html      地图编辑器
  docs/
    README_MAP_IMPORT.md    地图导入与规则生成说明
    路径层接口设计.md
    地图导入差异报告.md
    T2_slot_scan_recursive.md
    简令大致格式.md
  result/                   运行结果（自动生成，不提交）
```

---

## 2. 场景读取链路

```text
pfile.py
  -> scenario.build_state()
     -> deck_map.load_deck_map()
        -> 读取 map/福建舰.map.json
        -> normalize_map()
        -> rules_from_scene()
     -> scenario_map.build_state_from_scene()
  -> state_input.apply_task_state()
  -> TIR_Pyhop.plan()
```

规则默认从地图 tags/attributes 生成，不再读取旧的 `rules/*.json`。

---

## 3. 地图资源

当前地图：

```text
机位：42
临时位：18
非临时保障位：24
一站式位：7（P1-1~P1-7）
起飞位：C1/C2/C3
升降梯：E1/E2
降落区：LAND_1（地图名“降落区”）
油口：oil-1 ~ oil-13
充电口：chg-1 ~ chg-11，拆成 270V/115V 实例
H1~H5：直升机位，暂不参与固定翼
```

地图编辑器里的：

```text
依赖
```

会解析为机位的出依赖。当前地图生成 32 条出依赖。

---

## 4. 任务输入

| 文件 | 内容 |
|---|---|
| `task_input.py` | T1 波次、T2 起飞顺序、T3 波次飞行计划 |
| `state_input.py` | 每个任务的初始位置、T1/T3 时间字段 |

当前 map 场景下的运行情况：

| 任务 | Makespan | 说明 |
|---|---:|---|
| T1 | 10500 | 27 架、9×3 |
| T2 | 10200 | 24 架、8×3；规划后生成 `takeoff_order` |
| T3 | 32040 | 24 架、8×3；特殊情况：W1 全部为区域3飞机，约 210s |

T2 不预设保障状态，`TowTransfer` 也不检查 `fueled/armed/ins_aligned`；  
T2 只负责把飞机转移到保障位/目标位。

当前 T3 的初始布列已按 `result_T2.json` 的最终布列手动同步。  
T3 的波次输入目前是**特殊情况预置输入**：

- W1：区域3的全部 8 架飞机（按 P3 出依赖顺序排列），先清空 `LAND_1` 的 P3 干涉区；
- W2/W3：其余飞机沿用 T2 `takeoff_order` 的相对顺序，按 8 架一组分配；
- T3 尚未自动读取 T2 结果，后续如果正式接入，需要再增加读取/生成步骤。

为跑通该特殊情况，同时做了几处支撑性调整：

- T3 落机后的 `support_slot_for_tow` 不再选择临时位或 `LAND_1` 干涉区（P3）机位；
- 没有不阻碍降落的空闲保障位时，T3 落机后先停在临时位，不强行拖入 P3；
- `temp_slot` 候选增加了机位布局依赖过滤；
- 时态网络深拷贝改为快速复制，分支失败不再重复备份整张矩阵；
- 规划器提高递归深度限制，避免深搜索末尾触发 `RecursionError`。

### T2 起飞顺序 `takeoff_order`

T2 规划阶段不预设目标位起飞顺序；规划完成后，`pfile.py` 调用
`takeoff_order.build_takeoff_order()`，从 `FINAL_STATE` 的最终机位生成起飞顺序。

约束分三层：

- **机型序列是硬约束**：输出第 `i` 架飞机的型号必须等于 `task_input.T2_TAKEOFF_ORDER[i]`；
- **地图出依赖是硬约束**：如果机位 `A` 出现在机位 `B` 的 `RULES.exit_deps(B)` 中，
  且两个机位都停有飞机，则 `A` 上的飞机必须先于 `B` 上的飞机；
- **区域优先级是候选偏好**：默认 `task_input.T2_ZONE_PRIORITY = ('P3', 'P2', 'P1')`，
  在同型号、依赖已满足的候选飞机中按此顺序优先；必要时回溯，避免贪心导致后续无解。

T2 最终布列中已经停在目标位的 A 型飞机也会参与排序，即使它没有 `TowTransfer` 动作。  
该顺序输出到 `result/result_T2.json` 的 `takeoff_order` 字段，并在 `pfile.py` 控制台打印。
它不等同于 T2 的 `TowTransfer` 动作顺序。

---

## 5. 路径层

`path_service.py` 当前提供固定时长壳子：

```text
SelfTransfer -> 180 秒
TowTransfer  -> 600 秒
```

`SelfTransfer` / `TowTransfer` 会构造 `MoveRequest` 并调用：

```python
state.path_service.estimate(request)
```

返回的 `segments` 写入 `state.path_reservations`，回溯时随 state 回滚。

完整接口见 [docs/路径层接口设计.md](docs/路径层接口设计.md)。

---

## 6. 运行

```bash
cd FJ-planner/case/case_unified_t123
python pfile.py
```

`pfile.py` 当前通过：

```python
TASK_TYPE = 'T1'   # 或 T2 / T3
```

选择任务。

## 6.1 搜索日志

运行 `pfile.py` 时默认把搜索过程写入：

```text
result/plan_T1.log
result/plan_T2.log
result/plan_T3.log
```

日志格式：

- `PROGRESS`：搜索节点、耗时、深度、剩余任务、回溯次数、高频失败原因和高频尝试任务；
- `FAIL`：失败的任务、参数、原因（如 `no_instantiation_candidate`、`resource_unavailable`、`temporal_inconsistent`）；
- `END`：搜索结束状态（成功 / 失败 / 节点超限）。

可通过环境变量控制：

```bash
PLAN_LOG=0 python pfile.py          # 关闭日志
PLAN_LOG=result/my.log python pfile.py
PLAN_LOG_EVERY=100 python pfile.py  # 每 100 个节点强制输出一条 PROGRESS
PLAN_LOG_DETAIL=1 python pfile.py   # FAIL 行附带详情
PLAN_MAX_NODES=5000 python pfile.py # 搜索节点超限后停止，避免一直跑
```

检查 domain 读取的 state / 资源字段是否与 scenario 构造的字段一致：

```bash
python tools/check_fields.py
```

---

## 7. 结果文件

所有结果统一写入：

```text
result/
```

规划成功后 `pfile.py` 只导出与规划器无关的结果 JSON，不再用 Python 生成甘特图和简令：

```text
result/result_T1.json
result/result_T2.json
result/result_T3.json
```

结果 JSON 包含：

```text
task_type
makespan
base_time
actions
resources_init
resources_final
```

T2 额外包含：

```text
takeoff_order
  type_sequence
  zone_priority
  sequence
  details（order / aircraft / type / zone / position）
```

例如：

```json
"takeoff_order": {
  "type_sequence": ["B", "B", "A", "..."],
  "zone_priority": ["P3", "P2", "P1"],
  "sequence": ["B09", "B13", "B07", "..."],
  "details": [
    {"order": 1, "aircraft": "B09", "type": "B", "zone": "P3", "position": "P3-1"}
  ]
}
```

## 7.1 浏览器端查看器（甘特图 + 简令）

直接用浏览器打开：

```text
tools/report_viewer.html
```

然后点击“选择 result JSON”或把 `result/result_T1.json`、`result_T2.json`、`result_T3.json` 拖进页面。页面完全在浏览器本地解析 JSON，不需要 Python，也不需要安装额外依赖。

页面提供：

- **甘特图**：按飞机展示动作条，可勾选“显示资源占用行”，支持下载 `gantt_T*.svg`；
- **简令**：按当前结果 JSON 生成与 Python 版格式一致的简令，支持下载 `briefing_T*.txt`；
- 切换 T1/T2/T3 只需重新导入对应的结果 JSON，不需要重新运行规划。

因此可以把 `result_T3.json` 单独交给用户，用浏览器打开 `report_viewer.html` 即可重新生成甘特图和简令。

`tools/` 下的旧版 Python 后处理脚本仍保留作为可选备份，`pfile.py` 不再自动调用它们。

---

## 8. 当前限制

- H1~H5 直升机位暂不参与固定翼规划；
- 地图当前没有进依赖，只有出依赖；
- 机队已扩到 27 架（T1）/ 24 架（T2/T3）；T3 24 架搜索仍较重（当前约 210s）；
- T3 初始布列已按当前 T2 结果手动同步，但 T3 波次目前是特殊情况预置输入，
  尚未自动读取 T2 的 `takeoff_order`；
- T3 当前通过“W1 全部为区域3飞机”的特殊输入跑通，尚未验证 T2 完整顺序直接驱动 T3；
- T3 的 `SelfTransfer` 目前仍不检查机位出依赖（`p_can_exit`）；
- 路径层仍是固定时长，不计算真实几何路径；
- 降落与牵引的全局互斥尚未实现。
