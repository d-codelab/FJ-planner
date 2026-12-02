# case_t1 —— T1 大规模回收可执行用例

## 内容

- `domain_t1.py`：T1 领域知识（复合任务、分解方法、原子操作符）
- `slot_allocator.py`：资源层机位分配接口占位实现
- `pfile_t1.py`：3 波 × 每波 4 架、每波 1 架入库的问题实例
- `result_*.txt`：每次运行生成的规划结果
- `gantt_chart_*.png`：甘特图（可选）

## 运行

在 `FJ-planner` 项目根目录下：

```bash
python test_case/case_t1/pfile_t1.py
```

Windows 控制台如果中文乱码：

```bash
set PYTHONIOENCODING=utf-8
python test_case/case_t1/pfile_t1.py
```

需要看分解/回溯细节时：

```bash
set PLAN_VERBOSE=3
python test_case/case_t1/pfile_t1.py
```

## 当前模型

- 波次：W1/W2/W3，降落起始 0/1800/3600 秒，间隔 300 秒；
- 每波 4 架，第 4 架入库；
- 所有飞机降落后自行滑到舰首临时位；
- 入库飞机从临时位牵引到 `ELEV_1`，再执行入库动作：位置改为 `HANGAR`、释放升降梯；
- 降落 60 秒、自行转移 180 秒、牵引 600 秒；
- 资源简化表示：阻拦索 1、降落区 1、牵引车 2。

预期最后一条动作：

```text
('EnterHangar', 'A12', 5340, 5340)
```

## 简化点（后续替换）

- 机位由资源层接口 `slot_allocator.find_free_slot(state, aircraft, kind)` 返回；
  域方法拿到 ID 后，通过 `ReserveSlot` 预留，并把 ID 作为 `Transfer` 的终点参数；
- 资源种类和容量是示例值，后续按 `资源描述1.0` 替换；
- 未启用着陆区被占用/清空着陆区分支；
- 入库动作暂按 0 时长，后续可改为升降梯运行时间。
