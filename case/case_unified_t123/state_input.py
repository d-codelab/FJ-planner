"""每个任务的初始布列和时间字段。"""

TASK_STATE_INPUT = {
    'T1': {
        # 27 架全部从空中回收；波次最后一架入库
        'initial_positions': {
            'A01': 'AIR', 'A02': 'AIR', 'A03': 'AIR',
            'A04': 'AIR', 'A05': 'AIR', 'A06': 'AIR',
            'A07': 'AIR', 'A08': 'AIR', 'A09': 'AIR',
            'B01': 'AIR', 'B02': 'AIR', 'B03': 'AIR',
            'B04': 'AIR', 'B05': 'AIR', 'B06': 'AIR',
            'B07': 'AIR', 'B08': 'AIR', 'B09': 'AIR',
            'B10': 'AIR', 'B11': 'AIR', 'B12': 'AIR',
            'B13': 'AIR', 'B14': 'AIR', 'B15': 'AIR',
            'B16': 'AIR', 'B17': 'AIR', 'B18': 'AIR',
        },
    },
    'T2': {
        # 24 架：6 架 A 预置在 270V 保障位，其余 18 架在临时位。
        'initial_positions': {
            # A 型全部预置在 270V 保障位，T2 直接跳过
            'A01': 'P3-6', 'A02': 'P3-7', 'A03': 'P3-8',
            'A04': 'P2-3', 'A05': 'P2-4', 'A06': 'P2-7',
            'A07': 'P2-8',

            # B 型在临时位，等待转到 115V 保障位
            'B01': 'P1-8', 'B02': 'P1-9', 'B03': 'P1-10',
            'B04': 'P1-11', 'B05': 'P1-12', 'B06': 'P1-13',
            'B07': 'P1-14', 'B08': 'P1-15', 'B09': 'P1-16',
            'B10': 'P1-17', 'B11': 'P1-18', 'B12': 'P1-19',
            'B13': 'P1-20', 'B14': 'P1-21', 'B15': 'P1-22',
            'B16': 'P1-23', 'B17': 'P1-24',
        },
    },
    'T3': {
        # 24 架：初始布列同步自 T2 规划完成后的最终布列（result_T2.json）。
        'initial_positions': {
            'A01': 'P3-6', 'A02': 'P3-7', 'A03': 'P3-8',
            'A04': 'P2-3', 'A05': 'P2-4', 'A06': 'P2-7',
            'A07': 'P2-8',
            'B01': 'P2-5', 'B02': 'P3-4', 'B03': 'P1-5',
            'B04': 'P1-6', 'B05': 'P2-6', 'B06': 'P3-5',
            'B07': 'P3-3', 'B08': 'P1-4', 'B09': 'P3-1',
            'B10': 'P1-26', 'B11': 'P2-1', 'B12': 'P1-2',
            'B13': 'P3-2', 'B14': 'P1-1', 'B15': 'P2-2',
            'B16': 'P1-3', 'B17': 'P1-7',
        },
    },
}


def apply_task_state(state, task_type, task_input):
    task_type = task_type.upper()
    config = TASK_STATE_INPUT[task_type]
    state.task_type = task_type

    for ac, info in state.aircraft.items():
        info['pos'] = config['initial_positions'].get(ac, 'AIR')

    if task_type == 'T1':
        for wave in task_input.T1_WAVES:
            for item in wave['aircraft']:
                info = state.aircraft[item['id']]
                info['inbound'] = item['inbound']
                info['landing_time'] = item['landing_time']

    if task_type == 'T3':
        for wave in task_input.T3_WAVE_PLAN:
            for item in wave['aircraft']:
                info = state.aircraft[item['id']]
                info['takeoff_time'] = item['takeoff_time']
                info['landing_time'] = item['landing_time']

    state.slot_owner = {pid: None for pid in state.position_resources}
    for ac, info in state.aircraft.items():
        pos = info['pos']
        if pos in state.slot_owner and state.slot_owner[pos] is None:
            state.slot_owner[pos] = ac
            state.position_resources[pos].update_timeline(
                0, float('inf'), 1
            )

    return state
