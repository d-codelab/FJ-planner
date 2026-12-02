# slot_allocator.py —— 机位分配接口（资源层占位实现）
#
# 规划层调用 find_free_slot(state, aircraft_id, kind) 获取一个可用机位 ID，
# 然后把该 ID 作为转移算子的终点参数。当前按字典顺序取第一个可用机位；
# 后续由资源层替换为带区域、距离、负载均衡等偏好的分配逻辑。

def find_free_slot(state, aircraft_id, kind):
    """返回指定种类的一个空闲机位 ID；找不到返回 None。

    kind: 'temp' / 'elevator'
    当前规则：
      - 机位种类匹配；
      - occupied_by 为空；
      - reserved_by 为空或就是该飞机；
      - 按 slot_id 字典序取第一个。
    """
    for slot_id, slot in state.slots.items():
        if slot.get('kind') != kind:
            continue
        if slot.get('occupied_by') is not None:
            continue
        if slot.get('reserved_by') not in (None, aircraft_id):
            continue
        return slot_id
    return None
