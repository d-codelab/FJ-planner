"""每个任务需要重新配置的 state。

scenario.py 只负责固定场景（飞机规格、资源、覆盖关系）；
task_input.py 只负责飞行计划/起飞顺序；
本文件负责把任务输入落到 state 上的那部分：
- 飞机初始位置
- T1 的 inbound / landing_time
- T2 的初始保障状态、目标位机型映射
- T3 的 takeoff_time / landing_time 等
"""


TASK_STATE_INPUT = {
    'T1': {
        'initial_positions': {
            'A01': 'AIR', 'A02': 'AIR',
            'B01': 'AIR', 'B02': 'AIR', 'B03': 'AIR',
            'B04': 'AIR', 'B05': 'AIR', 'B06': 'AIR',
        },
        'aircraft_flags': {},
    },
    'T2': {
        'initial_positions': {
            'B01': 'P1-1', 'B02': 'P1-2', 'B03': 'P1-3',
            'B04': 'P1-4', 'B05': 'P1-5', 'B06': 'P1-6',
            'A01': 'P1-7', 'A02': 'P1-8',
        },
        'aircraft_flags': {
            'fueled': True,
            'armed': True,
            'ins_aligned': True,
        },
    },
    'T3': {
        'initial_positions': {
            'A01': 'S1', 'B01': 'S2', 'A02': 'S3',
            'B02': 'P1-1', 'B03': 'P1-2', 'B04': 'P1-3',
            'B05': 'P1-4', 'B06': 'P1-5',
        },
        'aircraft_flags': {},
    },
}


def apply_task_state(state, task_type, task_input):
    task_type = task_type.upper()
    config = TASK_STATE_INPUT[task_type]
    state.task_type = task_type

    # 1. 初始位置和任务相关标志
    for ac, info in state.aircraft.items():
        info['pos'] = config['initial_positions'].get(ac, 'AIR')
        for field, value in config.get('aircraft_flags', {}).items():
            info[field] = value

    # 2. T1：把飞行计划里的 inbound / landing_time 写进 state
    if task_type == 'T1':
        for wave in task_input.T1_WAVES:
            for item in wave['aircraft']:
                info = state.aircraft[item['id']]
                info['inbound'] = item['inbound']
                info['landing_time'] = item['landing_time']

    # 3. T2：目标位机型映射
    if task_type == 'T2':
        sequence = task_input.T2_TAKEOFF_ORDER
        # T2 使用临时位出位依赖
        state.slot_exit_deps = dict(state.temp_slot_exit_deps)
        # 位置只有起飞顺序；具体型号由飞行计划的起飞顺序决定
        state.takeoff_slot_type = {}
        for slot in state.takeoff_slot_sequence:
            order = state.takeoff_order[slot]
            if order <= len(sequence):
                state.takeoff_slot_type[slot] = sequence[order - 1]

    # 4. T3：把起飞/降落时间写进 state（方法也可以用波次里的值）
    if task_type == 'T3':
        for wave in task_input.T3_WAVE_PLAN:
            for item in wave['aircraft']:
                info = state.aircraft[item['id']]
                info['takeoff_time'] = item['takeoff_time']
                info['landing_time'] = item['landing_time']

    # 5. 根据初始位置重建占用和时间轴
    state.slot_owner = {pid: None for pid in state.position_resources}
    for ac, info in state.aircraft.items():
        pos = info['pos']
        if pos in state.slot_owner:
            state.slot_owner[pos] = ac
            state.position_resources[pos].update_timeline(
                0, float('inf'), 1
            )

    return state
