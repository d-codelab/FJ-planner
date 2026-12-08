"""pfile v2 资源维护的独立校验（只读，不启动规划器）。

用法（在本目录执行）：
    python -B check_pfile.py

检查项：
1. 每个资源实例有唯一 ID，可用量落在 [0, 容量] 内；
2. 各类索引引用的是资源主表里的同一个对象；
3. 充电口与机位、油口与机位的覆盖关系双向闭合；
4. 两次构造互相独立（不共享对象）；
5. 与《资源描述1.0》逐项对账（机位数、电缆数、牵引车数、机库容量）；
6. 飞机初始位置与所在位置的可用量一致。
"""

import os
import sys

CASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(os.path.dirname(CASE_DIR))
for path in (PROJECT_ROOT, CASE_DIR):
    if path not in sys.path:
        sys.path.insert(0, path)

import pfile
from process_module.resource_process import get_quantity_at_time


def check_unique_ids(state):
    ids = [resource.resource_id for resource in state.Resource_List]
    duplicates = {rid for rid in ids if ids.count(rid) > 1}
    assert not duplicates, '重复资源 ID：%s' % duplicates
    return len(ids)


def check_capacity_range(state):
    problems = []
    for resource in state.Resource_List:
        for quantity, moment in resource.quantity_timeline:
            if quantity < 0:
                problems.append('%s 在 %g 可用量为负' % (resource.resource_id, moment))
            if quantity > resource.capacity:
                problems.append('%s 在 %g 超出容量 %g'
                                % (resource.resource_id, moment, resource.capacity))
    assert not problems, '容量异常：\n' + '\n'.join(problems)


def check_index_identity(state):
    for name in ('position_resources', 'slot_resources', 'service_resources',
                 'fuel_port_resources', 'aircraft_resources'):
        for rid, resource in getattr(state, name).items():
            assert state.resource_by_id[rid] is resource, \
                '%s[%s] 不是主表中的同一个对象' % (name, rid)
    for port_id, channels in state.charge_port_resources.items():
        for channel in channels:
            assert state.resource_by_id[channel.resource_id] is channel, \
                '充电口 %s 的通道不在主表' % port_id


def check_coverage_closed(state):
    """覆盖关系双向闭合：机位清单里的来源必须在覆盖表里，反之亦然。"""
    for rid, slot in state.slot_resources.items():
        for port_id in slot.attributes.get('fuel_ports', ()):
            port = state.resource_by_id.get(port_id)
            assert port is not None, '%s 引用了未登记油口 %s' % (rid, port_id)
            assert rid in port.attributes.get('covered_slots', ()), \
                '%s 登记了油口 %s，但该油口覆盖表不含它' % (rid, port_id)
        for port_id in slot.attributes.get('charge_ports', ()):
            channels = state.charge_port_resources.get(port_id)
            assert channels, '%s 引用了未登记充电口 %s' % (rid, port_id)
            for channel in channels:
                assert rid in channel.attributes.get('covered_slots', ()), \
                    '%s 登记了充电口 %s，但该通道覆盖表不含它' % (rid, port_id)

    for port_id, port in state.fuel_port_resources.items():
        for slot_id in port.attributes.get('covered_slots', ()):
            slot = state.slot_resources.get(slot_id)
            assert slot is not None, '油口 %s 覆盖了未登记机位 %s' % (port_id, slot_id)
            assert port_id in slot.attributes.get('fuel_ports', ()), \
                '油口 %s 覆盖 %s，但该机位未登记此油口' % (port_id, slot_id)

    for port_id, channels in state.charge_port_resources.items():
        for channel in channels:
            for slot_id in channel.attributes.get('covered_slots', ()):
                slot = state.slot_resources.get(slot_id)
                assert slot is not None, \
                    '%s 覆盖了未登记机位 %s' % (channel.resource_id, slot_id)
                assert port_id in slot.attributes.get('charge_ports', ()), \
                    '%s 覆盖 %s，但该机位未登记此充电口' % (channel.resource_id, slot_id)


def check_independent_build():
    first = pfile.build_state('a')
    second = pfile.build_state('b')
    assert first.Resource_List[0] is not second.Resource_List[0], '两次构造共享了资源对象'
    first.aircraft['A01']['pos'] = 'AIR'
    assert second.aircraft['A01']['pos'] != 'AIR', '两次构造共享了飞机字典'


def check_against_document(state):
    """与《资源描述1.0》逐项对账。"""
    region_counts = {}
    for slot in pfile.REGION_SLOTS.values():
        region_counts[slot['region']] = region_counts.get(slot['region'], 0) + 1
    assert region_counts == {'区域1': 12, '区域2': 3, '区域3': 3}, region_counts

    # 电缆总数：115V 5 根、270V 20 根
    total = {'115V': 0, '270V': 0}
    for channels in state.charge_port_resources.values():
        for channel in channels:
            total[channel.attributes['voltage']] += channel.capacity
    assert total == {'115V': 5, '270V': 20}, total

    assert len(state.fuel_port_resources) == 9
    assert len(state.catapult_ids) == 3
    assert len(state.temp_slot_ids) == 2
    assert len(state.helicopter_slot_ids) == 5
    assert len(state.takeoff_prep_ids) == 3
    assert len(state.landing_area_ids) == 1
    assert len(state.elevator_ids) == 2

    for vehicle_type, pool_id in state.tug_pool_ids.items():
        pool = state.resource_by_id[pool_id]
        assert pool.capacity == pfile.TUG_POOLS[pool_id]['capacity']

    hangar = state.resource_by_id[state.hangar_pool_ids[0]]
    assert hangar.capacity == 20

    return total


def check_initial_occupancy(state):
    """飞机初始位置与所在位置的可用量必须一致（飞机停着 -> 可用量 0）。"""
    for ac, info in state.aircraft.items():
        pos = info['pos']
        resource = state.position_resources[pos]
        assert get_quantity_at_time(resource.quantity_timeline, 0) == 0, \
            '%s 停在 %s，但该位置初始可用量不是 0' % (ac, pos)
        assert state.slot_owner[pos] == ac, '%s 的占用方不是 %s' % (pos, ac)


def main():
    state = pfile.build_state()

    total = check_unique_ids(state)
    check_capacity_range(state)
    check_index_identity(state)
    check_coverage_closed(state)
    check_independent_build()
    cables = check_against_document(state)
    check_initial_occupancy(state)

    print('资源实例总数：', total)
    print('机位：%d（区域机位 %d + 临时位 %d）'
          % (len(state.slot_resources) + len(state.temp_slot_ids),
             len(state.slot_resources), len(state.temp_slot_ids)))
    print('充电通道：115V %d 根，270V %d 根' % (cables['115V'], cables['270V']))
    print('油口：', len(state.fuel_port_resources))
    print('位置索引条目：', len(state.position_resources))
    print('飞机：', ', '.join(state.aircraft_resources))
    print('全部检查通过。')
    return 0


if __name__ == '__main__':
    sys.exit(main())
