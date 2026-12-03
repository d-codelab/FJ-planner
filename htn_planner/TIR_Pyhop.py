import copy
import datetime
from htn_planner.plan_utils import (
    print_goal, print_methods, print_operators, print_state)
import process_module.temporal_process as temporal_process
import process_module.resource_process as resource_process
from process_module.temporal_process import TemporalConstraint


"""带时态和资源的规划算法版本（偏序规划 Partial-Order Planning）- 非随机，按照输入顺序规划"""

COUNT = 0
BACKTRACK_STATS = {
    'temporal': 0,
    'resource': 0,
}


############################################################
# States
class State:
    """A state is just a collection of variable bindings."""
    def __init__(self, name):
        self.__name__ = name


############################################################
# Commands to tell Pyhop what the operators and methods are
operators = {}
methods = {}


def declare_operators(*op_list):
    """
    在定义操作符之后调用此函数，告知规划器所有操作符。
    op_list 必须是函数列表，而非字符串列表。
    """
    operators.update({op.__name__: op for op in op_list})
    return operators


def declare_methods(task_name, *method_list):
    """
    每个任务调用一次此函数，告知规划器该任务对应的所有方法。
    task_name 必须是字符串。
    method_list 必须是函数列表，而非字符串列表。
    """
    methods.update({task_name: list(method_list)})
    return methods[task_name]


def get_operators():
    return operators


def get_methods():
    return methods


def reset_backtrack_stats():
    global COUNT
    COUNT = 0
    BACKTRACK_STATS['temporal'] = 0
    BACKTRACK_STATS['resource'] = 0


def record_temporal_backtrack():
    BACKTRACK_STATS['temporal'] += 1


def record_resource_backtrack():
    BACKTRACK_STATS['resource'] += 1


def get_backtrack_stats():
    return {
        'temporal': BACKTRACK_STATS['temporal'],
        'resource': BACKTRACK_STATS['resource'],
        'total': BACKTRACK_STATS['temporal'] + BACKTRACK_STATS['resource'],
    }


############################################################
# 偏序规划核心辅助函数

def is_eligible(task, remaining_tasks, stn):
    """
    判断 task 是否满足偏序可规划条件：
    基于STN判断当前任务中是否存在时态上前序的任务，若没有则可以进行规划
    """
    # 收集 task 自身的所有时态变量
    task_time_vars = set()
    if task.get('StartTime') is not None:
        task_time_vars.add(task['StartTime'])
    if task.get('EndTime') is not None:
        task_time_vars.add(task['EndTime'])

    if not task_time_vars:
        # 该任务没有时态变量，无前序时态约束限制，直接可选
        return True

    BIG = stn.stn.BIG_NUMBER

    for other in remaining_tasks:
        if other is task:
            continue

        # 收集未完成任务 other 的所有时态变量
        other_time_vars = set()
        if other.get('StartTime') is not None:
            other_time_vars.add(other['StartTime'])
        if other.get('EndTime') is not None:
            other_time_vars.add(other['EndTime'])

        # 检查所有 (other 的时态变量) -> (task 的时态变量) 的组合
        for other_var in other_time_vars:
            for task_var in task_time_vars:
                dist = stn.distance_matrix.get(task_var, {}).get(other_var, BIG)
                if dist != BIG and dist <= 0:
                    return False

    return True


############################################################
# The actual planner

def plan(state, tasks, operators, methods, temporal_constraints, resource_lists, verbose=0):
    """
    规划搜索入口（偏序规划版本）
    """
    reset_backtrack_stats()

    if verbose > 0:
        print('** hop, verbose={}: **\n   state = {}\n   tasks = {}'.format(verbose, state.__name__, tasks))

    # 初始时态约束网络检查，如果初始时态网络不一致，则直接返回不进行规划。
    stn_consistency, init_stn = temporal_process.initialize_temporal_network(temporal_constraints)
    if not stn_consistency:
        raise ValueError("The initial temporal constraints network is inconsistent.")

    # 开始任务规划（不再传递 all_constraints，时态状态由 init_stn 完整承载）
    result, stn, resource_list = seek_plan(
        state, tasks, operators, methods, [], 0, resource_lists, verbose, init_stn)

    if result is False or result is None:
        print('** Planning Failed: No solution found. **')
        return False, resource_lists

    if stn.if_temporal_plan():
        time_nodes_values = stn.find_earliest_solution()
        if not time_nodes_values:
            raise ValueError("The planning problem has no solution because temporal network is inconsistent.")
        else:
            format_result = []
            print('** Plan Solution **')
            for act in result:
                format_act = (act['TaskName'], *act['Parameters'],
                              time_nodes_values[act['StartTime']], time_nodes_values[act['EndTime']])
                format_result.append(format_act)
                print(format_act)
            if verbose > 0:
                backtrack_stats = get_backtrack_stats()
                print("回溯次数统计：时态={0}, 资源={1}, 总计={2}".format(
                    backtrack_stats['temporal'], backtrack_stats['resource'], backtrack_stats['total']
                ))
            return format_result, resource_list
    else:
        format_result = []
        print('** Plan Solution **')
        for act in result:
            format_result.append((act['TaskName'], *act['Parameters']))
            print((act['TaskName'], *act['Parameters']))
        return format_result, resource_list


def _resolve_event_id(event, state, selection):
    """
    解析 hold/release 的目标资源 ID。
    优先级：use_selected -> selection[kind][0]；id_from -> 从算子前状态按路径取值；否则 id。
    TODO: id_from 目前只走 dict/attr 路径，后续可按需扩展成通用 state 查询。
    """
    if event.get('use_selected'):
        ids = (selection or {}).get(event.get('kind')) or []
        return ids[0] if ids else None

    path = event.get('id_from')
    if path is None:
        return event.get('id')

    value = state
    for key in path:
        value = value.get(key) if isinstance(value, dict) else getattr(value, key, None)
        if value is None:
            return None
    return value


def _apply_resource_events(task, stn, resource_list, selection, pre_state):
    """
    把 hold/release 事件写入资源时间轴。
    事件 ID 在算子执行前解析：use_selected 取本次绑定结果，id_from 从算子前状态取值。
    事件时刻取当前 STN 的最早解并钉死，保证最终解与时间轴写入一致。
    """
    for raw_event in task.get('ResourceEvents', ()):
        # 复制事件，避免把解析结果写回方法声明的事件字典
        event = dict(raw_event)

        time_field = event.get('time', 'StartTime')
        time_var = task.get(time_field)
        if time_var is None:
            return False, stn

        event_time = temporal_process.get_earliest_can_start_time(stn, time_var)
        if event_time == float('inf'):
            return False, stn

        pin = [TemporalConstraint(time_var, 'RT', -event_time),
               TemporalConstraint('RT', time_var, event_time)]
        stn_consistency, stn = temporal_process.check_consistency(stn, pin)
        if not stn_consistency:
            return False, stn

        resolved_id = _resolve_event_id(event, pre_state, selection)
        if resolved_id is None:
            return False, stn

        event.pop('use_selected', None)
        event.pop('id_from', None)
        event['id'] = resolved_id

        if not resource_process.apply_resource_event(
                resource_list, event, event_time, selection=selection,
                group_of=getattr(pre_state, 'slot_group_of', None)):
            return False, stn

    return True, stn


def search_operators(state, task, remaining_tasks, operators, methods, plan, depth, resource_list, verbose, stn):
    """
    尝试执行一个原子任务（操作符）。
    失败时直接返回 False，由上层 seek_plan 偏序回溯，换任务重试。

    声明了 ResourceBinding 的任务：
      先由资源层选实例并回传 ID -> 绑定到动作参数 -> 调 operator -> 应用 hold/release 事件。
    未声明 ResourceBinding 的任务保持原顺序：operator -> 资源需求 -> 事件。
    """
    if verbose > 2:
        print('depth {} action {}'.format(depth, task))

    operator = operators[task['TaskName']]
    binding = task.get('ResourceBinding')
    resource_list_copy = copy.deepcopy(resource_list)
    selection = {}

    if binding:
        # 绑定路径：资源层先选实例，再把选中 ID 写入动作参数
        # TODO: 选位确定性，同一任务不会枚举其他候选；需换位时再加候选重试或 reserve 模式
        declared_duration = task.get('Duration')
        if declared_duration is None:
            print('** [ResourceBinding] task {} missing Duration **'.format(task['TaskName']))
            return False, stn, resource_list

        earliest_can_start = temporal_process.get_earliest_can_start_time(stn, task.get('StartTime'))
        read_time = earliest_can_start if earliest_can_start != float('inf') else 0

        # Step3：处理资源约束（绑定路径：先选资源实例并回传 ID）
        deal_result = resource_process.deal_resources(
            task.get('ResourceDemand'), task.get('StartTime'), task.get('EndTime'),
            declared_duration, read_time, resource_list_copy,
            selection_kinds=set(binding),
            group_of=getattr(state, 'slot_group_of', None)
        )
        # 找不到可用资源区间，触发回溯
        if deal_result is False:
            record_resource_backtrack()
            if verbose > 2:
                print('depth {} task {} no available resource'.format(depth, task['TaskName']))
            return False, stn, resource_list

        res_constraints, selection = deal_result

        # 检查资源产生的时态约束是否一致，不一致则发生回溯
        stn_copy = copy.deepcopy(stn)
        stn_consistency, new_stn = temporal_process.check_consistency(stn_copy, res_constraints)
        if not stn_consistency:
            record_resource_backtrack()
            return False, stn, resource_list

        bound_params = list(task['Parameters'])
        for kind, index in binding.items():
            ids = selection.get(kind) or []
            if not ids:
                record_resource_backtrack()
                return False, stn, resource_list
            bound_params[index] = ids[0]

        # 应用动作后，产生新的状态、生成新的时态约束
        new_state, new_constraints, duration = operator(
            copy.deepcopy(state), *bound_params,
            task.get('StartTime'), task.get('EndTime'), task.get('ResourceDemand')
        )
        # Step1：前提条件不满足，直接失败，交由上层换任务
        if not new_state:
            if verbose > 2:
                print('depth {} operator {} preconditions failed'.format(depth, task['TaskName']))
            return False, stn, resource_list

        # 声明时长用于选位，必须与 operator 实际时长一致
        if abs(duration - declared_duration) > 1e-9:
            print('** [ResourceBinding] task {} duration {} != declared {} **'.format(
                task['TaskName'], duration, declared_duration))
            return False, stn, resource_list

        # Step2：检查时态约束一致性（默认采用增量时态一致性检测），不一致则发生回溯
        stn_consistency, new_stn = temporal_process.check_consistency(new_stn, new_constraints)
        if not stn_consistency:
            record_temporal_backtrack()
            return False, stn, resource_list

        planned_task = dict(task)
        planned_task['Parameters'] = bound_params

    else:
        # 原有路径：先执行 operator，再处理资源需求
        # 应用动作后，产生新的状态、生成新的时态约束
        new_state, new_constraints, duration = operator(
            copy.deepcopy(state),
            *task['Parameters'],
            task.get('StartTime'),
            task.get('EndTime'),
            task.get('ResourceDemand')
        )

        if verbose > 2:
            print('depth {} new state:'.format(depth))

        # Step1：前提条件不满足，直接失败，交由上层换任务
        if not new_state:
            if verbose > 2:
                print('depth {} operator {} preconditions failed'.format(depth, task['TaskName']))
            return False, stn, resource_list

        # Step2：检查时态约束一致性（默认采用增量时态一致性检测），不一致则发生回溯
        stn_copy = copy.deepcopy(stn)
        stn_consistency, new_stn = temporal_process.check_consistency(stn_copy, new_constraints)
        if not stn_consistency:
            record_temporal_backtrack()
            if verbose > 2:
                print('depth {} operator {} temporal inconsistency'.format(depth, task['TaskName']))
            return False, stn, resource_list

        # Step3：处理资源约束
        if task.get('ResourceDemand'):
            earliest_can_start = temporal_process.get_earliest_can_start_time(new_stn, task['StartTime'])
            read_time = earliest_can_start if earliest_can_start != float('inf') else 0
            deal_result = resource_process.deal_resources(
                task['ResourceDemand'], task['StartTime'], task['EndTime'],
                duration, read_time, resource_list_copy,
                group_of=getattr(state, 'slot_group_of', None)
            )

            # 找不到可用资源区间，触发回溯
            if deal_result is False:
                record_resource_backtrack()
                if verbose > 2:
                    print('depth {} operator {} no available resource slot'.format(depth, task['TaskName']))
                return False, stn, resource_list

            res_constraints, selection = deal_result
            # 检查资源产生的时态约束是否一致，不一致则发生回溯
            stn_consistency, new_stn = temporal_process.check_consistency(new_stn, res_constraints)
            if not stn_consistency:
                record_resource_backtrack()
                if verbose > 2:
                    print('depth {} operator {} resource temporal inconsistency'.format(depth, task['TaskName']))
                return False, stn, resource_list

        planned_task = task

    # hold / release 事件：在 operator 之后执行，EndTime 已被时长约束固定
    # 事件 ID 从算子前状态解析（算子收到的是 deepcopy，state 未被修改）
    events_ok, new_stn = _apply_resource_events(
        task, new_stn, resource_list_copy, selection, state)
    if not events_ok:
        record_resource_backtrack()
        if verbose > 2:
            print('depth {} task {} resource event failed'.format(depth, task['TaskName']))
        return False, stn, resource_list

    # Step4：所有约束均满足，继续规划剩余任务
    solution = seek_plan(
        new_state, remaining_tasks, operators, methods,
        plan + [planned_task], depth + 1,
        resource_list_copy, verbose, new_stn
    )
    return solution


def search_methods(state, task, remaining_tasks, operators, methods, plan, depth, resource_list, verbose, stn):
    """
    尝试分解一个复合任务（方法）。
    遍历该任务的所有分解方法，全部失败则返回 False 发生回溯，由 seek_plan 换任务规划。
    """
    if verbose > 2:
        print('depth {} method instance {}'.format(depth, task))

    relevant = methods[task['TaskName']]
    for method in relevant:
        global COUNT
        COUNT += 1

        # 应用分解方法，生成子任务列表和时态约束
        subtasks, new_constraints = method(
            state, *task['Parameters'],
            task.get('StartTime'), task.get('EndTime'), COUNT, task.get('ResourceDemand')
        )

        if verbose > 2:
            print('depth {} new tasks: {}'.format(depth, subtasks))

        if subtasks is False:
            continue

        # 检查方法分解产生的时态约束是否一致，若不一致则发生回溯（任务分解产生的时态约束一定一致，这里是为了维护增量时态网络）
        stn_copy = copy.deepcopy(stn)
        stn_consistency, new_stn = temporal_process.check_consistency(stn_copy, new_constraints)

        if not stn_consistency:
            record_temporal_backtrack()
            if verbose > 2:
                print('depth {} method decomposition temporal inconsistency'.format(depth))
            continue

        # 子任务插入当前任务网络继续规划
        solution = seek_plan(
            state, subtasks + remaining_tasks, operators, methods,
            plan, depth + 1,
            resource_list, verbose, new_stn
        )

        if solution[0] is not False and solution[0] is not None:
            return solution

    # 所有分解方法均失败
    if verbose > 2:
        print('depth {} method {} all decompositions failed'.format(depth, task['TaskName']))
    return False, stn, resource_list


def seek_plan(state, tasks, operators, methods, plan, depth, resource_list, verbose=0, stn=[]):
    """
    偏序规划核心函数
    所有可选任务均失败则返回 False，触发上层回溯
    """
    if verbose > 1:
        print('depth {} tasks {}'.format(depth, tasks))

    # 终止条件：所有任务均已规划
    if tasks == []:
        if verbose > 2:
            print('depth {} returns plan {}'.format(depth, plan))
        return plan, stn, resource_list

    # 偏序任务选择：遍历所有满足时态前驱条件的任务
    found_eligible = False
    for i, task in enumerate(tasks):
        # 检查该任务是否满足偏序可调度条件（无未完成的时态前驱）
        if not is_eligible(task, tasks, stn):
            if verbose > 2:
                print('depth {} task {} has unfinished predecessors, skip'.format(depth, task['TaskName']))
            continue

        found_eligible = True
        remaining_tasks = tasks[:i] + tasks[i+1:]

        if verbose > 1:
            print('depth {} trying task {}'.format(depth, task['TaskName']))

        if task['TaskName'] in operators:
            result = search_operators(
                state, task, remaining_tasks, operators, methods,
                plan, depth, resource_list, verbose, stn
            )
        elif task['TaskName'] in methods:
            result = search_methods(
                state, task, remaining_tasks, operators, methods,
                plan, depth, resource_list, verbose, stn
            )
        else:
            print('There is no corresponding method or operator for task:{0}'.format(task['TaskName']))
            continue

        # 成功则直接返回
        if result[0] is not False and result[0] is not None:
            return result

        # 失败则继续尝试下一个可选任务（偏序回溯）
        if verbose > 1:
            print('depth {} task {} failed, trying next eligible task'.format(depth, task['TaskName']))

    # 没有任何可选任务（所有任务都有未完成前驱，或者都尝试失败）
    if verbose > 2:
        if not found_eligible:
            print('depth {} no eligible task found (all have unfinished predecessors)'.format(depth))
        else:
            print('depth {} all eligible tasks failed'.format(depth))
    return False, stn, resource_list

