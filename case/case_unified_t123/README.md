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
  state_input.py            任务初始位置和时间字段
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

当前三个任务在 map 场景下均可运行：

| 任务 | Makespan |
|---|---:|
| T1 | 1800 |
| T2 | 3600 |
| T3 | 7240 |

T2 不预设保障状态，`TowTransfer` 也不检查 `fueled/armed/ins_aligned`；  
T2 只负责把飞机转移到保障位/目标位。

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

---

## 7. 结果文件

所有甘特图和简令统一写入：

```text
result/
```

固定命名并覆盖：

```text
result/gantt_T1.png
result/gantt_T2.png
result/gantt_T3.png
result/briefing_T1.txt
result/briefing_T2.txt
result/briefing_T3.txt
```

---

## 8. 当前限制

- H1~H5 直升机位暂不参与固定翼规划；
- 地图当前没有进依赖，只有出依赖；
- 24 个保障位已经具备，但机队仍为 8 架；
- 路径层仍是固定时长，不计算真实几何路径；
- 降落与牵引的全局互斥尚未实现。
