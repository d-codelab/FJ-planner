"""T1 大规模回收任务输入。"""

TASK_TYPE = 'T1'
ROOT_TASK = 'LargeScaleRecovery'

WAVES = [
    {
        'wave_id': 'W1',
        'aircraft': [
            {'id': 'A01', 'landing_time': 0, 'inbound': False},
            {'id': 'A02', 'landing_time': 300, 'inbound': False},
            {'id': 'A03', 'landing_time': 600, 'inbound': True},
            {'id': 'A04', 'landing_time': 900, 'inbound': False},
        ],
    },
]

PARAMETERS = WAVES


def apply_state(state):
    for wave in WAVES:
        for item in wave['aircraft']:
            info = state.aircraft[item['id']]
            info['inbound'] = item['inbound']
            info['landing_time'] = item['landing_time']
    return state
