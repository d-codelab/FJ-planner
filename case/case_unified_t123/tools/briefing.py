"""从 result_*.json 单独生成简令。

不导入 domain、scenario、task_input 或规划器。
"""

import argparse
import os
import sys

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TOOLS_DIR)

from result_io import DEFAULT_RESULT_DIR, load_result
from briefing_render import generate_briefing


def main():
    parser = argparse.ArgumentParser(description='从 result JSON 生成简令')
    parser.add_argument(
        'result',
        nargs='?',
        default=os.path.join(DEFAULT_RESULT_DIR, 'result_T3.json'),
        help='结果 JSON 路径，默认 result/result_T3.json',
    )
    parser.add_argument('-o', '--output-dir', default=None, help='输出目录')
    parser.add_argument('--base-time', default=None, help='相对时间 0 对应的 HH:MM')
    args = parser.parse_args()

    data = load_result(args.result)
    task_type = data['task_type']
    output_dir = args.output_dir or os.path.dirname(os.path.abspath(args.result))
    os.makedirs(output_dir, exist_ok=True)
    base_time = args.base_time or data.get('base_time', '06:00')

    path = generate_briefing(
        data['actions'],
        data['resources_init'],
        data['resources_final'],
        output_dir,
        output_name='briefing_%s.txt' % task_type,
        task_type=task_type,
        base_time=base_time,
    )
    print('简令已生成：', path)


if __name__ == '__main__':
    main()
