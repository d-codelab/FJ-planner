# case_t1_res —— 自包含的 T1 大规模回收算例

## 内容

- `domain.py`：T1 领域知识（3 波 × 4 架、每波 1 架入库），含机位选择函数
- `pfile.py`：区域 1 的机位、进出依赖、区域互斥、油口/充电口数据和波次输入
- `result.txt`：一次运行结果
- `README.md`：本说明

不依赖 `case_hs`，也不包含甘特图等其他生成文件。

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

- 机位：`P1-1`～`P1-12`，另补一个单容量 `ELEV_1`；
- 进依赖：前一个机位已占用后，后一个机位才允许进入；
- 出依赖：相关机位空闲后，飞机才能离开；
- 区域互斥：`P1-3 ↔ P1-11`、`P1-4 ↔ P1-12`；
- 降落占 `着陆区`，牵引占 `牵引车`；
- 油口、充电口数据保留在 `Resource_List` 中，T1 暂不使用。

## 当前流程

- 所有飞机降落 → 资源规则分配舰首临时位 → 自行转移；
- 入库飞机 → 分配 `ELEV_1` → 牵引 → 入库动作（位置改 `HANGAR`、释放升降梯）；
- 机位分配遵循进依赖、出依赖和区域互斥。
