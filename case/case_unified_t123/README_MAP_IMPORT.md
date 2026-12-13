# 甲板地图驱动场景说明

本文件说明 `case_unified_t123` 如何读取甲板编辑器生成的 map JSON，并把它转换成规划器 state。

---

## 1. 输入文件

甲板编辑器导出的文件形如：

```text
福建舰.map*.json
```

当前默认取 case 目录下最新的：

```text
*.map*.json
```

地图格式：

```json
{
  "format": "deck-map",
  "map": {
    "version": 3,
    "mapName": "福建舰",
    "points": [...],
    "areas": [...],
    "tags": [...]
  }
}
```

---

## 2. 总体调用链

```text
pfile.py
  -> scenario.build_state()
     -> deck_map.load_deck_map()
        -> 找最新地图
        -> normalize_map()
        -> rules_from_scene()
     -> scenario_map.build_state_from_scene()
        -> 生成 Resource_List 和 state
  -> state_input.apply_task_state()
  -> TIR_Pyhop.plan()
```

对应文件：

| 文件 | 作用 |
|---|---|
| `deck_map.py` | map JSON -> DeckScene，并生成规则 |
| `scenario_map.py` | DeckScene -> state |
| `scenario.py` | 公共入口、legacy 回退 |
| `resource_rules.py` | 规则加载；默认从 map 生成 |
| `state_input.py` | 任务初始位置和时间字段 |
| `inputs/`（后续） | T1/T2/T3 任务输入 |

---

## 3. deck_map.py

### 3.1 读取地图

```python
scene = deck_map.load_deck_map()
```

内部：

1. `default_map_path()` 用 `glob('*.map*.json')` 找最新文件；
2. 校验 `format == 'deck-map'`；
3. 校验 `map.version == 3`；
4. 读取 `map.tags`，建立 tag id -> 名称表；
5. 展平：

```text
points
areas
areas[].stack.nodes
```

### 3.2 实体分类

| 地图内容 | 规划资源 |
|---|---|
| `资源类型/起飞准备位` | `prep` |
| `资源类型/直升机位` | 忽略，暂不参与固定翼 |
| `资源类型/油口` | `fuel_port` |
| `资源类型/充电口` | `charge_port` |
| `资源类型/起飞区域` | `catapult` |
| `资源类型/升降梯` | `elevator` |
| `资源类型/降落区` | `landing` |
| `临时停机位` | `slot.temp = True` |
| `一站式保障` | `slot.one_stop = True` |
| `清障侧位` | 目前不单独标注 |

### 3.3 ID 规则

```text
机位：P1-1 / P2-1 / P3-1
起飞准备位：T1 / T2 / T3
起飞位：C1 / C2 / C3
升降梯：E1 / E2
降落区：LAND_1（地图名“降落区”）
油口：oil-1 ~ oil-13
充电口：chg-1 ~ chg-11
```

充电口继续拆分：

```text
chg-1
  -> chg-1_270
  -> chg-1_115
```

### 3.4 覆盖关系

油口和充电口上的：

```text
覆盖位置
```

会反向填入机位：

```python
slot['fuel_ports']
slot['charge_piles']
```

### 3.5 规则生成

`rules_from_scene(scene)` 从 tags/attributes 生成：

```text
slot_dependencies
catapult
landing_area
transfer_slot
wing_spread
service_resource
```

当前地图生成结果：

```text
工位出依赖：32
工位进依赖：0
互斥对：4
展翼邻接：19
发车位：3
转场位：0
回收区：1
充电组：11
```

地图编辑器的 `依赖` 属性会先解析 `stack-xxx` 到机位名，再作为机位出依赖使用。  
当前解析出 32 条出依赖；`进依赖` 仍为 0。

---

## 4. scenario_map.py

`build_state_from_scene(scene, task_type, aircraft_specs, reusable)` 负责生成 state。

### 4.1 位置资源

- 机位：`工位`，容量来自地图 `容量`；
- T1/T2/T3：`机位`，role=`prep`；
- C1/C2/C3：`发车位`，role=`catapult`；
- E1/E2：`升降梯`；
- 降落区：`回收区`，role=`landing`。

### 4.2 能源接口

- 油口：`能源接口A`，容量 1；
- 充电口：`能源接口B`，按电压拆成 270V/115V 实例；
- 电缆数来自地图 `规格/.../电缆数`。

### 4.3 state 索引

```python
state.slot_ids
state.temp_slot_ids
state.one_stop_slot_ids
state.sideline_slot_ids
state.elevator_ids
state.catapult_ids
state.landing_area_ids
state.active_slot_ids
state.charge_pile_resources
state.fuel_port_resources
state.layout
state.deck_scene
```

当前值：

```text
机位：41
临时位：18（P1-8~P1-25）
一站式位：7（P1-1~P1-7）
起飞位：C1/C2/C3
升降梯：E1/E2
降落区：LAND_1
油口：oil-1~oil-13
充电组：11
```

---

## 5. 规则加载

`resource_rules.py` 默认从地图生成规则：

```text
deck_map.rules_from_scene(scene)
  -> ResourceRules
  -> domain.RULES
```

`rules/*.json` 保留为旧版回退：

```bash
SCENARIO_SOURCE=legacy python pfile.py
```

也可以在环境变量中显式指定：

```bash
RULES_SOURCE=legacy python pfile.py
```

当前 map 规则实际为：

```text
充电组 11 个
发车位 C1/C2/C3
回收区 LAND_1
展翼邻接 19
互斥对 4
```

---

## 6. T1/T2/T3 输入

地图只定义船场景，任务差异放在：

- `task_input.py`；
- `state_input.py`。

当前 T1/T2/T3 都已用地图场景跑通：

| 任务 | Makespan |
|---|---:|
| T1 | 1800 |
| T2 | 3600 |
| T3 | 7240 |

### T2 说明

T2 不再假设飞机已经完成保障：

- 删除了 `aircraft_flags`；
- `TowTransfer` 不再检查 `fueled/armed/ins_aligned`；
- T2 只负责把飞机从初始机位转移到保障位/目标位。

---

## 7. 运行

```bash
cd FJ-planner/case/case_unified_t123

# 默认地图场景
python pfile.py

# 旧手写场景
SCENARIO_SOURCE=legacy python pfile.py
```

`pfile.py` 当前仍是手动修改 `TASK_TYPE`（T1/T2/T3）。

---

## 8. 当前限制

- 地图 `依赖` 属性已作为机位出依赖使用；`进依赖` 仍为空；
- H1~H5 作为直升机位，暂不参与固定翼规划；
- C1/C2/C3 已读取干涉关系，C1 内部的 P1-16~P1-25 作为临时机位参与；
- 一站式位按地图标签启用，当前是 P1-1~P1-7；
- 清障位不单独配置，`state.sideline_slot_ids` 先取所有非临时机位，具体候选在 domain 中过滤；
- 路径层当前仍是 `FixedPathService` 固定 180/600 壳子；
- 油口/充电口覆盖关系已从地图读取，但地图规则细节仍需要继续校验。


## 9. 结果文件

规划与可视化结果统一保存在：

```text
case_unified_t123/result/
```

每次运行按任务覆盖：

```text
result/gantt_T1.png
result/gantt_T2.png
result/gantt_T3.png
result/briefing_T1.txt
result/briefing_T2.txt
result/briefing_T3.txt
```

不会再在 case 根目录生成大量带时间戳的 `gantt_*.png` / `briefing_*.txt`。
