import copy
from process_module.temporal_process import TemporalConstraint
from process_module.resource_process import deal_resources
from process_module.temporal_process import get_earliest_can_start_time

# ==================== 任务类型常量定义 ====================
class TaskType:
    """任务类型常量"""
    NORMAL = "Normal"                           # 普通任务
    SPLIT_POINT = "SplitPointTask"              # 可拆分任务
    PART_RESOURCE_DEMAND = "PartResourceDemandTask"  # 分段资源任务
    RESOURCE_COUPLE = "ResourceCoupleTask"      # 资源耦合任务


# ==================== 分段资源任务处理模块 ====================
def process_part_resource_demand_task(task, state, stn, resource_list, verbose=0):
    """
    处理分段资源任务，按照前置资源优先原则进行资源分配
    :param task: 任务
    :param state: 当前状态
    :param stn: 简单时态网络对象
    :param resource_list: 资源列表
    :param verbose: 调试输出级别
    :return: (是否成功, 新增的资源约束列表) 或 False
    """
    
    task_name = task['TaskName']
    task_start = task['StartTime']
    part_resource_demands = task.get('PartResourceDemand', [])
    
    if not part_resource_demands:
        raise ValueError(f"分段资源任务 {task_name} 没有定义分段资源需求")
    
    # 获取任务的最早可开始时间
    if stn is None:
        task_earliest_start = 0
    else:
        task_earliest_start = get_earliest_can_start_time(stn, task_start)
        if task_earliest_start == float('inf'):
            task_earliest_start = 0
    
    # 解析分段资源需求
    resource_segments = []
    for demand in part_resource_demands:
        start_spec, end_spec, resource_spec = demand
        
        # 解析开始时间偏移
        start_type, start_offset = start_spec
        if start_type != 'atStart':
            raise ValueError(f"不支持的时间规范类型: {start_type}")
        
        # 解析结束时间偏移
        end_type, end_offset = end_spec
        if end_type != 'atStart':
            raise ValueError(f"不支持的时间规范类型: {end_type}")
        
        # 解析资源需求
        resource_kind, quantity = resource_spec
        
        resource_segments.append({
            'start_offset': start_offset,
            'end_offset': end_offset,
            'duration': end_offset - start_offset,
            'resource_kind': resource_kind,
            'quantity': quantity
        })
    
    # 按照开始时间排序（确保按时序处理）
    resource_segments.sort(key=lambda x: x['start_offset'])
    
    # 使用优先级切换算法处理多段资源需求
    result = _allocate_part_resources_with_priority_switch(
        task_name, task_start, task_earliest_start, resource_segments, resource_list, verbose
    )
    
    if result is False:
        return False
    
    # 返回成功和资源约束
    resource_constraints, allocated_times = result
    return resource_constraints


def _allocate_part_resources_with_priority_switch(task_name, task_start, task_earliest_start, resource_segments, resource_list, verbose=0):
    """
    使用优先级切换算法分配分段资源
    :param task_name: 任务名称
    :param task_start: 任务开始时间变量
    :param task_earliest_start: 任务最早可开始时间
    :param resource_segments: 资源段列表
    :param resource_list: 资源列表
    :param verbose: 调试输出级别
    :return: (资源约束列表, 分配的时间列表) 或 False
    """
    n = len(resource_segments)
    if n == 0:
        return [], []
    
    # 初始化：优先处理第一个资源需求
    current_priority = 0  # 当前优先处理的资源段索引
    allocated_times = [None] * n  # 记录每个资源段分配的开始时间
    max_iterations = 1000  # 防止无限循环
    iteration = 0
    previous_priority = None  # 记录上一次处理的资源段索引
    
    while iteration < max_iterations:
        iteration += 1
        
        # 处理当前优先级的资源段
        seg = resource_segments[current_priority]
        
        # 计算该资源段的最早可开始时间
        # 优先使用 previous_priority 推导
        if previous_priority is not None and allocated_times[previous_priority] is not None:
            # 从其他资源段切换过来，使用其他资源段的时间推导
            time_offset = seg['start_offset'] - resource_segments[previous_priority]['start_offset']
            seg_earliest_start = allocated_times[previous_priority] + time_offset
            
            # 这避免了算法退回到已经尝试过的时间点
            if allocated_times[current_priority] is not None and seg_earliest_start <= allocated_times[current_priority]:
                seg_earliest_start = allocated_times[current_priority] + 1
        else:
            # 第一次处理，使用任务最早开始时间
            seg_earliest_start = task_earliest_start + seg['start_offset']
        
        # 在资源时间轴上搜索可用时间段
        resource_kind = seg['resource_kind']
        quantity = seg['quantity']
        duration = seg['duration']
        
        # 找到该资源种类的所有实例
        candidate_resources = [r for r in resource_list if r.resource_kind == resource_kind]
        
        if not candidate_resources:
            if verbose > 0:
                print(f"未找到资源种类 {resource_kind} 的实例")
            return False
        
        # 搜索最早可用的资源时间
        min_available_time = None
        selected_resource = None
        
        for res in candidate_resources:
            available_time = res.calculate_available_time(quantity, duration, seg_earliest_start)
            if available_time:
                if min_available_time is None or available_time[0] < min_available_time[0]:
                    min_available_time = available_time
                    selected_resource = res
        
        if min_available_time is None:
            if verbose > 0:
                print(f"资源段 {current_priority} 无法找到可用资源")
            return False
        
        # 记录该资源段的分配时间和选中的资源实例
        allocated_times[current_priority] = min_available_time[0]
        allocated_resources = [None] * n  # 记录每个资源段选中的资源实例
        allocated_resources[current_priority] = selected_resource
        
        # 校验其他资源段的可行性
        all_feasible = True
        next_priority = None
        
        for i in range(n):
            if i == current_priority:
                continue
            
            other_seg = resource_segments[i]
            # 计算该资源段的理论时间区间
            time_offset = other_seg['start_offset'] - seg['start_offset']
            theoretical_start = allocated_times[current_priority] + time_offset
            theoretical_end = theoretical_start + other_seg['duration']
            
            # 检查该时间区间是否可行
            other_resource_kind = other_seg['resource_kind']
            other_quantity = other_seg['quantity']
            
            # 找到该资源种类的所有实例
            other_candidates = [r for r in resource_list if r.resource_kind == other_resource_kind]
            
            # 检查是否有任一实例可以满足，并记录选中的实例
            feasible = False
            for res in other_candidates:
                if _check_resource_availability(res, other_quantity, theoretical_start, theoretical_end):
                    feasible = True
                    allocated_resources[i] = res  # 记录选中的资源实例
                    break
            
            if not feasible:
                # 该资源段不可行，切换优先级
                all_feasible = False
                next_priority = i
                break
        
        # 如果所有资源段都可行，则分配成功
        if all_feasible:
            # 执行资源占用
            # 使用当前优先级资源段作为基准计算所有资源段的实际时间
            resource_constraints = []
            base_seg = resource_segments[current_priority]
            base_time = allocated_times[current_priority]
            
            for i in range(n):
                seg = resource_segments[i]
                # 计算相对于基准资源段的时间偏移
                time_offset = seg['start_offset'] - base_seg['start_offset']
                actual_start = base_time + time_offset
                actual_end = actual_start + seg['duration']
                
                # 直接使用之前选中的资源实例进行更新
                quantity = seg['quantity']
                allocated_resources[i].update_timeline(actual_start, actual_end, quantity)
            
            # 生成资源约束（只需要约束任务的开始时间）
            # 任务开始时间 = 基准资源段的开始时间 - 基准资源段的偏移量
            task_actual_start = base_time - base_seg['start_offset']
            resource_constraints.append(
                TemporalConstraint(task_start, 'RT', -task_actual_start)
            )
            
            return resource_constraints, allocated_times
        else:
            # 切换优先级
            previous_priority = current_priority
            current_priority = next_priority
    
    # 超过最大迭代次数，分配失败
    if verbose > 0:
        print(f"分段资源分配超过最大迭代次数")
    return False


def _check_resource_availability(resource, quantity, start_time, end_time):
    """
    检查资源在指定时间区间内是否可用
    :param resource: 资源对象
    :param quantity: 所需数量
    :param start_time: 开始时间
    :param end_time: 结束时间
    :return: 是否可用
    """
    timeline = resource.quantity_timeline
    
    # 遍历时间轴，检查 [start_time, end_time] 区间内的资源是否充足
    for i in range(len(timeline) - 1):
        _, t_i = timeline[i]
        q_i_plus_1, t_i_plus_1 = timeline[i + 1]
        
        # 找到包含 start_time 的区间
        if t_i <= start_time < t_i_plus_1:
            # 检查从 start_time 到 end_time 的所有区间
            j = i
            while j < len(timeline) - 1:
                _, t_j = timeline[j]
                q_j_plus_1, t_j_plus_1 = timeline[j + 1]
                
                # 如果资源不足，返回 False
                if q_j_plus_1 < quantity:
                    return False
                
                # 如果已经覆盖到 end_time，返回 True
                if t_j_plus_1 >= end_time:
                    return True
                
                j += 1
            
            # 如果遍历完所有区间仍未覆盖到 end_time，返回 False
            return False
    
    return False


# ==================== 资源耦合任务处理模块 ====================
def process_resource_couple_task(task, duration, stn, resource_list, resource_couple_info, verbose=0):
    """
    处理资源耦合任务，资源耦合任务具有资源需求，同时会在任务结束时改变资源状态
    :param task: 任务
    :param state: 当前状态
    :param stn: 简单时态网络对象
    :param resource_list: 资源列表
    :param verbose: 调试输出级别
    :return: (是否成功, 资源约束列表, 需要变更的资源ID) 或 False
    """
    
    task_name = task['TaskName']
    task_start = task['StartTime']
    task_end = task['EndTime']
    resource_demand = task.get('ResourceDemand', {})
    
    if not resource_couple_info:
        raise ValueError(f"资源耦合任务 {task_name} 没有定义资源耦合信息")
    
    # 获取待变更的资源ID 
    target_resource_id = next(iter(resource_couple_info))  # TODO:目前只能处理单一事件只产生一个资源状态变更的情况
    if not target_resource_id:
        raise ValueError(f"资源耦合任务 {task_name} 没有指定目标资源ID")
    
    # 查找目标资源对象
    target_resource = None
    for res in resource_list:
        if res.resource_id == target_resource_id:
            target_resource = res
            break
    
    if target_resource is None:
        if verbose > 0:
            print(f"未找到目标资源 {target_resource_id}")
        return False
    
    # 计算资源对象的规划时间
    res_systime = target_resource.systime
    
    # 获取任务的最早可开始时间
    if stn is None:
        task_earliest_start = 0
    else:
        task_earliest_start = get_earliest_can_start_time(stn, task_start)
        if task_earliest_start == float('inf'):
            task_earliest_start = 0
    
    # 任务的最早可开始时间必须不早于资源规划时间
    actual_earliest_start = max(task_earliest_start, res_systime)
    
    # 处理资源需求（如果有）
    resource_constraints = []
    if resource_demand:
        # 使用资源处理模块分配资源（新返回值：约束 + 选中实例）
        deal_result = deal_resources(
            resource_demand, task_start, task_end, duration, actual_earliest_start, resource_list
        )

        if deal_result is False:
            if verbose > 0:
                print(f"资源耦合任务 {task_name} 无法找到可用资源")
            return False

        resource_constraints, _selection = deal_result
    else:
        # 即使没有资源需求，也需要添加时态约束确保任务在 RT_i 之后执行
        resource_constraints = [
            TemporalConstraint(task_start, 'RT', -actual_earliest_start)
        ]
    
    # 返回成功，资源约束，以及目标资源ID（用于后续资源时间轴更新）
    return resource_constraints, target_resource_id


def splice_resource_timeline(original_resource, new_timeline, task_end_time, verbose=0):
    """
    拼接资源时间轴 将原资源时间轴中 t <= task_end_time 的部分与新资源时间轴中 t >= task_end_time 的部分拼接
    :param original_resource: 原始资源对象
    :param new_timeline: 新的资源时间轴（列表形式）
    :param task_end_time: 任务结束时间
    :param verbose: 调试输出级别
    :return: 拼接后的资源时间轴
    """
    spliced_timeline = []
    
    # 步骤1: 复制原资源时间轴中所有 t <= task_end_time 的时间点对
    for quantity, time in original_resource.quantity_timeline:
        if time <= task_end_time:
            spliced_timeline.append((quantity, time))
        else:
            break
    
    # 步骤2: 提取新资源时间轴中所有 t >= task_end_time 的时间点对
    for quantity, time in new_timeline:
        if time >= task_end_time:
            spliced_timeline.append((quantity, time))
    
    # 步骤3: 去除冗余点（相邻两个点资源数量相同的情况）
    if len(spliced_timeline) > 2:
        i = 1
        while i < len(spliced_timeline) - 1:
            q_prev, _ = spliced_timeline[i - 1]
            q_curr, _ = spliced_timeline[i]
            q_next, _ = spliced_timeline[i + 1]
            
            # 如果当前点的数量与前一个点和后一个点都相同，则删除当前点
            if abs(q_curr - q_prev) < 1e-9 and abs(q_curr - q_next) < 1e-9:
                spliced_timeline.pop(i)
            else:
                i += 1
    
    if verbose > 1:
        print(f"拼接后的资源时间轴: {spliced_timeline}")
    
    return spliced_timeline


def update_resource_timeline_for_couple_task(resource_list, target_resource_id, new_resource_state, task_end_time, verbose=0):
    """
    更新资源耦合任务的资源时间轴
    :param resource_list: 资源列表
    :param target_resource_id: 目标资源ID
    :param new_timeline: 新的资源时间轴
    :param task_end_time: 任务结束时间
    :param verbose: 调试输出级别
    :return: 是否更新成功
    """
    for res in resource_list:
        if res.resource_id == target_resource_id:
            # 拼接资源时间轴
            spliced_timeline = splice_resource_timeline(res, new_resource_state[target_resource_id], task_end_time, verbose)
            
            # 更新资源对象的时间轴
            res.quantity_timeline = spliced_timeline
            
            if verbose > 0:
                print(f"资源 {target_resource_id} 的时间轴已更新")
            
            return True
    
    if verbose > 0:
        print(f"未找到资源 {target_resource_id}")
    
    return False


# ==================== 任务特征处理主接口 ====================
def process_task_feature(task, state, stn, resource_list, count, verbose=0):
    """
    任务特征处理主接口，根据任务类型选择相应的处理模块
    :param task: 任务字典
    :param state: 当前状态
    :param stn: 简单时态网络对象
    :param resource_list: 资源列表
    :param count: 计数器
    :param verbose: 调试输出级别
    :return: 根据任务类型返回不同的结果
        - 可拆分任务: (子任务列表, 新增时态约束列表)
        - 分段资源任务: 资源约束列表 或 False
        - 资源耦合任务: (资源约束列表, 目标资源ID) 或 False
        - 普通任务: None（表示不需要特殊处理）
    """
    task_type = task.get('TaskType', TaskType.NORMAL)
    
    if task_type == TaskType.PART_RESOURCE_DEMAND:
        # 处理分段资源任务
        return process_part_resource_demand_task(task, state, stn, resource_list, verbose)
    
    elif task_type == TaskType.RESOURCE_COUPLE:
        # 处理资源耦合任务
        return process_resource_couple_task(task, state, stn, resource_list, verbose)
    
    else:
        # 普通任务，不需要特殊处理
        return None


def is_special_task(task):
    """
    判断任务是否为特殊任务（需要特征处理）
    
    :param task: 任务字典
    :return: 是否为特殊任务
    """
    task_type = task.get('TaskType', TaskType.NORMAL)
    return task_type in [TaskType.SPLIT_POINT, TaskType.PART_RESOURCE_DEMAND, TaskType.RESOURCE_COUPLE]

