"""波次轮转示例：用 pfile 的标准范式跑一次规划并输出资源状态。

运行：python -B run_demo.py
"""

import os
import sys

CASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(os.path.dirname(CASE_DIR))
for path in (PROJECT_ROOT, CASE_DIR):
    if path not in sys.path:
        sys.path.insert(0, path)

import domain  # noqa: F401  导入即完成方法与算子声明
import pfile

WAVE_PLAN = [{
    'wave_id': 'W1',
    'support_start': 0,
    'aircraft': [
        {'id': 'A01', 'type': 'A', 'power': '270V', 'takeoff_time': 7200, 'landing_time': 9000},
    ],
}]

if __name__ == '__main__':
    pfile.solve_and_report(WAVE_PLAN)
