"""每个任务需要重新配置的 state。

scenario.py 只负责固定场景（飞机规格、资源、覆盖关系）；
task_input.py 只负责飞行计划/起飞顺序；
本文件负责把任务输入落到 state 上的那部分：

- 飞机初始位置
- 该任务参与规划的工位范围
- T1 的 inbound / landing_time
- T2 的初始位置和 active slots；T2 不预设保障状态
- T3 的 takeoff_time / landing_time 等

工位布局以甲板地图为准。
"""


TASK_STATE_INPUT = {
    'T1': {
        # 4 架从空中回收，落到工位
        'initial_positions': {
            'A01': 'AIR', 'A02': 'AIR',
            'B01': 'AIR', 'B02': 'AIR', 'B03': 'AIR',
            'B04': 'AIR', 'B05': 'AIR', 'B06': 'AIR',
        },
    },
    'T2': {
        # T2 初始停机位；地图和 legacy 场景都有的 P1-5~P1-12。
        'initial_positions': {
            'B01': 'P1-5', 'B02': 'P1-6', 'B03': 'P1-7',
            'B04': 'P1-8', 'B05': 'P1-9', 'B06': 'P1-10',
            'A01': 'P1-11', 'A02': 'P1-12',
        },
    },
    'T3': {
        # 3 架参与波次。B 型必须落在有 115V 的工位
        'initial_positions': {
            'A01': 'P1-5', 'B01': 'P1-3', 'A02': 'P1-7',
            'B02': 'P1-4', 'B03': 'P1-8',
            'B04': 'P1-9', 'B05': 'P1-10', 'B06': 'P1-11',
        },
    },
}


def apply_task_state(state, task_type, task_input):
    task_type = task_type.upper()
    config = TASK_STATE_INPUT[task_type]
    state.task_type = task_type

    # 1. 初始位置和任务相关标志
    for ac, info in state.aircraft.items():
        info['pos'] = config['initial_positions'].get(ac, 'AIR')

    # 3. T1：把飞行计划里的 inbound / landing_time 写进 state
    if task_type == 'T1':
        for wave in task_input.T1_WAVES:
            for item in wave['aircraft']:
                info = state.aircraft[item['id']]
                info['inbound'] = item['inbound']
                info['landing_time'] = item['landing_time']

    # 4. T2：不设起飞准备位，转移目标就是临时停机位。
    #    需要哪些机型由 task_input.T2_TAKEOFF_ORDER 直接给出，
    #    落到哪个位由规则里的进/出依赖决定，不需要在此做机型映射。

    # 5. T3：把起飞/降落时间写进 state（方法也可以用波次里的值）
    if task_type == 'T3':
        for wave in task_input.T3_WAVE_PLAN:
            for item in wave['aircraft']:
                info = state.aircraft[item['id']]
                info['takeoff_time'] = item['takeoff_time']
                info['landing_time'] = item['landing_time']

    # 6. 根据初始位置重建占用和时间轴
    state.slot_owner = {pid: None for pid in state.position_resources}
    for ac, info in state.aircraft.items():
        pos = info['pos']
        if pos in state.slot_owner and state.slot_owner[pos] is None:
            state.slot_owner[pos] = ac
            state.position_resources[pos].update_timeline(
                0, float('inf'), 1
            )

    return state
