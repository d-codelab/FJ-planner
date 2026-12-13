"""规则对象：从甲板地图生成进/出依赖、发车位、降落区、充电组等规则。

默认来源：
    deck_map.load_deck_map()
      -> deck_map.rules_from_scene()
      -> ResourceRules
"""

from __future__ import annotations

import deck_map


class RuleError(ValueError):
    """规则内容不合法。"""


def _require(cond, message):
    if not cond:
        raise RuleError(message)


class ResourceRules:
    """规则集合。属性访问全部返回只读结构，修改地图后重新加载。"""

    def __init__(self, raw):
        self._raw = raw
        self._by_set = {}
        required = {
            'slot_dependencies', 'catapult', 'transfer_slot',
            'landing_area', 'wing_spread', 'service_resource',
        }
        for name, data in raw.items():
            rule_set = data.get('rule_set')
            _require(rule_set in required,
                     '%s 的 rule_set 非法: %r' % (name, rule_set))
            _require(data.get('schema_version') == 1,
                     '%s 的 schema_version 应为 1' % name)
            self._by_set[rule_set] = data
        missing = required - set(self._by_set)
        _require(not missing, '缺少规则集: %s' % sorted(missing))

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

    def catapult_zone(self, catapult_id):
        """发车位所属区域，用于跨区域使用偏好。"""
        return self.catapult(catapult_id)['zone']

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


# 模块级缓存：地图规则只加载一次
_CACHE = {}


def load_map_rules():
    """从甲板地图生成规则。"""
    scene = deck_map.load_deck_map()
    return ResourceRules(deck_map.rules_from_scene(scene))


def get_rules():
    if 'map' not in _CACHE:
        _CACHE['map'] = load_map_rules()
    return _CACHE['map']


def reload_rules():
    """丢弃缓存，重新读取地图规则。"""
    _CACHE.clear()
    return get_rules()
