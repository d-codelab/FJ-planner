import datetime
import os

import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import numpy as np


RESOURCE_LINE_COLORS = ['#2E86AB', '#A23B72', '#F18F01', '#C73E1D', '#6A994E', '#BC4B51']
TASK_SOFT_COLOR_PALETTE = [
    '#8FB8DE', '#A8CFA8', '#F2C38F', '#D8B4D8', '#9FC7C9', '#F0B7A4', '#B7C3E0', '#C9D9A6', '#F4D6A0', '#D6C1E8',
    '#A9D4C6', '#E8B9B0', '#B8D0F0', '#BFD8B8', '#F1C9B7', '#C7B5D8', '#9DB9B9', '#E6C79C', '#C5D3F2', '#DAB6C4',
    '#B7D7D0', '#EBC4A8', '#ADC5E6', '#C6D6A4', '#F2D0B2', '#CFBFE3', '#A7CFC2', '#E8B5A8', '#BCCAE5', '#D2E0B0',
    '#F5D8AE', '#D9C3E8', '#9FC3D9', '#B8D8C0', '#EDC6B8', '#C3B8DE', '#A8D2D0', '#E9C39A', '#B5C7E8', '#D8B7D0',
    '#B1D8C7', '#F0C2AF', '#C0D1F0', '#C7DCA8', '#F3D3A7', '#D2C0E6', '#98C1D9', '#BFD7B5', '#E7B8B1', '#CDB8D8',
    '#A3D1C8', '#EDC8A3', '#B3CBEA', '#D3DDAE', '#F1CFB5', '#D7C6E8', '#A6C6C4', '#E6BFA6', '#BDD2EA', '#C8D8B9',
    '#EFCFB0', '#D0B8CC', '#9FCFD5', '#E5C6C3', '#B9C4E3', '#CADFAF', '#F2D5B8', '#C7BEE0', '#AED7CC'
]
FIXED_TASK_COLOR_PREFIXES = ['A', 'B', 'C']
FIXED_TASK_COLOR_MAX_INDEX = 23
RESOURCE_INIT_STATE_COLORS = {
    0: '#E0E0E0',
    1: '#81C784',
    3000: '#FFD54F',
    600: '#64B5F6',
    45: '#FF8A65',
}
RESOURCE_INIT_DEFAULT_AVAILABLE_COLOR = '#FFD54F'
RESOURCE_INIT_LEGEND_ORDER = [0, 3000, 600, 45]


def get_task_color_key(task_name):
    """
    将拆分任务 `XXX_pN` 归并到其前缀 `XXX`，使同源拆分任务共享颜色。
    例如：`A_F11_p1`、`A_F11_p2` -> `A_F11`。
    """
    if '_p' in task_name:
        prefix, suffix = task_name.rsplit('_p', 1)
        if suffix.isdigit():
            return prefix
    return task_name


def build_fixed_task_order():
    ordered_tasks = []
    for prefix in FIXED_TASK_COLOR_PREFIXES:
        for idx in range(1, FIXED_TASK_COLOR_MAX_INDEX + 1):
            ordered_tasks.append(f'{prefix}_F{idx}')
    return ordered_tasks


def build_fixed_color_map(task_names):
    """
    为任务名称建立跨方案稳定的固定颜色映射。
    颜色优先按预定义任务顺序分配，未纳入预定义集合的任务再按名称排序追加。
    拆分任务 `XXX_pN` 会先被归并为主任务 `XXX` 再分配颜色。
    """
    normalized_names = {get_task_color_key(name) for name in task_names}
    fixed_order = build_fixed_task_order()
    ordered_names = [name for name in fixed_order if name in normalized_names]

    remaining_names = sorted(name for name in normalized_names if name not in ordered_names)
    ordered_names.extend(remaining_names)

    if not ordered_names:
        return {}

    if len(ordered_names) > len(TASK_SOFT_COLOR_PALETTE):
        raise ValueError('预定义任务柔和配色数量不足，请扩充 TASK_SOFT_COLOR_PALETTE。')

    return {name: TASK_SOFT_COLOR_PALETTE[i] for i, name in enumerate(ordered_names)}


def get_quantity_at_time(timeline, time):
    """
    获取时间轴在指定时间点的资源数量。
    时间轴格式：(q, t) 表示区间 [上一时间点, t) 的资源量为 q。
    """
    for i in range(len(timeline) - 1):
        _, t_curr = timeline[i]
        q_next, t_next = timeline[i + 1]
        if t_curr <= time < t_next:
            return q_next

    if timeline and time >= timeline[-1][1]:
        if timeline[-1][1] == float('inf'):
            return timeline[-1][0]
        return 0

    return 0


def build_step_series(timeline, max_time):
    """
    将资源时间轴转为 matplotlib 可绘制的阶梯折线点序列。
    对于有限终点资源，会在终点补一条回落到 0 的垂线，确保“封口”。
    """
    if not timeline or len(timeline) < 2 or max_time <= 0:
        return [], []

    times = []
    quantities = []
    last_effective_end = None
    last_effective_quantity = 0

    for i in range(len(timeline) - 1):
        start_t = timeline[i][1]
        raw_end_t = timeline[i + 1][1]
        end_t = raw_end_t
        quantity = timeline[i + 1][0]

        if start_t >= max_time:
            break

        if end_t == float('inf'):
            end_t = max_time
        else:
            end_t = min(end_t, max_time)

        if end_t <= start_t:
            continue

        if quantities and quantities[-1] != quantity:
            times.append(start_t)
            quantities.append(quantities[-1])

        times.append(start_t)
        quantities.append(quantity)
        times.append(end_t)
        quantities.append(quantity)

        last_effective_end = end_t
        last_effective_quantity = quantity

        if end_t >= max_time:
            break

    if (
        last_effective_end is not None
        and last_effective_quantity != 0
        and timeline[-1][1] != float('inf')
        and timeline[-1][1] <= max_time
    ):
        times.append(last_effective_end)
        quantities.append(0)

    return times, quantities


def build_occupied_timeline(initial_timeline, final_timeline, max_time):
    """
    基于“初始可用量 - 最终剩余量”构造资源占用时间轴。
    占用量采用上升表示：0 表示未占用，正数表示占用了多少资源单位。
    """
    if not initial_timeline or not final_timeline or max_time <= 0:
        return []

    all_times = {0, max_time}

    for _, t in initial_timeline:
        if t != float('inf') and 0 <= t <= max_time:
            all_times.add(t)
    for _, t in final_timeline:
        if t != float('inf') and 0 <= t <= max_time:
            all_times.add(t)

    sorted_times = sorted(all_times)
    occupied_timeline = [(0, 0)]

    for i in range(len(sorted_times) - 1):
        t_start = sorted_times[i]
        t_end = sorted_times[i + 1]
        if t_end <= t_start:
            continue

        initial_q = get_quantity_at_time(initial_timeline, t_start)
        final_q = get_quantity_at_time(final_timeline, t_start)
        occupied_q = max(0, initial_q - final_q)
        occupied_timeline.append((occupied_q, t_end))

    return occupied_timeline


def _round_up_to_multiple(value, base):
    if base <= 0:
        return value
    return int(np.ceil(value / base) * base)



def build_resource_y_axis(max_capacity, initial_timeline, occupied_timeline):
    """
    为资源变化图生成更符合相对量级的纵轴刻度。
    刻度间隔优先采用资源本身的最小有效变化单位，避免放大后仍按 1、2、3 这样的固定等值刻度显示。
    """
    values = []
    for timeline in (initial_timeline, occupied_timeline):
        for quantity, _ in timeline:
            if quantity > 0:
                values.append(quantity)

    if not values:
        return [0, 1], 1

    unique_values = sorted(set(values))
    positive_diffs = [
        unique_values[i] - unique_values[i - 1]
        for i in range(1, len(unique_values))
        if unique_values[i] - unique_values[i - 1] > 0
    ]

    step_candidates = [value for value in [min(unique_values, default=0), *positive_diffs] if value > 0]
    base_step = min(step_candidates) if step_candidates else 1

    max_tick_count = 7
    step = base_step
    if max_capacity / step > max_tick_count:
        desired_step = max_capacity / max_tick_count
        step = _round_up_to_multiple(desired_step, base_step)

    upper_bound = max(step, _round_up_to_multiple(max_capacity, step))
    y_ticks = list(range(0, int(upper_bound) + int(step), int(step)))
    return y_ticks, upper_bound



def _find_task_row(task, occupied_rows):
    for row_idx, row_tasks in enumerate(occupied_rows):
        has_conflict = False
        for existing_task in row_tasks:
            if not (task['end'] <= existing_task['start'] or task['start'] >= existing_task['end']):
                has_conflict = True
                break
        if not has_conflict:
            return row_idx
    return len(occupied_rows)


def _render_resource_init_timeline(ax_resource_init, resource_list_init, max_time):
    resource_y_pos = 0
    resource_y_labels = []
    resource_y_ticks = []
    used_quantities = set()

    for res in resource_list_init:
        resource_id = res.resource_id
        timeline = getattr(res, 'quantity_timeline', None)

        if not timeline or len(timeline) < 2:
            continue

        for i in range(len(timeline) - 1):
            start_t = timeline[i][1]
            raw_end_t = timeline[i + 1][1]
            quantity = timeline[i + 1][0]

            if start_t >= max_time:
                break

            end_t = max_time if raw_end_t == float('inf') else min(raw_end_t, max_time)
            duration = end_t - start_t
            if duration <= 0:
                continue

            used_quantities.add(quantity)
            color = RESOURCE_INIT_STATE_COLORS.get(quantity, RESOURCE_INIT_DEFAULT_AVAILABLE_COLOR)
            alpha = 0.25 if quantity == 0 else 0.85
            ax_resource_init.barh(
                resource_y_pos,
                duration,
                left=start_t,
                height=0.52,
                color=color,
                edgecolor='#333333',
                linewidth=0.8,
                alpha=alpha
            )

            if quantity > 0:
                mid_point = start_t + duration / 2
                ax_resource_init.text(
                    mid_point,
                    resource_y_pos,
                    f'Q={quantity}',
                    ha='center',
                    va='center',
                    fontsize=8.8,
                    fontweight='bold',
                    color='#333333'
                )

        resource_y_labels.append(resource_id)
        resource_y_ticks.append(resource_y_pos)
        resource_y_pos += 1

    if not resource_y_ticks:
        ax_resource_init.set_visible(False)
        return False

    time_margin = max_time * 0.02
    ax_resource_init.set_yticks(resource_y_ticks)
    ax_resource_init.set_yticklabels(resource_y_labels, fontsize=9)
    ax_resource_init.set_ylabel('资源', fontsize=10)
    ax_resource_init.set_title('资源初始时间轴', fontsize=11, fontweight='bold', pad=6)
    ax_resource_init.grid(axis='x', alpha=0.3, linestyle='--', linewidth=0.8)
    ax_resource_init.set_xlim(-time_margin, max_time + time_margin)
    ax_resource_init.invert_yaxis()

    legend_elements = []
    legend_label_map = {0: '不可用'}
    for q in RESOURCE_INIT_LEGEND_ORDER:
        if q not in used_quantities:
            continue

        if q == 0:
            legend_elements.append(
                mpatches.Patch(
                    facecolor=RESOURCE_INIT_STATE_COLORS[0],
                    edgecolor='#333333',
                    label=legend_label_map[q],
                    alpha=0.25
                )
            )
        else:
            legend_elements.append(
                mpatches.Patch(
                    facecolor=RESOURCE_INIT_STATE_COLORS.get(q, RESOURCE_INIT_DEFAULT_AVAILABLE_COLOR),
                    edgecolor='#333333',
                    label=f'Q={q}',
                    alpha=0.85
                )
            )

    remaining_quantities = sorted(q for q in used_quantities if q not in RESOURCE_INIT_LEGEND_ORDER)
    for q in remaining_quantities:
        legend_elements.append(
            mpatches.Patch(
                facecolor=RESOURCE_INIT_STATE_COLORS.get(q, RESOURCE_INIT_DEFAULT_AVAILABLE_COLOR),
                edgecolor='#333333',
                label=f'Q={q}',
                alpha=0.85
            )
        )

    if legend_elements:
        ax_resource_init.legend(handles=legend_elements, loc='upper right', fontsize=8.5, framealpha=0.9)

    return True



def visualize_gantt(
    result,
    resource_list_init,
    resource_list_final,
    output_dir=None,
    show_time_tasks=None,
    allow_horizontal_label_shift=False,
    show_resource_init_timeline=False,
):
    """
    绘制任务执行甘特图及资源剖面图。
    :param result:算法输出结果
    :param resource_list_init:资源初始时间轴(ResourceModel)
    :param resource_list_final:资源最终时间轴(ResourceModel)
    :param output_dir:输出目录
    :param show_time_tasks:需要展示具体执行时间的任务(名称)列表
    :param allow_horizontal_label_shift:是否启用任务名称标签智能避障(标签不止会在任务条的上下方，可能会在上下左右等位置)
    :param show_resource_init_timeline:是否展示资源初始时间轴
    """
    if show_time_tasks is None:
        show_time_tasks = None

    if not result:
        print('没有规划结果可以可视化')
        return

    plt.rcParams['font.sans-serif'] = ['Arial Unicode MS', 'SimHei', 'DejaVu Sans']
    plt.rcParams['axes.unicode_minus'] = False

    tasks = []
    for item in result:
        task_name = item[0]
        start_time = item[-2]
        end_time = item[-1]
        tasks.append({
            'name': task_name,
            'start': start_time,
            'end': end_time,
            'duration': end_time - start_time,
        })

    max_time = max(task['end'] for task in tasks)

    init_resource_map = {
        res.resource_id: res for res in resource_list_init
        if getattr(res, 'quantity_timeline', None)
    }
    final_resources = [
        res for res in resource_list_final
        if getattr(res, 'quantity_timeline', None)
    ]

    all_tasks = []
    for task in tasks:
        task['task_name'] = task['name']
        task['color_key'] = get_task_color_key(task['name'])
        all_tasks.append(task)
    all_tasks.sort(key=lambda x: x['start'])

    occupied_rows = []
    task_row_map = {}
    for task in all_tasks:
        row_idx = _find_task_row(task, occupied_rows)
        if row_idx >= len(occupied_rows):
            occupied_rows.append([])
        occupied_rows[row_idx].append(task)
        task_row_map[id(task)] = row_idx

    num_resources = len(final_resources)
    has_resource_init_panel = show_resource_init_timeline and bool(init_resource_map)
    init_panel_ratio = 0.92
    resource_panel_ratio = 0.68
    task_panel_ratio = max(1.45, 0.24 * max(len(occupied_rows), 1) + 0.75)
    fig_height = max(
        6.5,
        2.8 + len(occupied_rows) * 0.62 + num_resources * 1.25 + (1.2 if has_resource_init_panel else 0.0)
    )

    height_ratios = ([init_panel_ratio] if has_resource_init_panel else []) + [task_panel_ratio] + [resource_panel_ratio] * num_resources
    fig, axes = plt.subplots(
        len(height_ratios),
        1,
        figsize=(18, fig_height),
        gridspec_kw={'height_ratios': height_ratios, 'hspace': 0.52}
    )

    axes = list(np.atleast_1d(axes))
    axis_idx = 0
    ax_resource_init = axes[axis_idx] if has_resource_init_panel else None
    if has_resource_init_panel:
        axis_idx += 1
    ax_task = axes[axis_idx]
    axis_idx += 1
    ax_resources = axes[axis_idx:] if num_resources > 0 else []

    if ax_resource_init is not None:
        panel_rendered = _render_resource_init_timeline(ax_resource_init, resource_list_init, max_time)
        if not panel_rendered:
            ax_resource_init = None

    task_names = [task['name'] for task in tasks]
    color_map = build_fixed_color_map(task_names)

    y_labels = [f'任务行 {i + 1}' for i in range(len(occupied_rows))]
    y_ticks = list(range(len(occupied_rows)))

    label_inside_padding_ratio = 0.9
    task_bar_height = 0.44
    task_row_height = 1.12
    inner_label_fontsize = 7.8
    external_label_fontsize = 6.6

    def estimate_label_need_width(label_text, should_show_time):
        lines = label_text.split('\n')
        max_line_len = max(len(line) for line in lines) if lines else 1
        base_char_width = max_time * (0.0058 if should_show_time else 0.0042)
        min_width = max_time * (0.03 if should_show_time else 0.018)
        return max(max_line_len * base_char_width, min_width)

    def estimate_text_size(label_text, should_show_time):
        lines = label_text.split('\n')
        line_count = max(1, len(lines))
        width = estimate_label_need_width(label_text, should_show_time)
        height = (0.2 * line_count + 0.14) * task_row_height
        return width, height

    def estimate_text_box(label_text, x_center, y_center, should_show_time):
        width, height = estimate_text_size(label_text, should_show_time)
        return {
            'x0': x_center - width / 2,
            'x1': x_center + width / 2,
            'y0': y_center - height / 2,
            'y1': y_center + height / 2,
        }

    tasks_with_external_labels = []
    for i, task in enumerate(all_tasks):
        task_name = task['task_name']
        should_show_time = (show_time_tasks is None) or (task_name in show_time_tasks)
        if should_show_time:
            label_text = f"{task_name}\n[{task['start']:.0f}-{task['end']:.0f}]"
        else:
            label_text = task_name

        inner_need_width = estimate_label_need_width(label_text, should_show_time)
        task_bar_width = max(task['duration'], 1e-6)
        if inner_need_width > task_bar_width * label_inside_padding_ratio:
            tasks_with_external_labels.append(i)

    def boxes_overlap(box_a, box_b, x_gap=max_time * 0.009, y_gap=0.12 * task_row_height):
        return not (
            box_a['x1'] + x_gap < box_b['x0'] or
            box_b['x1'] + x_gap < box_a['x0'] or
            box_a['y1'] + y_gap < box_b['y0'] or
            box_b['y1'] + y_gap < box_a['y0']
        )

    time_margin = max_time * 0.02
    task_plot_y_min = -0.78 * task_row_height
    task_plot_y_max = (len(occupied_rows) - 0.3) * task_row_height if occupied_rows else 0.78 * task_row_height
    task_plot_x_min = -time_margin
    task_plot_x_max = max_time + time_margin

    def build_candidate_layouts(mid_point, bar_center_y, line_top_y, line_bottom_y, allow_horizontal_shift, row_index, task_index):
        if allow_horizontal_shift:
            vertical_offsets = [0.44, 0.68, 0.92]
            horizontal_offsets = [0.0, -max_time * 0.035, max_time * 0.035, -max_time * 0.065, max_time * 0.065]
            candidate_layouts = []

            for v_offset in vertical_offsets:
                upper_y = bar_center_y + v_offset * task_row_height
                lower_y = bar_center_y - v_offset * task_row_height
                for x_offset in horizontal_offsets:
                    candidate_layouts.append((mid_point + x_offset, upper_y, 'top', line_top_y))
                    candidate_layouts.append((mid_point + x_offset, lower_y, 'bottom', line_bottom_y))

            return candidate_layouts

        base_offset = 0.38 * task_row_height
        offset_step = 0.12 * task_row_height
        available_up = max(0.0, task_plot_y_max - bar_center_y)
        available_down = max(0.0, bar_center_y - task_plot_y_min)
        max_vertical_reach = max(available_up, available_down)
        level_count = max(1, int(max_vertical_reach / offset_step) + 4)
        candidate_layouts = []

        if len(occupied_rows) == 1:
            prefer_upper_first = (task_index % 2 == 0)
        elif row_index == 0:
            prefer_upper_first = True
        elif row_index == len(occupied_rows) - 1:
            prefer_upper_first = False
        else:
            prefer_upper_first = (task_index % 2 == 0)

        for level in range(level_count):
            offset = base_offset + level * offset_step
            upper_candidate = (mid_point, bar_center_y + offset, 'top', line_top_y)
            lower_candidate = (mid_point, bar_center_y - offset, 'bottom', line_bottom_y)
            if prefer_upper_first:
                candidate_layouts.extend([upper_candidate, lower_candidate])
            else:
                candidate_layouts.extend([lower_candidate, upper_candidate])

        candidate_layouts.sort(key=lambda item: (abs(item[1] - bar_center_y), item[1] < bar_center_y if prefer_upper_first else item[1] > bar_center_y))
        return candidate_layouts

    def box_within_task_bounds(box):
        return (
            box['x0'] >= task_plot_x_min and
            box['x1'] <= task_plot_x_max and
            box['y0'] >= task_plot_y_min and
            box['y1'] <= task_plot_y_max
        )

    def clamp_box_center(x_center, y_center, label_text, should_show_time):
        width, height = estimate_text_size(label_text, should_show_time)
        half_width = width / 2
        half_height = height / 2
        clamped_x = min(max(x_center, task_plot_x_min + half_width), task_plot_x_max - half_width)
        clamped_y = min(max(y_center, task_plot_y_min + half_height), task_plot_y_max - half_height)
        return clamped_x, clamped_y

    placed_label_boxes = []

    for i, task in enumerate(all_tasks):
        y_pos = task_row_map[id(task)]
        task_name = task['task_name']
        color_key = task['color_key']

        ax_task.barh(
            y_pos * task_row_height,
            task['duration'],
            left=task['start'],
            height=task_bar_height,
            color=color_map[color_key],
            edgecolor='#333333',
            linewidth=0.8,
            alpha=0.85
        )

        bar_center_y = y_pos * task_row_height
        mid_point = task['start'] + task['duration'] / 2
        should_show_time = (show_time_tasks is None) or (task_name in show_time_tasks)
        if should_show_time:
            label_text = f"{task_name}\n[{task['start']:.0f}-{task['end']:.0f}]"
        else:
            label_text = task_name

        if i in tasks_with_external_labels:
            fontsize = external_label_fontsize
            line_top_y = bar_center_y + task_bar_height / 2
            line_bottom_y = bar_center_y - task_bar_height / 2
            candidate_layouts = build_candidate_layouts(
                mid_point,
                bar_center_y,
                line_top_y,
                line_bottom_y,
                allow_horizontal_label_shift,
                y_pos,
                i
            )

            if allow_horizontal_label_shift:
                if y_pos == 0:
                    candidate_layouts.sort(key=lambda item: (item[1] < bar_center_y, abs(item[0] - mid_point), abs(item[1] - bar_center_y)))
                elif y_pos == len(occupied_rows) - 1:
                    candidate_layouts.sort(key=lambda item: (item[1] > bar_center_y, abs(item[0] - mid_point), abs(item[1] - bar_center_y)))
                else:
                    candidate_layouts.sort(key=lambda item: (abs(item[0] - mid_point), abs(item[1] - bar_center_y)))

            selected_layout = None
            selected_box = None
            for candidate_x, candidate_y, va_align, line_end_y in candidate_layouts:
                clamped_x, clamped_y = clamp_box_center(candidate_x, candidate_y, label_text, should_show_time)
                candidate_box = estimate_text_box(label_text, clamped_x, clamped_y, should_show_time)
                if not box_within_task_bounds(candidate_box):
                    continue

                overlap_found = False
                for placed_box in placed_label_boxes:
                    if boxes_overlap(candidate_box, placed_box):
                        overlap_found = True
                        break
                if not overlap_found:
                    selected_layout = (clamped_x, clamped_y, va_align, line_end_y)
                    selected_box = candidate_box
                    break

            if selected_layout is None:
                for candidate_x, candidate_y, va_align, line_end_y in candidate_layouts:
                    clamped_x, clamped_y = clamp_box_center(candidate_x, candidate_y, label_text, should_show_time)
                    candidate_box = estimate_text_box(label_text, clamped_x, clamped_y, should_show_time)
                    if box_within_task_bounds(candidate_box):
                        selected_layout = (clamped_x, clamped_y, va_align, line_end_y)
                        selected_box = candidate_box
                        break

            if selected_layout is None:
                fallback_x, fallback_y = clamp_box_center(mid_point, bar_center_y + 0.44 * task_row_height, label_text, should_show_time)
                selected_layout = (fallback_x, fallback_y, 'top', line_top_y)
                selected_box = estimate_text_box(label_text, fallback_x, fallback_y, should_show_time)

            label_x_pos, label_y_pos, va_align, line_end_y = selected_layout
            placed_label_boxes.append(selected_box)

            ax_task.text(
                label_x_pos,
                label_y_pos,
                label_text,
                ha='center',
                va=va_align,
                fontsize=fontsize,
                fontweight='bold',
                color='#333333',
                bbox=dict(boxstyle='round,pad=0.34', facecolor='white', edgecolor='#666666', linewidth=0.5, alpha=0.92)
            )
            ax_task.plot(
                [mid_point, label_x_pos],
                [bar_center_y, label_y_pos],
                color='#666666',
                linewidth=0.8,
                linestyle='-',
                alpha=0.6
            )
        else:
            ax_task.text(
                mid_point,
                bar_center_y,
                label_text,
                ha='center',
                va='center',
                fontsize=inner_label_fontsize,
                fontweight='bold',
                color='#333333'
            )

    scaled_y_ticks = [tick * task_row_height for tick in y_ticks]
    ax_task.set_yticks(scaled_y_ticks)
    ax_task.set_yticklabels(y_labels, fontsize=9)
    ax_task.set_ylabel('任务', fontsize=10)
    ax_task.set_title('任务执行甘特图', fontsize=11, fontweight='bold', pad=7)
    ax_task.grid(axis='x', alpha=0.3, linestyle='--', linewidth=0.8)

    ax_task.set_xlim(-time_margin, max_time + time_margin)
    if occupied_rows:
        ax_task.set_ylim(task_plot_y_min, task_plot_y_max)

    for resource_idx, res in enumerate(final_resources):
        ax_res = ax_resources[resource_idx]
        resource_id = res.resource_id
        final_timeline = res.quantity_timeline
        init_res = init_resource_map.get(resource_id)
        initial_timeline = init_res.quantity_timeline if init_res else []

        occupied_timeline = build_occupied_timeline(initial_timeline, final_timeline, max_time)
        init_times, init_quantities = build_step_series(initial_timeline, max_time)
        occ_times, occ_quantities = build_step_series(occupied_timeline, max_time)

        line_color = RESOURCE_LINE_COLORS[resource_idx % len(RESOURCE_LINE_COLORS)]

        if init_times and init_quantities:
            ax_res.plot(
                init_times,
                init_quantities,
                color=line_color,
                linewidth=1.15,
                linestyle='-',
                alpha=0.92,
                label='初始可用'
            )

        if occ_times and occ_quantities:
            ax_res.plot(
                occ_times,
                occ_quantities,
                color=line_color,
                linewidth=1.0,
                linestyle=(0, (2.2, 1.4)),
                alpha=0.95,
                label='资源占用'
            )
            ax_res.fill_between(
                occ_times,
                occ_quantities,
                step='pre',
                alpha=0.14,
                color=line_color
            )

        max_initial = max((q for q, _ in initial_timeline), default=0)
        max_occupied = max((q for q, _ in occupied_timeline), default=0)
        max_capacity = max(max_initial, max_occupied, 1)
        y_ticks_res, y_upper_bound = build_resource_y_axis(max_capacity, initial_timeline, occupied_timeline)

        ax_res.set_xlim(-time_margin, max_time + time_margin)
        ax_res.set_ylabel(resource_id, fontsize=10, rotation=0, ha='right', va='center')
        ax_res.grid(axis='x', alpha=0.3, linestyle='--', linewidth=0.8)
        ax_res.grid(axis='y', alpha=0.2, linestyle=':', linewidth=0.5)

        y_margin = max(y_upper_bound * 0.08, y_ticks_res[1] * 0.25 if len(y_ticks_res) > 1 else 0.25)
        ax_res.set_ylim(-y_margin, y_upper_bound + y_margin)
        ax_res.set_yticks(y_ticks_res)
        ax_res.set_yticklabels([str(int(y)) for y in y_ticks_res])
        ax_res.legend(loc='upper right', fontsize=8, framealpha=0.9)

    if len(ax_resources) > 0:
        ax_resources[-1].set_xlabel('时间', fontsize=10)
    else:
        ax_task.set_xlabel('时间', fontsize=10)

    plt.tight_layout()

    current_datetime_str = datetime.datetime.now().strftime('%m%d_%H_%M_%S')
    filename = f'gantt_chart_{current_datetime_str}.png'
    if output_dir:
        filename = os.path.join(output_dir, filename)

    plt.savefig(filename, dpi=300, bbox_inches='tight')
    plt.show()

