"""规则加载：从 rules/ 目录读取各规则 JSON，合并成一个只读对象。

规则分成多个文件，按类别各管一类，外部单独修改某个 JSON 即可生效，
不需要改代码。加载时做结构校验，出错时报出文件名和字段位置。

用法：

    from resource_rules import load_rules
    rules = load_rules()                 # 读 rules/ 下全部文件
    rules.exit_deps('P1-5')              # -> ('P1-6', 'P1-7')
    rules.catapult('C1')['cooldown_s']   # -> 40
"""

from __future__ import annotations

import json
import os
from typing import Any

import deck_map


DEFAULT_RULE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'rules')

# 每个文件名对应一个 rule_set，加载时用来交叉校验
EXPECTED_RULE_SETS = {
    'slot_dependencies.json': 'slot_dependencies',
    'catapult.json': 'catapult',
    'transfer_slot.json': 'transfer_slot',
    'landing_area.json': 'landing_area',
    'wing_spread.json': 'wing_spread',
    'service_resource.json': 'service_resource',
}


class RuleError(ValueError):
    """规则文件内容不合法。"""


def _read_json(path):
    if not os.path.isfile(path):
        raise RuleError('规则文件不存在：%s' % path)
    with open(path, encoding='utf-8') as handle:
        try:
            return json.load(handle)
        except json.JSONDecodeError as exc:
            raise RuleError('规则文件 %s 不是合法 JSON：%s' % (os.path.basename(path), exc))


def _require(cond, message):
    if not cond:
        raise RuleError(message)


class ResourceRules:
    """规则集合。属性访问全部返回只读结构，修改请改 JSON 文件后重新加载。"""

    def __init__(self, raw):
        self._raw = raw
        self._by_set = {}
        for name, data in raw.items():
            rule_set = data.get('rule_set')
            _require(rule_set == EXPECTED_RULE_SETS[name],
                     '%s 的 rule_set 应为 %r，实际为 %r'
                     % (name, EXPECTED_RULE_SETS[name], rule_set))
            _require(data.get('schema_version') == 1,
                     '%s 的 schema_version 应为 1' % name)
            self._by_set[rule_set] = data

        self._slot_deps = self._build_slot_deps()
        self._wing = self._by_set['wing_spread']
        self._catapult = self._by_set['catapult']
        self._transfer = self._by_set['transfer_slot']
        self._landing = self._by_set['landing_area']
        self._service = self._by_set['service_resource']
        self._charge_group = self._build_charge_group()

    # ------------------------------------------------------------------
    # 加载与校验
    # ------------------------------------------------------------------

    def _build_slot_deps(self):
        data = self._by_set['slot_dependencies']
        zones = data.get('zones') or {}
        exit_deps = {}
        entry_deps = {}
        mutex_pairs = []
        exit_groups = []
        wing_neighbors = {}

        for zone_id, zone in zones.items():
            for slot_id, deps in (zone.get('exit_dependencies') or {}).items():
                _require(isinstance(deps, list),
                         '出依赖 %s 必须是数组' % slot_id)
                exit_deps[slot_id] = tuple(deps)
            for slot_id, deps in (zone.get('entry_dependencies') or {}).items():
                _require(isinstance(deps, list),
                         '进依赖 %s 必须是数组' % slot_id)
                entry_deps[slot_id] = tuple(deps)
            for pair in zone.get('mutex_pairs') or []:
                _require(isinstance(pair, list) and len(pair) == 2,
                         '%s 的 mutex_pairs 每项必须是两元素数组' % zone_id)
                mutex_pairs.append(tuple(pair))
            for group in zone.get('exit_order_groups') or []:
                exit_groups.append(tuple(group))
            for pair in zone.get('wing_neighbors') or []:
                _require(isinstance(pair, list) and len(pair) == 2,
                         '%s 的 wing_neighbors 每项必须是两元素数组' % zone_id)
                left, right = pair
                wing_neighbors.setdefault(left, set()).add(right)
                wing_neighbors.setdefault(right, set()).add(left)

        # 检查依赖引用的工位确实存在，避免写错名字后静默失效
        known = set(exit_deps) | set(entry_deps)
        for slot_id, deps in list(exit_deps.items()) + list(entry_deps.items()):
            for dep in deps:
                _require(dep in known or dep.startswith(('P1-', 'P2-', 'P3-')),
                         '%s 依赖了未知工位 %s' % (slot_id, dep))

        return {
            'exit': exit_deps,
            'entry': entry_deps,
            'mutex': tuple(mutex_pairs),
            'exit_groups': tuple(exit_groups),
            'wing_neighbors': {k: tuple(sorted(v)) for k, v in wing_neighbors.items()},
        }

    # ------------------------------------------------------------------
    # 工位依赖
    # ------------------------------------------------------------------

    def exit_deps(self, slot_id):
        """离开该工位前必须空闲的工位。"""
        return self._slot_deps['exit'].get(slot_id, ())

    def entry_deps(self, slot_id):
        """进入该工位前必须已被占用的工位。"""
        return self._slot_deps['entry'].get(slot_id, ())

    def mutex_partners(self, slot_id):
        """与该工位互斥的工位。"""
        out = []
        for left, right in self._slot_deps['mutex']:
            if slot_id == left:
                out.append(right)
            elif slot_id == right:
                out.append(left)
        return tuple(out)

    def wing_neighbors(self, slot_id):
        """展翼判定用的邻位。"""
        return self._slot_deps['wing_neighbors'].get(slot_id, ())

    # ------------------------------------------------------------------
    # 发车位
    # ------------------------------------------------------------------

    def catapult(self, catapult_id):
        data = dict(self._catapult.get('defaults') or {})
        data.update((self._catapult.get('items') or {}).get(catapult_id) or {})
        return data

    def catapult_interference(self, catapult_id):
        return tuple(self.catapult(catapult_id).get('interference_slots') or ())

    def catapult_cooldown(self, catapult_id):
        return float(self.catapult(catapult_id).get('cooldown_s') or 0)

    def catapult_separation(self, catapult_id):
        return float(self.catapult(catapult_id).get('separation_s') or 0)

    def catapult_preference(self, catapult_id, use_index):
        """按使用次数取首选项；序列为空时返回 None。"""
        cycle = self.catapult(catapult_id).get('preference_cycle') or ()
        if not cycle or not self._catapult.get('preference_enabled', True):
            return None
        return cycle[use_index % len(cycle)]

    # ------------------------------------------------------------------
    # 转场位
    # ------------------------------------------------------------------

    def transfer_slot(self, slot_id):
        data = dict(self._transfer.get('defaults') or {})
        data.update((self._transfer.get('items') or {}).get(slot_id) or {})
        return data

    def transfer_compatible(self, slot_id, aircraft_type):
        """该转场位能否停放此型号的单元。"""
        data = self.transfer_slot(slot_id)
        size_map = self._transfer.get('unit_size_map') or {}
        size = size_map.get(aircraft_type, aircraft_type)
        allowed = data.get('compatible_types') or ()
        return not allowed or size in allowed

    def transfer_interference(self, slot_id):
        items = self._transfer.get('items') or {}
        out = set((items.get(slot_id) or {}).get('interference_slots') or ())
        if self._transfer.get('interference_is_mutual', True):
            for other_id, other in items.items():
                if slot_id in (other.get('interference_slots') or ()):
                    out.add(other_id)
        return tuple(sorted(out))

    # ------------------------------------------------------------------
    # 回收区
    # ------------------------------------------------------------------

    def landing_area(self, area_id):
        data = dict(self._landing.get('defaults') or {})
        data.update((self._landing.get('items') or {}).get(area_id) or {})
        return data

    def landing_interference(self, area_id):
        return tuple(self.landing_area(area_id).get('interference_slots') or ())

    def landing_interval(self, area_id):
        return float(self.landing_area(area_id).get('usage_interval_s') or 0)

    def landing_duration(self, area_id):
        return float(self.landing_area(area_id).get('occupancy_duration_s') or 60)

    # ------------------------------------------------------------------
    # 展翼
    # ------------------------------------------------------------------

    def wing_allowed_types(self, neighbor_types):
        """按邻位型号返回可原地展翼的型号列表。

        neighbor_types：邻位上的单元型号集合，空集合表示邻位全空。
        """
        if self._wing.get('neighbors_pending'):
            return ('A', 'B')
        types = set(neighbor_types)
        for row in self._wing.get('table') or []:
            cond = row.get('neighbors') or {}
            if cond.get('all_empty'):
                if not types:
                    return tuple(row.get('allowed_types') or ())
                continue
            need_any = set(cond.get('any_occupied_by_types') or ())
            need_none = set(cond.get('none_occupied_by_types') or ())
            if need_any and not (types & need_any):
                continue
            if need_none and (types & need_none):
                continue
            return tuple(row.get('allowed_types') or ())
        return tuple((self._wing.get('defaults') or {}).get('allowed_types') or ())

    def prefer_in_place(self):
        return bool(self._wing.get('prefer_in_place', True))

    # ------------------------------------------------------------------
    # 服务资源
    # ------------------------------------------------------------------

    def _build_charge_group(self):
        group = self._service['charge_group']
        ports = {
            port_id: tuple(pile_ids)
            for port_id, pile_ids in group['physical_ports'].items()
        }
        port_index = {
            pile_id: port_id
            for port_id, pile_ids in ports.items()
            for pile_id in pile_ids
        }
        return {
            'enabled': group['enabled'],
            'ratio': group['voltage_ratio'],
            'ports': ports,
            'port_index': port_index,
        }

    def charge_group_enabled(self):
        return self._charge_group['enabled']

    def charge_group_ratio(self):
        return dict(self._charge_group['ratio'])

    def charge_group_ports(self):
        """物理充电口 -> 该口下的各电压实例 ID 元组。"""
        return dict(self._charge_group['ports'])

    def charge_port_of(self, pile_id):
        """反查某个实例属于哪个物理充电口；未登记则返回 None。"""
        return self._charge_group['port_index'].get(pile_id)

    def elevator(self):
        return dict(self._service.get('elevator') or {})

    def elevator_transfer_duration(self):
        return float(self.elevator().get('transfer_duration_s') or 0)

    # ------------------------------------------------------------------
    # 调试
    # ------------------------------------------------------------------

    def summary(self):
        cats = self._catapult.get('items') or {}
        return {
            '工位出依赖': len(self._slot_deps['exit']),
            '工位进依赖': len(self._slot_deps['entry']),
            '互斥对': len(self._slot_deps['mutex']),
            '展翼邻接': len(self._slot_deps['wing_neighbors']),
            '发车位': len(cats),
            '转场位': len(self._transfer.get('items') or {}),
            '回收区': len(self._landing.get('items') or {}),
            '充电组': len(self._charge_group['ports']),
        }


def load_rules(rule_dir=None):
    raw = {}
    base = rule_dir or DEFAULT_RULE_DIR
    for name in EXPECTED_RULE_SETS:
        raw[name] = _read_json(os.path.join(base, name))
    return ResourceRules(raw)


# 模块级缓存：默认目录加载一次，重复调用直接复用
_CACHE = {}


def _use_map_rules():
    source = os.environ.get('RULES_SOURCE') or os.environ.get('SCENARIO_SOURCE', 'map')
    return source.lower() != 'legacy'


def load_map_rules():
    """从甲板地图生成规则（默认来源）。"""
    scene = deck_map.load_deck_map()
    return ResourceRules(deck_map.rules_from_scene(scene))


def get_rules(rule_dir=None):
    if rule_dir is None and _use_map_rules():
        key = '__deck_map__'
        if key not in _CACHE:
            _CACHE[key] = load_map_rules()
        return _CACHE[key]

    key = rule_dir or DEFAULT_RULE_DIR
    if key not in _CACHE:
        _CACHE[key] = load_rules(rule_dir)
    return _CACHE[key]


def reload_rules(rule_dir=None):
    """丢弃缓存，重新读取地图或规则目录。"""
    if rule_dir is None and _use_map_rules():
        _CACHE.pop('__deck_map__', None)
    key = rule_dir or DEFAULT_RULE_DIR
    _CACHE.pop(key, None)
    return get_rules(rule_dir)


def _main():
    """命令行自检：python -B resource_rules.py"""
    rules = load_rules()
    print('规则目录：', DEFAULT_RULE_DIR)
    print()
    for name, count in rules.summary().items():
        print('  %-10s %d' % (name, count))
    print()
    print('工位出依赖：')
    for slot_id in ('P1-5', 'P1-6', 'P1-7', 'P1-8', 'P1-9', 'P1-10'):
        print('  %-8s <- %s' % (slot_id, rules.exit_deps(slot_id) or '无'))
    print()
    print('工位进依赖：')
    for slot_id in ('P1-6', 'P1-7', 'P1-8', 'P1-9', 'P1-10'):
        print('  %-8s <- %s' % (slot_id, rules.entry_deps(slot_id) or '无'))
    print()
    print('互斥对：')
    for slot_id in ('P1-3', 'P1-4'):
        print('  %-8s <-> %s' % (slot_id, rules.mutex_partners(slot_id) or '无'))
    print()
    print('发车位：')
    for cid in ('C1', 'C2', 'C3'):
        print('  %s 冷却 %gs 间隔 %gs 干涉 %d 处'
              % (cid, rules.catapult_cooldown(cid),
                 rules.catapult_separation(cid),
                 len(rules.catapult_interference(cid))))
    print()
    print('转场位：')
    for hid in ('H1', 'H2', 'H3', 'H4', 'H5'):
        print('  %s 可停 A=%s B=%s 干涉 %s'
              % (hid, rules.transfer_compatible(hid, 'A'),
                 rules.transfer_compatible(hid, 'B'),
                 rules.transfer_interference(hid) or '无'))
    print()
    print('充电组（比例 %s）：' % rules.charge_group_ratio())
    for port_id, pile_ids in sorted(rules.charge_group_ports().items()):
        print('  %-8s %s' % (port_id, ', '.join(pile_ids)))
    print()
    print('全部规则加载通过。')


if __name__ == '__main__':
    _main()
