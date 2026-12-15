"""从 result_*.json 单独生成甘特图。

不导入 domain、scenario、task_input 或规划器；
只需要结果 JSON 和 matplotlib。
"""

import argparse
import os
import sys

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TOOLS_DIR)

from result_io import DEFAULT_RESULT_DIR, load_result
from gantt_render import visualize_gantt


def main():
    parser = argparse.ArgumentParser(description='从 result JSON 生成甘特图')
    parser.add_argument(
        'result',
        nargs='?',
        default=os.path.join(DEFAULT_RESULT_DIR, 'result_T3.json'),
        help='结果 JSON 路径，默认 result/result_T3.json',
    )
    parser.add_argument('-o', '--output-dir', default=None, help='输出目录')
    args = parser.parse_args()

    data = load_result(args.result)
    task_type = data['task_type']
    output_dir = args.output_dir or os.path.dirname(os.path.abspath(args.result))
    os.makedirs(output_dir, exist_ok=True)

    path = visualize_gantt(
        data['actions'],
        data['resources_init'],
        data['resources_final'],
        output_dir,
        output_name='gantt_%s.png' % task_type,
        task_type=task_type,
    )
    if path:
        print('甘特图已生成：', path)
    else:
        print('没有可绘制的动作')


if __name__ == '__main__':
    main()
