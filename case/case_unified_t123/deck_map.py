"""甲板编辑器地图（deck-map）读取与归一化。

地图是资源定义的来源；本模块只做：

    map JSON -> 归一化 DeckScene

不直接修改规划器状态。scenario.py 再根据 DeckScene 构造 state。
"""

from __future__ import annotations

import glob
import json
import os
import re

CASE_DIR = os.path.dirname(os.path.abspath(__file__))


def default_map_path(case_dir=None):
    """优先取 case 目录下最新的 *.map*.json。"""
    base = case_dir or CASE_DIR
    paths = glob.glob(os.path.join(base, 'map', '*.map*.json'))
    if not paths:
        paths = glob.glob(os.path.join(base, '*.map*.json'))
    if not paths:
        raise FileNotFoundError('未找到甲板地图 JSON: %s/map/*.map*.json' % base)
    return max(paths, key=os.path.getmtime)


class DeckMapError(ValueError):
    pass


def load_deck_map(path=None):
    path = path or default_map_path()
    with open(path, encoding='utf-8') as f:
        raw = json.load(f)
    if raw.get('format') != 'deck-map':
        raise DeckMapError('不是 deck-map 格式: %s' % path)
    data = raw.get('map') or {}
    if data.get('version') != 3:
        raise DeckMapError('不支持的 map version: %r' % data.get('version'))
    scene = normalize_map(data)
    scene['meta']['path'] = os.path.abspath(path)
    return scene


def _tag_names(e, tag_names):
    return [tag_names.get(t, '') for t in e.get('tags', ())]


def _attr_pairs(e):
    out = []
    for item in e.get('__attributeTags') or ():
        path = item.get('path')
        value = item.get('value')
        if path:
            out.append((path, value))
    return out


def _values(e, tag_names, prefix):
    """收集 tag/attribute 中以 prefix 开头或等于 prefix 的值。"""
    out = []
    for name in _tag_names(e, tag_names):
        if name == prefix:
            out.append(None)
        elif name.startswith(prefix + ':'):
            out.append(name.split(':', 1)[1])
    for path, value in _attr_pairs(e):
        if path == prefix:
            out.append(value)
    return out


def _first_value(e, tag_names, prefix, default=None):
    values = [v for v in _values(e, tag_names, prefix) if v is not None]
    return values[0] if values else default


def _resource_type(e, tag_names):
    for name in _tag_names(e, tag_names):
        if name.startswith('资源类型/'):
            return name.split('/', 1)[1]
    return None


def _sem(e, tag_names):
    names = set(_tag_names(e, tag_names))
    if '一站式保障' in names:
        return 'one_stop'
    if '临时停机位' in names:
        return 'temp'
    if '清障侧位' in names:
        return 'sideline'
    return None


def _capacity(e, tag_names):
    value = _first_value(e, tag_names, '容量')
    if value is None:
        for path, val in _attr_pairs(e):
            if path == '容量':
                value = val
                break
    try:
        return int(float(value)) if value is not None else 1
    except (TypeError, ValueError):
        return 1


def _services(e, tag_names):
    out = []
    mapping = {
        '能力/加油': 'fuel',
        '能力/挂载': 'load',
        '能力/充电/270V': 'power_270',
        '能力/充电/115V': 'power_115',
        '能力/惯导': 'align',
        '能力/停放': 'park',
        '能力/接收飞机': 'receive',
        '能力/入库': 'hangar',
    }
    for name in _tag_names(e, tag_names):
        if name in mapping:
            out.append(mapping[name])
    return tuple(out)


def _type_compatible(e, tag_names):
    names = set(_tag_names(e, tag_names))
    if '适配类型/小' in names and '适配类型/大' in names:
        return ('A', 'B')
    if '适配类型/小' in names:
        return ('B',)
    if '适配类型/大' in names:
        return ('A',)
    return ('A', 'B')


def _x_y_heading(e):
    x = e.get('x')
    y = e.get('y')
    heading = e.get('heading')
    vertices = e.get('vertices')
    if (x is None or y is None) and vertices:
        x = sum(v.get('x', 0) for v in vertices) / float(len(vertices))
        y = sum(v.get('y', 0) for v in vertices) / float(len(vertices))
    return x, y, heading, tuple(vertices or ())


def _points_in(e, tag_names, prefix):
    return [v for v in _values(e, tag_names, prefix) if v is not None]


def _canonical_id(e, typ):
    name = e.get('name') or ''
    raw_id = e.get('id')
    if typ == '油口':
        m = re.fullmatch(r'油口(\d+)', name)
        return 'oil-%s' % m.group(1) if m else raw_id
    if typ == '充电口':
        m = re.fullmatch(r'充电口(\d+)', name)
        return 'chg-%s' % m.group(1) if m else raw_id
    if typ == '起飞准备位':
        return name or raw_id
    if typ == '起飞区域':
        return name or raw_id
    if typ == '升降梯':
        return name or raw_id
    if typ == '降落区':
        # 保留当前领域里的 LAND_1 别名，同时记录地图名称。
        return 'LAND_1'
    return name or raw_id


def _preference_cycle(e, tag_names):
    """读取 偏好序列/N:值，按 N 排序。"""
    items = []
    for name in _tag_names(e, tag_names):
        m = re.fullmatch(r'偏好序列/(\d+):(.+)', name)
        if m:
            items.append((int(m.group(1)), m.group(2)))
    for path, value in _attr_pairs(e):
        m = re.fullmatch(r'偏好序列/(\d+)', path or '')
        if m and value:
            items.append((int(m.group(1)), value))
    items.sort()
    return tuple(value for _, value in items)


def normalize_map(data):
    tag_names = {t['id']: t.get('name', '') for t in data.get('tags', ())}
    scene = {
        'meta': {
            'map_name': data.get('mapName'),
            'map_version': data.get('version'),
            'coordinate_space': data.get('coordinateSpace') or {},
            'format': 'deck-map',
        },
        'slots': {},
        'prep': {},
        'catapults': {},
        'elevators': {},
        'landing': {},
        'fuel_ports': {},
        'charge_ports': {},
        'helipads': {},
        'virtual': {},
        'layout': {},
    }

    # 区域堆叠节点的 id -> name，用于把“依赖:stack-xxx”解析成机位名。
    stack_index = {}
    for area in data.get('areas', ()):
        for node in (area.get('stack') or {}).get('nodes', ()):
            name = node.get('name') or node.get('id')
            stack_index['stack-%s-%s' % (area.get('id'), node.get('id'))] = name
            stack_index['stack-%s-%s' % (area.get('id'), name)] = name

    entries = []
    for point in data.get('points', ()):
        entries.append((point, None, 'point'))
    for area in data.get('areas', ()):
        entries.append((area, None, 'area'))
        for node in (area.get('stack') or {}).get('nodes', ()):
            entries.append((node, area, 'node'))

    for entity, parent, kind in entries:
        name = entity.get('name') or entity.get('id') or ''
        parent_group = (parent or {}).get('group')
        typ = _resource_type(entity, tag_names)
        if kind == 'node' and parent_group == 'grp-lift':
            continue

        x, y, heading, vertices = _x_y_heading(entity)
        base = {
            'id': None,
            'name': name,
            'map_id': entity.get('id'),
            'x': x,
            'y': y,
            'heading': heading,
            'vertices': vertices,
            'capacity': _capacity(entity, tag_names),
            'services': _services(entity, tag_names),
            'tags': tuple(_tag_names(entity, tag_names)),
            'attrs': tuple(_attr_pairs(entity)),
            'parent': (parent or {}).get('name'),
        }

        # 点：起飞准备位 / 直升机位 / 油口 / 充电口 / 虚拟资源
        if kind == 'point':
            if typ == '起飞准备位':
                ent = dict(base, id=name, role='prep')
                scene['prep'][name] = ent
                scene['layout'][name] = ent
            elif typ == '直升机位':
                ent = dict(base, id=name, role='helipad')
                scene['helipads'][name] = ent
                scene['layout'][name] = ent
            elif typ == '油口':
                pid = _canonical_id(entity, typ)
                ent = dict(base, id=pid, role='fuel_port',
                           covered_slots=tuple(_points_in(entity, tag_names, '覆盖位置')))
                scene['fuel_ports'][pid] = ent
                scene['layout'][pid] = ent
            elif typ == '充电口':
                pid = _canonical_id(entity, typ)
                cable_270 = _first_value(entity, tag_names, '规格/270V/电缆数', 0)
                cable_115 = _first_value(entity, tag_names, '规格/115V/电缆数', 0)
                cost_115 = _first_value(entity, tag_names, '折算/115V', 2)
                covered = tuple(_points_in(entity, tag_names, '覆盖位置'))
                children = {}
                for voltage, count in (('270V', cable_270), ('115V', cable_115)):
                    try:
                        count = int(float(count))
                    except (TypeError, ValueError):
                        count = 0
                    if count <= 0:
                        continue
                    child_id = '%s_%s' % (pid, '270' if voltage == '270V' else '115')
                    children[child_id] = {
                        'id': child_id,
                        'physical_port': pid,
                        'power_kind': voltage,
                        'cable_count': count,
                        'covered_slots': covered,
                        'quota_cost': float(cost_115) if voltage == '115V' else 1.0,
                    }
                ent = dict(base, id=pid, role='charge_port',
                           covered_slots=covered, children=children,
                           quota_enabled=bool(_values(entity, tag_names, '额度校验启用')))
                scene['charge_ports'][pid] = ent
                scene['layout'][pid] = ent
            elif typ == '机库':
                scene['virtual']['hangar'] = dict(base, id='HANGAR', role='hangar')
            elif typ == '牵引车':
                key = 'TUG_BAR' if '有杆牵引车' == name else 'TUG_BARLESS'
                scene['virtual'][key] = dict(base, id=key, role='tug')
            continue

        # 区域：起飞区域 / 升降梯 / 降落区 / 容器
        if kind == 'area':
            if typ == '起飞区域':
                cid = _canonical_id(entity, typ)
                interference = []
                for p in ('干涉位置',):
                    interference.extend(_points_in(entity, tag_names, p))
                zone = (_first_value(entity, tag_names, '区域')
                        or _first_value(entity, tag_names, '发车位区域')
                        or ('Z2' if cid == 'C3' else 'Z1'))
                ent = dict(base, id=cid, role='catapult',
                           interference=tuple(interference),
                           cooldown=_first_value(entity, tag_names, '冷却时长'),
                           separation=_first_value(entity, tag_names, '相互间隔'),
                           zone=zone,
                           preference_cycle=_preference_cycle(entity, tag_names),
                           preference_enabled=bool(_values(entity, tag_names, '偏好启用')))
                scene['catapults'][cid] = ent
                scene['layout'][cid] = ent
            elif typ == '升降梯':
                eid = _canonical_id(entity, typ)
                ent = dict(base, id=eid, role='elevator')
                scene['elevators'][eid] = ent
                scene['layout'][eid] = ent
            elif typ == '降落区':
                lid = _canonical_id(entity, typ)
                interference = _points_in(entity, tag_names, '干涉位置')
                ent = dict(base, id=lid, role='landing',
                           interference=tuple(interference),
                           duration=_first_value(entity, tag_names, '占用时长', 60),
                           interval=_first_value(entity, tag_names, '使用间隔', 0))
                scene['landing'][lid] = ent
                scene['layout'][lid] = ent
            continue

        # 节点：机位 / 临时位 / C1 内部机位
        if kind == 'node':
            if typ == '机位' or _sem(entity, tag_names) in ('one_stop', 'temp', 'sideline') \
                    or re.fullmatch(r'P[123]-\d+', name):
                sid = name
                sem = _sem(entity, tag_names)
                ent = dict(
                    base,
                    id=sid,
                    role='support',
                    one_stop=(sem == 'one_stop'),
                    temp=(sem == 'temp'),
                    sideline=(sem == 'sideline'),
                    type_compatible=_type_compatible(entity, tag_names),
                    fuel_ports=(),
                    charge_piles=(),
                    raw_dependencies=tuple(
                        _values(entity, tag_names, '依赖')
                        + _values(entity, tag_names, '出依赖')
                    ),
                )
                scene['slots'][sid] = ent
                scene['layout'][sid] = ent

    # 覆盖关系：由油口/充电口反填到机位
    for sid, slot in scene['slots'].items():
        fuel = []
        piles = []
        for pid, port in scene['fuel_ports'].items():
            if sid in port['covered_slots']:
                fuel.append(pid)
        for pid, port in scene['charge_ports'].items():
            if sid in port['covered_slots']:
                piles.extend(port['children'].keys())
        slot['fuel_ports'] = tuple(fuel)
        slot['charge_piles'] = tuple(sorted(piles))

    # 解析机位依赖：stack-xxx -> 机位名；区域依赖忽略。
    slot_ids = set(scene['slots'])
    for sid, slot in scene['slots'].items():
        deps = []
        for dep in slot.pop('raw_dependencies', ()):
            resolved = stack_index.get(dep, dep)
            if resolved in slot_ids and resolved != sid:
                deps.append(resolved)
        slot['dependencies'] = tuple(sorted(set(deps)))

    scene['temp_slot_ids'] = tuple(
        sid for sid, s in scene['slots'].items() if s['temp']
    )
    scene['one_stop_slot_ids'] = tuple(
        sid for sid, s in scene['slots'].items() if s['one_stop']
    )
    # 清障位：不单独标注，先给出“所有非临时机位”的集合；
    # 具体候选在 domain 中再按占用/依赖过滤。
    scene['clearing_slot_ids'] = tuple(
        sid for sid, s in scene['slots'].items() if not s['temp']
    )
    scene['slot_ids'] = tuple(scene['slots'])
    return scene


def _ent_values(ent, prefix):
    """从归一化实体的 tags/attrs 中收集规则值。"""
    out = []
    for name in ent.get('tags') or ():
        if name == prefix:
            out.append(None)
        elif name.startswith(prefix + ':'):
            out.append(name.split(':', 1)[1])
    for path, value in ent.get('attrs') or ():
        if path == prefix:
            out.append(value)
    return [v for v in out if v is not None]


def _float(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def rules_from_scene(scene):
    """把 DeckScene 转成 resource_rules 需要的六组规则。"""
    # 1. 工位依赖
    zones = {}
    for sid, slot in scene['slots'].items():
        zone_id = sid.split('-', 1)[0]
        zone = zones.setdefault(zone_id, {
            'exit_dependencies': {},
            'entry_dependencies': {},
            'mutex_pairs': [],
            'exit_order_groups': {},
            'wing_neighbors': [],
        })
        exit_deps = sorted(set(
            _ent_values(slot, '出依赖') + list(slot.get('dependencies') or ())
        ))
        entry_deps = sorted(set(_ent_values(slot, '进依赖')))
        if exit_deps:
            zone['exit_dependencies'][sid] = exit_deps
        if entry_deps:
            zone['entry_dependencies'][sid] = entry_deps
        for partner in sorted(set(_ent_values(slot, '互斥位置'))):
            pair = sorted([sid, partner])
            if pair not in zone['mutex_pairs']:
                zone['mutex_pairs'].append(pair)
        for neighbor in sorted(set(_ent_values(slot, '展翼邻接'))):
            pair = sorted([sid, neighbor])
            if pair not in zone['wing_neighbors']:
                zone['wing_neighbors'].append(pair)
        for group in _ent_values(slot, '离开顺序组'):
            zone['exit_order_groups'].setdefault(str(group), []).append(sid)

    for zone in zones.values():
        zone['exit_order_groups'] = [
            slots for _, slots in sorted(zone['exit_order_groups'].items())
        ]

    # 2. 起飞位
    catapults = {}
    preference_enabled = True
    for cid, item in scene['catapults'].items():
        catapults[cid] = {
            'zone': item.get('zone') or ('Z2' if cid == 'C3' else 'Z1'),
            'cooldown_s': _float(item.get('cooldown'), 0),
            'separation_s': _float(item.get('separation'), 0),
            'interference_slots': list(item.get('interference') or ()),
            'preference_cycle': list(item.get('preference_cycle') or ()),
        }
        if item.get('preference_enabled') is False:
            preference_enabled = False

    # 3. 降落区
    landing_areas = {}
    for lid, item in scene['landing'].items():
        landing_areas[lid] = {
            'usage_interval_s': _float(item.get('interval'), 0),
            'interference_slots': list(item.get('interference') or ()),
            'occupancy_duration_s': _float(item.get('duration'), 60),
        }

    # 4. 充电组
    physical_ports = {
        pid: list(item['children'].keys())
        for pid, item in scene['charge_ports'].items()
        if item['children']
    }

    # 5. 升降梯
    elevators = list(scene['elevators'].values())
    elevator_capacity = max([e.get('capacity', 1) for e in elevators] or [1])
    elevator_duration = 600
    if elevators:
        # 地图 E1/E2 的转运时长在 tag/attrs 中；没有时用 600。
        elevator_duration = int(_float(
            _ent_values(elevators[0], '转运时长')[0]
            if _ent_values(elevators[0], '转运时长') else 600
        ))

    return {
        'slot_dependencies.json': {
            'schema_version': 1,
            'rule_set': 'slot_dependencies',
            'zones': zones,
            'defaults': {},
        },
        'catapult.json': {
            'schema_version': 1,
            'rule_set': 'catapult',
            'preference_enabled': preference_enabled,
            'defaults': {
                'cooldown_s': 0,
                'separation_s': 0,
                'interference_slots': [],
            },
            'items': catapults,
        },
        'transfer_slot.json': {
            'schema_version': 1,
            'rule_set': 'transfer_slot',
            'interference_is_mutual': True,
            'items': {},
            'defaults': {'compatible_types': ['small', 'large'], 'interference_slots': []},
        },
        'landing_area.json': {
            'schema_version': 1,
            'rule_set': 'landing_area',
            'items': landing_areas,
            'defaults': {'usage_interval_s': 0, 'interference_slots': [], 'occupancy_duration_s': 60},
        },
        'wing_spread.json': {
            'schema_version': 1,
            'rule_set': 'wing_spread',
            'neighbors_pending': True,
            'prefer_in_place': True,
            'table': [],
            'defaults': {'allowed_types': ['A', 'B']},
        },
        'service_resource.json': {
            'schema_version': 1,
            'rule_set': 'service_resource',
            'charge_group': {
                'enabled': True,
                'voltage_ratio': {'115V': 1, '270V': 2},
                'physical_ports': physical_ports,
            },
            'elevator': {
                'capacity': elevator_capacity,
                'transfer_duration_s': elevator_duration,
                'can_receive_unit': True,
            },
            'defaults': {},
        },
    }
