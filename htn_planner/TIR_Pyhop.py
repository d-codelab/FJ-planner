import copy
import datetime
import sys
from htn_planner.plan_utils import (
    print_goal, print_methods, print_operators, print_state)
import process_module.temporal_process as temporal_process
import process_module.resource_process as resource_process
from process_module.temporal_process import TemporalConstraint
from htn_planner.search_log import SearchLog, SearchLimitExceeded


"""带时态和资源的规划算法版本（偏序规划 Partial-Order Planning）- 非随机，按照输入顺序规划"""
FINAL_STATE = None
COUNT = 0
BACKTRACK_STATS = {
    'temporal': 0,
    'resource': 0,
    'instantiation': 0,
}
_SEARCH_LOG = None


def _log_failure(depth, task, reason, detail=''):
    if _SEARCH_LOG is not None:
        _SEARCH_LOG.failure(depth, task, reason, detail)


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


############################################################
# 实例化规则注册表：rule_name -> provider(state, task, spec)
#
# 任务通过 task['Instantiation'] 声明待实例化的参数，例如：
#   'Instantiation': ({'param_index': 1, 'variable': var, 'kind': 'slot',
#                      'rule': 'slot_type_match'},)
# provider 只负责"当前状态下按偏好有哪些候选值"，planner 负责逐个尝试与回溯。
instantiation_rules = {}


def declare_instantiation_rules(**rules):
    """
    注册实例化规则。rules: rule_name -> provider callable。
    重复注册同名规则时后者覆盖（与 operators / methods 一致）。
    provider 签名: provider(state, task, spec) -> 按偏好排序的值序列。
    """
    for name, provider in rules.items():
        if not callable(provider):
            raise TypeError('instantiation rule {!r} is not callable'.format(name))
        instantiation_rules[name] = provider
    return instantiation_rules


def get_instantiation_rules():
    return instantiation_rules


def reset_instantiation_rules():
    """清空规则注册表（供测试隔离使用）。"""
    instantiation_rules.clear()


def get_operators():
    return operators


def get_methods():
    return methods


def reset_backtrack_stats():
    global COUNT
    COUNT = 0
    BACKTRACK_STATS['temporal'] = 0
    BACKTRACK_STATS['resource'] = 0
    BACKTRACK_STATS['instantiation'] = 0


def record_temporal_backtrack():
    BACKTRACK_STATS['temporal'] += 1


def record_resource_backtrack():
    BACKTRACK_STATS['resource'] += 1


def record_instantiation_backtrack():
    """记录一次"换候选"：仅当当前候选失败且还有下一个可试时调用。"""
    BACKTRACK_STATS['instantiation'] += 1


def get_backtrack_stats():
    return {
        'temporal': BACKTRACK_STATS['temporal'],
        'resource': BACKTRACK_STATS['resource'],
        'instantiation': BACKTRACK_STATS['instantiation'],
        'total': (BACKTRACK_STATS['temporal']
                  + BACKTRACK_STATS['resource']
                  + BACKTRACK_STATS['instantiation']),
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

def plan(state, tasks, temporal_constraints,  verbose=1, log_path=None,
         log_detail=False, log_every=200, max_nodes=None):
    """
    规划搜索入口（偏序规划版本）。

    log_path: 非空时把搜索过程实时写入该文件。
    max_nodes: 与日志配合，节点数超过限制时停止搜索并返回 False。
    """
    global FINAL_STATE, _SEARCH_LOG
    FINAL_STATE = None
    reset_backtrack_stats()
    _reject_resource_events(tasks)
    if sys.getrecursionlimit() < 10000:
        sys.setrecursionlimit(10000)

    log = None
    if log_path:
        log = SearchLog(
            log_path,
            summary_every=log_every,
            detail=log_detail,
            max_nodes=max_nodes,
        )
        log.header(
            getattr(state, '__name__', str(state)),
            getattr(state, 'task_type', ''),
            len(tasks),
        )
    previous_log = _SEARCH_LOG
    _SEARCH_LOG = log

    try:
        if verbose > 0:
            print('** hop, verbose={}: **\n   state = {}\n   tasks = {}'.format(verbose, state.__name__, tasks))

        # 初始时态约束网络检查，如果初始时态网络不一致，则直接返回不进行规划。
        stn_consistency, init_stn = temporal_process.initialize_temporal_network(temporal_constraints)
        if not stn_consistency:
            raise ValueError("The initial temporal constraints network is inconsistent.")
        state.stn = init_stn
        # 开始任务规划（不再传递 all_constraints，时态状态由 init_stn 完整承载）
        try:
            result = seek_plan(state, tasks, [], 0, verbose)
        except SearchLimitExceeded as exc:
            print('** Planning stopped: %s' % exc)
            if log is not None:
                log.failure(0, {'TaskName': 'PLAN'}, 'max_nodes_exceeded', str(exc))
                log.finish('limit_exceeded')
            return False

        if result is False or result is None:
            print('** Planning Failed: No solution found. **')
            if log is not None:
                log.finish('failed')
            return False

        if FINAL_STATE.stn.if_temporal_plan():
            time_nodes_values = FINAL_STATE.stn.find_earliest_solution()
            if not time_nodes_values:
                raise ValueError("The planning problem has no solution because temporal network is inconsistent.")
            format_result = []
            print('** Plan Solution **')
            for act in result:
                format_act = (act['TaskName'], *act['Parameters'],
                              time_nodes_values[act['StartTime']], time_nodes_values[act['EndTime']])
                format_result.append(format_act)
                print(format_act)
            if verbose > 0:
                backtrack_stats = get_backtrack_stats()
                print("回溯次数统计：时态={0}, 资源={1}, 实例化={2}, 总计={3}".format(
                    backtrack_stats['temporal'], backtrack_stats['resource'],
                    backtrack_stats['instantiation'], backtrack_stats['total']
                ))
            if log is not None:
                log.finish('success', len(result))
            return format_result
        else:
            format_result = []
            print('** Plan Solution **')
            for act in result:
                format_result.append((act['TaskName'], *act['Parameters']))
                print((act['TaskName'], *act['Parameters']))
            if log is not None:
                log.finish('success', len(result))
            return format_result
    finally:
        if log is not None:
            log.close()
        _SEARCH_LOG = previous_log


def _reject_resource_events(tasks):
    """
    ResourceEvents 机制已移除：资源效果必须直接写在算子里。
    残留的 ResourceEvents 声明会响亮报错，而不是静默产出错误的时间轴。
    """
    for task in tasks:
        if task.get('ResourceEvents'):
            raise ValueError(
                'ResourceEvents is no longer supported (task {!r}); '
                'move the resource effect into the operator.'.format(
                    task.get('TaskName')))


def _build_candidates(state, task):
    """
    按偏好顺序生成待实例化候选，Candidate 表示为 {param_index: value}。
    未声明 Instantiation 的任务返回 [{}]，使后续流程与改动前逐位等价。
    配置错误抛异常；无候选返回空列表。
    """
    specs = tuple(task.get('Instantiation') or ())
    if not specs:
        return [{}]

    if len(specs) > 1:
        # TODO: 支持多参数的稳定笛卡尔积（第一维最外层，各维保持偏好顺序）。
        raise NotImplementedError(
            'multiple Instantiation specs are not supported yet (task {!r})'.format(
                task.get('TaskName')))

    spec = specs[0]
    rule = spec.get('rule')
    provider = instantiation_rules.get(rule)
    if provider is None:
        raise ValueError(
            'instantiation rule {!r} is not registered (task {!r})'.format(
                rule, task.get('TaskName')))

    if 'param_index' not in spec:
        raise ValueError(
            "Instantiation spec missing 'param_index': {!r}".format(spec))
    index = spec['param_index']
    parameters = task.get('Parameters') or ()
    if not isinstance(index, int) or index < 0 or index >= len(parameters):
        raise ValueError(
            'param_index {!r} out of range for task {!r} Parameters {!r}'.format(
                index, task.get('TaskName'), parameters))

    values = provider(state, task, spec)
    if values is None:
        return []
    try:
        values = list(values)
    except TypeError:
        raise ValueError(
            'provider for rule {!r} must return an iterable'.format(rule))

    return [{index: value} for value in values]


def _bind_params(task, candidate):
    """
    把候选值绑定到任务参数，返回 (bound_params, planned_task)。
    不原地修改 task['Parameters']：任务 dict 在 remaining_tasks 与多次重试间共享。
    candidate 为空时原样返回，保持无 Instantiation 任务的旧行为。
    """
    if not candidate:
        return task['Parameters'], task

    bound_params = list(task['Parameters'])
    for index, value in candidate.items():
        bound_params[index] = value
    planned_task = dict(task)
    planned_task['Parameters'] = bound_params
    return bound_params, planned_task


def _apply_candidate(state, task, operator, binding, declared_duration,
                     candidate, remaining_tasks, plan, depth, verbose):
    """
    对单个实例化候选执行一次完整尝试：
    deepcopy 分支 -> 绑定参数 -> operator / 资源需求 / hold-release 事件 -> 下游 seek_plan。

    成功返回 solution；任何候选相关失败返回 False，由 search_operators 换下一个候选。
    deepcopy 恰好一次，位于本函数开头。

    声明了 ResourceBinding 的任务：
      先由资源层选实例并回传 ID -> 绑定到动作参数 -> 调 operator -> 应用 hold/release 事件。
    未声明 ResourceBinding 的任务保持原顺序：operator -> 资源需求 -> 事件。
    """
    if verbose > 2:
        print('depth {} action {}'.format(depth, task))

    branch_state = copy.deepcopy(state)
    selection = {}
    bound_params, planned_task = _bind_params(task, candidate)

    if binding:
        # 绑定路径：资源层先选实例，再把选中 ID 写入动作参数
        # TODO: 资源选位仍是确定性单候选；需要替换实例时再引入资源层候选枚举。
        declared_duration = task.get('Duration')
        if declared_duration is None:
            print('** [ResourceBinding] task {} missing Duration **'.format(task['TaskName']))
            _log_failure(depth, task, 'missing_duration')
            return False 

        earliest_can_start = temporal_process.get_earliest_can_start_time(branch_state.stn, task.get('StartTime'))
        read_time = earliest_can_start if earliest_can_start != float('inf') else 0

        # Step3：处理资源约束（绑定路径：先选资源实例并回传 ID）
        deal_result = resource_process.deal_resources(
            task.get('ResourceDemand'), task.get('StartTime'), task.get('EndTime'),
            declared_duration, read_time, branch_state.Resource_List,
            selection_kinds=set(binding),
            group_of=getattr(state, 'slot_group_of', None)
        )
        # 找不到可用资源区间，触发回溯
        if deal_result is False:
            record_resource_backtrack()
            _log_failure(depth, task, 'resource_unavailable')
            if verbose > 2:
                print('depth {} task {} no available resource'.format(depth, task['TaskName']))
            return False 

        res_constraints, selection = deal_result

        # 检查资源产生的时态约束是否一致，不一致则发生回溯
      
        stn_consistency, branch_state.stn = temporal_process.check_consistency( branch_state.stn, res_constraints, restore_on_failure=False)
        if not stn_consistency:
            record_resource_backtrack()
            _log_failure(depth, task, 'resource_temporal_inconsistent')
            return False 

        bound_params = list(bound_params)
        for kind, index in binding.items():
            ids = selection.get(kind) or []
            if not ids:
                record_resource_backtrack()
                _log_failure(depth, task, 'resource_binding_empty', kind)
                return False 
            bound_params[index] = ids[0]

        # 应用动作后，产生新的状态、生成新的时态约束
        new_state, new_constraints, duration = operator(
            branch_state, *bound_params,
            task.get('StartTime'), task.get('EndTime'), task.get('ResourceDemand')
        )
        # Step1：前提条件不满足，直接失败，交由上层换任务
        if not new_state:
            _log_failure(depth, task, 'operator_precondition_failed')
            if verbose > 2:
                print('depth {} operator {} preconditions failed'.format(depth, task['TaskName']))
            return False 

        # 声明时长用于选位，必须与 operator 实际时长一致
        if abs(duration - declared_duration) > 1e-9:
            print('** [ResourceBinding] task {} duration {} != declared {} **'.format(
                task['TaskName'], duration, declared_duration))
            _log_failure(depth, task, 'duration_mismatch',
                         '%s != %s' % (duration, declared_duration))
            return False 

        # Step2：检查时态约束一致性（默认采用增量时态一致性检测），不一致则发生回溯
        stn_consistency, new_state.stn = temporal_process.check_consistency(new_state.stn, new_constraints, restore_on_failure=False)
        if not stn_consistency:
            record_temporal_backtrack()
            _log_failure(depth, task, 'temporal_inconsistent')
            return False 

        planned_task = dict(task)
        planned_task['Parameters'] = bound_params

    else:
        # 原有路径：先执行 operator，再处理资源需求
        # 应用动作后，产生新的状态、生成新的时态约束
        new_state, new_constraints, duration = operator(
            branch_state,
            *bound_params,
            task.get('StartTime'),
            task.get('EndTime'),
            task.get('ResourceDemand')
        )

        if verbose > 2:
            print('depth {} new state:'.format(depth))

        # Step1：前提条件不满足，直接失败，交由上层换任务
        if not new_state:
            _log_failure(depth, task, 'operator_precondition_failed')
            if verbose > 2:
                print('depth {} operator {} preconditions failed'.format(depth, task['TaskName']))
            return False 

        # Step2：检查时态约束一致性（默认采用增量时态一致性检测），不一致则发生回溯
         
        stn_consistency, new_state.stn = temporal_process.check_consistency(new_state.stn, new_constraints, restore_on_failure=False)
        if not stn_consistency:
            record_temporal_backtrack()
            _log_failure(depth, task, 'temporal_inconsistent')
            if verbose > 2:
                print('depth {} operator {} temporal inconsistency'.format(depth, task['TaskName']))
            return False 

        # Step3：处理资源约束
        if task.get('ResourceDemand'):
            earliest_can_start = temporal_process.get_earliest_can_start_time(new_state.stn, task['StartTime'])
            read_time = earliest_can_start if earliest_can_start != float('inf') else 0
            deal_result = resource_process.deal_resources(
                task['ResourceDemand'], task['StartTime'], task['EndTime'],
                duration, read_time, new_state.Resource_List,
                group_of=getattr(state, 'slot_group_of', None)
            )

            # 找不到可用资源区间，触发回溯
            if deal_result is False:
                record_resource_backtrack()
                _log_failure(depth, task, 'resource_unavailable')
                if verbose > 2:
                    print('depth {} operator {} no available resource slot'.format(depth, task['TaskName']))
                return False

            res_constraints, selection = deal_result
            # 检查资源产生的时态约束是否一致，不一致则发生回溯
            stn_consistency, new_state.stn = temporal_process.check_consistency(new_state.stn, res_constraints, restore_on_failure=False)
            if not stn_consistency:
                record_resource_backtrack()
                _log_failure(depth, task, 'resource_temporal_inconsistent')
                if verbose > 2:
                    print('depth {} operator {} resource temporal inconsistency'.format(depth, task['TaskName']))
                return False

        # planned_task 已由 _bind_params 处理：无候选时为原 task，有候选时是带新参数列表的副本

    # Step4：所有约束均满足，继续规划剩余任务
    solution = seek_plan(
        new_state, remaining_tasks, 
        plan + [planned_task], depth + 1,
         verbose
    )
    return solution


def search_operators(state, task, remaining_tasks, plan, depth, verbose):
    """
    尝试执行一个原子任务（操作符）：
    先按 task['Instantiation'] 生成候选，逐个 deepcopy 分支尝试；
    候选本地失败或下游规划失败都换下一个候选，全部失败才返回 False，
    由上层 seek_plan 偏序回溯、换任务重试。

    - 未声明 Instantiation 的任务只有一个空候选，行为与改动前一致。
    - 候选只负责参数绑定；Duration / ResourceDemand 仍读 task 声明。
    """
    if verbose > 2:
        print('depth {} action {}'.format(depth, task))

    _reject_resource_events([task])

    operator = operators[task['TaskName']]

    binding = task.get('ResourceBinding')
    declared_duration = task.get('Duration')
    if binding and declared_duration is None:
        raise ValueError(
            '[ResourceBinding] task {!r} missing Duration'.format(task['TaskName']))

    candidates = _build_candidates(state, task)
    if not candidates:
        specs = task.get('Instantiation') or ()
        rule = '{}'.format(specs[0].get('rule')) if specs else ''
        _log_failure(depth, task, 'no_instantiation_candidate', rule)
        if verbose > 2:
            print('depth {} task {} has no instantiation candidate'.format(
                depth, task['TaskName']))
        return False

    # Instantiation 与 ResourceBinding 不能绑定同一个参数下标（无法决定谁覆盖谁）
    if binding and candidates[0]:
        conflict = set(candidates[0]) & set(binding.values())
        if conflict:
            raise ValueError(
                'task {!r} binds parameters {!r} via both Instantiation and '
                'ResourceBinding'.format(task['TaskName'], sorted(conflict)))

    if verbose > 2 and len(candidates) > 1:
        print('depth {} task {} has {} candidates'.format(
            depth, task['TaskName'], len(candidates)))

    for i, candidate in enumerate(candidates):
        if verbose > 2:
            print('depth {} task {} candidate {}/{}: {}'.format(
                depth, task['TaskName'], i + 1, len(candidates), candidate))

        solution = _apply_candidate(
            state, task, operator, binding, declared_duration,
            candidate, remaining_tasks, plan, depth, verbose)

        if solution is not False and solution is not None:
            return solution

        # 只有确实还有下一个候选可试时才计一次"换候选"
        if i + 1 < len(candidates):
            record_instantiation_backtrack()
        if verbose > 2:
            print('depth {} task {} candidate {} failed'.format(
                depth, task['TaskName'], i + 1))

    _log_failure(depth, task, 'all_candidates_failed',
                 'candidates=%d' % len(candidates))
    if verbose > 2:
        print('depth {} task {} all {} candidates failed'.format(
            depth, task['TaskName'], len(candidates)))
    return False


def search_methods(state, task, remaining_tasks, plan, depth, verbose):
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
        branch_state = copy.deepcopy(state)
        # 应用分解方法，生成子任务列表和时态约束
        subtasks, new_constraints = method(
            branch_state, *task['Parameters'],
            task.get('StartTime'), task.get('EndTime'), COUNT, task.get('ResourceDemand')
        )

        if verbose > 2:
            print('depth {} new tasks: {}'.format(depth, subtasks))

        if subtasks is False:
            _log_failure(depth, task, 'method_returned_false', method.__name__)
            continue

        _reject_resource_events(subtasks)

        # 检查方法分解产生的时态约束是否一致，若不一致则发生回溯（任务分解产生的时态约束一定一致，这里是为了维护增量时态网络）
     
        stn_consistency, branch_state.stn = temporal_process.check_consistency(branch_state.stn, new_constraints, restore_on_failure=False)

        if not stn_consistency:
            record_temporal_backtrack()
            _log_failure(depth, task, 'method_temporal_inconsistent',
                         method.__name__)
            if verbose > 2:
                print('depth {} method decomposition temporal inconsistency'.format(depth))
            continue

        # 子任务插入当前任务网络继续规划
        solution = seek_plan(
            branch_state,  subtasks + remaining_tasks, 
            plan, depth + 1,  verbose 
        )

        if solution is not False and solution is not None:
            return solution

    # 所有分解方法均失败
    _log_failure(depth, task, 'method_all_decompositions_failed')
    if verbose > 2:
        print('depth {} method {} all decompositions failed'.format(depth, task['TaskName']))
    return False


def seek_plan(state, tasks,  plan, depth,   verbose=0):
    global FINAL_STATE
    """
    偏序规划核心函数
    所有可选任务均失败则返回 False，触发上层回溯
    """
    if verbose > 1:
        print('depth {} tasks {}'.format(depth, tasks))

    if _SEARCH_LOG is not None:
        _SEARCH_LOG.tick()
        _SEARCH_LOG.progress(depth, len(plan), len(tasks), get_backtrack_stats())

    # 终止条件：所有任务均已规划
    if tasks == []:
        if verbose > 2:
            print('depth {} returns plan {}'.format(depth, plan))
        FINAL_STATE = state
        return plan

    # 偏序任务选择：遍历所有满足时态前驱条件的任务
    found_eligible = False
    for i, task in enumerate(tasks):
        # 检查该任务是否满足偏序可调度条件（无未完成的时态前驱）
        if not is_eligible(task, tasks, state.stn):
            if verbose > 2:
                print('depth {} task {} has unfinished predecessors, skip'.format(depth, task['TaskName']))
            continue

        found_eligible = True
        remaining_tasks = tasks[:i] + tasks[i+1:]

        if _SEARCH_LOG is not None:
            _SEARCH_LOG.note_task(task['TaskName'])

        if verbose > 1:
            print('depth {} trying task {}'.format(depth, task['TaskName']))

        if task['TaskName'] in operators:
            result = search_operators(
                state, task, remaining_tasks, 
                plan, depth, verbose
            )
        elif task['TaskName'] in methods:
            result = search_methods(
                state, task, remaining_tasks, 
                plan, depth, verbose
            )
        else:
            print('There is no corresponding method or operator for task:{0}'.format(task['TaskName']))
            continue

        # 成功则直接返回
        if result is not False and result is not None:
            return result

        # 失败则继续尝试下一个可选任务（偏序回溯）
        if verbose > 1:
            print('depth {} task {} failed, trying next eligible task'.format(depth, task['TaskName']))

    # 没有任何可选任务（所有任务都有未完成前驱，或者都尝试失败）
    _log_failure(
        depth,
        {'TaskName': 'SEEK'},
        'no_eligible_task' if not found_eligible else 'all_eligible_tasks_failed',
        'remaining=%d' % len(tasks),
    )
    if verbose > 2:
        if not found_eligible:
            print('depth {} no eligible task found (all have unfinished predecessors)'.format(depth))
        else:
            print('depth {} all eligible tasks failed'.format(depth))
    return False

