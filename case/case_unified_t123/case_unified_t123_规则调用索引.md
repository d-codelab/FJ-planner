# case_unified_t123 规则调用索引

代码版本 `feature/unified-t2-recursive`（`1f6e423`）

## 规则怎么进 domain

1. `pfile.py` 启动时导入 `domain`，执行 `RULES = resource_rules.get_rules()`。T1、T2、T3 共用这个入口。[pfile.py 第 18 行](C:/Users/28454/Documents/Codex/FJ-planner/case/case_unified_t123/pfile.py:18) · [domain.py 第 18 行](C:/Users/28454/Documents/Codex/FJ-planner/case/case_unified_t123/domain.py:18)
2. `get_rules()` 首次调用 `load_rules()`，后续复用缓存。`load_rules()` 按固定清单读取同级 `rules/` 下的 6 个 JSON。[get_rules()](C:/Users/28454/Documents/Codex/FJ-planner/case/case_unified_t123/resource_rules.py:309) · [load_rules()](C:/Users/28454/Documents/Codex/FJ-planner/case/case_unified_t123/resource_rules.py:297)
3. `_read_json()` 以 UTF-8 打开文件，用 `json.load()` 解析。`ResourceRules` 校验 `rule_set` 和 `schema_version`，整理工位依赖等数据，最终由 `domain.RULES` 持有。[读取 JSON](C:/Users/28454/Documents/Codex/FJ-planner/case/case_unified_t123/resource_rules.py:38) · [ResourceRules](C:/Users/28454/Documents/Codex/FJ-planner/case/case_unified_t123/resource_rules.py:53)

## domain 在哪里调用

| `rules/` 下的文件 | 用途和代码位置 |
| --- | --- |
| `slot_dependencies.json` | 进出依赖、工位互斥和出位判断。[p_slot_deps_ok()](C:/Users/28454/Documents/Codex/FJ-planner/case/case_unified_t123/domain.py:1057) · [p_can_exit()](C:/Users/28454/Documents/Codex/FJ-planner/case/case_unified_t123/domain.py:1347) |
| `catapult.json` | 发车位干涉、冷却、间隔和跨区域偏好。[p_catapult_clear()](C:/Users/28454/Documents/Codex/FJ-planner/case/case_unified_t123/domain.py:346) · [free_catapult()](C:/Users/28454/Documents/Codex/FJ-planner/case/case_unified_t123/domain.py:372) · [Takeoff()](C:/Users/28454/Documents/Codex/FJ-planner/case/case_unified_t123/domain.py:916) |
| `transfer_slot.json` | 转场位的型号适配和干涉。[p_transfer_slot_ok()](C:/Users/28454/Documents/Codex/FJ-planner/case/case_unified_t123/domain.py:398) |
| `landing_area.json` | 回收区干涉和占用时长。[Land()](C:/Users/28454/Documents/Codex/FJ-planner/case/case_unified_t123/domain.py:884) |
| `wing_spread.json` | 原地展翼判定。[p_wing_clear_here()](C:/Users/28454/Documents/Codex/FJ-planner/case/case_unified_t123/domain.py:294) |
| `service_resource.json` | 充电电压组互斥与组整体可用起点。[earliest_charge_start()](C:/Users/28454/Documents/Codex/FJ-planner/case/case_unified_t123/domain.py:166) |

以 T2 出位为例，`p_can_exit()` 从 `RULES.exit_deps('P1-5')` 取到 `P1-6` 和 `P1-7`，再查 `state.slot_owner`。两个位置都空闲才允许出位。[P1-5 的 JSON 配置](C:/Users/28454/Documents/Codex/FJ-planner/case/case_unified_t123/rules/slot_dependencies.json:61)

**运行时只读。** 六个 JSON 都是仓库中的配置文件。修改后重新运行 `pfile.py` 即可重新加载。具体字段是否参与规划，以 `domain.py` 的调用为准。
