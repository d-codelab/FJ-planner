"""检查 domain.py 读取的 state/资源字段是否与 scenario 构造出的字段一致。

用法::

    cd case/case_unified_t123
    python tools/check_fields.py
"""

import os
import re
import sys

CASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_ROOT = os.path.dirname(os.path.dirname(CASE_DIR))
sys.path.insert(0, PROJECT_ROOT)
sys.path.insert(0, CASE_DIR)

import scenario
import state_input
import task_input
import domain


def main():
    source = open(os.path.join(CASE_DIR, 'domain.py'), encoding='utf-8').read()

    state = scenario.build_state(task_type='T3')
    state_input.apply_task_state(state, 'T3', task_input)

    state_fields = set(vars(state))
    # stn 由 TIR_Pyhop.plan() 在初始化时态网络后写入，不在 scenario 阶段。
    expected_dynamic = {'stn'}

    direct = set(re.findall(r'\bstate\.([A-Za-z_][A-Za-z0-9_]*)', source))
    getattr_fields = set(re.findall(r"getattr\(state,\s*['\"]([^'\"]+)", source))
    referenced = direct | getattr_fields
    missing_state = sorted((referenced - state_fields) - expected_dynamic)

    # state.aircraft[ac][key] / state.aircraft[ac].get(key)
    aircraft_keys = set(re.findall(
        r"aircraft\[[^\]]+\]\[['\"]([^'\"]+)['\"]\]", source))
    aircraft_keys |= set(re.findall(
        r"aircraft\[[^\]]+\]\.get\(['\"]([^'\"]+)['\"]", source))
    initial_aircraft_keys = set(next(iter(state.aircraft.values())).keys())
    # wing_mode 由 SpreadWings 算子首次写入，_wing_state 用 .get 读取。
    optional_aircraft = {'wing_mode'}
    missing_aircraft = sorted(aircraft_keys - initial_aircraft_keys - optional_aircraft)

    # resource.attributes[key] / attributes.get(key)
    attr_keys = set(re.findall(
        r"attributes(?:\.get\(|\[)['\"]([^'\"]+)['\"]", source))
    all_resource_attrs = set()
    for resource in state.Resource_List:
        all_resource_attrs.update(getattr(resource, 'attributes', {}).keys())
    missing_attrs = sorted(attr_keys - all_resource_attrs)

    rule_calls = sorted(set(re.findall(r'RULES\.([A-Za-z_][A-Za-z0-9_]*)', source)))
    missing_rules = [name for name in rule_calls if not hasattr(domain.RULES, name)]

    print('== domain -> scenario 字段检查 ==')
    print('state 字段缺失:', missing_state or '无')
    print('  说明: stn 由规划器初始化时态网络后写入，属于预期动态字段')
    print('aircraft 字段缺失:', missing_aircraft or '无')
    if 'wing_mode' in aircraft_keys:
        print('  说明: wing_mode 初始未写入，_wing_state 用 .get 读取，SpreadWings 写入')
    print('resource.attributes 字段缺失:', missing_attrs or '无')
    print('RULES 方法缺失:', missing_rules or '无')
    print('检查结论:', '字段名称一致' if not (
        missing_state or missing_aircraft or missing_attrs or missing_rules
    ) else '存在缺失字段，请检查上方列表')


if __name__ == '__main__':
    main()
