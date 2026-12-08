"""任务输入：只放飞行计划 / 起飞顺序，不放场景资源。"""

# T1 大规模回收：波次 + 降落/入库安排
T1_WAVES = [
    {
        'wave_id': 'W1',
        'aircraft': [
            {'id': 'A01', 'landing_time': 0, 'inbound': False},
            {'id': 'A02', 'landing_time': 300, 'inbound': False},
            {'id': 'B01', 'landing_time': 600, 'inbound': True},
            {'id': 'B02', 'landing_time': 900, 'inbound': False},
        ],
    },
]

# T2 起飞准备：暂时只把起飞顺序当作输入
T2_TAKEOFF_ORDER = ['B', 'B', 'B', 'B', 'A', 'A']

# T3 波次轮转：起飞/降落飞行计划
T3_WAVE_PLAN = [
    {
        'wave_id': 'W1',
        'support_start': 0,
        'aircraft': [
            {
                'id': 'A01',
                'takeoff_time': 600,
                'landing_time': 6000,
            },
            {
                'id': 'B01',
                'takeoff_time': 900,
                'landing_time': 6500,
            },
            {
                'id': 'A02',
                'takeoff_time': 1200,
                'landing_time': 7000,
            },
        ],
    },
]

TASK_INPUT = {
    'T1': T1_WAVES,
    'T2': T2_TAKEOFF_ORDER,
    'T3': T3_WAVE_PLAN,
}
