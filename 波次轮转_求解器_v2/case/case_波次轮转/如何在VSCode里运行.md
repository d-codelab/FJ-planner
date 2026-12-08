# 在 VS Code 里运行

## 一、打开工作区

双击本目录下的 **`波次轮转.code-workspace`**，或在 VS Code 里选择
「文件 → 打开工作区」，选中该文件。

工作区已经预置好 6 个根目录，左侧资源管理器会分成这几块：

| 根目录 | 内容 |
|---|---|
| **★ 求解器 + 新版代码** | 整个工程（默认根） |
| 新版 pfile 与 domain | `case/case_波次轮转/`：pfile.py、domain.py、run_demo.py、校验脚本 |
| 旧版备份 v1 | `_backup_v1/`：上一版 pfile / domain |
| 求解器源码 | `htn_planner/`：`TIR_Pyhop.py`（规划算法） |
| 资源与时态模块 | `process_module/`：`resource_process.py`、`temporal_process.py` |
| 对照场景 | `case/case_大规模回收/`：原有的回收场景，用于回归 |

> 不需要手动配 `PYTHONPATH`，工作区设置里已经加好了。

---

## 二、跑 Demo 的三种方式

### 方式 1：按 F5（推荐）

1. 打开 `case/case_波次轮转/run_demo.py`；
2. 左侧活动栏点「运行和调试」（Ctrl+Shift+D）；
3. 顶部下拉框选 **「运行 Demo（波次轮转完整流程）」**；
4. 按 **F5**，或点绿色三角。

终端会输出资源清单、动作序列、飞机状态带和各资源时间轴。

### 方式 2：任务菜单

1. `Ctrl+Shift+P` 打开命令面板；
2. 输入 `Tasks: Run Task`；
3. 选下面任一条：

| 任务 | 作用 |
|---|---|
| `1. 资源自检` | 只建资源，打印清单 + 结构自检 |
| `2. 资源校验` | 校验资源结构 + 与《资源描述1.0》对账 |
| `3. 运行 Demo` | 跑完整规划（默认任务，`Ctrl+Shift+B` 直接触发） |
| `4. 结果校验` | 校验规划结果不超容量 |
| `5. 一键跑全套` | 依次跑完上面四个 |

### 方式 3：终端手敲

打开 VS Code 内置终端（Ctrl+`` ` ``），然后：

```powershell
cd case\case_波次轮转

python -B run_demo.py       # 跑 Demo
python -B pfile.py          # 资源自检
python -B check_pfile.py    # 资源校验
python -B check_plan.py     # 结果校验
```

脚本内部已经把项目根加进 `sys.path`，所以在 `case_波次轮转` 目录下直接跑就行，
不依赖外部环境变量。

---

## 三、正常输出长什么样

```
== 规划结果 ==
  动作数 11，Makespan 9240

== 飞机状态带 ==
  A01 [(0, 0), (0, 3870), (1, 7200), (0, 7260), (1, 9000), (0, 9240), (1, inf)]
  A02 [(0, 0), (1, inf)]
  A03 [(0, 0), (1, inf)]

== 各资源最终时间轴（只列发生变化的） ==
  P1-3             [(0, 0), (1, 3690), (2, 9060), (1, inf)]
  LAND_1           [(0, 0), (1, 9000), (0, 9060), (1, inf)]
  C1               [(0, 0), (1, 3690), (0, 7300), (1, inf)]
  油口6              [(0, 0), (0, 1200), (1, inf)]
  充电口6/270V        [(0, 0), (4, 1830), (3, 3660), (4, inf)]
  A01              [(0, 0), (0, 3870), (1, 7200), (0, 7260), (1, 9000), (0, 9240), (1, inf)]
```

**怎么读飞机状态带**（以 A01 为例）：

```
[(0,0), (0,3870), (1,7200), (0,7260), (1,9000), (0,9240), (1,inf)]
          │         │          │          │         │         │
          3870      7200       7260       9000      9240      inf
      保障+滑行完  开始起飞   起飞完     开始降落   回收完
      （可用0=忙） （可用1=闲）
```

可用量 1 = 闲置，0 = 在忙。想看某一刻在做什么：

```python
import pfile
print(pfile.aircraft_state_at(final_state, 'A01', 1500))  # -> '挂载'
```

---

## 四、改配置后怎么试

改的是 `case/case_波次轮转/pfile.py` 第 2 节（资源配置区）：

| 想改什么 | 改哪里 |
|---|---|
| 加一个机位 | `REGION_SLOTS` 加一条（记得同步覆盖表） |
| 改充电口电缆数 | `CHARGE_PORTS` 里的 `'cables'` |
| 加一架飞机 | `AIRCRAFT` 加一条，`pos` 指向一个空机位 |
| 改牵引车数量 | `TUG_POOLS` 里的 `'capacity'` |
| 加一类新资源 | 先在 `RESOURCE_CLASS_DEFAULTS` 加默认设定，再加配置 |

改完跑 `python -B check_pfile.py`。如果机位和油口/充电口的覆盖表对不上，
这里会直接报出来。

改规则请去 `domain.py` 第 2 节的 `RESOURCE_RULES`（展翼邻接、区域互斥、弹射器偏好等），
**不要改 pfile**。

---

## 五、换一个场景跑

新建 `case/case_xxx/` 目录，放一个入口脚本：

```python
import os
import sys

CASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(os.path.dirname(CASE_DIR))
for path in (PROJECT_ROOT, CASE_DIR):
    if path not in sys.path:
        sys.path.insert(0, path)

import domain   # 必须先导入，完成方法与算子声明
import pfile

MY_PLAN = [...]          # 你的任务输入

if __name__ == '__main__':
    pfile.solve_and_report(MY_PLAN)
```

资源怎么建、状态怎么记都由 `pfile` 负责，你只要提供 `MY_PLAN`。

---

## 六、找不到 Python 解释器时

按 `Ctrl+Shift+P`，选 `Python: Select Interpreter`，挑一个 3.8 以上的。

当前工程在 **Python 3.13.14** 上验证通过。依赖只有标准库，
`matplotlib`、`numpy` 都不需要。

---

## 七、想打断点单步调试

选 **「运行 Demo（波次轮转完整流程）」** 后按 F9 在 `domain.py` 的某个算子里下断点，
按 F5 就会停在那里。`justMyCode` 已设为 `false`，可以进到求解器内部
（`htn_planner/TIR_Pyhop.py`）单步看搜索过程。

常用的观察点：

```python
# 在 domain.py 的算子开头
print('ac=', ac, 'pos=', state.aircraft[ac]['pos'],
      'start=', _earliest(state.stn, st))
```

---

## 八、常见问题

| 现象 | 原因 / 处理 |
|---|---|
| `ModuleNotFoundError: No module named 'process_module'` | 用错了入口。从 `case_波次轮转` 目录运行，或直接按 F5 用预置的调试配置 |
| `There is no corresponding method or operator for task: WaveRotation` | 忘了 `import domain`。导入才会注册方法和算子 |
| 规划结果是 `No solution found` | 先用 `check_pfile.py` 确认资源没配错，再把 `verbose=3` 打开看卡在哪一步 |
| 飞机时间轴一直是 `[(0,0),(1,inf)]` | 没调 `pfile.fill_aircraft_state_ends(final)`。`solve_and_report()` 里已经自动调了 |
| 时间轴出现负数可用量 | 同一个资源被重复释放。检查 domain 里有没有既 `_release` 又按区间归还 |
