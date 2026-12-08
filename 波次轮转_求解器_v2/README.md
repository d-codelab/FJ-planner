# 波次轮转 · 求解器 + pfile v2

本目录是可直接运行的最小工程：求解器（`htn_planner` / `process_module`）+ 新版
资源维护层 `pfile` + 波次轮转领域 `domain`。

## 快速开始

### 方式 1：VS Code（推荐）

双击 **`波次轮转.code-workspace`** 打开工作区，然后：

- 打开 `case/case_波次轮转/run_demo.py`
- 按 **F5**，顶部选「运行 Demo（波次轮转完整流程）」

或用任务：`Ctrl+Shift+P` → `Tasks: Run Task` → `3. 运行 Demo`

### 方式 2：命令行

```powershell
cd case\case_波次轮转

python -B run_demo.py       # 跑完整流程
python -B pfile.py          # 只建资源 + 结构自检
python -B check_pfile.py    # 资源校验（含与文档对账）
python -B check_plan.py     # 规划结果校验
```

不需要装第三方库，Python 3.8+ 即可（在 3.13.14 上验证）。

## 目录说明

```
波次轮转.code-workspace       VS Code 工作区（含 6 个根目录）
.vscode/                      调试配置（6 个）、任务（5 个）、工程设置

htn_planner/                  规划器：偏序搜索 + 时态约束
  TIR_Pyhop.py                主流程：plan / seek_plan / 回溯
  plan_utils.py               工具

process_module/               资源与时态底层
  resource_process.py         ResourceModel、时间轴、update_timeline
  temporal_process.py         STN、check_consistency、最早时刻

case/case_波次轮转/            ★ 本次主体
  pfile.py                    资源状态与时间轴维护层（v2）
  domain.py                   波次轮转领域：方法与算子 + 资源规则
  run_demo.py                 最小调用示例
  check_pfile.py              资源结构校验
  check_plan.py               规划结果校验
  pfile_v2_说明.md            pfile 逐段说明（重点看这个）
  如何在VSCode里运行.md        运行细节与排查
  result.txt                  最近一次规划输出
  _backup_v1/                 上一版 pfile / domain

case/case_大规模回收/         原有场景，用于回归
pfile_training_resources.py   训练资源脚本（原样保留）
```

## 当前状态

| 项目 | 结果 |
|---|---|
| 资源实例 | 61 个（18 机位 + 2 临时位 + 5 直升机位 + 3 起飞准备区 + 1 降落区 + 3 弹射器 + 2 升降梯 + 9 油口 + 12 充电通道 + 2 牵引车池 + 1 机库 + 3 飞机） |
| 充电通道 | 115V 5 根、270V 20 根 |
| 单机 Demo | 11 个动作，Makespan 9240，0.1 s |
| 两机 | 22 个动作，Makespan 9390，0.2 s |
| 三机 | 规模受限，暂未解出（见下方「已知限制」） |
| 原场景回归 | `max_finish_time: 1620`，未受影响 |

## 分层原则

| 层 | 负责 | 改它的频率 |
|---|---|---|
| `pfile.py` | 有什么资源、容量多少、此刻剩多少 | 低（改配置，不改代码） |
| `domain.py` | 谁能用谁、什么条件下能做、先选谁 | 高（持续补规则） |

**规则一律写 `domain.py` 的 `RESOURCE_RULES`，不要写进 `pfile`。**

## 已知限制

1. **三架飞机解不出**：偏序搜索 + 每步整状态 `deepcopy`，3 架会指数级增长。
   建议分段提交（每次 2 架），或换成更强的搜索策略。
2. **充电口供电额度共享未实现**：文档提到“一根 115V 占两份 270V 额度”，
   当前两种电压是独立时间轴，没有联合校验。属于规则层，待补。
3. **机库虽建了时间轴，入库/出库动作尚未接入**。
4. **持续占用右端点固定 `10**9`**，计划期超过该值需调整 `HOLD_FOREVER`。

## 最近修的一个隐蔽 bug

`P1-3` 曾出现可用量 2（容量 1），原因是偏序搜索的**规划顺序 ≠ 时间顺序**：
先规划了 9060 的占用，后规划了 3690 的释放，导致对“还没占用”的位置提前归还。

修法是引入位置占用账本 `state.position_ledger`，释放前核对
「有记录 + 属本机 + 释放不早于占用」。顺带把两架飞机的求解耗时从 21.5 s 降到 0.2 s。

详见 `case/case_波次轮转/pfile_v2_说明.md` 第八点五节。
