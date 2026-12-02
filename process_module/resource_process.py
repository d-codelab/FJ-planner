import copy
from process_module.temporal_process import TemporalConstraint

# ==================== 资源类型常量定义 ====================
class ResourceType:
    """资源类型常量"""
    TIME_WINDOW = "TimeWindow"      # 时间窗型资源
    REUSABLE = "Reusable"           # 可重用型资源
    CONSUMABLE = "Consumable"       # 消耗型资源


# ==================== 资源模型类 ====================
class ResourceModel:
    """
    资源模型类，用于管理资源状态
    """
    def __init__(self, resource_id, resource_kind, resource_type, quantity_timeline=None):
        """
        初始化资源模型
        :param resource_id: 资源唯一标识符
        :param resource_kind: 资源种类
        :param resource_type: 资源类型 (TimeWindow/Reusable/Consumable)
        :param quantity_timeline: 资源时间轴
        """
        self.resource_id = resource_id
        self.resource_kind = resource_kind
        self.resource_type = resource_type
        self.quantity_timeline = quantity_timeline if quantity_timeline is not None else []
        self.systime = 0
        # 确保时间轴按时间排序
        self.quantity_timeline.sort(key=lambda x: x[1])
    
    def calculate_available_time(self, required_quantity, duration, read_time):
        """
        计算资源可用时间，给定任务最早可开始时间(read_time)，计算任务最早可行资源时间区间
        :param required_quantity: 所需资源数量
        :param duration: 任务持续时间
        :param read_time: 任务最早可开始时间（读取时间）
        :returns
            成功: (start_time, end_time) 表示可用的时间区间
            失败: False
        """
        N = len(self.quantity_timeline)
        i = 0

        while i < N - 1:
            _, start_time = self.quantity_timeline[i]
            res_quantity, end_time = self.quantity_timeline[i + 1]
            
            # 资源数量不足，跳过当前区间
            if res_quantity < required_quantity:
                i += 1
                continue
            
            # 确定实际可开始时间：取start_time和read_time的较大值
            actual_start = max(start_time, read_time)
            
            # 检查当前区间是否足够
            if actual_start + duration <= end_time:
                return (actual_start, actual_start + duration)
            
            # 当前区间不足，需要跨越多个区间检查
            # 从下一个区间开始，找到第一个资源不足或时间足够的位置
            k = i + 2
            while k <= N - 1:
                q_k, t_k = self.quantity_timeline[k]
                # 资源不足，无法继续
                if q_k < required_quantity:
                    break
                # 找到足够的时间段
                if actual_start + duration <= t_k:
                    return (actual_start, actual_start + duration)
                k += 1
            
            # 跳到资源不足的位置继续搜索
            i = k
        
        return False
    
    def update_timeline(self, start_time, end_time, required_quantity):
        """
        更新资源时间轴（根据资源类型采用不同的更新策略）
        :param start_time: 任务开始时间
        :param end_time: 任务结束时间
        :param required_quantity: 所需资源数量
        :returns: 是否更新成功
        """
        if start_time == "" or end_time == "":
            return False
        
        if self.resource_type in [ResourceType.TIME_WINDOW, ResourceType.REUSABLE]:
            return self._update_timeline_reusable(start_time, end_time, required_quantity)
        elif self.resource_type == ResourceType.CONSUMABLE:
            return self._update_timeline_consumable(start_time, end_time, required_quantity)
        else:
            raise ValueError(f"未知的资源类型: {self.resource_type}")
    
    def _update_timeline_reusable(self, start_time, end_time, num):
        """
        更新时间窗型/可重用型资源的时间轴
        :param start_time: 任务开始时间
        :param end_time: 任务结束时间
        :param num: 所需资源数量
        :return: 是否更新成功
        """
        updated = False
        
        # 步骤1: 处理开始时间点 - 若不存在则插入
        if not self._time_exists(start_time):
            # 找到满足 t_k < start_time < t_{k+1} 的 (q_{k+1}, t_{k+1})
            for i in range(len(self.quantity_timeline) - 1):
                _, t_i = self.quantity_timeline[i]
                q_i_plus_1, t_i_plus_1 = self.quantity_timeline[i + 1]
                if t_i < start_time < t_i_plus_1:
                    self.quantity_timeline.append((q_i_plus_1, start_time))
                    self.quantity_timeline.sort(key=lambda x: x[1])
                    updated = True
                    break
        
        # 步骤2: 处理结束时间点 - 若不存在则插入
        if not self._time_exists(end_time):
            # 找到满足 t_k < end_time < t_{k+1} 的 (q_{k+1}, t_{k+1})
            for i in range(len(self.quantity_timeline) - 1):
                _, t_i = self.quantity_timeline[i]
                q_i_plus_1, t_i_plus_1 = self.quantity_timeline[i + 1]
                if t_i < end_time < t_i_plus_1:
                    self.quantity_timeline.append((q_i_plus_1, end_time))
                    self.quantity_timeline.sort(key=lambda x: x[1])
                    updated = True
                    break

        # 步骤3: 更新 start_time < t_i <= end_time 区间内的资源数量
        for i in range(len(self.quantity_timeline)):
            quantity, time = self.quantity_timeline[i]
            if start_time < time <= end_time:
                self.quantity_timeline[i] = (quantity - num, time)
                updated = True
        
        # 步骤4: 删除冗余时间点（q_i = q_{i+1}的情况）
        # for i in range(len(self.quantity_timeline) - 1):
        #     quantity, time = self.quantity_timeline[i]
        #     if abs(time - end_time) < 1e-9:
        #         if quantity == self.quantity_timeline[i + 1][0]:
        #             self.quantity_timeline.pop(i)
        #         break
        #     if time > end_time:  # 如果已遍历完所有小于结束时间的点，则跳出循环
        #         break
        self._remove_redundant_points()
        
        self.systime = max(self.systime, end_time)

        return updated 
    
    def _update_timeline_consumable(self, start_time, end_time, num):
        """
        更新消耗型资源的时间轴
        """
        updated = False
        
        # 步骤1: 处理开始时间点
        if not self._time_exists(start_time):
            # 找到满足 t_k < start_time < t_{k+1} 的 (q_{k+1}, t_{k+1})
            for i in range(len(self.quantity_timeline) - 1):
                _, t_i = self.quantity_timeline[i]
                q_i_plus_1, t_i_plus_1 = self.quantity_timeline[i + 1]
                if t_i < start_time < t_i_plus_1:
                    self.quantity_timeline.append((q_i_plus_1, start_time))
                    self.quantity_timeline.sort(key=lambda x: x[1])
                    updated = True
                    break
        
        # 步骤2: 更新 t_i > start_time 的所有资源数量
        for i in range(len(self.quantity_timeline)):
            quantity, time = self.quantity_timeline[i]
            if time > start_time:
                self.quantity_timeline[i] = (quantity - num, time)
                updated = True
        
        self.systime = max(self.systime, end_time)
        
        return updated
    
    def _time_exists(self, time):
        """检查时间点是否存在于时间轴中"""
        return any(abs(t - time) < 1e-9 for _, t in self.quantity_timeline)  # 工程上不使用==来判断，可能会有浮点影响
    
    def _remove_redundant_points(self):
        """删除冗余的时间点（相邻两个点资源数量相同的情况）"""
        i = 1
        while i < len(self.quantity_timeline) - 1:
            q_curr, _ = self.quantity_timeline[i]
            q_next, _ = self.quantity_timeline[i + 1]

            # 如果当前点的数量与下一个点相同，则删除当前点
            if abs(q_curr - q_next) < 1e-9:
                self.quantity_timeline.pop(i)
            else:
                i += 1
    
    def get_timeline_copy(self):
        """获取时间轴的深拷贝"""
        return copy.deepcopy(self.quantity_timeline)


# ==================== 资源时间轴交集运算 ====================
def intersect_timelines(resource1, resource2):
    """
    计算两个资源时间轴的交集
    :param resource1: 第一个资源对象
    :param resource2: 第二个资源对象
    :returns: 新的资源对象，其时间轴为两个输入资源的交集
    """
    timeline1 = resource1.quantity_timeline
    timeline2 = resource2.quantity_timeline

    if not timeline1 or not timeline2:
        return None
    
    max_time = min(timeline1[-1][1], timeline2[-1][1])

    # 合并所有时间点
    all_times = sorted(set([t for _, t in timeline1 if t <= max_time] + [t for _, t in timeline2 if t <= max_time]))
    
    if len(all_times) < 2:
        return None
    
    # 构建交集时间轴
    intersection = [(0, 0)]
    
    # 遍历所有相邻的时间点对，计算每个区间的交集数量
    for i in range(len(all_times) - 1):
        t_current = all_times[i]
        t_next = all_times[i + 1]
        
        # 获取区间 [t_current, t_next] 的数量
        q1 = _get_quantity_at_time(timeline1, t_current)
        q2 = _get_quantity_at_time(timeline2, t_current)
        
        # 交集数量（两个都为1时才为1）
        intersection_quantity = min(q1, q2)
        
        # 添加点 (intersection_quantity, t_next)
        # 表示区间 [t_current, t_next] 的数量为 intersection_quantity
        # 但要去除冗余：如果和上一个点的数量相同，则更新时间而不是添加新点
        if len(intersection) == 1:
            # 第一个区间，直接添加
            intersection.append((intersection_quantity, t_next))
        elif intersection[-1][0] == intersection_quantity:
            # 数量相同，更新最后一个点的时间
            intersection[-1] = (intersection_quantity, t_next)
        else:
            # 数量不同，添加新点
            intersection.append((intersection_quantity, t_next))
            
    # 如果交集为空或只有起始点，返回 None
    if len(intersection) <= 1:
        return None
    
    # 创建新的资源对象
    # 将两个资源的ID都转换为列表，然后合并
    if isinstance(resource1.resource_id, list):
        id_list1 = resource1.resource_id
    else:
        id_list1 = [resource1.resource_id]
    
    if isinstance(resource2.resource_id, list):
        id_list2 = resource2.resource_id
    else:
        id_list2 = [resource2.resource_id]

    combined_id = id_list1 + id_list2

    return ResourceModel(
        resource_id=combined_id,
        resource_kind="Intersection",
        resource_type=resource1.resource_type,
        quantity_timeline=intersection
    )


def _get_quantity_at_time(timeline, time):
    """
    获取时间轴在指定时间点的资源数量
    :param timeline: 资源时间轴
    :param time: 查询的时间点
    :returns: 该时间点的资源可用数量
    """
    # 找到 time 所在的区间 [t_i, t_{i+1}]，返回 q_{i+1}
    for i in range(len(timeline) - 1):
        _, t_i = timeline[i]
        q_i_plus_1, t_i_plus_1 = timeline[i + 1]
        if t_i <= time < t_i_plus_1:
            return q_i_plus_1
    
    # 如果 time >= 最后一个时间点，返回最后一个点的数量
    if timeline and time >= timeline[-1][1]:
        return timeline[-1][0]
    
    return 0


def recursive_intersect(resource_groups):
    """
    递归计算多个资源组的笛卡尔积交集
    :param resource_groups: 资源组列表，每个组包含同一种类的多个资源实例
    :returns: 所有可能的资源组合的交集列表
    """
    if len(resource_groups) == 0:
        return []
    
    if len(resource_groups) == 1:
        return resource_groups[0]
    
    if len(resource_groups) == 2:
        return intersect_resource_groups(resource_groups[0], resource_groups[1])
    
    # 递归处理：先处理后面的组，然后与第一组做交集
    first_group = resource_groups[0]
    rest_result = recursive_intersect(resource_groups[1:])
    
    return intersect_resource_groups(first_group, rest_result)


def intersect_resource_groups(group1, group2):
    """
    计算两个资源组之间的笛卡尔积交集
    :param group1: 第一个资源组
    :param group2: 第二个资源组
    :returns: 所有可能配对的交集资源列表
    """
    intersections = []
    
    for res1 in group1:
        for res2 in group2:
            intersect_result = intersect_timelines(res1, res2)
            if intersect_result:
                intersections.append(intersect_result)
    
    return intersections


# ==================== 资源与规划衔接接口 ====================
def deal_resources(resource_demand, start_time_var, end_time_var, duration, read_time, resource_list):
    """
    处理资源约束的主接口函数    
    :param resource_demand: 资源需求字典 {resource_kind: required_quantity}
    :param start_time_var: 任务开始时间变量
    :param end_time_var: 任务结束时间变量
    :param duration: 任务持续时间
    :param read_time: 任务最早可开始时间
    :param resource_list: 所有资源对象列表
    :returns:
        成功: 返回资源约束列表（时态约束）
        失败: 返回False
    """
    if not resource_demand:
        return []
    
    # 单资源需求情况
    if len(resource_demand) == 1:
        return _deal_single_resource(
            resource_demand, start_time_var, end_time_var, duration, read_time, resource_list
        )
    
    # 多资源需求情况
    else:
        return _deal_multiple_resources(
            resource_demand, start_time_var, end_time_var, duration, read_time, resource_list
        )


def _deal_single_resource(resource_demand, start_time_var, end_time_var, duration, read_time, resource_list):
    """
    处理单资源需求，遍历该资源种类的所有实例，选择最早可用的资源
    """
    res_kind = list(resource_demand.keys())[0]
    res_num = resource_demand[res_kind]
    
    # 收集该资源种类的所有候选时间
    res_candidate_times = {}
    
    for res in resource_list:
        if res.resource_kind == res_kind:
            available_time = res.calculate_available_time(res_num, duration, read_time)
            if available_time:
                res_candidate_times[res.resource_id] = available_time
    
    # 如果没有可用资源，返回False
    if not res_candidate_times:
        return False
    
    # 选择最早可用的资源
    min_res_id = min(res_candidate_times, key=lambda x: res_candidate_times[x][0])
    min_available_time = res_candidate_times[min_res_id]
    
    # 更新该资源的时间轴
    for res in resource_list:
        if res.resource_id == min_res_id:
            res.update_timeline(min_available_time[0], min_available_time[1], res_num)
            break
    
    # 返回资源约束，需要同时添加上下界约束来强制绑定开始时间
    res_constraints = [
        TemporalConstraint(start_time_var, 'RT', -min_available_time[0]),  # start_time >= min_available_time[0]
        TemporalConstraint('RT', start_time_var, min_available_time[0])    # start_time <= min_available_time[0]
    ]
    
    return res_constraints


def _deal_multiple_resources(resource_demand, start_time_var, end_time_var, duration, read_time, resource_list):
    """
    处理多资源需求
    1. 为每种资源构建有效资源时间轴集合
    2. 执行笛卡尔积交集运算，生成复合资源时间轴
    3. 选择最早可用的复合资源
    4. 更新所有相关资源的时间轴
    """
    resource_types_needed = list(resource_demand.keys())
    
    # 步骤1: 构建每种资源的有效资源时间轴集合
    matched_resources = {res_type: [] for res_type in resource_types_needed}
    
    for res in resource_list:
        if res.resource_kind in resource_types_needed:
            # 创建有效资源时间轴副本（只保留满足数量要求的时间段）
            required_num = resource_demand[res.resource_kind]
            effective_timeline = _create_effective_timeline(res, required_num)
            
            if effective_timeline:
                matched_resources[res.resource_kind].append(effective_timeline)
    
    # 确保所有需要的资源都有至少一个实例
    for res_type, res_list in matched_resources.items():
        if not res_list:
            return False
    
    # 步骤2: 执行笛卡尔积交集运算
    resource_groups = [matched_resources[res_type] for res_type in resource_types_needed]
    composite_timelines = recursive_intersect(resource_groups)
    
    if not composite_timelines:
        return False
    
    # 步骤3: 在复合资源时间轴中选择最早可用的时间段
    res_candidate_times = []
    
    for comp_res in composite_timelines:
        # 复合资源的需求数量统一为1
        available_time = comp_res.calculate_available_time(1, duration, read_time)
        if available_time:
            res_candidate_times.append((comp_res.resource_id, available_time))
    
    if not res_candidate_times:
        return False
    
    # 选择最早可用的复合资源
    min_composite = min(res_candidate_times, key=lambda x: x[1][0])
    selected_resource_ids = min_composite[0]
    min_available_time = min_composite[1]
    
    # 步骤4: 更新所有相关资源的时间轴
    for res in resource_list:
        if res.resource_id in selected_resource_ids:
            required_num = resource_demand[res.resource_kind]
            res.update_timeline(min_available_time[0], min_available_time[1], required_num)
    
    # 返回资源约束，需要同时添加上下界约束来强制绑定开始时间
    res_constraints = [
        TemporalConstraint(start_time_var, 'RT', -min_available_time[0]),  # start_time >= min_available_time[0]
        TemporalConstraint('RT', start_time_var, min_available_time[0])    # start_time <= min_available_time[0]
    ]
    
    return res_constraints


def _create_effective_timeline(resource, required_quantity):
    """
    创建有效资源时间轴副本，只保留资源可用量大于required_quantity的资源区间
    :param resource: 原始资源对象
    :param required_quantity: 所需资源数量
    :returns: 有效资源时间轴对象，如果没有满足条件的时间段则返回None
    """
    effective_timeline = []
    
    for i in range(len(resource.quantity_timeline)):
        quantity, time = resource.quantity_timeline[i]
        
        # 只保留满足数量要求的时间点
        if quantity >= required_quantity:
            # 将数量统一设为1（用于后续的复合资源处理）
            if len(effective_timeline) > 1 and effective_timeline[-1][0] == 1:
                effective_timeline.pop(-1)
                effective_timeline.append((1, time))
            else:
                effective_timeline.append((1, time))
        else:
            if len(effective_timeline) > 1 and effective_timeline[-1][0] == 0:
                effective_timeline.pop(-1)
                effective_timeline.append((0, time))
            else:
                effective_timeline.append((0, time))
            
    if not effective_timeline or all(q == 0 for q, _ in effective_timeline):
        return None
    
    # 创建新的资源对象
    return ResourceModel(
        resource_id=resource.resource_id,
        resource_kind=resource.resource_kind,
        resource_type=resource.resource_type,
        quantity_timeline=effective_timeline
    )
