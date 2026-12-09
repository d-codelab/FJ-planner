"""把 result.json 画成独立的甘特图 HTML。

只读取结果 JSON，不依赖规划算法。
用法：
    python report/gantt.py
    python report/gantt.py output/result.json -o output/gantt.html
"""

import argparse
import html
import math
import os

from result_io import (
    DEFAULT_OUTPUT_DIR,
    fmt_time,
    group_by_aircraft,
    load_result,
    params_text,
)

ACTION_COLORS = {
    'SetPower': '#64748b',
    'Refuel': '#0ea5e9',
    'Arm': '#f59e0b',
    'AlignINS': '#8b5cf6',
    'SpreadWings': '#14b8a6',
    'Land': '#ef4444',
    'SelfTransfer': '#22c55e',
    'TowTransfer': '#16a34a',
    'Takeoff': '#dc2626',
    'EnterHangar': '#475569',
}


def color_for(name):
    return ACTION_COLORS.get(name, '#334155')


def nice_step(span, target=10):
    if span <= 0:
        return 1
    raw = span / float(target)
    magnitude = 10 ** math.floor(math.log10(raw))
    for factor in (1, 2, 5, 10):
        step = factor * magnitude
        if span / step <= target:
            return step
    return 10 * magnitude


def render(data):
    actions = data['actions']
    makespan = max(data.get('makespan', 0), max((a['end'] for a in actions), default=0), 1)
    groups = group_by_aircraft(actions)

    used_names = []
    for action in actions:
        if action['name'] not in used_names:
            used_names.append(action['name'])

    step = nice_step(makespan)
    ticks = []
    t = 0
    while t <= makespan + 1e-9:
        ticks.append(t)
        t += step
    if ticks[-1] < makespan - 1e-9:
        ticks.append(makespan)

    legend = ''.join(
        '<span class="legend-item"><i style="background:%s"></i>%s</span>'
        % (color_for(name), html.escape(name))
        for name in used_names
    )

    rows = []
    for ac, items in groups.items():
        bars = []
        for action in items:
            start, end = action['start'], action['end']
            left = max(0.0, min(100.0, start / makespan * 100.0))
            duration = max(0.0, end - start)
            width = duration / makespan * 100.0
            instant = duration <= 1e-9
            if instant:
                width = 0.35
            title = '%s %s   %s - %s' % (
                action['name'],
                params_text(action),
                fmt_time(start),
                fmt_time(end),
            )
            label = ''
            if width >= 7:
                label = '<span class="bar-label">%s</span>' % html.escape(action['name'])
            bars.append(
                '<div class="bar%s" style="left:%.4f%%;width:%.4f%%;background:%s" title="%s">%s</div>'
                % (
                    ' instant' if instant else '',
                    left,
                    width,
                    color_for(action['name']),
                    html.escape(title),
                    label,
                )
            )

        rows.append(
            '<div class="row">'
            '<div class="row-label">%s</div>'
            '<div class="track">%s</div>'
            '</div>' % (html.escape(ac), ''.join(bars))
        )

    tick_html = ''.join(
        '<div class="tick" style="left:%.4f%%"><span>%s</span></div>'
        % (t / makespan * 100.0, fmt_time(t))
        for t in ticks
    )

    counts = {}
    for action in actions:
        counts[action['name']] = counts.get(action['name'], 0) + 1
    count_text = '，'.join('%s %d' % (k, v) for k, v in counts.items())

    return """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>%s 甘特图</title>
<style>
  * { box-sizing: border-box; }
  body {
    margin: 0; padding: 28px 24px 40px;
    background: #f8fafc; color: #0f172a;
    font-family: "Microsoft YaHei", "PingFang SC", "Segoe UI", sans-serif;
  }
  .page { max-width: 1280px; margin: 0 auto; }
  h1 { margin: 0 0 6px; font-size: 24px; letter-spacing: .02em; }
  .sub { color: #64748b; font-size: 13px; margin-bottom: 18px; }
  .cards { display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 16px; }
  .card {
    background: #fff; border: 1px solid #e2e8f0; border-radius: 10px;
    padding: 10px 14px; min-width: 120px;
  }
  .card span { display: block; color: #64748b; font-size: 12px; margin-bottom: 3px; }
  .card strong { font-size: 18px; font-weight: 650; }
  .legend { display: flex; flex-wrap: wrap; gap: 14px; margin: 10px 0 14px; font-size: 12px; color: #475569; }
  .legend-item { display: inline-flex; align-items: center; gap: 6px; }
  .legend-item i { width: 12px; height: 12px; border-radius: 3px; display: inline-block; }
  .chart {
    background: #fff; border: 1px solid #e2e8f0; border-radius: 12px;
    overflow: hidden; box-shadow: 0 6px 20px rgba(15, 23, 42, .05);
  }
  .axis-row { display: grid; grid-template-columns: 86px 1fr; min-height: 34px; background: #f1f5f9; }
  .axis-row .row-label { background: #f1f5f9; }
  .axis-track { position: relative; }
  .tick { position: absolute; top: 0; bottom: 0; border-left: 1px dashed #cbd5e1; }
  .tick span {
    position: absolute; top: 8px; left: 4px;
    color: #64748b; font-size: 11px; white-space: nowrap;
  }
  .row { display: grid; grid-template-columns: 86px 1fr; min-height: 36px; border-top: 1px solid #eef2f7; }
  .row:nth-child(odd) .track { background: #fbfdff; }
  .row-label {
    display: flex; align-items: center; padding: 0 10px;
    font-size: 12px; font-weight: 600; color: #334155;
    background: #f8fafc; border-right: 1px solid #eef2f7;
  }
  .track {
    position: relative;
    background-image: linear-gradient(to right, rgba(148, 163, 184, .10) 1px, transparent 1px);
    background-size: 10%% 100%%;
  }
  .bar {
    position: absolute; top: 8px; height: 20px; border-radius: 5px;
    display: flex; align-items: center; justify-content: center;
    color: #fff; font-size: 10px; overflow: hidden; white-space: nowrap;
    box-shadow: inset 0 -1px 0 rgba(0, 0, 0, .15);
  }
  .bar.instant { border-radius: 2px; box-shadow: 0 0 0 2px #fff, 0 0 0 3px currentColor; }
  .bar-label { padding: 0 4px; text-overflow: ellipsis; }
  .foot { margin-top: 12px; color: #94a3b8; font-size: 12px; }
</style>
</head>
<body>
<div class="page">
  <h1>%s 行动甘特图</h1>
  <div class="sub">由 result.json 生成，只依赖规划结果，不依赖具体规划算法。</div>
  <div class="cards">
    <div class="card"><span>任务类型</span><strong>%s</strong></div>
    <div class="card"><span>完成时间</span><strong>%s</strong></div>
    <div class="card"><span>动作数</span><strong>%d</strong></div>
    <div class="card"><span>飞机/对象数</span><strong>%d</strong></div>
  </div>
  <div class="legend">%s</div>
  <div class="chart">
    <div class="axis-row">
      <div class="row-label">时间</div>
      <div class="axis-track">%s</div>
    </div>
    %s
  </div>
  <div class="foot">动作统计：%s。零时长动作以细竖线显示。</div>
</div>
</body>
</html>
""" % (
        html.escape(data.get('task_type', '任务')),
        html.escape(data.get('task_type', '任务')),
        html.escape(data.get('task_type', '任务')),
        fmt_time(makespan),
        len(actions),
        len(groups),
        legend,
        tick_html,
        ''.join(rows),
        html.escape(count_text),
    )


def main():
    parser = argparse.ArgumentParser(description='从 result.json 生成甘特图')
    parser.add_argument('result', nargs='?', default=None, help='结果 JSON 路径')
    parser.add_argument('-o', '--output', default=None, help='输出 HTML 路径')
    args = parser.parse_args()

    data = load_result(args.result)
    output = args.output or os.path.join(DEFAULT_OUTPUT_DIR, 'gantt.html')
    os.makedirs(os.path.dirname(os.path.abspath(output)), exist_ok=True)
    with open(output, 'w', encoding='utf-8') as f:
        f.write(render(data))
    print('甘特图已生成：', output)


if __name__ == '__main__':
    main()
