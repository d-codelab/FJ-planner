# case_t1_res —— 基于 case_hs 资源描述的 T1 算例

## 内容

- `domain.py`：T1 大规模回收领域知识（3 波 × 4 架、每波 1 架入库）
- `slot_allocator.py`：按 `case_hs/pfile.py` 的机位、进出依赖、区域互斥分配机位
- `pfile.py`：复用 `case_hs.pfile` 的资源初值，补充波次、飞机和升降梯位
- `result_*.txt` / `gantt_chart_*.png`：运行产物

## 运行

在 `FJ-planner` 根目录：

```bash
python test_case/case_t1_res/pfile.py
```

Windows 控制台中文乱码时：

```bash
set PYTHONIOENCODING=utf-8
python test_case/case_t1_res/pfile.py
```

## 资源衔接

- 机位：`case_hs.pfile` 的 `P1-1`～`P1-12`；
- 进依赖、出依赖、区域互斥：直接使用 `case_hs.pfile` 的 `slot_entry_dependencies`、`slot_exit_dependencies`、`slot_mutex_pairs`；
- 降落：占 `着陆区` 资源；
- 牵引：占 `牵引车` 资源；
- 升降梯：资源描述里暂未列出，`pfile` 补了一个 `ELEV_1` 单容量机位；
- 油口、充电口资源保留在 `Resource_List` 中，T1 暂不使用。

## 当前流程

- 所有飞机降落 → 资源规则分配舰首临时位 → 自行转移；
- 入库飞机 → 分配 `ELEV_1` → 牵引 → 入库动作（位置改 `HANGAR`、释放升降梯）；
- 机位分配遵循进依赖（前序机位已占用）、出依赖（相关机位空闲）和区域互斥。
