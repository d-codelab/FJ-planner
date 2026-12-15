"""统一 case 规划结果简令生成工具。

独立于规划器：只消费 ``TIR_Pyhop.plan()`` 返回的动作元组
``(TaskName, *Parameters, start, end)`` 和鸭子类型的资源对象
（``resource_id`` / ``resource_kind`` / ``quantity_timeline``），
不 import ``htn_planner`` / ``process_module``。

简令结构参考 ``case/case_unified_t123/简令大致格式.md``：

- 一、保障任务：按飞机分组，取 ``Takeoff`` / ``Land``（没有则按转场驻舰），
  相对时间 + 基准时刻换算成 ``HH:MM``；
- 二、保障节点：逐条动作翻译成 ``HH:MM xx飞机 做xx任务``；
- 三、保障班组 / 五、细节（固定） / 六、保障要求：业务固定文本，原样输出；
- 四、保障要素：按资源前缀归类实际使用过的资源。

用法（在 ``pfile.py`` 中）::

    from utils.briefing_generate_unified import generate_briefing

    generate_briefing(
        result,
        resource_list_init,          # 规划前的名义容量快照（deepcopy）
        TIR_Pyhop.FINAL_STATE.Resource_List,
        os.path.dirname(os.path.abspath(__file__)),
        task_type='T3',
        base_time='06:00',
    )
"""

import datetime
import math
import os
import re
from dataclasses import dataclass

# 相对时间 0 对应的业务基准时刻。可被 generate_briefing(base_time=...) 覆盖。
DEFAULT_BASE_TIME = '06:00'

# 算子 -> 保障节点动词。SetPower 按 on/off 单独处理。
NODE_VERBS = {
    'Takeoff': '开飞',
    'Land': '降落',
    'Refuel': '加油',
    'Arm': '挂弹',
    'AlignINS': '对准惯导',
    'SpreadWings': '展翼',
    'SelfTransfer': '自行转移',
    'TowTransfer': '牵引转移',
    'EnterHangar': '入库',
}

SETPOWER_VERBS = {'on': '供电', 'off': '断电'}

# 二、保障节点里可选的过滤项，例如 {'SetPower:off'} 可去掉断电节点。
SKIP_NODE_KEYS = set()

# 三 / 五 / 六 固定内容直接原样输出。按需修改这里即可。
DEFAULT_FIXED_SECTIONS = {
    '三、保障班组': '1个起飞班组、1个回收班组、9个舰面班组、11个转运小组',
    '五、细节（固定）': '',
    '六、保障要求': '',
}

# 保障要素的归类顺序（固定顺序，未匹配的按资源种类/名称追加）。
CATEGORY_ORDER = (
    '油料', '电源', '牵引车', '弹射器', '升降通道',
    '回收区', '缓冲库', '工位', '转场位',
)

EPS = 1e-9


@dataclass(frozen=True)
class _Action:
    operator: str
    aircraft: str
    params: tuple
    start: float
    end: float


# ==================== 基础工具 ====================

def _natural_key(text):
    parts = re.split(r'(\d+)', text)
    return tuple(
        (0, int(part)) if part.isdigit() else (1, part.lower())
        for part in parts
        if part != ''
    )


def _parse_actions(result):
    """动作元组约定：(动作名, 飞机编号, *参数, 开始, 结束)。"""
    return [
        _Action(
            operator=item[0],
            aircraft=item[1],
            params=tuple(item[1:-2]),
            start=item[-2],
            end=item[-1],
        )
        for item in result
    ]


def _group_by_aircraft(actions):
    grouped = {}
    for action in actions:
        grouped.setdefault(action.aircraft, []).append(action)
    for items in grouped.values():
        items.sort(key=lambda a: (a.start, a.end))
    return sorted(grouped, key=_natural_key), grouped


# ==================== 时间换算 ====================

def _parse_base_time(value):
    """pfile 约定传入 'HH:MM'，转成当天秒数。"""
    hours, minutes = value.split(':')
    return int(hours) * 3600 + int(minutes) * 60


def _format_clock(relative_seconds, base_seconds):
    """absolute_sec = base_time_seconds + relative_sec，截到分钟并输出 HH:MM。"""
    total_minutes = int((base_seconds + relative_seconds) // 60)
    hours = (total_minutes // 60) % 24
    minutes = total_minutes % 60
    return '%02d:%02d' % (hours, minutes)


# ==================== 资源时间轴 ====================

def _clamp_timeline(timeline, horizon):
    points = sorted(
        (
            (float(quantity),
             horizon if math.isinf(moment) else min(max(float(moment), 0.0), horizon))
            for quantity, moment in timeline
        ),
        key=lambda item: item[1],
    )
    merged = []
    for quantity, moment in points:
        if merged and abs(moment - merged[-1][1]) < EPS:
            if moment >= horizon - EPS:
                # inf 截断后与已有断点重合：后一段长度为 0，保留先到的点。
                continue
            merged[-1] = (quantity, moment)
        else:
            merged.append((quantity, moment))
    return merged


def _quantity_at_time(timeline, moment):
    for i in range(len(timeline) - 1):
        t_curr = timeline[i][1]
        q_next, t_next = timeline[i + 1]
        if t_curr <= moment < t_next:
            return q_next
    return timeline[-1][0]


def _has_usage(initial_timeline, final_timeline, horizon):
    initial = _clamp_timeline(initial_timeline, horizon)
    final = _clamp_timeline(final_timeline, horizon)

    times = {0.0, horizon}
    for _, moment in list(initial) + list(final):
        times.add(moment)
    boundary = sorted(times)

    for start in boundary[:-1]:
        initial_q = _quantity_at_time(initial, start)
        final_q = _quantity_at_time(final, start)
        if initial_q - final_q > EPS:
            return True
    return False


def _used_resources(resource_list_init, resource_list_final, horizon):
    initial_map = {resource.resource_id: resource for resource in resource_list_init}
    return {
        resource.resource_id: resource
        for resource in resource_list_final
        if _has_usage(
            initial_map[resource.resource_id].quantity_timeline,
            resource.quantity_timeline,
            horizon,
        )
    }


def _classify_resource(resource_id, resource_kind):
    if resource_id.startswith('OIL_'):
        return '油料'
    if resource_id.startswith('CHG_'):
        return '电源'
    if resource_id.startswith('TUG_'):
        return '牵引车'
    if resource_id.startswith('LAND_'):
        return '回收区'
    if resource_id.startswith('ELEV_'):
        return '升降通道'
    if resource_id.startswith('HANGAR'):
        return '缓冲库'
    if re.fullmatch(r'C\d+', resource_id):
        return '弹射器'
    if re.fullmatch(r'H\d+', resource_id):
        return '转场位'
    if re.fullmatch(r'P[123]-\d+', resource_id):
        return '工位'
    return resource_kind or '其他'


def _element_text(used_resources):
    categories = []
    for rid in sorted(used_resources, key=_natural_key):
        category = _classify_resource(rid, used_resources[rid].resource_kind)
        if category not in categories:
            categories.append(category)

    ordered = [c for c in CATEGORY_ORDER if c in categories]
    ordered.extend(
        sorted(
            (c for c in categories if c not in CATEGORY_ORDER),
            key=_natural_key,
        )
    )
    return '、'.join(ordered) + '等' if ordered else '无'


# ==================== 简令各段 ====================

def _task_lines(aircraft_order, grouped, base_seconds):
    lines = []
    for index, aircraft in enumerate(aircraft_order, start=1):
        actions = grouped[aircraft]
        takeoffs = [a for a in actions if a.operator == 'Takeoff']
        lands = [a for a in actions if a.operator == 'Land']

        if takeoffs and lands:
            takeoff = takeoffs[0]
            land = lands[0]
            sorties = len(takeoffs)
            line = (
                '%s飞机 1批%d架次起飞 时间%s-%s，降落 时间%s-%s'
                % (
                    aircraft, sorties,
                    _format_clock(takeoff.start, base_seconds),
                    _format_clock(takeoff.end, base_seconds),
                    _format_clock(land.start, base_seconds),
                    _format_clock(land.end, base_seconds),
                )
            )
        elif takeoffs:
            takeoff = takeoffs[0]
            sorties = len(takeoffs)
            line = (
                '%s飞机 1批%d架次起飞 时间%s-%s'
                % (
                    aircraft, sorties,
                    _format_clock(takeoff.start, base_seconds),
                    _format_clock(takeoff.end, base_seconds),
                )
            )
        else:
            # T1/T2 没有起飞/降落：按“转场驻舰”给出该机全部动作的时间跨度。
            start = min(a.start for a in actions)
            end = max(a.end for a in actions)
            line = (
                '%s飞机 1批1架次转场驻舰 时间%s-%s'
                % (
                    aircraft,
                    _format_clock(start, base_seconds),
                    _format_clock(end, base_seconds),
                )
            )
        lines.append('%d.%s' % (index, line))
    return lines


def _node_lines(actions, base_seconds):
    rows = []
    for action in actions:
        if action.operator == 'SetPower':
            mode = action.params[1]
            verb = SETPOWER_VERBS[mode]
            key = 'SetPower:%s' % mode
        else:
            verb = NODE_VERBS.get(action.operator, action.operator)
            key = action.operator
        if key in SKIP_NODE_KEYS:
            continue
        rows.append((
            action.start,
            _natural_key(action.aircraft),
            action.aircraft,
            verb,
        ))

    rows.sort(key=lambda item: (item[0], item[1], item[3]))
    return [
        '%s %s飞机 %s' % (_format_clock(start, base_seconds), aircraft, verb)
        for start, _, aircraft, verb in rows
    ]


# ==================== 入口 ====================

def build_briefing(
    result,
    resource_list_init,
    resource_list_final,
    base_time=DEFAULT_BASE_TIME,
):
    """返回完整简令文本（不写文件）。"""
    actions = _parse_actions(result)
    if not actions:
        raise ValueError('没有可用的规划结果，无法生成简令')

    base_seconds = _parse_base_time(base_time)
    horizon = max(action.end for action in actions)

    aircraft_order, grouped = _group_by_aircraft(actions)

    used_resources = _used_resources(
        resource_list_init, resource_list_final, horizon,
    )

    lines = ['一、保障任务', '']
    lines.extend(_task_lines(aircraft_order, grouped, base_seconds))
    lines.extend(['', '二、保障节点', ''])
    lines.extend(_node_lines(actions, base_seconds))

    for heading in ('三、保障班组', '四、保障要素', '五、细节（固定）', '六、保障要求'):
        lines.extend(['', heading, ''])
        if heading == '四、保障要素':
            lines.append(_element_text(used_resources))
        else:
            lines.append(DEFAULT_FIXED_SECTIONS[heading])

    return '\n'.join(lines) + '\n'


def generate_briefing(
    result,
    resource_list_init,
    resource_list_final,
    output_dir=None,
    output_name=None,
    task_type=None,
    base_time=DEFAULT_BASE_TIME,
    write_file=True,
):
    """生成简令文本并可选写入 UTF-8 文件。

    :returns: 写文件时返回路径；``write_file=False`` 时返回文本。
    """
    text = build_briefing(
        result,
        resource_list_init,
        resource_list_final,
        base_time=base_time,
    )
    if not write_file:
        return text

    directory = output_dir or os.getcwd()
    os.makedirs(directory, exist_ok=True)
    if output_name:
        filename = output_name
    else:
        stamp = datetime.datetime.now().strftime('%m%d_%H_%M_%S')
        prefix = 'briefing_%s' % task_type if task_type else 'briefing'
        filename = '%s_%s.txt' % (prefix, stamp)
    path = os.path.join(directory, filename)
    with open(path, 'w', encoding='utf-8') as handle:
        handle.write(text)
    return path
