"""T3 波次轮转任务输入。"""

TASK_TYPE = 'T3'
ROOT_TASK = 'WaveRotation'

WAVE_PLAN = [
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

PARAMETERS = WAVE_PLAN


def apply_state(state):
    for wave in WAVE_PLAN:
        for item in wave['aircraft']:
            info = state.aircraft[item['id']]
            info['takeoff_time'] = item['takeoff_time']
            info['landing_time'] = item['landing_time']
    return state
