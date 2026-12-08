"""
搜索指引模块
核心作用：指引算法优先规划长持续时长的资源任务，从而尽可能减少资源任务回溯情形的出现
"""
import copy


class TaskNode:
    """任务节点类，用于表示任务网络中的任务"""
    
    def __init__(self, task_dict):
        """
        初始化任务节点
        :param task_dict: 任务字典，包含TaskName, Parameters, StartTime, EndTime等信息
        """
        self.task_name = task_dict['TaskName']
        self.parameters = task_dict.get('Parameters', [])
        self.start_time = task_dict.get('StartTime')
        self.end_time = task_dict.get('EndTime')
        self.time_window = task_dict.get('TimeWindow', [])
        self.resource_demand = task_dict.get('ResourceDemand', {})
        self.task_type = task_dict.get('TaskType', 'Normal')
        
        # 搜索指引相关属性
        self.weight = 0.0  # 任务权重
        self.planning_flag = 0  # 规划标签：0-未尝试，1-已尝试
        
        # 原始任务字典（用于规划时传递）
        self.original_dict = task_dict
    
    def to_dict(self):
        """转换回任务字典格式"""
        return self.original_dict
    
    def set_weight(self, weight):
        """设置任务权重"""
        self.weight = weight
    
    def set_planning_flag(self, flag):
        """设置规划标签"""
        self.planning_flag = flag
    
    def has_resource_demand(self):
        """判断任务是否有资源需求"""
        return bool(self.resource_demand)
    
    def get_resource_duration_sum(self):
        """
        计算资源需求持续时长总和（已废弃，保留用于兼容性）
        """
        if not self.has_resource_demand():
            return 0.0
        
        # 返回资源种类数（仅用于兼容性）
        return float(len(self.resource_demand))
    
    def __repr__(self):
        return f"TaskNode({self.task_name}, weight={self.weight}, flag={self.planning_flag})"


class SearchGuideModule:
    """搜索指引模块类"""
    
    def __init__(self, operators, methods):
        """
        初始化搜索指引模块
        :param operators: 操作符字典
        :param methods: 方法字典
        """
        self.operators = operators
        self.methods = methods
        self.weight_cache = {}  # 权重缓存，避免重复计算
    
    def build_task_network(self, tasks):
        """
        构建任务网络（将任务字典列表转换为TaskNode列表）
        :param tasks: 任务字典列表
        :return: TaskNode列表
        """
        task_network = []
        for task_dict in tasks:
            task_node = TaskNode(task_dict)
            task_network.append(task_node)
        return task_network
    
    def calculate_task_weight(self, task_node, state=None):
        """
        计算任务权重（基于松弛规划模型）
        :param task_node: 任务节点
        :param state: 当前状态（用于方法分解，可选）
        :return: 任务权重
        """
        task_name = task_node.task_name
        
        # 检查缓存
        cache_key = task_name
        if cache_key in self.weight_cache:
            return self.weight_cache[cache_key]
        
        # 原子任务：权重 = 资源需求持续时长总和
        if task_name in self.operators:
            weight = self._calculate_operator_weight(task_node)
            self.weight_cache[cache_key] = weight
            return weight
        
        # 复合任务：权重 = 所有分解方法中权重最小的
        elif task_name in self.methods:
            weight = self._calculate_method_weight(task_node, state)
            self.weight_cache[cache_key] = weight
            return weight
        
        else:
            # 未知任务类型，返回0
            return 0.0
    
    def _calculate_operator_weight(self, task_node):
        """
        计算原子任务权重
        原子任务权重 = 任务持续时长 × 资源需求种类数
        """
        # special_task_weights = {
        #     'C_F3': 2400.0,
        #     'C_F7': 3600.0,
        #     'C_F12': 6000.0,
        # }
        # if task_node.task_name in special_task_weights:
        #     return special_task_weights[task_node.task_name]

        # 获取操作符函数
        operator = self.operators[task_node.task_name]
        
        # 尝试获取任务持续时长
        try:
            # 创建一个临时状态来获取持续时长
            # 为临时state添加所有可能需要的属性（设为空字典）
            from htn_planner.GSTIR_Pyhop import State
            temp_state = State('temp')
            
            # 添加常见的状态属性（根据domain定义）
            temp_state.tlzj = {}
            temp_state.yljc = {}
            temp_state.dkjc = {}
            temp_state.sjhz = {}
            temp_state.gdyr = {}
            temp_state.zttp = {}
            temp_state.syqd = {}
            temp_state.sscj = {}
            temp_state.syzt = {}
            temp_state.tyxc = {}
            temp_state.plcs = {}
            temp_state.sjhc = {}
            temp_state.plcs2 = {}
            temp_state.lljy = {}
            temp_state.ztfk = {}
            temp_state.mgqjz = {}
            temp_state.mccs = {}
            temp_state.sjsb = {}
            temp_state.cgqtc = {}
            temp_state.qcxttc = {}
            temp_state.gkqhcs = {}
            temp_state.qztqr = {}
            
            result = operator(
                temp_state, 
                *task_node.parameters, 
                task_node.start_time, 
                task_node.end_time, 
                task_node.time_window,
                task_node.resource_demand
            )
            
            # 检查返回值
            if result is None or result is False:
                return 0.0
            
            # 解包返回值
            _, _, duration = result
            
            # 计算资源需求种类数
            resource_count = len(task_node.resource_demand) if task_node.resource_demand else 0
            
            # 如果没有资源需求，资源种类数视为1（避免权重为0）
            if resource_count == 0:
                resource_count = 1
            
            # 权重 = 任务持续时长 × 资源需求种类数
            weight = float(duration) * resource_count
            
            return weight
        except Exception as e:
            # 如果无法获取持续时长，返回0
            return 0.0
    
    def _calculate_method_weight(self, task_node, state):
        """
        计算复合任务权重
        复合任务权重 = 所有分解方法中子任务权重总和的最小值
        """
        task_name = task_node.task_name
        method_list = self.methods[task_name]
        
        min_weight = float('inf')
        
        for method in method_list:
            try:
                # 尝试分解任务（忽略前提条件）
                # 使用临时状态和计数器
                from htn_planner.GSTIR_Pyhop import State
                temp_state = State('temp') if state is None else state
                temp_count = 0
                
                # 方法签名: (state, spacecraft, st, et, timewindow, count, resource)
                subtasks, _ = method(
                    temp_state,
                    *task_node.parameters,      # spacecraft
                    task_node.start_time,       # st
                    task_node.end_time,         # et
                    task_node.time_window,      # timewindow
                    temp_count,                 # count
                    task_node.resource_demand   # resource
                )
                
                # 如果分解失败，跳过该方法
                if subtasks is False or subtasks is None:
                    continue
                
                # 计算子任务权重总和
                method_weight = 0.0
                for subtask_dict in subtasks:
                    subtask_node = TaskNode(subtask_dict)
                    subtask_weight = self.calculate_task_weight(subtask_node, temp_state)
                    method_weight += subtask_weight
                
                # 更新最小权重
                if method_weight < min_weight:
                    min_weight = method_weight
            
            except Exception as e:
                # 如果分解过程出错，跳过该方法
                continue
        
        # 如果所有方法都失败，返回0
        if min_weight == float('inf'):
            return 0.0
        
        return min_weight
    
    def initialize_task_weights(self, task_network, state=None):
        """
        初始化任务网络中所有任务的权重
        :param task_network: 任务网络（TaskNode列表）
        :param state: 当前状态
        """
        for task_node in task_network:
            weight = self.calculate_task_weight(task_node, state)
            task_node.set_weight(weight)
    
    def select_next_task(self, task_network, stn=None, verbose=0):
        """
        从任务网络中选择下一个要规划的任务
        选择规则：
        1. 先找出当前任务网络中没有前序任务的任务（时态上可立即执行的）
        2. 在这些任务中，选择规划标签为0且权重最高的任务
        :param task_network: 任务网络（TaskNode列表）
        :param stn: 时态网络（用于分析任务依赖关系）
        :param verbose: 详细程度
        :return: 选中的任务节点，如果没有可选任务则返回None
        """
        # 筛选出规划标签为0的未尝试任务
        untried_tasks = [task for task in task_network if task.planning_flag == 0]
        
        if not untried_tasks:
            if verbose > 2:
                print(f"  [任务选择] 所有任务都已尝试")
            return None
        
        if verbose > 2:
            print(f"  [任务选择] 未尝试任务: {[t.task_name for t in untried_tasks]}")
        
        # 如果提供了时态网络，进行时态依赖分析
        executable_tasks = untried_tasks
        if stn is not None:
            filtered = self._filter_executable_tasks(untried_tasks, task_network, stn)
            if filtered:
                executable_tasks = filtered
                if verbose > 2 and len(filtered) < len(untried_tasks):
                    filtered_out = [t.task_name for t in untried_tasks if t not in filtered]
                    print(f"  [任务选择] 时态依赖过滤掉: {filtered_out}")
                    print(f"  [任务选择] 可执行任务: {[t.task_name for t in executable_tasks]}")
        
        # 选择权重最高的任务
        # 当权重相同时，按任务名称字典序排序（A优先于Z），保证确定性
        # 使用sorted排序：先按权重降序，再按任务名升序，然后取第一个
        sorted_tasks = sorted(executable_tasks, key=lambda t: (-t.weight, t.task_name))
        
        if verbose > 2:
            print(f"  [任务选择] 排序后任务权重:")
            for i, t in enumerate(sorted_tasks[:5]):  # 只显示前5个
                print(f"    {i+1}. {t.task_name}: 权重={t.weight:.1f}, 标签={t.planning_flag}")
        
        selected_task = sorted_tasks[0] if sorted_tasks else None
        
        if verbose > 2 and selected_task:
            print(f"  [任务选择] 选中任务: {selected_task.task_name} (权重={selected_task.weight:.1f})")
        
        return selected_task
    
    def _filter_executable_tasks(self, candidate_tasks, all_tasks, stn):
        """
        筛选出在当前任务网络中没有前序任务的任务（时态上可立即执行的）
        :param candidate_tasks: 候选任务列表
        :param all_tasks: 当前任务网络中的所有任务
        :param stn: FloydWarshall对象（时态网络）
        :return: 可立即执行的任务列表
        """
        executable_tasks = []
        
        # 检查stn是否为FloydWarshall对象
        if not stn or not hasattr(stn, 'distance_matrix'):
            # 如果没有时态网络信息，返回所有候选任务
            return candidate_tasks
        
        distance_matrix = stn.distance_matrix
        
        for task in candidate_tasks:
            # 检查该任务是否有前序任务存在于当前任务网络中
            has_predecessor = False
            
            if task.start_time:
                # 遍历当前任务网络中的其他任务
                for other_task in all_tasks:
                    if other_task.task_name == task.task_name:
                        continue
                    
                    if not other_task.end_time:
                        continue
                    
                    # 检查距离矩阵：distance_matrix[task.start_time][other_task.end_time]
                    # TemporalConstraint(t1, t2, v) 对应 distance_matrix[t1][t2] = v，含义是 t2 - t1 <= v
                    # distance_matrix[task.start_time][other_task.end_time] = v
                    # 表示 other_task.end_time - task.start_time <= v
                    # 若 v <= 0，则 other_task.end_time <= task.start_time，即 other_task 必须先于 task 完成
                    # => other_task 是 task 的前序任务
                    if task.start_time in distance_matrix and other_task.end_time in distance_matrix.get(task.start_time, {}):
                        distance = distance_matrix[task.start_time].get(other_task.end_time, float('inf'))
                        
                        # 如果距离不是无穷大且<=0，说明存在前序约束
                        if distance != float('inf') and distance <= 0:
                            has_predecessor = True
                            break
            
            # 如果没有前序任务，则该任务可立即执行
            if not has_predecessor:
                executable_tasks.append(task)
        
        return executable_tasks if executable_tasks else candidate_tasks
    
    def _has_precedence_constraint(self, stn, predecessor_end, successor_start):
        """
        检查时态网络中是否存在前序约束：successor_start >= predecessor_end
        即predecessor必须在successor之前完成
        :param stn: 时态网络
        :param predecessor_end: 前序任务的结束时间节点
        :param successor_start: 后继任务的开始时间节点
        :return: 如果存在前序约束返回True，否则返回False
        """
        try:
            # STN是一个列表，包含所有时态约束
            if isinstance(stn, list):
                for constraint in stn:
                    # 约束格式：TemporalConstraint(time_point1, time_point2, value)
                    # 表示：time_point1 - time_point2 >= value
                    # 我们要找：successor_start - predecessor_end >= 0
                    if hasattr(constraint, 'time_point1') and hasattr(constraint, 'time_point2'):
                        if constraint.time_point1 == successor_start and constraint.time_point2 == predecessor_end:
                            if constraint.value >= 0:
                                return True
        except:
            pass
        
        return False
    
    def update_planning_flags(self, task_network, is_operator_success):
        """
        更新任务网络中所有任务的规划标签
        :param task_network: 任务网络（TaskNode列表）
        :param is_operator_success: 是否成功规划了一个原子任务
        """
        if is_operator_success:
            # 原子任务成功执行，重置所有任务的规划标签为0
            for task in task_network:
                task.set_planning_flag(0)
        else:
            # 复合任务分解，规划标签保持不变
            pass
    
    def convert_to_task_dicts(self, task_network):
        """
        将任务网络转换回任务字典列表
        :param task_network: 任务网络（TaskNode列表）
        :return: 任务字典列表
        """
        return [task.to_dict() for task in task_network]
    
    def clear_cache(self):
        """清空权重缓存"""
        self.weight_cache.clear()


def create_search_guide(operators, methods):
    """
    创建搜索指引模块实例的工厂函数
    :param operators: 操作符字典
    :param methods: 方法字典
    :return: SearchGuideModule实例
    """
    return SearchGuideModule(operators, methods)

