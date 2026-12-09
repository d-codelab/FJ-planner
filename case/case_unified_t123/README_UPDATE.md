# 本次更新：最新资源规则适配 + 路径层接口壳子

本版本基于 `origin/refactor-dev` 最新提交 `895bd63`，在该分支的资源规则、充电额度共享和场景配置基础上继续修改。

主要完成三件事：

1. T1/T2/T3 任务输入拆分；
2. T1/T2/T3 在当前资源规则下跑通；
3. 接入路径层接口壳子，并补充甘特图、简令程序。

---

## 1. 本次做了什么

### 1.1 任务输入拆分

删除原来的 `task_input.py`，改为：

```text
inputs/t1.py
inputs/t2.py
inputs/t3.py
```

每个文件提供：

```python
TASK_TYPE
ROOT_TASK
PARAMETERS
apply_state(state)
```

`pfile.py` 根据 `TASK_TYPE` 加载对应输入，也可以直接用环境变量：

```bash
TASK_TYPE=T1 python pfile.py
TASK_TYPE=T2 python pfile.py
TASK_TYPE=T3 python pfile.py
```

### 1.2 T1/T2/T3 跑通

当前结果：

| 任务 | Makespan | 说明 |
|---|---:|---|
| T1 | 1800 | 4 架单元降落、中转、升降通道、入库 |
| T2 | 1200 | 递归 `ProcessAvailable`，2 个 B 型起飞目标 |
| T3 | 7240 | 保障链、充电电压互斥、起飞、降落、回收 |

本次同时修正了：

- `ResourceDemand` 使用了不存在的资源种类 `牵引车`，改为实际的 `牵引设备`；
- T2 改为递归 `ProcessAvailable(type_sequence, index)`，不再需要同时实例化 `ac` 和 `to`；
- T2 的 `p_can_exit` 改为直接读取 `rules` 中的出位依赖。

### 1.3 充电资源

在最新资源规则基础上保留：

- 充电口按 270V / 115V 拆分；
- 同一物理充电口的共享额度 `charge_quota`；
- 每根 115V 电缆占两份 270V 额度。

额外增加电压互斥 `voltage_exclusion`：

- 每个物理充电口一把 115V 互斥锁；
- 270V 动作占用 270V 电缆，同时对 115V 锁占 1 个名额；
- 270V 动作要求同口下所有 115V 电缆从开始起空闲；
- 115V 动作要求锁满容量，才允许占用 115V 电缆；
- 多个 270V 可以并行预留，115V 等所有 270V 释放。

规则文件：

```text
rules/service_resource.json
```

### 1.4 甘特图与简令

新增两个只读取结果 JSON、不依赖规划算法的后处理程序：

```text
report/gantt.py
report/briefing.py
```

运行：

```bash
python report/gantt.py
python report/briefing.py
```

输出：

```text
output/gantt.html
output/briefing.html
output/briefing.md
```

`pfile.py` 会导出：

```text
output/result_T1.json
output/result_T2.json
output/result_T3.json
output/result.json
```

---

## 2. 路径层如何接

采用 A 方案：

> 规划器持有路径预留；路径层只做纯计算和干涉检查；路径层不保存全局状态。

### 2.1 调用位置

路径层只在移动算子内部调用：

```text
SelfTransfer -> move_mode='self'
TowTransfer  -> move_mode='tow'
```

调用顺序：

```text
1. 确定目标位置可用，得到候选 start
2. 构造 MoveRequest
3. 调用 state.path_service.estimate(request)
4. 不可行 -> 算子失败，规划器回溯
5. 可行 -> duration = result.duration
6. 把 result.segments 写入 state.path_reservations
7. 更新位置资源
8. pin_start_end(st, et, start, duration)
```

### 2.2 传给路径层的参数

核心字段：

```text
request_id
layout_version
move_mode
from_pos / to_pos
aircraft_id / aircraft_type / aircraft_size
wing_state
earliest_start
tug_type / tug_count
occupied_positions
path_reservations
zone_closures
```

其中：

- `occupied_positions` 不是只传 `slot_owner`，还要带机型、尺寸、展翼状态；
- `path_reservations` 是**已经排入计划**的路径占用，不只是当前正在移动的飞机；
- `zone_closures` 用于降落锁、弹射尾流区、升降通道、临时禁行区等。

### 2.3 路径层返回什么

```text
feasible
duration
path
segments
earliest_start
conflicts
reason
layout_version
```

`segments` 每段包含：

```text
segment_id
enter_time
exit_time
capacity
footprint
```

时间使用半开区间 `[enter_time, exit_time)`。  
第一版规划器只消费 `feasible` 和 `duration`，`segments` 写入状态，为后续路径冲突检查保留。

### 2.4 当前壳子

```text
path_service.py
```

提供 `FixedPathService`：

```text
SelfTransfer -> 180 秒
TowTransfer  -> 600 秒
```

它不做真实几何路径计算，默认所有 `from/to` 都可达。  
可以通过 `unreachable_pairs` 人为配置不可达点对，测试算子失败和回溯：

```python
FixedPathService(unreachable_pairs={('P1-5', 'C3')})
```

当前 `scenario.build_state()` 初始化：

```python
state.path_service = FixedPathService()
state.path_reservations = {}
state.layout_version = 'deck_v1'
```

### 2.5 后续替换真实路径层

真实路径层只需要实现同样的 `estimate(request) -> MoveResult`：

1. 读取 `layout_version` 对应布局；
2. 根据 `from/to、机型、模式、展翼状态、牵引车` 计算路径；
3. 用 `occupied_positions`、`path_reservations`、`zone_closures` 检查干涉；
4. 返回 `duration + path + segments`；
5. 不可行时返回 `feasible=False` 和冲突原因；
6. 规划器继续负责提交 `segments` 和回溯回滚。

路径层需要额外准备的几何数据：

- 工位坐标和朝向；
- 通道、交叉口和连接关系；
- 飞机 / 牵引车 footprint；
- 展翼 / 折叠后的占用范围；
- 净空和转弯半径；
- 禁行区、降落锁区、弹射尾流区。

详细接口契约见：

```text
case/case_unified_t123/路径层接口设计.md
```

---

## 3. 验证

已执行：

```bash
TASK_TYPE=T1 python pfile.py
TASK_TYPE=T2 python pfile.py
TASK_TYPE=T3 python pfile.py
python report/gantt.py
python report/briefing.py
```

结果：

```text
T1 makespan 1800
T2 makespan 1200
T3 makespan 7240
```

另外验证了：

- 270V 充电时 115V 接入被拒绝；
- 270V 释放后 115V 可以接入；
- 路径层不可达点对会让移动算子失败；
- 路径预留会写入 `state.path_reservations`。

---

## 4. 当前限制

- 路径层还是固定时长壳子，没有真实几何路径；
- 路径段 `segments` 已记录，但固定服务不检查路径冲突；
- `EnterHangar` / `Land` / `Takeoff` 还未接路径层；
- 路径层需要布局几何数据后才能做真实干涉计算。
