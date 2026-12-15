import copy
"""
时态约束处理模块
"""


def initialize_empty_distance_matrix():
    """初始化一个空的距离矩阵"""
    return {}


def initialize_distance_matrix_from_stn(stn):
    """
    基于简单时态网络初始化距离矩阵
    :param stn: 简单时态网络对象
    :return: 距离矩阵字典
    """
    distance_matrix = {}
    nodes = stn.get_nodes()
    
    for node_i in nodes:
        distance_matrix[node_i] = {}
        for node_j in nodes:
            if node_i == node_j:
                distance_matrix[node_i][node_j] = 0.0
            else:
                distance_matrix[node_i][node_j] = stn.BIG_NUMBER
    
    return distance_matrix


def deep_copy_distance_matrix(distance_matrix):
    """深拷贝距离矩阵"""
    return copy.deepcopy(distance_matrix)


class TemporalConstraint:
    """时态约束类，表示两个时间点之间的约束关系"""
    
    def __init__(self, time_point1, time_point2, value):
        """
        初始化时态约束
        :param time_point1: 第一个时间点
        :param time_point2: 第二个时间点
        :param value: 约束值
        """
        self.time_point1 = time_point1
        self.time_point2 = time_point2
        self.value = value
    
    def get_time_point1(self):
        """获取第一个时间点"""
        return self.time_point1
    
    def get_time_point2(self):
        """获取第二个时间点"""
        return self.time_point2
    
    def get_value(self):
        """获取约束值"""
        return self.value


class FloydWarshall:
    """Floyd-Warshall算法实现类，用于检查时态网络一致性"""
    
    def __init__(self, stn=None, other=None):
        """
        初始化Floyd-Warshall对象
        :param stn: 简单时态网络对象
        :param other: 另一个FloydWarshall对象（用于拷贝）
        """
        if stn:
            self._initialize_from_stn(stn)
        elif other:
            self._initialize_from_other(other)
        else:
            self._initialize_empty()

    def __deepcopy__(self, memo):
        """快速深拷贝：距离矩阵只包含不可变浮点数，按行复制即可。"""
        cls = self.__class__
        result = cls.__new__(cls)
        memo[id(self)] = result
        result.stn = copy.deepcopy(self.stn, memo)
        result.distance_matrix = {
            row_key: row.copy()
            for row_key, row in self.distance_matrix.items()
        }
        result.nodes = set(self.nodes)
        result.temporal_constraints = list(self.temporal_constraints)
        result.consistent = self.consistent
        result.earliest_solution = dict(self.earliest_solution)
        result.latest_solution = dict(self.latest_solution)
        return result
    
    def _initialize_from_stn(self, stn):
        """从STN初始化"""
        self.stn = stn
        self.distance_matrix = initialize_distance_matrix_from_stn(stn)
        self.nodes = set(stn.get_nodes())
        self.temporal_constraints = stn.temporal_constraints
        self.consistent = stn.consistent
        self.earliest_solution = stn.earliest_solution
        self.latest_solution = stn.latest_solution
    
    def _initialize_from_other(self, other):
        """从另一个FloydWarshall对象拷贝初始化"""
        self.stn = other.stn
        self.distance_matrix = deep_copy_distance_matrix(other.distance_matrix)
        self.nodes = copy.deepcopy(other.nodes)
        self.temporal_constraints = copy.deepcopy(other.temporal_constraints)
        self.consistent = other.consistent
        self.earliest_solution = copy.deepcopy(other.earliest_solution)
        self.latest_solution = copy.deepcopy(other.latest_solution)
    
    def _initialize_empty(self):
        """初始化为空"""
        self.stn = SimpleTemporalNetwork()
        self.distance_matrix = initialize_empty_distance_matrix()
        self.nodes = set()
        self.temporal_constraints = []
        self.consistent = 1
        self.earliest_solution = {}
        self.latest_solution = {}
    
    def is_temporal_plan(self):
        """检查是否为时态规划"""
        return bool(self.nodes)
    
    def add_new_node(self, new_node):
        """
        为Floyd-Warshall矩阵添加新的节点
        :param new_node: 新节点
        """
        self.stn.add_node(new_node)
        self.nodes.add(new_node)
        self.distance_matrix[new_node] = {}
        
        for node in self.distance_matrix.keys():
            self.distance_matrix[new_node][node] = self.stn.BIG_NUMBER
            self.distance_matrix[node][new_node] = self.stn.BIG_NUMBER
    
    def _filter_redundant_constraints(self, constraints):
        """
        过滤冗余约束
        :param constraints: 约束列表
        :return: 过滤后的约束列表
        """
        filtered = []
        
        for constraint in constraints:
            from_node = constraint.get_time_point1()
            to_node = constraint.get_time_point2()
            constraint_value = constraint.get_value()
            
            # 确保节点存在
            if from_node not in self.distance_matrix:
                self.add_new_node(from_node)
            if to_node not in self.distance_matrix:
                self.add_new_node(to_node)
            
            # 仅添加非冗余约束
            current_distance = self.distance_matrix[from_node].get(to_node, self.stn.BIG_NUMBER)
            if current_distance == self.stn.BIG_NUMBER or constraint_value < current_distance:
                filtered.append(constraint)
                self.distance_matrix[from_node][to_node] = constraint_value
                self.stn.add_temporal_constraint(constraint)
        
        return filtered

    def _has_negative_cycle(self):
        """检查是否存在负环"""
        for node in self.nodes:
            if self.distance_matrix[node].get(node, 0) < 0:
                return True
        return False

    def incremental_check_consistency(self, new_constraints, restore_on_failure=True):
        """
        增量检测一致性

        :param restore_on_failure: 失败时是否恢复原网络。规划器在临时的
            branch_state 上检查时传 False，失败后分支会直接丢弃，可省去
            整张距离矩阵的备份拷贝。
        """
        old_state = FloydWarshall(other=self) if restore_on_failure else None
        
        # 预处理新约束以移除冗余
        filtered_constraints = self._filter_redundant_constraints(new_constraints)
        
        # 如果没有有效的约束要添加，则无需继续
        if not filtered_constraints:
            return True
        
        # 运行Floyd-Warshall增量传播新约束
        if not self._propagate_constraints_incrementally(filtered_constraints):
            self.stn.set_consistent(-1)
            if old_state is not None:
                self.restore_from(old_state)
            return False
        
        # STN仍然一致
        self.stn.set_consistent(1)
        return True
    
    def _propagate_constraints_incrementally(self, constraints):
        """
        增量传播约束
        :param constraints: 约束列表
        :return: 是否成功（无负环）
        """
        for constraint in constraints:
            time_point1 = constraint.get_time_point1()
            time_point2 = constraint.get_time_point2()
            
            # 从涉及新约束的节点进行传播
            for node_i in self.nodes:
                for node_j in self.nodes:
                    # 通过time_point1传播
                    dist_via_tp1 = (
                        self.distance_matrix[node_i].get(time_point1, self.stn.BIG_NUMBER) + 
                        self.distance_matrix[time_point1].get(node_j, self.stn.BIG_NUMBER)
                    )
                    if dist_via_tp1 < self.distance_matrix[node_i].get(node_j, self.stn.BIG_NUMBER):
                        self.distance_matrix[node_i][node_j] = dist_via_tp1
                    
                    # 通过time_point2传播
                    dist_via_tp2 = (
                        self.distance_matrix[node_i].get(time_point2, self.stn.BIG_NUMBER) + 
                        self.distance_matrix[time_point2].get(node_j, self.stn.BIG_NUMBER)
                    )
                    if dist_via_tp2 < self.distance_matrix[node_i].get(node_j, self.stn.BIG_NUMBER):
                        self.distance_matrix[node_i][node_j] = dist_via_tp2
            
            # 检查负环
            if self._has_negative_cycle():
                return False
        
        return True
    
    def full_check_consistency(self, new_constraints, restore_on_failure=True):
        """
        完整一致性检验，时间复杂度为O(n^3)

        :param restore_on_failure: 失败时是否恢复原网络。
        """
        # 备份当前状态，供回溯使用
        old_state = FloydWarshall(other=self) if restore_on_failure else None
        
        # 预处理新约束以移除冗余
        filtered_constraints = self._filter_redundant_constraints(new_constraints)
        
        # 如果没有有效的约束要添加，则无需继续
        if not filtered_constraints:
            return True
        
        # 运行Floyd-Warshall算法传播新约束
        if not self._propagate_constraints_fully():
            self.stn.set_consistent(-1)
            if old_state is not None:
                self.restore_from(old_state)
            return False
        
        # STN仍然一致
        self.stn.set_consistent(1)
        return True
    
    def _propagate_constraints_fully(self):
        """
        完整传播约束
        :return: 是否成功（无负环）
        """
        for node_k in self.nodes:
            for node_i in self.nodes:
                for node_j in self.nodes:
                    dist_via_k = (
                        self.distance_matrix[node_i].get(node_k, self.stn.BIG_NUMBER) + 
                        self.distance_matrix[node_k].get(node_j, self.stn.BIG_NUMBER)
                    )
                    if dist_via_k < self.distance_matrix[node_i].get(node_j, self.stn.BIG_NUMBER):
                        self.distance_matrix[node_i][node_j] = dist_via_k
        
        # 检查负环
        return not self._has_negative_cycle()
    
    def initial_check_consistency(self):
        """
        Floyd-Warshall算法检验STN的一致性，时间复杂度为O(n^3)
        :return: 是否一致
        """
        # 初始化距离矩阵
        for constraint in self.temporal_constraints:
            from_node = constraint.get_time_point1()
            to_node = constraint.get_time_point2()
            constraint_value = constraint.get_value()
            
            current_distance = self.distance_matrix[from_node].get(to_node, self.stn.BIG_NUMBER)
            if current_distance == self.stn.BIG_NUMBER or constraint_value < current_distance:
                self.distance_matrix[from_node][to_node] = constraint_value
        
        # 运行Floyd-Warshall算法传播约束
        if not self._propagate_constraints_fully():
            self.stn.set_consistent(-1)
            return False
        
        # STN一致
        self.stn.set_consistent(1)
        return True

    def find_earliest_solution(self):
        """
        找到所有节点到"RT"节点的最短距离，作为最早开始时刻解
        :return: 最早解字典
        """
        solution = {}
        if self.stn.consistent == -1:
            return solution
        
        for node in self.distance_matrix.keys():
            solution[node] = -1 * self.distance_matrix[node].get("RT", self.stn.BIG_NUMBER)
        
        self.stn.earliest_solution = solution
        return solution
    
    def find_latest_solution(self):
        """
        找到"RT"节点到所有节点的最短距离，作为最晚结束时刻解
        :return: 最晚解字典
        """
        solution = {}
        if self.stn.consistent == -1:
            return solution
        
        for node in self.distance_matrix.keys():
            solution[node] = self.distance_matrix["RT"].get(node, self.stn.BIG_NUMBER)
        
        self.stn.latest_solution = solution
        return solution
    
    def print_distance_matrix(self):
        """打印距离矩阵"""
        result = []
        cell_width = 10
        
        # 打印表头
        result.append("".ljust(cell_width))
        for col in self.distance_matrix.keys():
            result.append(col.ljust(cell_width))
        result.append("\n")
        
        # 打印每一行
        for row in self.distance_matrix.keys():
            result.append(row.ljust(cell_width))
            for col in self.distance_matrix[row].keys():
                result.append(f"{self.distance_matrix[row][col]:<{cell_width}.1f}")
            result.append("\n")
        
        return "".join(result)
    
    def print_solution(self):
        """打印解决方案"""
        result = []
        
        # 整理节点
        nodes = set()
        for time_point in self.stn.get_nodes():
            if time_point == "RT":
                nodes.add(time_point)
                continue
            nodes.add(time_point.split(".")[0])
        
        # 定义列宽
        column_widths = {
            'task_id': len("TaskId") + 2,
            'duration': len("Duration") + 2,
            'earliest_start': len("EarliestStart") + 2,
            'latest_start': len("LatestStart") + 2,
            'earliest_end': len("EarliestEnd") + 2,
            'latest_end': len("LatestEnd") + 4
        }
        
        # 添加表头
        result.append(
            f" {'TaskId'.ljust(column_widths['task_id'])} "
            f"{'Duration'.ljust(column_widths['duration'])} "
            f"{'EarliestStart'.ljust(column_widths['earliest_start'])} "
            f"{'EarliestEnd'.ljust(column_widths['earliest_end'])} "
            f"{'LatestStart'.ljust(column_widths['latest_start'])} "
            f"{'LatestEnd'.ljust(column_widths['latest_end'])}\n"
        )
        
        # 添加分隔线
        total_width = sum(column_widths.values())
        result.append("-" * total_width + "\n")
        
        # TODO: 校验这里的时态变量获取是否正确（是否使用.s和.e作为时态变量名称）
        # 添加任务和持续时间
        for time_point in nodes:
            if time_point == "RT":
                continue
            
            task_id = time_point
            earliest_start = self.find_earliest_solution().get(f"{task_id}.s", self.stn.BIG_NUMBER)
            earliest_end = self.find_earliest_solution().get(f"{task_id}.e", self.stn.BIG_NUMBER)
            latest_start = self.find_latest_solution().get(f"{task_id}.s", self.stn.BIG_NUMBER)
            latest_end = self.find_latest_solution().get(f"{task_id}.e", self.stn.BIG_NUMBER)
            duration = earliest_end - earliest_start
            
            result.append(
                f"{task_id.ljust(column_widths['task_id'])} "
                f"{duration:<{column_widths['duration']}.2f} "
                f"{earliest_start:<{column_widths['earliest_start']}.2f} "
                f"{earliest_end:<{column_widths['earliest_end']}.2f} "
                f"{latest_start:<{column_widths['latest_start']}.2f} "
                f"{latest_end:<{column_widths['latest_end']}.2f}\n"
            )
        
        return "".join(result)
    
    def restore_from(self, other):
        """
        从另一个STN中恢复具体节点及约束
        :param other: 另一个FloydWarshall对象
        """
        self.nodes = copy.deepcopy(other.nodes)
        self.temporal_constraints = copy.deepcopy(other.temporal_constraints)
        self.distance_matrix = deep_copy_distance_matrix(other.distance_matrix)
        self.consistent = other.consistent
        self.earliest_solution = copy.deepcopy(other.earliest_solution)
        self.latest_solution = copy.deepcopy(other.latest_solution)
    
    def if_temporal_plan(self):
        if len(self.nodes) == 0 or self.nodes == set() or self.nodes is None:
            return False
        else:
            return True


class SimpleTemporalNetwork:
    """简单时态网络类"""
    
    BIG_NUMBER = float('inf')
    
    def __init__(self):
        self.nodes = []
        self.consistent = 1
        self.temporal_constraints = []
        self.earliest_solution = {}
        self.latest_solution = {}

    def __deepcopy__(self, memo):
        cls = self.__class__
        result = cls.__new__(cls)
        memo[id(self)] = result
        result.nodes = list(self.nodes)
        result.consistent = self.consistent
        # TemporalConstraint 创建后不再修改，可共享引用。
        result.temporal_constraints = list(self.temporal_constraints)
        result.earliest_solution = dict(self.earliest_solution)
        result.latest_solution = dict(self.latest_solution)
        return result
    
    def get_nodes(self):
        """获取所有节点"""
        return self.nodes
    
    def add_node(self, node):
        """添加节点"""
        if node not in self.nodes:
            self.nodes.append(node)
    
    def add_temporal_constraint(self, constraint):
        """添加时态约束"""
        self.temporal_constraints.append(constraint)
    
    def set_consistent(self, consistent_value):
        """设置一致性状态"""
        self.consistent = consistent_value
    
    def restore_from(self, other):
        """从另一个STN恢复"""
        self.__dict__ = copy.deepcopy(other.__dict__)


def initialize_temporal_network(constraints):
    """
    对外函数接口：初始化时态网络
    :param constraints: 约束列表
    :return: (是否一致, FloydWarshall对象)
    """
    stn = SimpleTemporalNetwork()
    
    # 确保所有的节点都被加入到网络中
    for constraint in constraints:
        stn.add_node(constraint.time_point1)
        stn.add_node(constraint.time_point2)
        stn.add_temporal_constraint(constraint)
    
    # 初始化距离矩阵
    floyd_warshall = FloydWarshall(stn=stn)
    result = floyd_warshall.initial_check_consistency()
    
    return result, floyd_warshall


def check_consistency(floyd_warshall, new_constraints, default_check_type='incremental',
                      restore_on_failure=True):
    """
    对外接口函数：时态一致性检查
    :param floyd_warshall: FloydWarshall对象
    :param new_constraints: 新约束列表
    :param restore_on_failure: 失败时是否恢复原网络；规划器传 False
    :return: (是否一致, FloydWarshall对象)
    """
    # 检查并添加新的节点
    for constraint in new_constraints:
        floyd_warshall.stn.add_node(constraint.time_point1)
        floyd_warshall.stn.add_node(constraint.time_point2)
    
    if default_check_type == 'incremental':
        result = floyd_warshall.incremental_check_consistency(
            new_constraints, restore_on_failure=restore_on_failure)
    else:
        result = floyd_warshall.full_check_consistency(
            new_constraints, restore_on_failure=restore_on_failure)
    return result, floyd_warshall


def get_earliest_can_start_time(floyd_warshall, node):
    """
    对外接口函数：返回指定节点的最早可开始时间
    :param floyd_warshall: FloydWarshall对象
    :param node: 要查询的节点名称
    :return: 节点的最早开始时间，如果节点不存在或网络不一致，则返回无穷大
    """
    if floyd_warshall.stn.consistent != 1:
        return float('inf')
    return floyd_warshall.find_earliest_solution().get(node, float('inf'))
