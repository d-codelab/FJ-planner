"""统一 case 规划结果甘特图工具。

独立于规划器：只消费 ``htn_planner.TIR_Pyhop.plan()`` 返回的动作元组
``(TaskName, *Parameters, start, end)`` 和鸭子类型的资源对象
（``resource_id`` / ``resource_kind`` / ``quantity_timeline``），
不 import ``htn_planner`` / ``process_module``。

版式：

- 上半部分：按飞机分泳道的动作甘特图，动作按算子着色，窄动作靠颜色 + 图例识别；
- 下半部分：只展示实际被占用资源的“初始可用 / 占用”阶梯面板。

用法（在 ``pfile.py`` 中）::

    from utils.gantt_visualize_unified import visualize_gantt

    visualize_gantt(
        result,
        resource_list_init,          # 规划前的名义容量快照（deepcopy）
        TIR_Pyhop.FINAL_STATE.Resource_List,
        os.path.dirname(os.path.abspath(__file__)),
        output_name='gantt_T3.png',
        task_type='T3',
    )
"""

import datetime
import math
import os
import re
from dataclasses import dataclass

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.ticker import MaxNLocator

# ==================== 视觉常量 ====================

# 8 个经 CVD/对比度校验的分类色（固定顺序，不循环）。
COLOR_BLUE = '#257de0'
COLOR_ORANGE = '#f47230'
COLOR_AQUA = '#00b894'
COLOR_YELLOW = '#f2a600'
COLOR_MAGENTA = '#ee7fac'
COLOR_GREEN = '#008a17'
COLOR_VIOLET = '#6a4ce2'
COLOR_RED = '#ec4647'
# 断电用中性灰 + 斜线纹理，和供电的蓝色明确区分；灰不是第 9 个分类色。
COLOR_OFF = '#949494'

INK_PRIMARY = '#191919'
INK_SECONDARY = '#555555'
GRID_COLOR = '#e7e7e7'
BASELINE_COLOR = '#c2c2c2'

# 算子 -> (填充色, 短中文名, 填充纹理)。超过 8 个算子时用纹理做复合编码，
# 不新增分类色。
OPERATOR_STYLES = {
    'SetPower': (COLOR_BLUE, '供电', None),
    'Refuel': (COLOR_ORANGE, '加油', None),
    'Arm': (COLOR_AQUA, '挂弹', None),
    'AlignINS': (COLOR_YELLOW, '对准', None),
    'SpreadWings': (COLOR_MAGENTA, '展翼', None),
    'SelfTransfer': (COLOR_GREEN, '自转', None),
    'TowTransfer': (COLOR_GREEN, '牵转', '//'),
    'Takeoff': (COLOR_VIOLET, '起飞', None),
    'Land': (COLOR_RED, '降落', None),
    'EnterHangar': (INK_SECONDARY, '入库', 'xx'),
}

OPERATOR_ORDER = (
    'SetPower', 'Refuel', 'Arm', 'AlignINS', 'SpreadWings',
    'SelfTransfer', 'TowTransfer', 'Takeoff', 'Land', 'EnterHangar',
)

RESOURCE_KIND_ORDER = (
    '工位', '机位', '升降梯', '回收区', '发车位',
    '转场位', '能源接口A', '能源接口B', '牵引设备', '缓冲库',
)

EPS = 1e-9
ZERO_DURATION = 1e-9


@dataclass(frozen=True)
class _Action:
    operator: str
    aircraft: str
    params: tuple
    start: float
    end: float

    @property
    def duration(self):
        return max(0.0, self.end - self.start)


@dataclass(frozen=True)
class _Panel:
    resource_id: str
    resource_kind: str
    initial_timeline: tuple
    final_timeline: tuple
    capacity: float
    occupancy: tuple
    first_positive_time: float


# ==================== 通用小工具 ====================

def _is_number(value):
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def _natural_key(text):
    """A01 < A02 < B01；P1-2 < P1-10。"""
    parts = re.split(r'(\d+)', str(text))
    return tuple(
        (0, int(part)) if part.isdigit() else (1, part.lower())
        for part in parts
        if part != ''
    )


def _configure_fonts():
    plt.rcParams.update({
        'font.sans-serif': [
            'SimHei', 'Microsoft YaHei', 'Arial Unicode MS',
            'Noto Sans CJK SC', 'DejaVu Sans',
        ],
        'axes.unicode_minus': False,
        'font.size': 8,
        'axes.titlesize': 11,
        'axes.labelsize': 9,
        'xtick.labelsize': 8,
        'ytick.labelsize': 8,
        'legend.fontsize': 8,
    })


# ==================== 动作解析 ====================

def _key_param(params):
    """取动作的关键资源参数（最后一个有意义的字符串参数）。

    ``params`` 不应包含飞机编号：例如 ``SetPower`` 传 ``('on', 'CHG_7')``，
    ``Arm`` 传空元组。
    """
    for value in reversed(params):
        if isinstance(value, str) and value and value not in ('on', 'off', 'None', 'null'):
            return value
    return None


def _parse_actions(result):
    actions = []
    skipped = 0
    for item in result or []:
        if not isinstance(item, (tuple, list)) or len(item) < 3:
            skipped += 1
            continue
        start, end = item[-2], item[-1]
        if not (_is_number(start) and _is_number(end)):
            # 非时态输出（没有数值起止）或坏数据：跳过。
            skipped += 1
            continue
        start, end = float(start), float(end)
        if end < start:
            start, end = end, start
        params = tuple(item[1:-2])
        aircraft = params[0] if params and isinstance(params[0], str) else '未知'
        actions.append(_Action(
            operator=str(item[0]),
            aircraft=aircraft,
            params=params,
            start=start,
            end=end,
        ))
    return actions, skipped


def _group_by_aircraft(actions):
    grouped = {}
    for action in actions:
        grouped.setdefault(action.aircraft, []).append(action)
    for items in grouped.values():
        items.sort(key=lambda a: (a.start, a.end))
    order = sorted(
        (ac for ac in grouped if ac != '未知'),
        key=_natural_key,
    )
    if '未知' in grouped:
        order.append('未知')
    return order, grouped


# ==================== 资源时间轴 ====================

def _clamp_timeline(timeline, horizon):
    """把时间轴裁到 [0, horizon]，inf 截到 horizon；不修改原对象。"""
    points = []
    for entry in timeline or []:
        if not isinstance(entry, (tuple, list)) or len(entry) < 2:
            continue
        quantity, moment = entry[0], entry[1]
        if not _is_number(quantity):
            continue
        # moment 可能是 inf（资源一直保持），截到 makespan。
        if isinstance(moment, float) and math.isinf(moment):
            moment = horizon
        if not _is_number(moment):
            continue
        moment = min(max(float(moment), 0.0), horizon)
        points.append((float(quantity), moment))

    points.sort(key=lambda item: item[1])
    merged = []
    for quantity, moment in points:
        if merged and abs(moment - merged[-1][1]) < EPS:
            if moment >= horizon - EPS:
                # inf 截断后与已有断点重合：后一段长度为 0，保留先到的点。
                continue
            merged[-1] = (quantity, moment)
        else:
            merged.append((quantity, moment))
    if not merged:
        return [(0.0, 0.0), (0.0, horizon)]
    if merged[0][1] > EPS:
        merged.insert(0, (0.0, 0.0))
    if merged[-1][1] < horizon - EPS:
        merged.append((merged[-1][0], horizon))
    return merged


def get_quantity_at_time(timeline, moment):
    """(q, t) 表示 [上一时间点, t) 的可用量为 q。"""
    for i in range(len(timeline) - 1):
        t_curr = timeline[i][1]
        q_next, t_next = timeline[i + 1]
        if t_curr <= moment < t_next:
            return q_next
    if timeline and moment >= timeline[-1][1]:
        return timeline[-1][0]
    return 0.0


def _build_occupancy(initial_timeline, final_timeline, horizon):
    """占用 = max(0, 初始可用 - 最终可用)，返回 (q, t_end) 形式的右侧点。"""
    times = {0.0, horizon}
    for _, moment in list(initial_timeline) + list(final_timeline):
        if 0.0 <= moment <= horizon:
            times.add(moment)
    boundary = sorted(times)

    occupancy = [(0.0, 0.0)]
    for start, end in zip(boundary, boundary[1:]):
        if end <= start:
            continue
        initial_q = get_quantity_at_time(initial_timeline, start)
        final_q = get_quantity_at_time(final_timeline, start)
        occupancy.append((max(0.0, initial_q - final_q), end))
    return occupancy


def _step_points(timeline):
    xs, ys = [], []
    for i in range(1, len(timeline)):
        quantity = timeline[i][0]
        xs.extend([timeline[i - 1][1], timeline[i][1]])
        ys.extend([quantity, quantity])
    return xs, ys


def _first_positive_time(occupancy):
    for i in range(1, len(occupancy)):
        if occupancy[i][0] > EPS:
            return occupancy[i - 1][1]
    return math.inf


def _collect_panels(resource_list_init, resource_list_final, horizon, only_used):
    init_map = {}
    for resource in resource_list_init or []:
        rid = getattr(resource, 'resource_id', None)
        if rid is not None:
            init_map[rid] = resource

    panels = []
    for resource in resource_list_final or []:
        rid = getattr(resource, 'resource_id', None)
        final_raw = getattr(resource, 'quantity_timeline', None)
        if rid is None or not final_raw:
            continue
        initial_resource = init_map.get(rid)
        if initial_resource is None:
            continue
        initial_raw = getattr(initial_resource, 'quantity_timeline', None) or []
        if only_used and list(final_raw) == list(initial_raw):
            continue

        initial_timeline = _clamp_timeline(initial_raw, horizon)
        final_timeline = _clamp_timeline(final_raw, horizon)
        occupancy = _build_occupancy(initial_timeline, final_timeline, horizon)

        capacity = max((q for q, _ in initial_timeline), default=0.0)
        first_positive = _first_positive_time(occupancy)
        panels.append(_Panel(
            resource_id=str(rid),
            resource_kind=str(getattr(resource, 'resource_kind', '') or ''),
            initial_timeline=tuple(initial_timeline),
            final_timeline=tuple(final_timeline),
            capacity=capacity,
            occupancy=tuple(occupancy),
            first_positive_time=first_positive,
        ))

    def sort_key(panel):
        try:
            kind_rank = RESOURCE_KIND_ORDER.index(panel.resource_kind)
        except ValueError:
            kind_rank = len(RESOURCE_KIND_ORDER)
        first = panel.first_positive_time
        if math.isinf(first):
            first = horizon
        return (kind_rank, first, _natural_key(panel.resource_id))

    panels.sort(key=sort_key)
    return panels


# ==================== 绘制 ====================

def _operator_style(operator):
    return OPERATOR_STYLES.get(operator, (INK_SECONDARY, operator, None))


def _action_style(action):
    """SetPower 的 on/off 用两种样式区分，其余算子按算子名取色。"""
    if action.operator == 'SetPower':
        mode = action.params[1] if len(action.params) > 1 else None
        if mode == 'off':
            return COLOR_OFF, '断电', '\\\\'
        return COLOR_BLUE, '供电', None
    return _operator_style(action.operator)


def _estimate_text_width(text, fontsize):
    widest = 0.0
    for line in text.split('\n'):
        width = 0.0
        for char in line:
            # CJK 按 1em，ASCII 按约 0.56em。
            width += (1.0 if ord(char) > 0x2E7F else 0.56) * fontsize / 72.0
        widest = max(widest, width)
    return widest


def _label_text(action, show_time):
    _, short_name, _ = _action_style(action)
    key = _key_param(action.params[1:])
    first = short_name if key is None else '%s %s' % (short_name, key)
    if show_time:
        return '%s\n[%g-%g]' % (first, action.start, action.end)
    return first


def _render_aircraft_lanes(ax, aircraft_order, grouped, horizon, axes_width_in,
                           show_time_tasks):
    row_index = {ac: idx for idx, ac in enumerate(aircraft_order)}
    share_time = show_time_tasks is not None

    for aircraft, actions in grouped.items():
        y = row_index[aircraft]
        for action in actions:
            color, short_name, hatch = _action_style(action)
            show_time = share_time and (
                action.operator in show_time_tasks or action.aircraft in show_time_tasks
            )

            if action.duration <= ZERO_DURATION:
                ax.vlines(action.start, y - 0.24, y + 0.24,
                          color=color, linewidth=1.2, zorder=3)
                ax.plot([action.start], [y], marker='D', markersize=6.5,
                        markerfacecolor=color, markeredgecolor='white',
                        markeredgewidth=1.0, zorder=4)
                text = short_name
                if show_time:
                    text = '%s [%g-%g]' % (short_name, action.start, action.end)
                ax.annotate(text, (action.start, y), xytext=(4, 7),
                            textcoords='offset points', fontsize=6.5,
                            color=INK_PRIMARY, zorder=5)
                continue

            ax.barh(
                y, action.duration, left=action.start, height=0.36,
                color=color, edgecolor=INK_PRIMARY, linewidth=0.5,
                hatch=hatch, alpha=0.95, zorder=2,
            )

            label = _label_text(action, show_time)
            bar_width_in = action.duration / horizon * axes_width_in
            label_width_in = _estimate_text_width(label, 6.6)
            if bar_width_in > 0.02 and label_width_in <= 0.80 * bar_width_in:
                ax.text(action.start + action.duration / 2.0, y, label,
                        ha='center', va='center', fontsize=6.6,
                        color=INK_PRIMARY, linespacing=1.0, zorder=5)

    # 泳道分隔线与坐标轴
    for idx in range(1, len(aircraft_order)):
        ax.axhline(idx - 0.5, color=GRID_COLOR, linewidth=0.7, zorder=0)
    ax.set_yticks(range(len(aircraft_order)))
    ax.set_yticklabels(aircraft_order, fontsize=9, fontweight='bold')
    ax.set_ylim(len(aircraft_order) - 0.5, -0.5)
    ax.set_ylabel('飞机', fontsize=9)
    ax.grid(axis='x', color=GRID_COLOR, linestyle='--', linewidth=0.6, alpha=0.9)
    ax.set_axisbelow(True)


def _add_operator_legend(fig, actions):
    present = {a.operator for a in actions}
    unknown = sorted(present - set(OPERATOR_STYLES))
    handles = []

    # SetPower 的供电/断电分别出图例。
    if 'SetPower' in present:
        modes = {
            (a.params[1] if len(a.params) > 1 else None)
            for a in actions if a.operator == 'SetPower'
        }
        if 'on' in modes or None in modes:
            handles.append(Patch(facecolor=COLOR_BLUE, edgecolor=INK_PRIMARY,
                                 linewidth=0.5, label='SetPower 供电'))
        if 'off' in modes:
            handles.append(Patch(facecolor=COLOR_OFF, edgecolor=INK_PRIMARY,
                                 linewidth=0.5, hatch='\\\\', label='SetPower 断电'))

    for operator in OPERATOR_ORDER:
        if operator == 'SetPower' or operator not in present:
            continue
        color, short_name, hatch = _operator_style(operator)
        label = '%s %s' % (operator, short_name)
        if operator == 'SpreadWings':
            handles.append(Line2D([], [], marker='D', linestyle='None',
                                  markerfacecolor=color, markeredgecolor='white',
                                  markersize=6.5, label=label + '（瞬时）'))
        else:
            handles.append(Patch(facecolor=color, edgecolor=INK_PRIMARY,
                                 linewidth=0.5, hatch=hatch, label=label))

    for operator in unknown:
        color, short_name, hatch = _operator_style(operator)
        handles.append(Patch(facecolor=color, edgecolor=INK_PRIMARY,
                             linewidth=0.5, hatch=hatch, label=operator))
    if not handles:
        return
    fig.legend(
        handles=handles, loc='upper center', bbox_to_anchor=(0.5, 0.952),
        ncol=min(5, len(handles)), frameon=False, fontsize=8,
        handlelength=1.5, columnspacing=1.5,
    )


def _render_resource_panel(ax, panel, horizon, show_legend):
    initial_xs, initial_ys = _step_points(panel.initial_timeline)
    occupancy_xs, occupancy_ys = _step_points(panel.occupancy)

    ax.plot(initial_xs, initial_ys, color=BASELINE_COLOR, linewidth=1.0,
            linestyle='--', drawstyle='steps-post', zorder=1,
            label='初始可用')
    ax.plot(occupancy_xs, occupancy_ys, color=COLOR_BLUE, linewidth=1.2,
            drawstyle='steps-post', zorder=2, label='占用')
    ax.fill_between(occupancy_xs, 0, occupancy_ys, step='post',
                    color=COLOR_BLUE, alpha=0.16, linewidth=0, zorder=1)

    upper = max(panel.capacity, max((q for q, _ in panel.occupancy), default=0.0), 1.0)
    ax.set_ylim(0, upper * 1.18)
    ax.yaxis.set_major_locator(MaxNLocator(nbins=3, integer=True))
    kind_suffix = ' (%s)' % panel.resource_kind if panel.resource_kind else ''
    ax.set_ylabel(panel.resource_id + kind_suffix, fontsize=7.2,
                  rotation=0, ha='right', va='center', labelpad=4)
    ax.grid(axis='x', color=GRID_COLOR, linestyle='--', linewidth=0.6, alpha=0.9)
    ax.set_axisbelow(True)

    if show_legend:
        ax.legend(loc='upper right', fontsize=6.5, framealpha=0.9,
                  ncol=2, borderpad=0.3, handlelength=1.6)


def _save_figure(fig, output_dir, task_type, output_name, dpi):
    directory = output_dir or os.getcwd()
    os.makedirs(directory, exist_ok=True)
    if output_name:
        filename = output_name
    else:
        stamp = datetime.datetime.now().strftime('%m%d_%H_%M_%S')
        prefix = 'gantt_%s' % task_type if task_type else 'gantt'
        filename = '%s_%s.png' % (prefix, stamp)
    path = os.path.join(directory, filename)
    fig.savefig(path, dpi=dpi, bbox_inches='tight',
                facecolor='white', pad_inches=0.2)
    return path


def visualize_gantt(
    result,
    resource_list_init,
    resource_list_final,
    output_dir=None,
    show_time_tasks=None,
    output_name=None,
    task_type=None,
    show=False,
    save_png=True,
    only_used_resources=True,
    dpi=300,
):
    """生成“最后一次运行结果”的甘特图 PNG。

    :param result: ``TIR_Pyhop.plan()`` 返回的动作元组列表。
    :param resource_list_init: 规划前的资源快照（名义容量，需 deepcopy）。
    :param resource_list_final: 规划后的 ``FINAL_STATE.Resource_List``。
    :param output_dir: 输出目录，默认当前目录。
    :param show_time_tasks: 需要显示 ``[start-end]`` 的算子名或飞机编号列表；
        默认为 None，不显示时间。
    :param output_name: 输出文件名；默认 ``gantt_<task>_<时间戳>.png``。
    :param task_type: 任务类型（T1/T2/T3），用于标题和默认文件名。
    :param show: 是否调用 ``plt.show()``；默认 False，避免阻塞规划入口。
    :param save_png: 是否保存 PNG。
    :param only_used_resources: 只画最终时间轴与初始时间轴不同的资源。
    :param dpi: 输出分辨率。
    :returns: PNG 路径；无可视化内容时返回 None。
    """
    _configure_fonts()

    actions, skipped = _parse_actions(result)
    if skipped:
        print('甘特图：跳过 %d 个非时态/无效动作' % skipped)
    if not actions:
        print('没有规划结果可以可视化')
        return None

    horizon = max(action.end for action in actions)
    if horizon <= 0:
        horizon = 1.0
    if show_time_tasks is not None and not isinstance(show_time_tasks, (list, tuple, set)):
        show_time_tasks = [show_time_tasks]

    aircraft_order, grouped = _group_by_aircraft(actions)
    panels = _collect_panels(
        resource_list_init, resource_list_final, horizon, only_used_resources,
    )

    n_rows = len(aircraft_order)
    n_panels = len(panels)
    fig_width = 18.0
    axes_width_in = fig_width * 0.855
    task_ratio = max(2.8, 0.75 * n_rows + 1.5)
    height_ratios = [task_ratio] + [1.0] * n_panels
    fig_height = max(6.5, 1.6 + 0.62 * n_rows + 0.62 * n_panels)

    fig, axes = plt.subplots(
        1 + n_panels, 1,
        figsize=(fig_width, fig_height),
        sharex=True,
        gridspec_kw={'height_ratios': height_ratios, 'hspace': 0.16},
    )
    axes = list(np.atleast_1d(axes))

    ax_task = axes[0]
    panel_axes = axes[1:]
    fig.subplots_adjust(left=0.16, right=0.985, top=0.90, bottom=0.055)

    _render_aircraft_lanes(
        ax_task, aircraft_order, grouped, horizon, axes_width_in, show_time_tasks,
    )

    pad = max(horizon * 0.01, 1.0)
    ax_task.set_xlim(-pad, horizon + pad)

    for index, panel in enumerate(panels):
        _render_resource_panel(panel_axes[index], panel, horizon, show_legend=(index == 0))

    if panel_axes:
        for axis in panel_axes[:-1]:
            axis.tick_params(labelbottom=False)
        panel_axes[-1].set_xlabel('时间', fontsize=9)
    else:
        ax_task.set_xlabel('时间', fontsize=9)

    fig.suptitle(
        '%s 甘特图 | %d 个动作 / %d 架飞机 / makespan %g'
        % (task_type or '规划', len(actions), n_rows, horizon),
        fontsize=13, fontweight='bold', y=0.985,
    )
    _add_operator_legend(fig, actions)
    fig.text(
        0.01, 0.008,
        '说明：宽度不足的动作不显示文字，按颜色查图例；◇ 表示零时长动作。',
        ha='left', fontsize=8, color=INK_SECONDARY,
    )

    path = None
    if save_png:
        path = _save_figure(fig, output_dir, task_type, output_name, dpi)

    if show:
        plt.show()
    else:
        plt.close(fig)

    return path
