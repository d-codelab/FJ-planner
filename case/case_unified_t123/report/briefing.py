"""从 result.json 生成简令。

输出：
    output/briefing.html
    output/briefing.md

只读取结果 JSON，不依赖规划算法。
用法：
    python report/briefing.py
    python report/briefing.py output/result.json
"""

import argparse
import html
import os
import re
from collections import Counter

from result_io import (
    DEFAULT_OUTPUT_DIR,
    fmt_duration,
    fmt_time,
    group_by_aircraft,
    load_result,
    params_text,
)


def first_action(actions, name):
    for action in actions:
        if action['name'] == name:
            return action
    return None


def final_position(actions):
    if not actions:
        return '-'
    last = actions[-1]
    params = last['params']
    if last['name'] == 'EnterHangar':
        return 'HANGAR'
    if last['name'] in ('SelfTransfer', 'TowTransfer') and len(params) >= 2:
        return str(params[1])
    if last['name'] == 'Takeoff':
        return 'AIR'
    if last['name'] == 'Land' and len(params) >= 2:
        return str(params[1])
    return '-'


def build_aircraft_rows(groups):
    rows = []
    for ac, actions in groups.items():
        takeoff = first_action(actions, 'Takeoff')
        landing = first_action(actions, 'Land')
        rows.append({
            'aircraft': ac,
            'start': min(a['start'] for a in actions),
            'end': max(a['end'] for a in actions),
            'takeoff': takeoff['start'] if takeoff else None,
            'landing': landing['start'] if landing else None,
            'final': final_position(actions),
            'actions': actions,
        })
    return rows


def resource_counts(actions):
    groups = {
        '充电口': Counter(),
        '加油口': Counter(),
        '发车位': Counter(),
        '回收区': Counter(),
        '升降通道': Counter(),
        '转场位': Counter(),
        '缓冲库': Counter(),
    }
    prefixes = {
        'CHG_': '充电口',
        'OIL_': '加油口',
        'LAND_': '回收区',
        'ELEV_': '升降通道',
    }

    for action in actions:
        for param in action['params']:
            if not isinstance(param, str):
                continue
            for prefix, group in prefixes.items():
                if param.startswith(prefix):
                    groups[group][param] += 1
                    break
            else:
                if re.fullmatch(r'C\d+', param):
                    groups['发车位'][param] += 1
                elif re.fullmatch(r'H\d+', param):
                    groups['转场位'][param] += 1
                elif param == 'HANGAR':
                    groups['缓冲库'][param] += 1
    return {k: dict(v) for k, v in groups.items() if v}


def aircraft_sentence(row):
    parts = ['%s 开始' % fmt_time(row['start'])]
    if row['takeoff'] is not None:
        parts.append('%s 起飞' % fmt_time(row['takeoff']))
    if row['landing'] is not None:
        parts.append('%s 降落' % fmt_time(row['landing']))
    if row['final'] not in ('-', 'AIR'):
        parts.append('最终位于 %s' % row['final'])
    parts.append('%s 结束' % fmt_time(row['end']))
    return '，'.join(parts) + '。'


def render_markdown(data, rows, resources):
    lines = []
    lines.append('# %s 简令' % data.get('task_type', '任务'))
    lines.append('')
    lines.append('- 完成时间：%s' % fmt_time(data['makespan']))
    lines.append('- 动作数：%d' % len(data['actions']))
    lines.append('- 飞机/对象数：%d' % len(rows))
    lines.append('')

    lines.append('## 关键节点')
    lines.append('')
    lines.append('| 飞机 | 开始 | 起飞 | 降落 | 结束 | 结束位置 |')
    lines.append('|---|---|---|---|---|---|')
    for row in rows:
        lines.append('| %s | %s | %s | %s | %s | %s |' % (
            row['aircraft'],
            fmt_time(row['start']),
            '-' if row['takeoff'] is None else fmt_time(row['takeoff']),
            '-' if row['landing'] is None else fmt_time(row['landing']),
            fmt_time(row['end']),
            row['final'],
        ))
    lines.append('')

    lines.append('## 飞机简令')
    lines.append('')
    for row in rows:
        lines.append('- **%s**：%s' % (row['aircraft'], aircraft_sentence(row)))
    lines.append('')

    if resources:
        lines.append('## 资源使用')
        lines.append('')
        for group, counts in resources.items():
            text = '，'.join('%s %d 次' % (k, v) for k, v in counts.items())
            lines.append('- %s：%s' % (group, text))
        lines.append('')

    lines.append('## 动作明细')
    lines.append('')
    lines.append('| 飞机 | 动作 | 参数 | 开始 | 结束 | 时长 |')
    lines.append('|---|---|---|---|---|---|')
    for row in rows:
        for action in row['actions']:
            lines.append('| %s | %s | %s | %s | %s | %s |' % (
                row['aircraft'],
                action['name'],
                params_text(action).replace('|', '/'),
                fmt_time(action['start']),
                fmt_time(action['end']),
                fmt_duration(action['start'], action['end']),
            ))
    lines.append('')
    lines.append('> 本简令由 result.json 自动生成，不依赖规划算法。')
    return '\n'.join(lines)


def render_html(data, rows, resources):
    node_rows = []
    for row in rows:
        node_rows.append(
            '<tr><td><b>%s</b></td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>'
            % (
                html.escape(row['aircraft']),
                fmt_time(row['start']),
                '-' if row['takeoff'] is None else fmt_time(row['takeoff']),
                '-' if row['landing'] is None else fmt_time(row['landing']),
                fmt_time(row['end']),
                html.escape(row['final']),
            )
        )

    sentences = ''.join(
        '<li><b>%s</b>：%s</li>' % (html.escape(row['aircraft']), html.escape(aircraft_sentence(row)))
        for row in rows
    )

    resource_html = ''
    if resources:
        blocks = []
        for group, counts in resources.items():
            text = '，'.join('%s %d 次' % (k, v) for k, v in counts.items())
            blocks.append('<li><b>%s</b>：%s</li>' % (html.escape(group), html.escape(text)))
        resource_html = '<h2>资源使用</h2><ul class="plain">%s</ul>' % ''.join(blocks)

    action_rows = []
    for row in rows:
        for action in row['actions']:
            action_rows.append(
                '<tr><td>%s</td><td><span class="tag">%s</span></td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>'
                % (
                    html.escape(row['aircraft']),
                    html.escape(action['name']),
                    html.escape(params_text(action)),
                    fmt_time(action['start']),
                    fmt_time(action['end']),
                    fmt_duration(action['start'], action['end']),
                )
            )

    return """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>%s 简令</title>
<style>
  * { box-sizing: border-box; }
  body {
    margin: 0; padding: 28px 24px 48px;
    background: #f8fafc; color: #0f172a;
    font-family: "Microsoft YaHei", "PingFang SC", "Segoe UI", sans-serif;
    line-height: 1.6;
  }
  .page { max-width: 1180px; margin: 0 auto; }
  h1 { margin: 0 0 6px; font-size: 24px; }
  h2 { margin: 26px 0 10px; font-size: 17px; border-left: 4px solid #2563eb; padding-left: 9px; }
  .sub { color: #64748b; font-size: 13px; margin-bottom: 18px; }
  .cards { display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 4px; }
  .card { background: #fff; border: 1px solid #e2e8f0; border-radius: 10px; padding: 10px 14px; min-width: 130px; }
  .card span { display: block; color: #64748b; font-size: 12px; margin-bottom: 3px; }
  .card strong { font-size: 18px; }
  table { width: 100%%; border-collapse: collapse; background: #fff; font-size: 13px; }
  th, td { border: 1px solid #e2e8f0; padding: 7px 9px; text-align: left; vertical-align: top; }
  th { background: #f1f5f9; color: #334155; font-weight: 600; }
  tr:nth-child(even) td { background: #fbfdff; }
  ul.plain { margin: 0; padding-left: 20px; }
  .tag { display: inline-block; padding: 1px 7px; border-radius: 999px; background: #e2e8f0; color: #334155; font-size: 12px; }
  .foot { margin-top: 18px; color: #94a3b8; font-size: 12px; }
</style>
</head>
<body>
<div class="page">
  <h1>%s 简令</h1>
  <div class="sub">由 result.json 自动生成，只依赖规划结果，不依赖具体规划算法。</div>
  <div class="cards">
    <div class="card"><span>任务类型</span><strong>%s</strong></div>
    <div class="card"><span>完成时间</span><strong>%s</strong></div>
    <div class="card"><span>动作数</span><strong>%d</strong></div>
    <div class="card"><span>飞机/对象数</span><strong>%d</strong></div>
  </div>

  <h2>关键节点</h2>
  <table>
    <thead><tr><th>飞机</th><th>开始</th><th>起飞</th><th>降落</th><th>结束</th><th>结束位置</th></tr></thead>
    <tbody>%s</tbody>
  </table>

  <h2>飞机简令</h2>
  <ul class="plain">%s</ul>

  %s

  <h2>动作明细</h2>
  <table>
    <thead><tr><th>飞机</th><th>动作</th><th>参数</th><th>开始</th><th>结束</th><th>时长</th></tr></thead>
    <tbody>%s</tbody>
  </table>

  <div class="foot">本页面由 report/briefing.py 生成。</div>
</div>
</body>
</html>
""" % (
        html.escape(data.get('task_type', '任务')),
        html.escape(data.get('task_type', '任务')),
        html.escape(data.get('task_type', '任务')),
        fmt_time(data['makespan']),
        len(data['actions']),
        len(rows),
        ''.join(node_rows),
        sentences,
        resource_html,
        ''.join(action_rows),
    )


def main():
    parser = argparse.ArgumentParser(description='从 result.json 生成简令')
    parser.add_argument('result', nargs='?', default=None, help='结果 JSON 路径')
    parser.add_argument('-o', '--output-dir', default=DEFAULT_OUTPUT_DIR, help='输出目录')
    args = parser.parse_args()

    data = load_result(args.result)
    groups = group_by_aircraft(data['actions'])
    rows = build_aircraft_rows(groups)
    resources = resource_counts(data['actions'])

    os.makedirs(args.output_dir, exist_ok=True)
    html_path = os.path.join(args.output_dir, 'briefing.html')
    md_path = os.path.join(args.output_dir, 'briefing.md')

    with open(html_path, 'w', encoding='utf-8') as f:
        f.write(render_html(data, rows, resources))
    with open(md_path, 'w', encoding='utf-8') as f:
        f.write(render_markdown(data, rows, resources))

    print('简令已生成：', html_path)
    print('Markdown：', md_path)


if __name__ == '__main__':
    main()
