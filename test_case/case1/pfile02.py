from re import T
import time
import sys
import os

# 将项目根目录添加到 Python 路径中，以便能够导入 htn_planner 模块
# 当前文件在 experiment_algorithm_compare/problem01/ 下，需要向上两级到达项目根目
project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, project_root)

# 将 experiment_algorithm_compare 目录添加到路径，以便导入 domain_total
experiment_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, experiment_dir)

import domain_total
# import htn_planner.TIR_Pyhop_PR as GSTIR_Pyhop
import htn_planner.TIR_Pyhop as GSTIR_Pyhop
import htn_planner.plan_utils as utils
import utils.gantt_visualize as visualize
from process_module.resource_process import ResourceModel
from process_module.temporal_process import TemporalConstraint


start_time = time.time()
initialState = GSTIR_Pyhop.State('state0')

# 月事件 A-M1: 嫦娥五号在轨状态巡检维护 相关状态
initialState.tlzj = {}
initialState.yljc = {}
initialState.dkjc = {}
initialState.sjhz = {}

# 月事件 A-M2: 嫦娥五号月球采样在轨作业 相关状态
initialState.gdyr = {}
initialState.zttp = {}
initialState.syqd = {}
initialState.sscj = {}
initialState.syzt = {}

# 月事件 A-M3: 天问一号综合传感器回传 相关状态
initialState.tyxc = {}
initialState.plcs = {}
initialState.sjhc = {}
initialState.plcs2 = {}
initialState.lljy = {}
initialState.ztfk = {}

# 月事件 A-M4: 空间站人工系统姿态校准 相关状态
initialState.mgqjz = {}
initialState.mccs = {}
initialState.sjsb = {}

# 月事件 A-M5: 天宫一号系统环境控制与生保工况确认 相关状态
initialState.cgqtc = {}
initialState.qcxttc = {}
initialState.gkqhcs = {}
initialState.qztqr = {}

TaskList = [
    {'TaskName':'A_M1', 'Parameters':['TH01'], 'StartTime':'A_M11_st', 'EndTime':'A_M11_et', 'TimeWindow':[], 'ResourceDemand':{}},
    {'TaskName':'A_M3', 'Parameters':['TH01'], 'StartTime':'A_M31_st', 'EndTime':'A_M31_et', 'TimeWindow':[], 'ResourceDemand':{}},

    {'TaskName':'B_M1', 'Parameters':['TH01'], 'StartTime':'B_M11_st', 'EndTime':'B_M11_et', 'TimeWindow':[], 'ResourceDemand':{}},
    {'TaskName':'B_M3', 'Parameters':['TH01'], 'StartTime':'B_M31_st', 'EndTime':'B_M31_et', 'TimeWindow':[], 'ResourceDemand':{}},

    {'TaskName':'C_M1', 'Parameters':['TH01'], 'StartTime':'C_M11_st', 'EndTime':'C_M11_et', 'TimeWindow':[], 'ResourceDemand':{}},
    {'TaskName':'C_M2', 'Parameters':['TH01'], 'StartTime':'C_M21_st', 'EndTime':'C_M21_et', 'TimeWindow':[], 'ResourceDemand':{}}
]

Constraints_List = [
        TemporalConstraint('A_M11_st', 'RT', 0),
        TemporalConstraint('A_M21_st', 'RT', 0),
        TemporalConstraint('A_M31_st', 'RT', 0),
        TemporalConstraint('A_M41_st', 'RT', 0),
        TemporalConstraint('A_M51_st', 'RT', 0),

        TemporalConstraint('B_M11_st', 'RT', 0),
        TemporalConstraint('B_M21_st', 'RT', 0),
        TemporalConstraint('B_M31_st', 'RT', 0),
        TemporalConstraint('B_M41_st', 'RT', 0),
        TemporalConstraint('B_M51_st', 'RT', 0),

        TemporalConstraint('C_M11_st', 'RT', 0),
        TemporalConstraint('C_M21_st', 'RT', 0),
        TemporalConstraint('C_M31_st', 'RT', 0),
        TemporalConstraint('C_M41_st', 'RT', 0),
        TemporalConstraint('C_M51_st', 'RT', 0),

        TemporalConstraint('A_M31_st', 'A_M11_et', 0),
        TemporalConstraint('A_M31_st', 'A_M21_et', 0),

        TemporalConstraint('B_M21_st', 'B_M11_et', 0),
        TemporalConstraint('B_M51_st', 'B_M21_et', 0),

        TemporalConstraint('C_M21_st', 'C_M11_et', 0),
        TemporalConstraint('C_M31_st', 'C_M21_et', 0),
        TemporalConstraint('C_M31_st', 'C_M11_et', 0)

    ]


Resource_List = [
        ResourceModel('TIANLIAN2-01', 'TTCR', 'TimeWindow', [
                (0,0)
                ,(0,1538 ), (1,4831 )
                ,(0,7375 ), (1,10752)
                ,(0,13295), (1,16781)
                ,(0,19326), (1,22826)

        ]),
        ResourceModel('PayloadPower', 'PayloadPower', 'Reusable', [(0,0), (3, float('inf'))]),
        ResourceModel('DR', 'DR', 'Reusable', [(0,0), (3,float('inf'))]),
        ResourceModel('COM', 'COM', 'Reusable', [(0,0), (3,float('inf'))]),
        ResourceModel('MR', 'MRD', 'Reusable', [(0,0), (1,float('inf'))]),
        ResourceModel('HTY', 'HTY', 'TimeWindow', [(0,0), (0,3600), (1,18000), (0,21600), (1,36000)])
    ]

Methods = GSTIR_Pyhop.get_methods()
Operators = GSTIR_Pyhop.get_operators()

# 记录结果
result, resource_list = GSTIR_Pyhop.plan(initialState, TaskList, Operators, Methods, Constraints_List, Resource_List, verbose=0)
end_time = time.time()
time_cost = end_time - start_time
max_finish_time = utils.get_finished_time(result)
utils.record_result(result, time_cost, resource_list, max_finish_time, os.path.dirname(os.path.abspath(__file__)))
visualize.visualize_gantt(result, Resource_List, resource_list, os.path.dirname(os.path.abspath(__file__)), ["A_F1"])
print('** TimeCost: ', end_time-start_time, 's')