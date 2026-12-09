"""T2 起飞准备任务输入。"""

TASK_TYPE = 'T2'
ROOT_TASK = 'TakeoffPreparation'

TAKEOFF_ORDER = ['B', 'B']

PARAMETERS = TAKEOFF_ORDER


def apply_state(state):
    state.sorties = {
        'S%02d' % (i + 1): {'aircraft': None}
        for i in range(len(TAKEOFF_ORDER))
    }

    state.takeoff_slot_type = {}
    for slot in state.takeoff_slot_sequence:
        order = state.takeoff_order[slot]
        if order <= len(TAKEOFF_ORDER):
            state.takeoff_slot_type[slot] = TAKEOFF_ORDER[order - 1]
    return state
