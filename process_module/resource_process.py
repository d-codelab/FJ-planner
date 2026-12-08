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
def deal_resources(resource_demand, start_time_var, end_time_var, duration, read_time,
                   resource_list, selection_kinds=None, group_of=None):
    """
    处理资源约束的主接口函数
    :param resource_demand: 资源需求字典 {resource_kind: required_quantity 或
        {'quantity': n, 'mode': 'occupy'|'select'}}
    :param start_time_var: 任务开始时间变量
    :param end_time_var: 任务结束时间变量
    :param duration: 任务持续时间
    :param read_time: 任务最早可开始时间
    :param resource_list: 所有资源对象列表
    :param selection_kinds: 需要回传选中实例 ID 的资源种类集合；None 表示全部
    :param group_of: 关联组映射 {resource_id: group_id}；同组资源共享占用
    :returns:
        成功: (资源约束列表, selection)
              selection = {resource_kind: [选中的 resource_id, ...]}
        失败: False
    """
    if not resource_demand:
        return [], {}

    # 单资源需求情况
    if len(resource_demand) == 1:
        return _deal_single_resource(
            resource_demand, start_time_var, end_time_var, duration, read_time,
            resource_list, selection_kinds=selection_kinds, group_of=group_of
        )

    # 多资源需求情况
    else:
        return _deal_multiple_resources(
            resource_demand, start_time_var, end_time_var, duration, read_time,
            resource_list, selection_kinds=selection_kinds, group_of=group_of
        )


def _deal_single_resource(resource_demand, start_time_var, end_time_var, duration, read_time,
                          resource_list, selection_kinds=None, group_of=None):
    """
    处理单资源需求。
    需求值可以是数量，也可以是 {'quantity': n, 'mode': 'occupy'|'select'}。
    选位按关联组去重；mode='select' 只选位并钉开始时间，不扣减时间轴。
    返回 (资源约束, {资源种类: [选中实例 ID]})。
    """
    res_kind = list(resource_demand.keys())[0]
    spec = resource_demand[res_kind]
    if isinstance(spec, dict):
        res_num = spec.get('quantity', 1)
        mode = spec.get('mode', 'occupy')
    else:
        res_num = spec
        mode = 'occupy'

    # 按关联组聚合；未登记的实例各自成组
    groups = {}
    for res in resource_list:
        if res.resource_kind != res_kind:
            continue
        if group_of:
            group_id = group_of.get(res.resource_id, ('__single__', res.resource_id))
        else:
            group_id = ('__single__', res.resource_id)
        groups.setdefault(group_id, []).append(res)

    candidates = []
    for members in groups.values():
        available_time = _group_available_time(members, res_num, duration, read_time)
        if not available_time:
            continue
        member_ids = sorted((res.resource_id for res in members), key=_resource_sort_key)
        candidates.append((available_time, members, member_ids))

    # 没有可用资源
    if not candidates:
        return False

    # 最早可用优先；同一时刻按组内最小实例 ID（自然排序）
    min_available_time, members, member_ids = min(
        candidates, key=lambda item: (item[0][0], _resource_sort_key(item[2][0])))
    selected_id = member_ids[0]

    # mode='select' 只选位，不占用时间轴；占用由后续 hold 事件完成
    if mode != 'select':
        for res in members:
            res.update_timeline(min_available_time[0], min_available_time[1], res_num)

    # 返回资源约束，需要同时添加上下界约束来强制绑定开始时间
    res_constraints = [
        TemporalConstraint(start_time_var, 'RT', -min_available_time[0]),  # start_time >= min_available_time[0]
        TemporalConstraint('RT', start_time_var, min_available_time[0])    # start_time <= min_available_time[0]
    ]

    selection = {}
    if selection_kinds is None or res_kind in selection_kinds:
        selection[res_kind] = [selected_id]
    return res_constraints, selection


def _deal_multiple_resources(resource_demand, start_time_var, end_time_var, duration, read_time,
                             resource_list, selection_kinds=None, group_of=None):
    """
    处理多资源需求
    1. 为每种资源构建有效资源时间轴集合
    2. 执行笛卡尔积交集运算，生成复合资源时间轴
    3. 选择最早可用的复合资源
    4. 更新所有相关资源的时间轴
    返回 (资源约束, selection)。
    mode='select' 已支持（只选位不占用）；关联组在多资源路径中暂不支持。
    """
    resource_types_needed = list(resource_demand.keys())

    def _spec(kind):
        """把需求值归一化为 (数量, 模式)；裸数字视为数量且模式为 'occupy'"""
        spec = resource_demand[kind]
        if isinstance(spec, dict):
            return spec.get('quantity', 1), spec.get('mode', 'occupy')
        return spec, 'occupy'

    def _required_num(kind):
        """只取需求数量，供时间轴过滤使用"""
        return _spec(kind)[0]

    # 步骤1: 构建每种资源的有效资源时间轴集合
    matched_resources = {res_type: [] for res_type in resource_types_needed}

    for res in resource_list:
        if res.resource_kind in resource_types_needed:
            # 创建有效资源时间轴副本（只保留满足数量要求的时间段）
            required_num = _required_num(res.resource_kind)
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

    # 步骤4: 更新所有相关资源的时间轴（select 模式只选位，不占用）
    for res in resource_list:
        if res.resource_id in selected_resource_ids:
            required_num, mode = _spec(res.resource_kind)
            if mode != 'select':
                res.update_timeline(min_available_time[0], min_available_time[1],
                                    required_num)

    # 回传被选中的具体实例 ID（按资源种类分组）
    id_to_kind = {res.resource_id: res.resource_kind for res in resource_list}
    selection = {}
    for resource_id in selected_resource_ids:
        kind = id_to_kind.get(resource_id)
        if kind and (selection_kinds is None or kind in selection_kinds):
            selection.setdefault(kind, []).append(resource_id)

    # 返回资源约束，需要同时添加上下界约束来强制绑定开始时间
    res_constraints = [
        TemporalConstraint(start_time_var, 'RT', -min_available_time[0]),  # start_time >= min_available_time[0]
        TemporalConstraint('RT', start_time_var, min_available_time[0])    # start_time <= min_available_time[0]
    ]

    return res_constraints, selection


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


# ==================== 资源占用/释放与关联组接口 ====================

def _resource_sort_key(resource_id):
    """资源 ID 的自然排序：P1-2 排在 P1-10 之前；其它 ID 按字符串。"""
    text = str(resource_id)
    prefix, sep, suffix = text.rpartition('-')
    if sep and suffix.isdigit():
        return (0, prefix, int(suffix))
    return (1, text)


def _group_available_time(members, required_quantity, duration, read_time):
    """
    关联组共同的可用区间：组内所有成员都必须可用。
    TODO: 目前只支持单实例/组内成员同容量；同种多实例需求后续再扩展。
    """
    if len(members) == 1:
        return members[0].calculate_available_time(required_quantity, duration, read_time)

    common = members[0]
    for other in members[1:]:
        common = intersect_timelines(common, other)
        if common is None:
            return False
    return common.calculate_available_time(required_quantity, duration, read_time)


def get_quantity_at_time(timeline, time):
    """公开的时间轴数量查询（右端点编码：返回 [t_i, t_{i+1}) 对应的数量）。"""
    return _get_quantity_at_time(timeline, time)


def _group_members(resource_list, resource, group_of):
    """返回与 resource 同组的全部资源；没有关联组时只返回自身。"""
    if not group_of:
        return [resource]
    group_id = group_of.get(resource.resource_id, ('__single__', resource.resource_id))
    members = []
    for res in resource_list:
        if res.resource_kind != resource.resource_kind:
            continue
        other_id = group_of.get(res.resource_id, ('__single__', res.resource_id))
        if other_id == group_id:
            members.append(res)
    return members


def apply_resource_event(resource_list, event, event_time, selection=None, group_of=None):
    """
    应用 hold / release 资源事件（原地修改时间轴）。
      hold:    检查组内所有成员在 event_time 的可用量，再对组内成员扣减 [event_time, inf)
      release: 对组内成员加回 [event_time, inf)
    event['use_selected'] 为真时，资源 ID 取 selection[event['kind']][0]。
    返回 False 表示资源不存在或 hold 不可用。
    TODO: 多资源类型同事件（如同时释放多个种类）后续按需扩展。
    """
    kind = event.get('kind')
    resource_id = event.get('id')
    if event.get('use_selected'):
        ids = (selection or {}).get(kind) or []
        if not ids:
            return False
        resource_id = ids[0]
    if resource_id is None:
        return False

    target = None
    for res in resource_list:
        if res.resource_id == resource_id and (kind is None or res.resource_kind == kind):
            target = res
            break
    if target is None:
        return False

    members = _group_members(resource_list, target, group_of)
    quantity = event.get('quantity', 1)
    op = event.get('op')

    if op == 'hold':
        for res in members:
            if _get_quantity_at_time(res.quantity_timeline, event_time) < quantity:
                return False
        for res in members:
            res.update_timeline(event_time, float('inf'), quantity)
        return True

    if op == 'release':
        for res in members:
            res.update_timeline(event_time, float('inf'), -quantity)
        return True

    return False
