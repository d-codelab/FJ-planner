# case_t2_json_rules —— 用 JSON 管理实例化偏好

这个算例不在 domain 里写死实例化 provider，而是把候选筛选、排序、随机策略放到 `rules.json` 中。

## 1. 文件

- `domain.py`：解析 `rules.json`，为每条规则生成 provider 并注册给规划器；
- `pfile.py`：状态、机位资源、根任务；从 `rules.json` 读取默认规则名；
- `rules.json`：实例化规则配置；
- `README.md`：本说明。

## 2. 运行

```bash
cd FJ-planner
python case/case_t2_json_rules/pfile.py
```

当前结果：

```text
('TowTransfer', 'A01', 'T01', 0, 600)
('TowTransfer', 'A02', 'T02', 600, 1200)
('TowTransfer', 'B01', 'T03', 0, 600)
('TowTransfer', 'B02', 'T04', 600, 1200)
```

## 3. rules.json 结构

```json
{
  "default_rule": "slot_by_depth",
  "rules": {
    "slot_by_depth": {
      "filters": [
        {"field": "role", "op": "eq", "value": "target"}
      ],
      "sort": [
        {"field": "depth", "order": "asc"}
      ],
      "shuffle": false
    },
    "slot_random": {
      "filters": [
        {"field": "role", "op": "eq", "value": "target"}
      ],
      "sort": [],
      "shuffle": true
    }
  }
}
```

字段含义：

| 字段 | 含义 |
|---|---|
| `default_rule` | 默认使用的实例化规则 |
| `filters` | 对候选值逐条过滤 |
| `sort` | 对候选值排序，越靠后优先级越高 |
| `shuffle` | 是否在排序后随机打乱 |
| `limit` | 可选，只保留前 N 个候选 |

## 4. provider 如何生成

`domain.py` 读取 JSON 后，为每条规则生成 provider：

```python
for rule_name, config in RULES['rules'].items():
    TIR_Pyhop.declare_instantiation_rules(
        **{rule_name: _make_rule_provider(config)}
    )
```

provider 的候选范围来自：

```python
spec['variable'].values
```

也就是第一步按飞机型号筛选出的合法机位域。

然后按 JSON 配置：

```text
过滤 → 排序 → 随机 → 截断
```

## 5. 当前支持的规则字段

过滤字段：

- `role`：`target` / `temp`；
- `type`：机位允许的飞机型号；
- `depth`：机位深度；
- `available`：当前是否空闲；
- `order`：在起飞顺序中的位置。

比较操作：

- `eq`
- `ne`
- `in`
- `not_none`

## 6. 如何新增规则

在 `rules.json` 里新增一条：

```json
"slot_shallow_available": {
  "filters": [
    {"field": "role", "op": "eq", "value": "target"},
    {"field": "available", "op": "eq", "value": true}
  ],
  "sort": [
    {"field": "depth", "order": "asc"}
  ],
  "shuffle": false
}
```

然后把任务使用的规则名切换成它：

```python
state.slot_rule = 'slot_shallow_available'
```

或者在 `rules.json` 修改：

```json
"default_rule": "slot_shallow_available"
```

## 7. 当前限制

- 规划器一次只支持一个 `Instantiation` spec；
- 规则 provider 只返回候选，不保证候选最终可用；
- `TowTransfer` 仍然会检查机位资源时间轴，失败时换下一个候选；
- 目前规则只作用于机位变量，后续可扩展到其他变量类型。
