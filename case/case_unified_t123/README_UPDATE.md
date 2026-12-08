# 本次更新说明

本版在 `case_unified_t123` 上完成了 T2 递归清障方案，并保证 T1/T2/T3 可运行。

## 1. T2 改为递归分解

`TakeoffPreparation` 现在只做输入检查，然后生成：

```text
ProcessAvailable(type_sequence, index)
```

递归处理逻辑：

- 当前可用飞机满足 `type_sequence[index]`：生成起飞转移，`index + 1`；
- 没有可用需求飞机、但有 spare 飞机：生成清障转移，`index` 不变；
- `index == len(type_sequence)`：结束。

## 2. 目标位 `to` 使用变量

`TowTransfer` 任务的目标位置由规划器实例化：

- 起飞位候选：`takeoff_slot_for_type`；
- 清障侧位候选：`sideline_slot`。

B 型架次可以在多个 B 型目标位中选择，A 型同理。

## 3. 移除 sortie_id / state.sorties

转移是否算起飞架次，只看目标位置：

```python
is_takeoff = p_takeoff_slot(state, to)
```

- 目标是起飞准备位：设置 `assigned=True`；
- 目标不是起飞准备位：普通转移/清障，不占架次；
- 规划结果不再输出 sortie 字段。

## 4. 场景扩展

为了支持 8 架飞机、6 个架次：

- 飞机：A01/A02 + B01..B06；
- 临时位：P1-1..P1-8；
- 目标位：T01..T06；
- 清障侧位：P2-1/P2-2。

T2 输入：

```python
T2_TAKEOFF_ORDER = ['B', 'B', 'B', 'B', 'A', 'A']
```

## 5. 运行结果

T2 实际生成 8 个原子任务：

```text
B01 -> T01
B02 -> T02
B03 -> T03
B04 -> T04
B05 -> P2-1
B06 -> P2-2
A01 -> T05
A02 -> T06
```

T1、T3 也已在当前场景下运行通过。

## 6. 规划器适配

- 递归复合任务：当前规划器支持；
- `type_sequence` / `index`：普通参数；
- `to`：原子任务上的 `Instantiation`，当前规划器支持单参数实例化；
- 不使用 `ResourceBinding`；
- 不使用 `ResourceEvents`；资源效果直接写在算子里。

## 7. 仍存在的限制

- 飞机 `ac` 仍然是方法内确定性选择，不会自动尝试下一架候选；
- 递归链当前串行；
- 侧位只检查空闲，没有检查是否再次挡路；
- T3 的一站式位仍按方法分解时当前状态判断。
