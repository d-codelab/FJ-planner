"""按任务类型加载对应输入。"""

import importlib


def load(task_type):
    task_type = task_type.lower()
    if task_type not in ('t1', 't2', 't3'):
        raise ValueError('task_type must be T1/T2/T3')
    return importlib.import_module('inputs.%s' % task_type)
