# 资源规则配置说明

规则从 `rules/` 目录读取，按类别拆成 6 个 JSON 文件。**改 JSON 即可调整筛选条件，不用改代码**；
`domain.py` 在启动时加载，重启规划即生效。

## 1. 文件清单

| 文件 | 管什么 |
|---|---|
| `slot_dependencies.json` | 工位进/出依赖、离开顺序组、区域互斥、展翼邻接 |
| `catapult.json` | 发车位干涉位置、冷却时间、相互间隔、使用偏好顺序 |
| `transfer_slot.json` | 转场位适配类型、干涉位置、型号到尺寸的对照 |
| `landing_area.json` | 回收区使用间隔、干涉位置、占用时长 |
| `wing_spread.json` | 原地展翼判定表 |
| `service_resource.json` | 充电额度共享、升降通道转运规则 |

所有文件必带两个字段：

```json
{
  "schema_version": 1,
  "rule_set": "slot_dependencies"
}
```

`rule_set` 必须与文件名对应，加载时会校验，写错会直接报错。

## 2. 工位依赖 `slot_dependencies.json`

按区域（`P1` / `P2` / `P3`）组织。每个区域支持这些字段：

| 字段 | 含义 |
|---|---|
| `wing_neighbors` | 展翼判定用的邻接对，双向自动补齐 |
| `exit_dependencies` | 出依赖：离开该工位前，这些工位必须全部空闲 |
| `entry_dependencies` | 进依赖：进入该工位前，这些工位必须已被占用 |
| `exit_order_groups` | 离开顺序组，同组内各工位分别校验自己的出依赖 |
| `mutex_pairs` | 互斥对：一个被占用时另一个也视为被占用 |

**出依赖和进依赖的区别**：

- 出依赖（`exit_dependencies`）——"我走之前，别人得先走"
  `"P1-5": ["P1-6", "P1-7"]` 表示 `P1-5` 要离开，`P1-6`、`P1-7` 必须先空出来。
- 进依赖（`entry_dependencies`）——"我进之前，别人得先进"
  `"P1-6": ["P1-5"]` 表示 `P1-6` 要进入，`P1-5` 必须先被占用。

空数组 `[]` 表示不需要等待任何工位。

## 3. 发车位 `catapult.json`

```json
"C1": {
  "interference_slots": ["P1-5", "P1-6", "P1-8", "P1-9", "P1-10"],
  "cooldown_s": 40,
  "separation_s": 40,
  "preference_cycle": ["C1", "C3", "C2", "C3", "C1", "C2"]
}
```

| 字段 | 含义 |
|---|---|
| `interference_slots` | 这些位置被占用时，本发车位不可用 |
| `cooldown_s` | 使用后自身冷却时间 |
| `separation_s` | 与相邻发车位之间的最小间隔 |
| `preference_cycle` | 偏好序列，循环取用 |

`preference_cycle` 的用法：第 1 次使用时优先第 1 项，第 2 次用第 2 项，用完从头再来。
若首选位不可用则按序列顺延；整条序列都不可用时，回退到按最早可用时间排序。

`preference_enabled` 置 `false` 可整体关闭偏好，只按时间排序。

## 4. 转场位 `transfer_slot.json`

```json
"unit_size_map": { "A": "large", "B": "small" },
"items": {
  "H1": { "compatible_types": ["small"], "interference_slots": ["P3-3"] }
}
```

`unit_size_map` 把单元型号映射到尺寸；`compatible_types` 用尺寸表达（`small` / `large`）。
要让某型号能停在某转场位，改 `compatible_types` 即可。

`interference_is_mutual` 为 `true` 时，干涉是双向的：A 干涉 B 就自动等价于 B 干涉 A，
不用两边都写。

## 5. 回收区 `landing_area.json`

| 字段 | 含义 |
|---|---|
| `usage_interval_s` | 两次使用之间的最小间隔 |
| `interference_slots` | 这些位置被占用时回收区不可用 |
| `occupancy_duration_s` | 单次占用时长 |

## 6. 展翼 `wing_spread.json`

`table` 按顺序匹配，先匹配先命中。

```json
{
  "name": "邻位有 B 且无 A",
  "neighbors": { "any_occupied_by_types": ["B"], "none_occupied_by_types": ["A"] },
  "allowed_types": ["B"]
}
```

| 条件字段 | 含义 |
|---|---|
| `any_occupied_by_types` | 邻位中至少有一个是该型号 |
| `none_occupied_by_types` | 邻位中不能出现这些型号 |
| `all_empty` | 所有邻位都空（含没有邻位的情况） |

`allowed_types` 是可原地展翼的型号列表，空数组表示一律不允许。

`neighbors_pending` 置 `true` 时跳过邻位判定，一律允许——对应文档里的"邻接待确认"。

## 7. 服务资源 `service_resource.json`

**充电额度共享**（已启用）：

```json
"charge_quota": {
  "enabled": true,
  "quota_unit": "270V",
  "cost_per_cable": { "270V": 1, "115V": 2 },
  "share_within": "physical_port",
  "physical_ports": {
    "CHG_P6": ["CHG_6_270", "CHG_6_115"]
  }
}
```

一根 115V 电缆占两份 270V 额度。`scenario.py` 把充电口按电压拆成独立实例，
`physical_ports` 再把这些实例归回同一个物理口——**同组成员共用一份供电额度**。

额度计算方式：

```
总额度 = Σ(该成员电缆根数 × 该电压成本)
已占用 = Σ((根数 - 当前可用量) × 成本)
能否接入 = 已占用 + 本次需要 <= 总额度
```

以 `CHG_P6` 为例：4 根 270V × 1 + 2 根 115V × 2 = **8**。若已占 4 根 270V（4 额度），
再来一根 115V（2 额度），4 + 2 = 6 ≤ 8，可以接入。

`enabled` 置 `false` 即整体关闭，回到各电压独立计时。未在 `physical_ports`
中登记的充电口不参与共享校验，直接放行。

**电压互斥**：

```json
"voltage_exclusion": {
  "enabled": true,
  "lock_capacity": 100
}
```

同一物理口内的 270V 与 115V 互斥：

- 270V 动作占用 270V 电缆，同时对 115V 锁占 1 个名额；
- 270V 动作要求同口下所有 115V 电缆从开始起空闲；
- 115V 动作要求锁满容量，才允许占用 115V 电缆；
- 多个 270V 可以并行预留，115V 等所有 270V 释放。

`lock_capacity` 取足够大的值，避免多个 270V 同时预留时因锁容量不足失败。
置 `enabled: false` 可关闭这层互斥，只保留共享额度。

**升降通道**：

```json
"elevator": { "capacity": 1, "transfer_duration_s": 600, "can_receive_unit": true }
```

单次转运 600 秒，占用满后才释放。

## 8. 规则怎么影响候选筛选

| 环节 | 用哪份规则 | 筛掉什么 |
|---|---|---|
| 工位候选（保障位） | `slot_dependencies` | 出依赖不满足、互斥冲突 |
| 中转位候选 | `slot_dependencies` | 进/出依赖不满足、互斥冲突 |
| 发车位候选 | `catapult` | 干涉位置被占用 |
| 转场位候选 | `transfer_slot` | 型号不适配、干涉位置被占用 |
| 回收区候选 | `landing_area` | 干涉位置被占用 |
| 原地展翼判定 | `wing_spread` | 邻位型号不允许 |
| 起飞冷却 | `catapult` | 冷却期与间隔未过 |
| 充电口候选 | `service_resource` | 共享额度不足 |

规则只做**初步筛选**（把明显不可用的排除掉），最终可行性仍由算子校验。

## 9. 改完怎么生效

直接改 JSON，重新运行 `pfile.py` 即生效。需要在不重启的情况下重载：

```python
import resource_rules
rules = resource_rules.reload_rules()
```

改错了会报错，错误信息会指出是哪个文件、哪个字段：

```
规则文件 catapult.json 不是合法 JSON：Expecting ',' delimiter
P1-99 依赖了未知工位 P1-88
```

## 10. 自检

```powershell
cd case\case_unified_t123
python -B resource_rules.py     # 打印各规则条目数
```
