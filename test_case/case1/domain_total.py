from process_module.temporal_process import TemporalConstraint
# import htn_planner.TIR_Pyhop_PR as GSTIR_Pyhop
import htn_planner.TIR_Pyhop as GSTIR_Pyhop


# ========== 月事件 A-M1: 核心舱在轨状态巡检与维护 ==========
def m_A_M1(state, spacecraft, st=None, et=None, timewindow=None, count=None, resource=None):
    subtask1_st = 'A_F1_st' + str(count)
    subtask1_et = 'A_F1_et' + str(count)
    subtask2_st = 'A_F2_st' + str(count)
    subtask2_et = 'A_F2_et' + str(count)
    subtask3_st = 'A_F3_st' + str(count)
    subtask3_et = 'A_F3_et' + str(count)
    subtask4_st = 'A_F4_st' + str(count)
    subtask4_et = 'A_F4_et' + str(count)
    subtasks = [
        {'TaskName':'A_F1', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask1_st, 'EndTime':subtask1_et, 'TimeWindow':timewindow, 'ResourceDemand':{'TTCR':1}},
        {'TaskName':'A_F2', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask2_st, 'EndTime':subtask2_et, 'TimeWindow':timewindow, 'ResourceDemand':{'TTCR':1, 'PayloadPower':1}},
        {'TaskName':'A_F3', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask3_st, 'EndTime':subtask3_et, 'TimeWindow':timewindow, 'ResourceDemand':{'TTCR':1, 'DR':1}},
        {'TaskName':'A_F4', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask4_st, 'EndTime':subtask4_et, 'TimeWindow':timewindow, 'ResourceDemand':{'PayloadPower':1}},

    ]
    constraints = [
        TemporalConstraint(subtask1_st, st, 0),
        TemporalConstraint(subtask2_st, subtask1_et, 0),
        TemporalConstraint(subtask3_st, subtask2_et, 0),
        TemporalConstraint(subtask4_st, subtask3_et, 0),
        TemporalConstraint(et, subtask4_et, 0), 
    ]
    return subtasks, constraints

GSTIR_Pyhop.declare_methods('A_M1', m_A_M1)

def A_F1(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 300
    state.tlzj[spacecraft] = {'status':True, 'EffectTime':et, 'ReadTime':[et]}
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def A_F2(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 200
    state.yljc[spacecraft] = {'status':True, 'EffectTime':et, 'ReadTime':[et]}  # 效果
    constraints = [TemporalConstraint(st, et, duration),  # 任务自身持续时长约束
                    TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def A_F3(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 400
    state.dkjc[spacecraft] = {'status':True, 'EffectTime':et, 'ReadTime':[et]}
    constraints = [TemporalConstraint(st, et, duration),
                    TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def A_F4(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 150
    state.sjhz[spacecraft] = {'status':True, 'EffectTime':et, 'ReadTime':[et]}
    constraints = [TemporalConstraint(st, et, duration),
                    TemporalConstraint(et, st, -duration)]
    return state, constraints, duration


# ========== 月事件 A-M2: 流体物理科学载荷在轨试验 ==========
def m_A_M2(state, spacecraft, st=None, et=None, timewindow=None, count=None, resource=None):
    subtask1_st = 'A_F5_st' + str(count)
    subtask1_et = 'A_F5_et' + str(count)
    subtask2_st = 'A_F6_st' + str(count)
    subtask2_et = 'A_F6_et' + str(count)
    subtask3_st = 'A_F7_st' + str(count)
    subtask3_et = 'A_F7_et' + str(count)
    subtask4_st = 'A_F8_st' + str(count)
    subtask4_et = 'A_F8_et' + str(count)
    subtask5_st = 'A_F9_st' + str(count)
    subtask5_et = 'A_F9_et' + str(count)
    subtasks = [
        {'TaskName':'A_F5', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask1_st, 'EndTime':subtask1_et, 'TimeWindow':timewindow, 'ResourceDemand':{'PayloadPower':1}},
        {'TaskName':'A_F6', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask2_st, 'EndTime':subtask2_et, 'TimeWindow':timewindow, 'ResourceDemand':{'TTCR':1}},
        {'TaskName':'A_F7', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask3_st, 'EndTime':subtask3_et, 'TimeWindow':timewindow, 'ResourceDemand':{'PayloadPower':1, 'TTCR':1}},
        {'TaskName':'A_F8', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask4_st, 'EndTime':subtask4_et, 'TimeWindow':timewindow, 'ResourceDemand':{'PayloadPower':1, 'DR':1}},
        {'TaskName':'A_F9', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask5_st, 'EndTime':subtask5_et, 'TimeWindow':timewindow, 'ResourceDemand':{'PayloadPower':1, 'TTCR':1}},
    ]
    constraints = [
        TemporalConstraint(subtask1_st, st, 0),
        TemporalConstraint(subtask2_st, subtask1_et, 0),
        TemporalConstraint(subtask3_st, subtask2_et, 0),
        TemporalConstraint(subtask4_st, subtask3_et, 0),
        TemporalConstraint(subtask5_st, subtask4_et, 0),
        TemporalConstraint(et, subtask5_et, 0)
    ]
    return subtasks, constraints

GSTIR_Pyhop.declare_methods('A_M2', m_A_M2)

def A_F5(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 600
    state.gdyr[spacecraft] = {'status':True, 'EffectTime':et, 'ReadTime':[et]}
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def A_F6(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 300
    state.zttp[spacecraft] = {'status':True, 'EffectTime':et, 'ReadTime':[et]}
    constraints = [TemporalConstraint(st, et, duration),
                    TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def A_F7(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 100
    state.syqd[spacecraft] = {'status':True, 'EffectTime':et, 'ReadTime':[et]}
    constraints = [TemporalConstraint(st, et, duration),
                    TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def A_F8(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 1800
    state.sscj[spacecraft] = {'status':True, 'EffectTime':et, 'ReadTime':[et]}
    constraints = [TemporalConstraint(st, et, duration),
                    TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def A_F9(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 200
    state.syzt[spacecraft] = {'status':True, 'EffectTime':et, 'ReadTime':[et]}
    constraints = [TemporalConstraint(st, et, duration),
                    TemporalConstraint(et, st, -duration)]
    return state, constraints, duration


# ========== 月事件 A-M3: 天地数据综合传输与下传 ==========
def m_A_M3(state, spacecraft, st=None, et=None, timewindow=None, count=None, resource=None):
    subtask1_st = 'A_F10_st' + str(count)
    subtask1_et = 'A_F10_et' + str(count)
    subtask2_st = 'A_F11_st' + str(count)
    subtask2_et = 'A_F11_et' + str(count)
    subtask3_st = 'A_F12_st' + str(count)
    subtask3_et = 'A_F12_et' + str(count)
    subtask4_st = 'A_F13_st' + str(count)
    subtask4_et = 'A_F13_et' + str(count)
    subtask5_st = 'A_F14_st' + str(count)
    subtask5_et = 'A_F14_et' + str(count)
    subtask6_st = 'A_F15_st' + str(count)
    subtask6_et = 'A_F15_et' + str(count)
    subtasks = [
        {'TaskName':'A_F10', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask1_st, 'EndTime':subtask1_et, 'TimeWindow':timewindow, 'ResourceDemand':{'DR':2, 'TTCR':1}},
        {'TaskName':'A_F11', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask2_st, 'EndTime':subtask2_et, 'TimeWindow':timewindow, 'ResourceDemand':{'DR':3, 'TTCR':1}},
        {'TaskName':'A_F12', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask3_st, 'EndTime':subtask3_et, 'TimeWindow':timewindow, 'ResourceDemand':{'PayloadPower':1, 'DR':1}},
        {'TaskName':'A_F13', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask4_st, 'EndTime':subtask4_et, 'TimeWindow':timewindow, 'ResourceDemand':{'DR':3, 'TTCR':1}},
        {'TaskName':'A_F14', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask5_st, 'EndTime':subtask5_et, 'TimeWindow':timewindow, 'ResourceDemand':{'DR':1, 'TTCR':1}},
        {'TaskName':'A_F15', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask6_st, 'EndTime':subtask6_et, 'TimeWindow':timewindow, 'ResourceDemand':{'TTCR':1}},
    ]
    constraints = [
        TemporalConstraint(subtask1_st, st, 0),
        TemporalConstraint(subtask2_st, subtask1_et, 0),
        TemporalConstraint(subtask3_st, subtask2_et, 0),
        TemporalConstraint(subtask4_st, subtask3_et, 0),
        TemporalConstraint(subtask5_st, subtask4_et, 0),
        TemporalConstraint(subtask6_st, subtask5_et, 0),
        TemporalConstraint(et, subtask6_et, 0)
    ]
    return subtasks, constraints

GSTIR_Pyhop.declare_methods('A_M3', m_A_M3)

def A_F10(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 1200
    state.tyxc[spacecraft] = {'status':True, 'EffectTime':et, 'ReadTime':[et]}
    constraints = [TemporalConstraint(st, et, duration),
                    TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def A_F11(state, spacecraft, st=None, et=None, timewindow=None, resource=None, split_tab=None):
    if split_tab == 'split':
        subtasks = [
            {'TaskName':'A_F11_p1', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':st+'p1', 'EndTime':et+'p1', 'TimeWindow':timewindow, 'ResourceDemand':{'DR':3, 'TTCR':1}},
            {'TaskName':'A_F11_p2', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':st+'p2', 'EndTime':et+'p2', 'TimeWindow':timewindow, 'ResourceDemand':{'DR':3, 'TTCR':1}},
            {'TaskName':'A_F11_p3', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':st+'p3', 'EndTime':et+'p3', 'TimeWindow':timewindow, 'ResourceDemand':{'DR':3, 'TTCR':1}},
        ]
        new_constraints = [
            TemporalConstraint(st+'p1', st, 0),
            TemporalConstraint(et, et+'p3', 0),
            TemporalConstraint(st+'p2', et+'p1', 0),
            TemporalConstraint(st+'p3', et+'p2', 0)
        ]
        return subtasks, new_constraints 
    else:
        duration = 600
        state.plcs[spacecraft] = {'status':True, 'EffectTime':et, 'ReadTime':[et]}
        constraints = [TemporalConstraint(st, et, duration),
                    TemporalConstraint(et, st, -duration)]
        return state, constraints, duration

def A_F11_p1(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 200
    constraints = [TemporalConstraint(st, et, duration),
                TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def A_F11_p2(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 200
    constraints = [TemporalConstraint(st, et, duration),
                TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def A_F11_p3(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 200
    state.plcs[spacecraft] = {'status':True, 'EffectTime':et, 'ReadTime':[et]}
    constraints = [TemporalConstraint(st, et, duration),
                TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def A_F12(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 300
    state.sjhc[spacecraft] = {'status':True, 'EffectTime':et, 'ReadTime':[et]}
    constraints = [TemporalConstraint(st, et, duration),
                    TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def A_F13(state, spacecraft, st=None, et=None, timewindow=None, resource=None, split_tab=None):
    if split_tab == 'split':
        subtasks = [
            {'TaskName':'A_F13_p1', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':st+'p1', 'EndTime':et+'p1', 'TimeWindow':timewindow, 'ResourceDemand':{'DR':3, 'TTCR':1}},
            {'TaskName':'A_F13_p2', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':st+'p2', 'EndTime':et+'p2', 'TimeWindow':timewindow, 'ResourceDemand':{'DR':3, 'TTCR':1}},
            {'TaskName':'A_F13_p3', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':st+'p3', 'EndTime':et+'p3', 'TimeWindow':timewindow, 'ResourceDemand':{'DR':3, 'TTCR':1}},
        ]
        new_constraints = [
            TemporalConstraint(st+'p1', st, 0),
            TemporalConstraint(et, et+'p3', 0),
            TemporalConstraint(st+'p2', et+'p1', 0),
            TemporalConstraint(st+'p3', et+'p2', 0)
        ]
        return subtasks, new_constraints 
    else:
        duration = 750
        state.plcs2[spacecraft] = {'status':True, 'EffectTime':et, 'ReadTime':[et]}
        constraints = [TemporalConstraint(st, et, duration),
                        TemporalConstraint(et, st, -duration)]
        return state, constraints, duration

def A_F13_p1(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 250
    constraints = [TemporalConstraint(st, et, duration),
                    TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def A_F13_p2(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 250
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def A_F13_p3(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 250
    state.plcs2[spacecraft] = {'status':True, 'EffectTime':et, 'ReadTime':[et]}
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def A_F14(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 400
    state.lljy[spacecraft] = {'status':True, 'EffectTime':et, 'ReadTime':[et]}
    constraints = [TemporalConstraint(st, et, duration),
                    TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def A_F15(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 150
    state.ztfk[spacecraft] = {'status':True, 'EffectTime':et, 'ReadTime':[et]}
    constraints = [TemporalConstraint(st, et, duration),
                    TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

# ========== 月事件 A-M4: 空间站姿轨控系统常规校准 ==========
def m_A_M4(state, spacecraft, st=None, et=None, timewindow=None, count=None, resource=None):
    subtask1_st = 'A_F16_st' + str(count)
    subtask1_et = 'A_F16_et' + str(count)
    subtask2_st = 'A_F17_st' + str(count)
    subtask2_et = 'A_F17_et' + str(count)
    subtask3_st = 'A_F18_st' + str(count)
    subtask3_et = 'A_F18_et' + str(count)
    subtasks = [
        {'TaskName':'A_F16', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask1_st, 'EndTime':subtask1_et, 'TimeWindow':timewindow, 'ResourceDemand':{'TTCR':1}},
        {'TaskName':'A_F17', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask2_st, 'EndTime':subtask2_et, 'TimeWindow':timewindow, 'ResourceDemand':{'TTCR':1}},
        {'TaskName':'A_F18', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask3_st, 'EndTime':subtask3_et, 'TimeWindow':timewindow, 'ResourceDemand':{'DR':1, 'TTCR':1}},
    ]
    constraints = [
        TemporalConstraint(subtask1_st, st, 0),
        TemporalConstraint(subtask2_st, subtask1_et, 0),
        TemporalConstraint(subtask3_st, subtask2_et, 0),
        TemporalConstraint(et, subtask3_et, 0)
    ]
    return subtasks, constraints

GSTIR_Pyhop.declare_methods('A_M4', m_A_M4)

def A_F16(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 900
    state.mgqjz[spacecraft] = {'status':True, 'EffectTime':et, 'ReadTime':[et]}
    constraints = [TemporalConstraint(st, et, duration),
                    TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def A_F17(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 600
    state.mccs[spacecraft] = {'status':True, 'EffectTime':et, 'ReadTime':[et]}
    constraints = [TemporalConstraint(st, et, duration),
                    TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def A_F18(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 200
    state.sjsb[spacecraft] = {'status':True, 'EffectTime':et, 'ReadTime':[et]}
    constraints = [TemporalConstraint(st, et, duration),
                    TemporalConstraint(et, st, -duration)]
    return state, constraints, duration


# ========== 月事件 A-M5: 环控生保系统参数调测与工况确认 ==========
def m_A_M5(state, spacecraft, st=None, et=None, timewindow=None, count=None, resource=None):
    subtask1_st = 'A_F19_st' + str(count)
    subtask1_et = 'A_F19_et' + str(count)
    subtask2_st = 'A_F20_st' + str(count)
    subtask2_et = 'A_F20_et' + str(count)
    subtask3_st = 'A_F21_st' + str(count)
    subtask3_et = 'A_F21_et' + str(count)
    subtask4_st = 'A_F22_st' + str(count)
    subtask4_et = 'A_F22_et' + str(count)
    subtasks = [
        {'TaskName':'A_F19', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask1_st, 'EndTime':subtask1_et, 'TimeWindow':timewindow, 'ResourceDemand':{'TTCR':1, 'PayloadPower':1}},
        {'TaskName':'A_F20', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask2_st, 'EndTime':subtask2_et, 'TimeWindow':timewindow, 'ResourceDemand':{'PayloadPower':1}},
        {'TaskName':'A_F21', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask3_st, 'EndTime':subtask3_et, 'TimeWindow':timewindow, 'ResourceDemand':{'TTCR':1, 'PayloadPower':1}},
        {'TaskName':'A_F22', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask4_st, 'EndTime':subtask4_et, 'TimeWindow':timewindow, 'ResourceDemand':{'TTCR':1, 'PayloadPower':1}},
    ]
    constraints = [
        TemporalConstraint(subtask1_st, st, 0),
        TemporalConstraint(subtask2_st, subtask1_et, 0),
        TemporalConstraint(subtask3_st, subtask2_et, 0),
        TemporalConstraint(subtask4_st, subtask3_et, 0),
        TemporalConstraint(et, subtask4_et, 0)
    ]
    return subtasks, constraints

GSTIR_Pyhop.declare_methods('A_M5', m_A_M5)

def A_F19(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 500
    state.cgqtc[spacecraft] = {'status':True, 'EffectTime':et, 'ReadTime':[et]}
    constraints = [TemporalConstraint(st, et, duration),
                    TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def A_F20(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 800
    state.qcxttc[spacecraft] = {'status':True, 'EffectTime':et, 'ReadTime':[et]}
    constraints = [TemporalConstraint(st, et, duration),
                    TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def A_F21(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 400
    state.gkqhcs[spacecraft] = {'status':True, 'EffectTime':et, 'ReadTime':[et]}
    constraints = [TemporalConstraint(st, et, duration),
                    TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def A_F22(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 200
    state.qztqr[spacecraft] = {'status':True, 'EffectTime':et, 'ReadTime':[et]}
    constraints = [TemporalConstraint(st, et, duration),
                    TemporalConstraint(et, st, -duration)]
    return state, constraints, duration


# ========== 事件 B-M1: 问天舱材料科学载荷在轨运行与数据采集 ==========
def m_B_M1(state, spacecraft, st=None, et=None, timewindow=None, count=None, resource=None):
    subtask1_st = 'B_F1_st' + str(count)
    subtask1_et = 'B_F1_et' + str(count)
    subtask2_st = 'B_F2_st' + str(count)
    subtask2_et = 'B_F2_et' + str(count)
    subtask3_st = 'B_F3_st' + str(count)
    subtask3_et = 'B_F3_et' + str(count)
    subtask4_st = 'B_F4_st' + str(count)
    subtask4_et = 'B_F4_et' + str(count)
    subtask5_st = 'B_F5_st' + str(count)
    subtask5_et = 'B_F5_et' + str(count)
    subtasks = [
        {'TaskName':'B_F1', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask1_st, 'EndTime':subtask1_et, 'TimeWindow':timewindow, 'ResourceDemand':{'PayloadPower':1}},
        {'TaskName':'B_F2', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask2_st, 'EndTime':subtask2_et, 'TimeWindow':timewindow, 'ResourceDemand':{'TTCR':1}},
        {'TaskName':'B_F3', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask3_st, 'EndTime':subtask3_et, 'TimeWindow':timewindow, 'ResourceDemand':{'TTCR':1}},
        {'TaskName':'B_F4', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask4_st, 'EndTime':subtask4_et, 'TimeWindow':timewindow, 'ResourceDemand':{'DR':2}},
        {'TaskName':'B_F5', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask5_st, 'EndTime':subtask5_et, 'TimeWindow':timewindow, 'ResourceDemand':{'DR':1}},
    ]
    constraints = [
        TemporalConstraint(subtask1_st, st, 0), # 闭包关系，最早的子任务晚于复合任务的开始时间
        TemporalConstraint(subtask2_st, subtask1_et, 0),  # 子任务间时序关系，子任务2晚于子任务1执行（2st>=1et）
        TemporalConstraint(subtask3_st, subtask2_et, 0),  # 子任务间时序关系，子任务3晚于子任务2执行（3st>=2et）
        TemporalConstraint(subtask4_st, subtask3_et, 0),  # 子任务间时序关系，子任务4晚于子任务3执行（4st>=3et）
        TemporalConstraint(subtask5_st, subtask4_et, 0),  # 子任务间时序关系，子任务5晚于子任务4执行 (5st>=4et)
        TemporalConstraint(et, subtask5_et, 0)  # 闭包关系，最晚的子任务早于复合任务的结束时间
    ]
    return subtasks, constraints

GSTIR_Pyhop.declare_methods('B_M1', m_B_M1)

def B_F1(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 900
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def B_F2(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 400
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def B_F3(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 150
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def B_F4(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 2400
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def B_F5(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 300
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration


# ========== 事件 B-M2: 空间站轨道微小修正与姿态保持 ==========
def m_B_M2(state, spacecraft, st=None, et=None, timewindow=None, count=None, resource=None):
    subtask1_st = 'B_F6_st' + str(count)
    subtask1_et = 'B_F6_et' + str(count)
    subtask2_st = 'B_F7_st' + str(count)
    subtask2_et = 'B_F7_et' + str(count)
    subtask3_st = 'B_F8_st' + str(count)
    subtask3_et = 'B_F8_et' + str(count)
    subtask4_st = 'B_F9_st' + str(count)
    subtask4_et = 'B_F9_et' + str(count)
    subtasks = [
        {'TaskName':'B_F6', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask1_st, 'EndTime':subtask1_et, 'TimeWindow':timewindow, 'ResourceDemand':{'TTCR':1}},
        {'TaskName':'B_F7', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask2_st, 'EndTime':subtask2_et, 'TimeWindow':timewindow, 'ResourceDemand':{'PayloadPower':1}},
        {'TaskName':'B_F8', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask3_st, 'EndTime':subtask3_et, 'TimeWindow':timewindow, 'ResourceDemand':{'TTCR':1}},
        {'TaskName':'B_F9', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask4_st, 'EndTime':subtask4_et, 'TimeWindow':timewindow, 'ResourceDemand':{'TTCR':1}},
    ]
    constraints = [
        TemporalConstraint(subtask1_st, st, 0),
        TemporalConstraint(subtask2_st, subtask1_et, 0),
        TemporalConstraint(subtask3_st, subtask2_et, 0),
        TemporalConstraint(subtask4_st, subtask3_et, 0),
        TemporalConstraint(et, subtask4_et, 0)
    ]
    return subtasks, constraints

GSTIR_Pyhop.declare_methods('B_M2', m_B_M2)

def B_F6(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 600
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def B_F7(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 400
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def B_F8(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 300
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def B_F9(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 600
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration


# ========== 事件 B-M3: 核心舱环控系统生保维护与性能调测 ==========
def m_B_M3(state, spacecraft, st=None, et=None, timewindow=None, count=None, resource=None):
    subtask1_st = 'B_F10_st' + str(count)
    subtask1_et = 'B_F10_et' + str(count)
    subtask2_st = 'B_F11_st' + str(count)
    subtask2_et = 'B_F11_et' + str(count)
    subtask3_st = 'B_F12_st' + str(count)
    subtask3_et = 'B_F12_et' + str(count)
    subtask4_st = 'B_F13_st' + str(count)
    subtask4_et = 'B_F13_et' + str(count)
    subtask5_st = 'B_F14_st' + str(count)
    subtask5_et = 'B_F14_et' + str(count)
    subtask6_st = 'B_F15_st' + str(count)
    subtask6_et = 'B_F15_et' + str(count)
    subtasks = [
        {'TaskName':'B_F10', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask1_st, 'EndTime':subtask1_et, 'TimeWindow':timewindow, 'ResourceDemand':{'PayloadPower':1}},
        {'TaskName':'B_F11', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask2_st, 'EndTime':subtask2_et, 'TimeWindow':timewindow, 'ResourceDemand':{'TTCR':1, 'PayloadPower':1}},
        {'TaskName':'B_F12', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask3_st, 'EndTime':subtask3_et, 'TimeWindow':timewindow, 'ResourceDemand':{'PayloadPower':1}},
        {'TaskName':'B_F13', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask4_st, 'EndTime':subtask4_et, 'TimeWindow':timewindow, 'ResourceDemand':{'TTCR':1, 'PayloadPower':1}},
        {'TaskName':'B_F14', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask5_st, 'EndTime':subtask5_et, 'TimeWindow':timewindow, 'ResourceDemand':{'PayloadPower':1, 'TTCR':1}},
        {'TaskName':'B_F15', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask6_st, 'EndTime':subtask6_et, 'TimeWindow':timewindow, 'ResourceDemand':{'PayloadPower':1}},
    ]
    constraints = [
        TemporalConstraint(subtask1_st, st, 0),
        TemporalConstraint(subtask2_st, subtask1_et, 0),
        TemporalConstraint(subtask3_st, subtask2_et, 0),
        TemporalConstraint(subtask4_st, subtask3_et, 0),
        TemporalConstraint(subtask5_st, subtask4_et, 0),
        TemporalConstraint(subtask6_st, subtask5_et, 0),
        TemporalConstraint(et, subtask6_et, 0)
    ]
    return subtasks, constraints

GSTIR_Pyhop.declare_methods('B_M3', m_B_M3)

def B_F10(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 300
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def B_F11(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 1200
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def B_F12(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 500
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def B_F13(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 1500
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def B_F14(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 400
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def B_F15(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 600
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration


# ========== 事件 B-M4: 天地一回路天地热控系统循环检测与验证 ==========
def m_B_M4(state, spacecraft, st=None, et=None, timewindow=None, count=None, resource=None):
    subtask1_st = 'B_F16_st' + str(count)
    subtask1_et = 'B_F16_et' + str(count)
    subtask2_st = 'B_F17_st' + str(count)
    subtask2_et = 'B_F17_et' + str(count)
    subtask3_st = 'B_F18_st' + str(count)
    subtask3_et = 'B_F18_et' + str(count)
    subtask4_st = 'B_F19_st' + str(count)
    subtask4_et = 'B_F19_et' + str(count)
    subtasks = [
        {'TaskName':'B_F16', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask1_st, 'EndTime':subtask1_et, 'TimeWindow':timewindow, 'ResourceDemand':{'COM':1, 'TTCR':1}},
        {'TaskName':'B_F17', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask2_st, 'EndTime':subtask2_et, 'TimeWindow':timewindow, 'ResourceDemand':{'COM':1, 'DR':2}},
        {'TaskName':'B_F18', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask3_st, 'EndTime':subtask3_et, 'TimeWindow':timewindow, 'ResourceDemand':{'COM':1, 'TTCR':1}},
        {'TaskName':'B_F19', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask4_st, 'EndTime':subtask4_et, 'TimeWindow':timewindow, 'ResourceDemand':{'DR':1, 'TTCR':1}},
    ]
    constraints = [
        TemporalConstraint(subtask1_st, st, 0),
        TemporalConstraint(subtask2_st, subtask1_et, 0),
        TemporalConstraint(subtask3_st, subtask2_et, 0),
        TemporalConstraint(subtask4_st, subtask3_et, 0),
        TemporalConstraint(et, subtask4_et, 0)
    ]
    return subtasks, constraints

GSTIR_Pyhop.declare_methods('B_M4', m_B_M4)

def B_F16(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 300
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def B_F17(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 1800
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def B_F18(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 500
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def B_F19(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 200
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration


# ========== 事件 B-M5: 天地测控链路建立与在轨数据传输 ==========
def m_B_M5(state, spacecraft, st=None, et=None, timewindow=None, count=None, resource=None):
    subtask1_st = 'B_F20_st' + str(count)
    subtask1_et = 'B_F20_et' + str(count)
    subtask2_st = 'B_F21_st' + str(count)
    subtask2_et = 'B_F21_et' + str(count)
    subtask3_st = 'B_F22_st' + str(count)
    subtask3_et = 'B_F22_et' + str(count)
    subtask4_st = 'B_F23_st' + str(count)
    subtask4_et = 'B_F23_et' + str(count)
    subtasks = [
        {'TaskName':'B_F20', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask1_st, 'EndTime':subtask1_et, 'TimeWindow':timewindow, 'ResourceDemand':{'TTCR':1, 'DR':2}},
        {'TaskName':'B_F21', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask2_st, 'EndTime':subtask2_et, 'TimeWindow':timewindow, 'ResourceDemand':{'TTCR':1, 'DR':2}},
        {'TaskName':'B_F22', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask3_st, 'EndTime':subtask3_et, 'TimeWindow':timewindow, 'ResourceDemand':{'TTCR':1, 'DR':1}},
        {'TaskName':'B_F23', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask4_st, 'EndTime':subtask4_et, 'TimeWindow':timewindow, 'ResourceDemand':{'TTCR':1, 'DR':1}},
    ]
    constraints = [
        TemporalConstraint(subtask1_st, st, 0),
        TemporalConstraint(subtask2_st, subtask1_et, 0),
        TemporalConstraint(subtask3_st, subtask2_et, 0),
        TemporalConstraint(subtask4_st, subtask3_et, 0),
        TemporalConstraint(et, subtask4_et, 0)
    ]
    return subtasks, constraints

GSTIR_Pyhop.declare_methods('B_M5', m_B_M5)

def B_F20(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 800
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def B_F21(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 800
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def B_F22(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 1200
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def B_F23(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 300
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration


# ========== 事件 C-M1: 空间站机械臂在轨自检与维护 ==========
def m_C_M1(state, spacecraft, st=None, et=None, timewindow=None, count=None, resource=None):
    subtask1_st = 'C_F1_st' + str(count)
    subtask1_et = 'C_F1_et' + str(count)
    subtask2_st = 'C_F2_st' + str(count)
    subtask2_et = 'C_F2_et' + str(count)
    subtask3_st = 'C_F3_st' + str(count)
    subtask3_et = 'C_F3_et' + str(count)
    subtask4_st = 'C_F4_st' + str(count)
    subtask4_et = 'C_F4_et' + str(count)
    subtask5_st = 'C_F5_st' + str(count)
    subtask5_et = 'C_F5_et' + str(count)
    subtasks = [
        {'TaskName':'C_F1', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask1_st, 'EndTime':subtask1_et, 'TimeWindow':timewindow, 'ResourceDemand':{'MRD':1, 'PayloadPower':1}},
        {'TaskName':'C_F2', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask2_st, 'EndTime':subtask2_et, 'TimeWindow':timewindow, 'ResourceDemand':{'MRD':1, 'TTCR':1}},
        {'TaskName':'C_F3', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask3_st, 'EndTime':subtask3_et, 'TimeWindow':timewindow, 'ResourceDemand':{'MRD':1, 'PayloadPower':1, 'TTCR':1}},
        {'TaskName':'C_F4', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask4_st, 'EndTime':subtask4_et, 'TimeWindow':timewindow, 'ResourceDemand':{'MRD':1, 'TTCR':1}},
        {'TaskName':'C_F5', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask5_st, 'EndTime':subtask5_et, 'TimeWindow':timewindow, 'ResourceDemand':{'MRD':1, 'PayloadPower':1}},
    ]
    constraints = [
        TemporalConstraint(subtask1_st, st, 0), # 闭包关系，最早的子任务晚于复合任务的开始时间
        TemporalConstraint(subtask2_st, subtask1_et, 0),  # 子任务间时序关系，子任务2晚于子任务1执行（2st>=1et）
        TemporalConstraint(subtask3_st, subtask2_et, 0),  # 子任务间时序关系，子任务3晚于子任务2执行（3st>=2et）
        TemporalConstraint(subtask4_st, subtask3_et, 0),  # 子任务间时序关系，子任务4晚于子任务3执行（4st>=3et）
        TemporalConstraint(subtask5_st, subtask4_et, 0),  # 子任务间时序关系，子任务5晚于子任务4执行 (5st>=4et)
        TemporalConstraint(et, subtask5_et, 0)  # 闭包关系，最晚的子任务早于复合任务的结束时间
    ]
    return subtasks, constraints

GSTIR_Pyhop.declare_methods('C_M1', m_C_M1)

def C_F1(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 400
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def C_F2(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 600
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def C_F3(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 800
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def C_F4(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 300
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def C_F5(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 500
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration


# ========== 事件 C-M2: 科学载荷样品更换与试验续做 ==========
def m_C_M2(state, spacecraft, st=None, et=None, timewindow=None, count=None, resource=None):
    subtask1_st = 'C_F6_st' + str(count)
    subtask1_et = 'C_F6_et' + str(count)
    subtask2_st = 'C_F7_st' + str(count)
    subtask2_et = 'C_F7_et' + str(count)
    subtask3_st = 'C_F8_st' + str(count)
    subtask3_et = 'C_F8_et' + str(count)
    subtask4_st = 'C_F9_st' + str(count)
    subtask4_et = 'C_F9_et' + str(count)
    subtask5_st = 'C_F10_st' + str(count)
    subtask5_et = 'C_F10_et' + str(count)
    subtasks = [
        {'TaskName':'C_F6', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask1_st, 'EndTime':subtask1_et, 'TimeWindow':timewindow, 'ResourceDemand':{'TTCR':1, 'PayloadPower':1}},
        {'TaskName':'C_F7', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask2_st, 'EndTime':subtask2_et, 'TimeWindow':timewindow, 'ResourceDemand':{'MRD':1, 'TTCR':1, 'PayloadPower':1}},
        {'TaskName':'C_F8', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask3_st, 'EndTime':subtask3_et, 'TimeWindow':timewindow, 'ResourceDemand':{'PayloadPower':1, 'TTCR':1}},
        {'TaskName':'C_F9', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask4_st, 'EndTime':subtask4_et, 'TimeWindow':timewindow, 'ResourceDemand':{'PayloadPower':1, 'DR':1}},
        {'TaskName':'C_F10', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask5_st, 'EndTime':subtask5_et, 'TimeWindow':timewindow, 'ResourceDemand':{'TTCR':1, 'PayloadPower':1}},
    ]
    constraints = [
        TemporalConstraint(subtask1_st, st, 0),
        TemporalConstraint(subtask2_st, subtask1_et, 0),
        TemporalConstraint(subtask3_st, subtask2_et, 0),
        TemporalConstraint(subtask4_st, subtask3_et, 0),
        TemporalConstraint(subtask5_st, subtask4_et, 0),
        TemporalConstraint(et, subtask5_et, 0)
    ]
    return subtasks, constraints

GSTIR_Pyhop.declare_methods('C_M2', m_C_M2)

def C_F6(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 200
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def C_F7(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 1200
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def C_F8(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 400
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def C_F9(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 150
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def C_F10(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 200
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration


# ========== 事件 C-M3: 空间站舱体表面状态检测与清理 ==========
def m_C_M3(state, spacecraft, st=None, et=None, timewindow=None, count=None, resource=None):
    subtask1_st = 'C_F11_st' + str(count)
    subtask1_et = 'C_F11_et' + str(count)
    subtask2_st = 'C_F12_st' + str(count)
    subtask2_et = 'C_F12_et' + str(count)
    subtask3_st = 'C_F13_st' + str(count)
    subtask3_et = 'C_F13_et' + str(count)
    subtask4_st = 'C_F14_st' + str(count)
    subtask4_et = 'C_F14_et' + str(count)
    subtasks = [
        {'TaskName':'C_F11', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask1_st, 'EndTime':subtask1_et, 'TimeWindow':timewindow, 'ResourceDemand':{'MRD':1, 'PayloadPower':1, 'TTCR':1}},
        {'TaskName':'C_F12', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask2_st, 'EndTime':subtask2_et, 'TimeWindow':timewindow, 'ResourceDemand':{'MRD':1, 'TTCR':1, 'PayloadPower':1, 'HTY':1}},
        {'TaskName':'C_F13', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask3_st, 'EndTime':subtask3_et, 'TimeWindow':timewindow, 'ResourceDemand':{'MRD':1, 'TTCR':1, 'PayloadPower':1, 'HTY':1}},
        {'TaskName':'C_F14', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask4_st, 'EndTime':subtask4_et, 'TimeWindow':timewindow, 'ResourceDemand':{'MRD':1, 'PayloadPower':1}},
    ]
    constraints = [
        TemporalConstraint(subtask1_st, st, 0),
        TemporalConstraint(subtask2_st, subtask1_et, 0),
        TemporalConstraint(subtask3_st, subtask2_et, 0),
        TemporalConstraint(subtask4_st, subtask3_et, 0),
        TemporalConstraint(et, subtask4_et, 0)
    ]
    return subtasks, constraints

GSTIR_Pyhop.declare_methods('C_M3', m_C_M3)

def C_F11(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 800
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def C_F12(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 2000
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def C_F13(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 600
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def C_F14(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 700
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration


# ========== 事件 C-M4: 天地指令上行与在轨验证 ==========
def m_C_M4(state, spacecraft, st=None, et=None, timewindow=None, count=None, resource=None):
    subtask1_st = 'C_F15_st' + str(count)
    subtask1_et = 'C_F15_et' + str(count)
    subtask2_st = 'C_F16_st' + str(count)
    subtask2_et = 'C_F16_et' + str(count)
    subtask3_st = 'C_F17_st' + str(count)
    subtask3_et = 'C_F17_et' + str(count)
    subtask4_st = 'C_F18_st' + str(count)
    subtask4_et = 'C_F18_et' + str(count)
    subtasks = [
        {'TaskName':'C_F15', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask1_st, 'EndTime':subtask1_et, 'TimeWindow':timewindow, 'ResourceDemand':{'DR':1, 'TTCR':1}},
        {'TaskName':'C_F16', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask2_st, 'EndTime':subtask2_et, 'TimeWindow':timewindow, 'ResourceDemand':{'DR':2, 'TTCR':1}},
        {'TaskName':'C_F17', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask3_st, 'EndTime':subtask3_et, 'TimeWindow':timewindow, 'ResourceDemand':{'PayloadPower':1, 'TTCR':1}},
        {'TaskName':'C_F18', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask4_st, 'EndTime':subtask4_et, 'TimeWindow':timewindow, 'ResourceDemand':{'DR':1, 'TTCR':1}},
    ]
    constraints = [
        TemporalConstraint(subtask1_st, st, 0),
        TemporalConstraint(subtask2_st, subtask1_et, 0),
        TemporalConstraint(subtask3_st, subtask2_et, 0),
        TemporalConstraint(subtask4_st, subtask3_et, 0),
        TemporalConstraint(et, subtask4_et, 0)
    ]
    return subtasks, constraints

GSTIR_Pyhop.declare_methods('C_M4', m_C_M4)

def C_F15(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 300
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def C_F16(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 1200
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def C_F17(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 500
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def C_F18(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 200
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration


# ========== 事件 C-M5: 空间站能源系统检测与调节 ==========
def m_C_M5(state, spacecraft, st=None, et=None, timewindow=None, count=None, resource=None):
    subtask1_st = 'C_F19_st' + str(count)
    subtask1_et = 'C_F19_et' + str(count)
    subtask2_st = 'C_F20_st' + str(count)
    subtask2_et = 'C_F20_et' + str(count)
    subtask3_st = 'C_F21_st' + str(count)
    subtask3_et = 'C_F21_et' + str(count)
    subtask4_st = 'C_F22_st' + str(count)
    subtask4_et = 'C_F22_et' + str(count)
    subtasks = [
        {'TaskName':'C_F19', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask1_st, 'EndTime':subtask1_et, 'TimeWindow':timewindow, 'ResourceDemand':{'TTCR':1}},
        {'TaskName':'C_F20', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask2_st, 'EndTime':subtask2_et, 'TimeWindow':timewindow, 'ResourceDemand':{'PayloadPower':1}},
        {'TaskName':'C_F21', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask3_st, 'EndTime':subtask3_et, 'TimeWindow':timewindow, 'ResourceDemand':{'TTCR':1, 'PayloadPower':1}},
        {'TaskName':'C_F22', 'TaskType':'Normal', 'Parameters':[spacecraft], 'StartTime':subtask4_st, 'EndTime':subtask4_et, 'TimeWindow':timewindow, 'ResourceDemand':{'TTCR':1, 'PayloadPower':1}},
    ]
    constraints = [
        TemporalConstraint(subtask1_st, st, 0),
        TemporalConstraint(subtask2_st, subtask1_et, 0),
        TemporalConstraint(subtask3_st, subtask2_et, 0),
        TemporalConstraint(subtask4_st, subtask3_et, 0),
        TemporalConstraint(et, subtask4_et, 0)
    ]
    return subtasks, constraints

GSTIR_Pyhop.declare_methods('C_M5', m_C_M5)

def C_F19(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 400
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def C_F20(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 900
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def C_F21(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 600
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration

def C_F22(state, spacecraft, st=None, et=None, timewindow=None, resource=None):
    duration = 300
    constraints = [TemporalConstraint(st, et, duration),
                   TemporalConstraint(et, st, -duration)]
    return state, constraints, duration


GSTIR_Pyhop.declare_operators(
    A_F1, A_F2, A_F3, A_F4,
    A_F5, A_F6, A_F7, A_F8, A_F9,
    A_F10, A_F11, A_F12, A_F13, A_F14, A_F15,
    A_F16, A_F17, A_F18,
    A_F19, A_F20, A_F21, A_F22,
    A_F11_p1, A_F11_p2, A_F11_p3,
    A_F13_p1, A_F13_p2, A_F13_p3,
    B_F1, B_F2, B_F3, B_F4, B_F5,
    B_F6, B_F7, B_F8, B_F9,
    B_F10, B_F11, B_F12, B_F13, B_F14, B_F15,
    B_F16, B_F17, B_F18, B_F19,
    B_F20, B_F21, B_F22, B_F23,
    C_F1, C_F2, C_F3, C_F4, C_F5,
    C_F6, C_F7, C_F8, C_F9, C_F10,
    C_F11, C_F12, C_F13, C_F14,
    C_F15, C_F16, C_F17, C_F18,
    C_F19, C_F20, C_F21, C_F22
)