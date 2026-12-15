# FJ-planner

舰载机出动回收保障任务规划器，基于 HTN（分层任务网络）、时态约束网络（STN）和资源时间轴，对甲板机位、保障资源、起飞位、降落区和牵引设备进行联合规划。

当前主分支：`feature/unified-t2-recursive`

---

## 1. 项目主要结构

```text
FJ-planner/
  htn_planner/                      规划器核心
    TIR_Pyhop.py                    偏序 HTN 规划、实例化候选、时态/资源检查、搜索日志接入
    plan_utils.py                   规划器调试/结果辅助函数
    search_log.py                   结构化搜索日志（PROGRESS / FAIL / END）
    README.md                       规划器接口与行为说明

  process_module/                   时态与资源过程模块
    temporal_process.py             STN / Floyd-Warshall 时态约束一致性检查
    resource_process.py             ResourceModel、资源时间轴和可用区间计算
    navigate_process.py             路径/导航辅助过程
    search_guide_module.py          搜索引导辅助过程
    task_feature_process.py         任务特征辅助过程

  case/                             规划算例
    case_unified_t123/              主算例：甲板地图驱动的 T1/T2/T3 统一算例
    case_t2_binding/                T2 变量实例化绑定示例
    case_t2_json_rules/             JSON 配置实例化偏好示例
    case_大规模回收/                早期 T1 大规模回收示例

  utils/                            通用辅助工具
    domain_tree_html.py             领域树 HTML 可视化辅助

  resource_selection_preferences.example.json
  资源处理说明.md
  .gitignore
```

---

## 2. 主算例 `case/case_unified_t123`

`case_unified_t123` 使用甲板编辑器导出的地图 JSON 作为船场景和规则来源，包含三个任务：

| 任务 | 顶层任务 | 当前结果 |
|---|---|---|
| T1 大规模回收 | `LargeScaleRecovery` | 27 架、9×3；Makespan 10500 |
| T2 起飞准备 | `TakeoffPreparation` | 24 架、8×3；Makespan 10200；输出 `takeoff_order` |
| T3 波次轮转 | `WaveRotation` | 24 架、8×3；特殊情况输入跑通，Makespan 32040，约 210s |

主要文件：

```text
case/case_unified_t123/
  pfile.py                  启动入口，选择 TASK_TYPE = 'T1' / 'T2' / 'T3'
  scenario.py               公共船场景入口
  deck_map.py               map JSON -> DeckScene / 规则
  scenario_map.py           DeckScene -> planner state
  resource_rules.py         地图规则对象
  domain.py                 T1/T2/T3 谓词、provider、方法、操作符
  path_service.py           路径层接口壳子
  task_input.py             T1/T2/T3 飞行计划 / 起飞顺序配置
  state_input.py            各任务初始位置与时间字段
  takeoff_order.py          T2 最终布列 -> 起飞顺序后处理
  map/福建舰.map.json        甲板编辑器导出的地图
  editor/甲板编辑器V9.4.html 地图编辑器
  docs/                     地图导入、路径层、领域设计等说明
  tools/
    report_viewer.html      浏览器端导入 result JSON 生成甘特图和简令
    check_fields.py         检查 domain 与 scenario 字段名是否一致
    result_io.py            旧版 Python 结果读取脚本（可选）
    gantt.py                旧版 Python 甘特图命令行（可选）
    briefing.py             旧版 Python 简令命令行（可选）
    gantt_render.py         旧版 Python 甘特图绘制
    briefing_render.py      旧版 Python 简令文本构建
```

### 场景与规划链路

```text
map/福建舰.map.json
  -> deck_map.load_deck_map()
     -> normalize_map()
     -> rules_from_scene()
  -> scenario_map.build_state_from_scene()
  -> state_input.apply_task_state()
  -> task_input 提供任务输入
  -> domain.py 注册方法/算子/实例化规则
  -> htn_planner.TIR_Pyhop.plan()
  -> result/result_T*.json
  -> tools/report_viewer.html（浏览器端甘特图 + 简令）
```

规则默认从地图 tags/attributes 生成，不再读取旧的 `rules/*.json`。

---

## 3. 规划器核心 `htn_planner`

- 偏序 HTN 规划：`seek_plan`、`search_methods`、`search_operators`
- 原子任务参数实例化：`Instantiation` + provider 候选循环
- 时态网络：与 `process_module/temporal_process.py` 协作检查 STN 一致性
- 资源时间轴：通过 `ResourceModel.calculate_available_time()` / `update_timeline()` 维护资源占用
- 回溯统计：`get_backtrack_stats()`
- 搜索日志：`plan(..., log_path=...)` 启用，默认由 `pfile.py` 写入 `result/plan_T*.log`

相关文档：[htn_planner/README.md](htn_planner/README.md)

---

## 4. 主要输出

运行 T1/T2/T3 统一算例：

```bash
cd FJ-planner/case/case_unified_t123
python pfile.py
```

输出：

```text
result/result_T1.json
result/result_T2.json
result/result_T3.json
result/plan_T1.log
result/plan_T2.log
result/plan_T3.log
```

T2 结果额外包含：

```json
{
  "takeoff_order": {
    "type_sequence": ["B", "B", "..."],
    "zone_priority": ["P3", "P2", "P1"],
    "sequence": ["B09", "B13", "..."],
    "details": [
      {"order": 1, "aircraft": "B09", "type": "B", "zone": "P3", "position": "P3-1"}
    ]
  }
}
```

T2 起飞顺序约束：

1. 输出型号序列必须等于 `T2_TAKEOFF_ORDER`；
2. 地图机位出依赖必须满足；
3. 跨区域优先级 `T2_ZONE_PRIORITY = ('P3', 'P2', 'P1')` 作为候选偏好；
4. 必要时回溯，避免贪心导致后续无解。

浏览器端查看：

```text
打开 case/case_unified_t123/tools/report_viewer.html
导入 result/result_T*.json
```

---

## 5. 其他算例

### `case/case_t2_binding`

T2 起飞准备的变量实例化示例：飞机保留在 `state.aircraft`，目标机位作为变量，在 `TowTransfer` 执行前由实例化规则选择目标机位。

### `case/case_t2_json_rules`

把实例化候选的筛选、排序、随机策略放到 `rules.json`，由 `domain.py` 生成 provider。

### `case/case_大规模回收`

早期 T1 大规模回收算例，保留用于参考和回归对比。

---

## 6. 运行说明

当前主算例通过 `pfile.py` 顶部的 `TASK_TYPE` 选择任务：

```python
TASK_TYPE = 'T1'   # 或 'T2' / 'T3'
```

常用环境变量：

```bash
PLAN_LOG=0 python pfile.py          # 关闭搜索日志
PLAN_LOG=result/my.log python pfile.py
PLAN_LOG_EVERY=100 python pfile.py
PLAN_LOG_DETAIL=1 python pfile.py
PLAN_MAX_NODES=5000 python pfile.py
```

字段检查：

```bash
cd FJ-planner/case/case_unified_t123
python tools/check_fields.py
```

---

## 7. 当前限制

- T3 当前通过“W1 全部为区域3飞机”的特殊输入跑通，尚未自动读取 T2 `takeoff_order`；
- T3 的 `SelfTransfer` 尚未检查机位出依赖 `p_can_exit`；
- T3 24 架搜索仍较重，当前约 210 秒；
- 路径层当前为固定时长壳子，不计算真实几何路径；
- 降落与牵引的全局互斥尚未实现。
