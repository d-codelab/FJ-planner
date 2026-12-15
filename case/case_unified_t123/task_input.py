"""任务输入：T1 9×3、T2 8×3、T3 8×3。"""

# T1 大规模回收：3 波，每波 9 架，最后一架入库
T1_WAVES = [
    {
        'wave_id': 'W1',
        'aircraft': [
            {'id': 'A01', 'landing_time': 0, 'inbound': False},
            {'id': 'A02', 'landing_time': 300, 'inbound': False},
            {'id': 'A03', 'landing_time': 600, 'inbound': False},
            {'id': 'B01', 'landing_time': 900, 'inbound': False},
            {'id': 'B02', 'landing_time': 1200, 'inbound': False},
            {'id': 'B03', 'landing_time': 1500, 'inbound': False},
            {'id': 'B04', 'landing_time': 1800, 'inbound': False},
            {'id': 'B05', 'landing_time': 2100, 'inbound': False},
            {'id': 'A09', 'landing_time': 2400, 'inbound': True},
        ],
    },
    {
        'wave_id': 'W2',
        'aircraft': [
            {'id': 'A04', 'landing_time': 3600, 'inbound': False},
            {'id': 'A05', 'landing_time': 3900, 'inbound': False},
            {'id': 'B06', 'landing_time': 4200, 'inbound': False},
            {'id': 'B07', 'landing_time': 4500, 'inbound': False},
            {'id': 'B08', 'landing_time': 4800, 'inbound': False},
            {'id': 'B09', 'landing_time': 5100, 'inbound': False},
            {'id': 'B10', 'landing_time': 5400, 'inbound': False},
            {'id': 'B11', 'landing_time': 5700, 'inbound': False},
            {'id': 'A08', 'landing_time': 6000, 'inbound': True},
        ],
    },
    {
        'wave_id': 'W3',
        'aircraft': [
            {'id': 'A06', 'landing_time': 7200, 'inbound': False},
            {'id': 'A07', 'landing_time': 7500, 'inbound': False},
            {'id': 'B12', 'landing_time': 7800, 'inbound': False},
            {'id': 'B13', 'landing_time': 8100, 'inbound': False},
            {'id': 'B14', 'landing_time': 8400, 'inbound': False},
            {'id': 'B15', 'landing_time': 8700, 'inbound': False},
            {'id': 'B16', 'landing_time': 9000, 'inbound': False},
            {'id': 'B17', 'landing_time': 9300, 'inbound': False},
            {'id': 'B18', 'landing_time': 9600, 'inbound': True},
        ],
    },
]

# T2 起飞准备：3 波，共 24 架，17 B + 7 A
T2_TAKEOFF_ORDER = [
    'B', 'B', 'B', 'B', 'B', 'B', 'A', 'A',
    'B', 'B', 'B', 'B', 'B', 'B', 'A', 'A',
    'B', 'B', 'B', 'B', 'B', 'A', 'A', 'A',
]

# T2 规划完成后生成起飞顺序时的跨区域偏好（不是硬性分块；
# 在同型号、出依赖满足的候选中按此顺序优先）。
T2_ZONE_PRIORITY = ('P3', 'P2', 'P1')

# T3 波次轮转：3 波，每波 8 架。
# 特殊情况预置输入：第一波全部安排当前区域3的 8 架飞机，
# 先清空 LAND_1 的 P3 干涉区；其余飞机沿用 T2 takeoff_order 中的相对顺序。
T3_WAVE_PLAN = [
    {
        'wave_id': 'W1',
        'support_start': 0,
        'aircraft': [
            {'id': 'B09', 'takeoff_time': 3900, 'landing_time': 12000},
            {'id': 'B13', 'takeoff_time': 4500, 'landing_time': 12600},
            {'id': 'B07', 'takeoff_time': 5100, 'landing_time': 13200},
            {'id': 'B02', 'takeoff_time': 5700, 'landing_time': 13800},
            {'id': 'B06', 'takeoff_time': 6300, 'landing_time': 14400},
            {'id': 'A01', 'takeoff_time': 6900, 'landing_time': 15000},
            {'id': 'A02', 'takeoff_time': 7500, 'landing_time': 15600},
            {'id': 'A03', 'takeoff_time': 8100, 'landing_time': 16200},
        ],
    },
    {
        'wave_id': 'W2',
        'support_start': 0,
        'aircraft': [
            # 在 W1 第一架降落前起飞，保持空中不断档
            {'id': 'B11', 'takeoff_time': 11400, 'landing_time': 19500},
            {'id': 'B15', 'takeoff_time': 12000, 'landing_time': 20100},
            {'id': 'B14', 'takeoff_time': 12600, 'landing_time': 20700},
            {'id': 'B12', 'takeoff_time': 13200, 'landing_time': 21300},
            {'id': 'B16', 'takeoff_time': 13800, 'landing_time': 21900},
            {'id': 'B08', 'takeoff_time': 14400, 'landing_time': 22500},
            {'id': 'B03', 'takeoff_time': 15000, 'landing_time': 23100},
            {'id': 'A04', 'takeoff_time': 15600, 'landing_time': 23700},
        ],
    },
    {
        'wave_id': 'W3',
        'support_start': 0,
        'aircraft': [
            # 在 W2 第一架降落前起飞，保持空中不断档
            {'id': 'A05', 'takeoff_time': 18900, 'landing_time': 27000},
            {'id': 'B01', 'takeoff_time': 19500, 'landing_time': 27600},
            {'id': 'B05', 'takeoff_time': 20100, 'landing_time': 28200},
            {'id': 'B04', 'takeoff_time': 20700, 'landing_time': 28800},
            {'id': 'B17', 'takeoff_time': 21300, 'landing_time': 29400},
            {'id': 'B10', 'takeoff_time': 21900, 'landing_time': 30000},
            {'id': 'A06', 'takeoff_time': 22500, 'landing_time': 30600},
            {'id': 'A07', 'takeoff_time': 23100, 'landing_time': 31200},
        ],
    },
]

TASK_INPUT = {
    'T1': T1_WAVES,
    'T2': T2_TAKEOFF_ORDER,
    'T3': T3_WAVE_PLAN,
}
