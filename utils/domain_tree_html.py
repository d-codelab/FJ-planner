"""把 HTN 的声明结构导出为树形 HTML。

独立于规划器运行：只 ``import domain`` 触发 ``declare_methods`` /
``declare_operators``，然后读取注册表，不执行 ``plan()``。

每个复合任务的子任务名通过 AST 从方法源码里提取（domain 中所有
``'TaskName'`` 都是字符串常量），结果是一棵“声明层面支持哪些分解”的树，
不是某一次运行实际走的路径。

用法::

    python utils/domain_tree_html.py
    python utils/domain_tree_html.py case/case_unified_t123 -o out.html
"""

import argparse
import ast
import datetime
import inspect
import json
import os
import sys
import textwrap

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_CASE_DIR = os.path.join(PROJECT_ROOT, 'case', 'case_unified_t123')

# 三个顶层任务入口，与 pfile.py 的 build_root() 对应。
ROOTS = (
    {'task_type': 'T1', 'task': 'LargeScaleRecovery', 'name': '大规模回收'},
    {'task_type': 'T2', 'task': 'TakeoffPreparation', 'name': '起飞准备'},
    {'task_type': 'T3', 'task': 'WaveRotation', 'name': '波次轮转'},
)

# 复合任务的中文名与业务说明。
TASK_INFO = {
    'LargeScaleRecovery': {
        'name': '大规模回收',
        'desc': '按波次对全部飞机执行回收。',
    },
    'WaveRecovery': {
        'name': '波次回收',
        'desc': '处理单个波次：先降落回收；需要入库时追加入库纵队。',
    },
    'LandingColumn': {
        'name': '降落纵队',
        'desc': '按降落时刻排序，逐架执行单机回收。',
    },
    'AircraftRecovery': {
        'name': '单机回收',
        'desc': '飞机降落至回收区，随后自行转移到临时机位。',
    },
    'InboundColumn': {
        'name': '入库纵队',
        'desc': '需要入库的飞机依次牵引到升降通道并进入缓冲库。',
    },
    'TakeoffPreparation': {
        'name': '起飞准备',
        'desc': '按型号顺序把可用飞机调运到起飞位。',
    },
    'ProcessAvailable': {
        'name': '逐架次调配',
        'desc': '递归处理起飞顺序：有同型可用机就调运，没有就先清空侧位。',
    },
    'WaveRotation': {
        'name': '波次轮转',
        'desc': '按波次组织飞机出动与回收。',
    },
    'Wave': {
        'name': '单波次调度',
        'desc': '为波次内每架飞机并行安排出动流程和回收流程。',
    },
    'AircraftLaunchCycle': {
        'name': '单机出动流程',
        'desc': '供电→加油→断电→挂弹→供电→对准惯导→断电→展翼→滑行→起飞。',
    },
    'RecoverAircraft': {
        'name': '单机回收流程',
        'desc': '飞机降落，落到指定机位后执行降落后转移。',
    },
    'TransferAfterLanding': {
        'name': '降落后转移',
        'desc': '优先转入一站式保障位；否则先转临时位，再牵引到保障位。',
    },
}

# 分解方法里无法从子任务名直接看出的分支语义。
METHOD_NOTES = {
    'M_WaveRecovery': '有入库需求时拆成降落纵队 + 入库纵队；无入库需求时只有降落纵队。',
    'M_AircraftLaunchCycle': '供电 / 断电各出现两次，树中按算子合并为一项。',
    'M_TransferAfterLanding': '两条可选路径：一站式保障位（一次自行转移）；或临时位 + 牵引到保障位。',
    'M_ProcessAvailable': '递归处理起飞顺序；递归到序列末尾时返回空分解。',
    'M_TakeoffPreparationRecursive': '只校验需求与临时位容量，具体架次交给逐架次调配。',
}

# 操作符的业务信息。参数名从算子签名自动读取，PARAM_LABELS 只提供中文标签；
# duration 留空时从源码里的 duration 常量自动推算。未配置的算子使用代码名兜底。
OPERATOR_INFO = {
    'Refuel': {
        'name': '加油',
        'phase': '能源保障',
        'resource': '油口 OIL_*',
        'duration': None,
        'desc': '为飞机补充燃油，占用一个油口直到加油完成。',
        'precondition': '飞机停在可接入该油口的工位。',
    },
    'SetPower': {
        'name': '供电 / 断电',
        'phase': '能源保障',
        'resource': '充电口 CHG_*',
        'duration': None,
        'desc': '接入或断开地面电源；供电会长期占用充电口，断电时释放。',
        'precondition': '供电：飞机在当前工位，充电口可用且同一物理口的另一电压组空闲；断电：飞机已接有充电口。',
    },
    'Arm': {
        'name': '挂弹',
        'phase': '状态保障',
        'resource': '不占用资源',
        'duration': None,
        'desc': '为飞机挂装弹药，把保障状态置为已挂弹。',
        'precondition': '飞机当前处于断电状态。',
    },
    'AlignINS': {
        'name': '对准惯导',
        'phase': '状态保障',
        'resource': '不占用资源',
        'duration': None,
        'desc': '在供电状态下完成惯导对准。',
        'precondition': '飞机已供电且接着充电口。',
    },
    'SpreadWings': {
        'name': '展翼',
        'phase': '构型准备',
        'resource': '不占用资源（邻位判断）',
        'duration': '瞬时（0 秒）',
        'desc': '将机翼展开到出动构型。',
        'precondition': '邻位满足原地展翼条件；否则随转移过程展开。',
    },
    'SelfTransfer': {
        'name': '自行转移',
        'phase': '机位转移',
        'resource': '起止机位',
        'duration': None,
        'desc': '飞机依靠自身动力从一个机位移动到另一个机位。',
        'precondition': '未接充电口，目标机位可用。',
    },
    'TowTransfer': {
        'name': '牵引转移',
        'phase': '机位转移',
        'resource': '牵引设备 / 目标机位',
        'duration': None,
        'desc': '由牵引设备把飞机转移到目标机位；T2 中用于调运至起飞位。',
        'precondition': '未接充电口；调往起飞位时还需可出位、型号匹配、已完成加油 / 挂弹 / 惯导对准。',
    },
    'Takeoff': {
        'name': '起飞',
        'phase': '起降',
        'resource': '发车位（含冷却期）',
        'duration': '60 秒 + 冷却',
        'desc': '从发车位起飞并释放发车位。',
        'precondition': '飞机位于发车位且由本机占用，已断开地面电源。',
    },
    'Land': {
        'name': '降落',
        'phase': '起降',
        'resource': '回收区 LAND_*',
        'duration': '按规则（默认 60 秒）',
        'desc': '飞机降落到回收区，占用回收区直到转移。',
        'precondition': '回收区空闲且与相邻作业无干涉。',
    },
    'EnterHangar': {
        'name': '入库',
        'phase': '回收入库',
        'resource': '升降通道 / 缓冲库',
        'duration': None,
        'desc': '飞机由升降通道进入缓冲库。',
        'precondition': '飞机位于升降通道。',
    },
}

PARAM_LABELS = {
    'ac': '飞机',
    'fuel_port': '加油口',
    'mode': '模式（on / off）',
    'pile': '充电口',
    'to': '目标机位',
    'area': '回收区',
}

# 算子签名里由规划器注入、不属于业务参数的字段。
HIDDEN_PARAMS = {'state', 'st', 'et', 'resource'}

FALLBACK_PHASE = '未分类'

PHASES = (
    '能源保障', '状态保障', '构型准备', '机位转移', '起降', '回收入库',
    FALLBACK_PHASE,
)

PHASE_COLORS = {
    '能源保障': '#257de0',
    '状态保障': '#f47230',
    '构型准备': '#00b894',
    '机位转移': '#b7791f',
    '起降': '#d63384',
    '回收入库': '#008a17',
    FALLBACK_PHASE: '#6b7280',
}


# ==================== 声明读取 ====================

def _prepare_path(case_dir):
    for path in (PROJECT_ROOT, case_dir):
        if path not in sys.path:
            sys.path.insert(0, path)


def _load_registries(case_dir):
    _prepare_path(case_dir)
    import domain  # noqa: F401  触发声明注册
    import htn_planner.TIR_Pyhop as planner

    return planner.get_methods(), planner.get_operators()


def _method_subtasks(method):
    """按出现顺序返回方法里声明的子任务名，同名只保留第一次。"""
    source = textwrap.dedent(inspect.getsource(method))
    tree = ast.parse(source)
    positions = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Dict):
            continue
        for key, value in zip(node.keys, node.values):
            if (
                isinstance(key, ast.Constant)
                and key.value == 'TaskName'
                and isinstance(value, ast.Constant)
                and isinstance(value.value, str)
            ):
                positions.setdefault(value.value, value.lineno)
    return sorted(positions, key=positions.get)


def _duration_seconds(operator):
    """读取算子源码里形如 ``duration = 1200`` 的常量。"""
    source = textwrap.dedent(inspect.getsource(operator))
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id == 'duration':
                value = node.value
                if isinstance(value, ast.Constant) and isinstance(value.value, (int, float)):
                    return value.value
    return None


def _format_duration(seconds, override):
    if override:
        return override
    if seconds is None:
        return '按规则'
    if seconds == 0:
        return '瞬时（0 秒）'
    if seconds < 60:
        return '%d 秒' % seconds
    if seconds % 60 == 0:
        return '%d 分钟' % (seconds // 60)
    return '%d 分 %d 秒' % (seconds // 60, seconds % 60)


# ==================== 树构建 ====================

def _operator_node(name, operators):
    info = OPERATOR_INFO.get(name, {})
    params = [
        {'code': code, 'label': PARAM_LABELS.get(code, code)}
        for code in inspect.signature(operators[name]).parameters
        if code not in HIDDEN_PARAMS
    ]
    return {
        'kind': 'operator',
        'name': name,
        'label': info.get('name', name),
        'phase': info.get('phase', FALLBACK_PHASE),
        'resource': info.get('resource', '未配置'),
        'duration': _format_duration(
            _duration_seconds(operators[name]), info.get('duration')),
        'desc': info.get('desc', ''),
        'precondition': info.get('precondition', ''),
        'params': params,
    }


def _task_node(task_name, methods, operators, path):
    info = TASK_INFO.get(task_name, {})
    label = info.get('name', task_name)
    if task_name in path:
        return {
            'kind': 'ref',
            'name': task_name,
            'label': label,
            'note': '该任务在当前路径上再次出现，为避免无限展开只显示引用。',
        }

    node = {
        'kind': 'task',
        'name': task_name,
        'label': label,
        'desc': info.get('desc', ''),
        'methods': [],
    }
    inner_path = path | {task_name}

    for method in methods[task_name]:
        children = []
        for sub_name in _method_subtasks(method):
            if sub_name in operators:
                children.append(_operator_node(sub_name, operators))
            else:
                children.append(_task_node(sub_name, methods, operators, inner_path))
        node['methods'].append({
            'kind': 'method',
            'name': method.__name__,
            'label': '分解方法',
            'note': METHOD_NOTES.get(method.__name__, ''),
            'children': children,
        })
    return node


def _operator_catalog(operators):
    index = {name: position for position, name in enumerate(operators)}
    phase_order = {phase: position for position, phase in enumerate(PHASES)}
    items = [_operator_node(name, operators) for name in operators]
    items.sort(key=lambda item: (phase_order[item['phase']], index[item['name']]))
    return items


def build_payload(methods, operators):
    return {
        'generatedAt': datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'stats': {'tasks': len(methods), 'operators': len(operators)},
        'roots': [
            {
                'taskType': root['task_type'],
                'name': root['name'],
                'code': root['task'],
                'tree': _task_node(root['task'], methods, operators, frozenset()),
            }
            for root in ROOTS
        ],
        'operators': _operator_catalog(operators),
        'phases': list(PHASES),
    }


# ==================== HTML 渲染 ====================

HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>HTN 任务分解与操作符</title>
<style>
:root {
  --bg: #f6f7fb;
  --card: #ffffff;
  --ink: #1f2430;
  --muted: #667085;
  --line: #e4e7ec;
  --task: #1f6feb;
  --method: #667085;
  --ref: #b45309;
  --operator: #087443;
}
* { box-sizing: border-box; }
html, body { margin: 0; padding: 0; }
body {
  background: var(--bg);
  color: var(--ink);
  font-family: "Microsoft YaHei", "PingFang SC", "Hiragino Sans GB", sans-serif;
  font-size: 14px;
  line-height: 1.5;
}
.page { max-width: 1500px; margin: 0 auto; padding: 28px 24px 52px; }
header h1 { margin: 0; font-size: 24px; letter-spacing: 0.5px; }
.lede { margin: 6px 0 0; color: var(--muted); font-size: 13px; }
.stats { display: flex; gap: 18px; flex-wrap: wrap; margin-top: 14px; color: var(--muted); font-size: 13px; }
.stats b { color: var(--ink); font-size: 16px; margin-right: 3px; }
.tabs { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 18px; }
.tab {
  border: 1px solid var(--line);
  background: #fff;
  color: var(--muted);
  border-radius: 999px;
  padding: 8px 16px;
  font-size: 14px;
  cursor: pointer;
  transition: all .15s ease;
}
.tab:hover { border-color: #b8c0cc; color: var(--ink); }
.tab.active { background: var(--ink); border-color: var(--ink); color: #fff; }
.layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 360px;
  gap: 18px;
  margin-top: 18px;
  align-items: start;
}
.panel {
  background: var(--card);
  border: 1px solid var(--line);
  border-radius: 14px;
  box-shadow: 0 1px 2px rgba(16, 24, 40, .04);
}
.toolbar {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  padding: 14px 16px;
  border-bottom: 1px solid var(--line);
}
#search {
  flex: 1 1 220px;
  min-width: 180px;
  height: 34px;
  padding: 0 12px;
  border: 1px solid var(--line);
  border-radius: 8px;
  font-size: 13px;
  color: var(--ink);
  outline: none;
  background: #fbfcfd;
}
#search:focus { border-color: #9db6f8; background: #fff; }
.btn {
  height: 34px;
  padding: 0 12px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: #fff;
  color: var(--muted);
  font-size: 13px;
  cursor: pointer;
}
.btn:hover { color: var(--ink); border-color: #b8c0cc; }
.legend { display: flex; gap: 12px; flex-wrap: wrap; color: var(--muted); font-size: 12px; }
.legend span { display: inline-flex; align-items: center; gap: 5px; }
.sw { width: 9px; height: 9px; border-radius: 3px; display: inline-block; }
.sw-task { background: var(--task); }
.sw-method { background: var(--method); }
.sw-operator { background: var(--operator); }
.sw-ref { background: var(--ref); }
.tree { padding: 14px 12px 20px; }
.tree-pane-content { display: none; }
.tree-pane-content.active { display: block; }
.node .row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 8px;
  border-radius: 8px;
  cursor: pointer;
  outline: none;
}
.node .row:hover { background: #f2f4f7; }
.node .row:focus-visible { box-shadow: 0 0 0 2px #c7d7fe; }
.node .row.selected { background: #eef4ff; box-shadow: inset 0 0 0 1px #c7d7fe; }
.children {
  margin-left: 17px;
  padding-left: 10px;
  border-left: 1px dashed #d0d5dd;
}
.node.collapsed > .children { display: none; }
.node.hidden { display: none; }
.caret {
  flex: 0 0 18px;
  width: 18px;
  height: 18px;
  padding: 0;
  border: none;
  background: transparent;
  color: #98a2b3;
  font-size: 12px;
  line-height: 18px;
  cursor: pointer;
}
.caret.leaf { cursor: default; }
.badge {
  flex: none;
  padding: 1px 7px;
  border-radius: 999px;
  font-size: 11px;
  line-height: 18px;
  white-space: nowrap;
}
.badge-task { background: #e8f0fe; color: var(--task); }
.badge-method { background: #f2f4f7; color: #475467; }
.badge-operator { background: #e7f6ec; color: var(--operator); }
.badge-ref { background: #fff4e5; color: var(--ref); }
.badge-unknown { background: #fee4e2; color: #b42318; }
.label { font-size: 14px; }
.code { font-family: Consolas, "Courier New", monospace; font-size: 12px; color: #98a2b3; }
.ref-hint { font-size: 12px; color: var(--ref); }
.phase-dot { width: 8px; height: 8px; border-radius: 50%; margin-left: 2px; flex: none; }
.detail { position: sticky; top: 20px; padding: 18px; min-height: 300px; }
.detail-head { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.detail h2 { margin: 0; font-size: 18px; }
.subcode { margin-top: 4px; font-family: Consolas, "Courier New", monospace; font-size: 12px; color: #98a2b3; }
.field { margin-top: 14px; }
.field .k { font-size: 12px; color: var(--muted); margin-bottom: 3px; }
.field .v { font-size: 14px; line-height: 1.65; }
.placeholder { color: #98a2b3; padding-top: 40px; text-align: center; }
.catalog { margin-top: 22px; }
.catalog h2 { font-size: 16px; margin: 0 0 12px; }
.phase-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(250px, 1fr)); gap: 14px; }
.phase-card { background: #fff; border: 1px solid var(--line); border-radius: 14px; padding: 14px 16px; }
.phase-title { display: flex; align-items: center; gap: 7px; margin: 0 0 8px; font-size: 14px; }
.op-item { padding: 9px 0; border-top: 1px dashed #eaecf0; }
.op-item:first-of-type { border-top: none; padding-top: 2px; }
.op-name { font-size: 14px; font-weight: 600; }
.op-name .code { font-weight: 400; margin-left: 6px; }
.op-meta { font-size: 12px; color: var(--muted); margin-top: 2px; }
@media (max-width: 980px) {
  .layout { grid-template-columns: 1fr; }
  .detail { position: static; }
}
</style>
</head>
<body>
<div class="page">
  <header>
    <h1>HTN 任务分解与操作符</h1>
    <p class="lede">按声明生成的任务分解树。</p>
    <div class="stats">
      <span><b id="stat-tasks">0</b>个复合任务</span>
      <span><b id="stat-operators">0</b>个操作符</span>
      <span id="stat-time"></span>
    </div>
    <div class="tabs" id="tabs"></div>
  </header>

  <div class="layout">
    <section class="panel">
      <div class="toolbar">
        <input id="search" type="search" placeholder="搜索任务、方法或操作符…" autocomplete="off">
        <button class="btn" type="button" data-action="expand">展开全部</button>
        <button class="btn" type="button" data-action="collapse">折叠全部</button>
        <div class="legend">
          <span>标签含义:</span>
          <span><i class="sw sw-task"></i>复合任务</span>
          <span><i class="sw sw-method"></i>分解方法</span>
          <span><i class="sw sw-operator"></i>操作符</span>
          <span><i class="sw sw-ref"></i>递归引用</span>
        </div>
      </div>
      <div class="tree" id="tree"></div>
    </section>

    <aside class="panel detail" id="detail">
      <div class="placeholder">点击左侧节点查看说明</div>
    </aside>
  </div>

  <section class="catalog">
    <h2>操作符清单</h2>
    <div class="phase-grid" id="catalog"></div>
  </section>
</div>

<script>
const DATA = /*__DATA__*/;
const PHASE_COLOR = /*__PHASE_COLORS__*/;

const treeHost = document.getElementById('tree');
const detailHost = document.getElementById('detail');
const searchInput = document.getElementById('search');
let activeType = DATA.roots[0].taskType;

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function kindLabel(kind) {
  return {
    task: '复合任务',
    method: '分解方法',
    operator: '操作符',
    ref: '递归引用',
    unknown: '未声明'
  }[kind] || kind;
}

function buildNode(node) {
  const wrap = el('div', 'node kind-' + node.kind);
  const row = el('div', 'row');
  row.tabIndex = 0;
  row.dataset.search = [node.name, node.label, node.phase || '', node.desc || '']
    .join(' ').toLowerCase();

  const children = node.kind === 'task' ? node.methods : node.children;
  const hasChildren = !!(children && children.length);

  const caret = el('button', 'caret' + (hasChildren ? '' : ' leaf'), hasChildren ? '▾' : '');
  caret.type = 'button';
  caret.setAttribute('aria-label', '展开或折叠');
  if (hasChildren) {
    caret.addEventListener('click', function (event) {
      event.stopPropagation();
      toggleNode(wrap, caret);
    });
  }
  row.appendChild(caret);

  const badge = el('span', 'badge badge-' + node.kind, kindLabel(node.kind));
  row.appendChild(badge);

  if (node.kind === 'method') {
    row.appendChild(el('span', 'code', node.name));
  } else {
    row.appendChild(el('span', 'label', node.label || node.name));
    if (node.name && node.name !== node.label) {
      row.appendChild(el('span', 'code', node.name));
    }
  }
  if (node.kind === 'operator') {
    const dot = el('span', 'phase-dot');
    dot.style.background = PHASE_COLOR[node.phase] || '#6b7280';
    dot.title = node.phase;
    row.appendChild(dot);
  }
  if (node.kind === 'ref') {
    row.appendChild(el('span', 'ref-hint', '↩ ' + node.name));
  }

  row.addEventListener('click', function () {
    selectRow(row, node);
  });
  row.addEventListener('keydown', function (event) {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      selectRow(row, node);
    }
  });
  row.addEventListener('dblclick', function () {
    if (hasChildren) toggleNode(wrap, caret);
  });

  wrap.appendChild(row);

  if (hasChildren) {
    const childWrap = el('div', 'children');
    children.forEach(function (child) {
      childWrap.appendChild(buildNode(child));
    });
    wrap.appendChild(childWrap);
  }
  return wrap;
}

function toggleNode(wrap, caret) {
  wrap.classList.toggle('collapsed');
  caret.textContent = wrap.classList.contains('collapsed') ? '▸' : '▾';
}

function selectRow(row, node) {
  treeHost.querySelectorAll('.row.selected').forEach(function (item) {
    item.classList.remove('selected');
  });
  row.classList.add('selected');
  showDetail(node);
}

function addField(label, value) {
  const field = el('div', 'field');
  field.appendChild(el('div', 'k', label));
  field.appendChild(el('div', 'v', value));
  detailHost.appendChild(field);
}

function showDetail(node) {
  detailHost.innerHTML = '';
  const head = el('div', 'detail-head');
  if (node.kind !== 'method') {
    head.appendChild(el('span', 'badge badge-' + node.kind, kindLabel(node.kind)));
  }
  head.appendChild(el('h2', '', node.kind === 'method' ? '分解方法' : (node.label || node.name)));
  detailHost.appendChild(head);

  if (node.name && node.name !== node.label) {
    detailHost.appendChild(el('div', 'subcode', node.name));
  }
  if (node.desc) addField('说明', node.desc);
  if (node.kind === 'method' && node.note) addField('分解说明', node.note);
  if (node.kind === 'ref') addField('说明', node.note);
  if (node.kind === 'operator') {
    addField('所属阶段', node.phase);
    addField('占用资源', node.resource);
    addField('标准时长', node.duration);
    if (node.params.length) {
      addField('参数', node.params.map(function (item) {
        return item.label + '（' + item.code + '）';
      }).join('、'));
    }
    addField('前置条件', node.precondition);
  }
  if (node.kind === 'task') {
    addField('分解方法', String(node.methods.length) + ' 个');
  }
}

function renderTabs() {
  const host = document.getElementById('tabs');
  DATA.roots.forEach(function (root) {
    const tab = el('button', 'tab', root.taskType + ' · ' + root.name);
    tab.type = 'button';
    tab.dataset.type = root.taskType;
    tab.title = root.code;
    tab.addEventListener('click', function () {
      setActive(root.taskType);
    });
    host.appendChild(tab);
  });
}

function renderTrees() {
  DATA.roots.forEach(function (root) {
    const pane = el('div', 'tree-pane-content');
    pane.dataset.type = root.taskType;
    pane.appendChild(buildNode(root.tree));
    treeHost.appendChild(pane);
  });
}

function activePane() {
  return treeHost.querySelector('.tree-pane-content[data-type="' + activeType + '"]');
}

function setActive(type) {
  activeType = type;
  document.querySelectorAll('.tab').forEach(function (tab) {
    tab.classList.toggle('active', tab.dataset.type === type);
  });
  document.querySelectorAll('.tree-pane-content').forEach(function (pane) {
    pane.classList.toggle('active', pane.dataset.type === type);
  });
  searchInput.value = '';
  activePane().querySelectorAll('.node').forEach(function (node) {
    node.classList.remove('hidden');
  });
  const root = DATA.roots.filter(function (item) {
    return item.taskType === type;
  })[0];
  showDetail(root.tree);
}

function setAllCollapsed(collapsed) {
  activePane().querySelectorAll('.node').forEach(function (node) {
    const childWrap = node.querySelector(':scope > .children');
    if (!childWrap) return;
    node.classList.toggle('collapsed', collapsed);
    const caret = node.querySelector(':scope > .row > .caret');
    if (caret) caret.textContent = collapsed ? '▸' : '▾';
  });
}

function filterNode(nodeEl, query) {
  const row = nodeEl.querySelector(':scope > .row');
  const selfHit = row && row.dataset.search.indexOf(query) !== -1;
  let childHit = false;
  const childWrap = nodeEl.querySelector(':scope > .children');
  if (childWrap) {
    for (const child of childWrap.children) {
      if (filterNode(child, query)) childHit = true;
    }
  }
  const visible = selfHit || childHit;
  nodeEl.classList.toggle('hidden', !visible);
  if (childHit) {
    nodeEl.classList.remove('collapsed');
    const caret = row.querySelector('.caret');
    if (caret) caret.textContent = '▾';
  }
  return visible;
}

function applySearch() {
  const pane = activePane();
  const query = searchInput.value.trim().toLowerCase();
  if (!query) {
    pane.querySelectorAll('.node').forEach(function (node) {
      node.classList.remove('hidden');
    });
    return;
  }
  filterNode(pane.firstElementChild, query);
}

function renderCatalog() {
  const host = document.getElementById('catalog');
  DATA.phases.forEach(function (phase) {
    const items = DATA.operators.filter(function (op) {
      return op.phase === phase;
    });
    if (!items.length) return;

    const card = el('div', 'phase-card');
    const title = el('h3', 'phase-title');
    const dot = el('span', 'phase-dot');
    dot.style.background = PHASE_COLOR[phase] || '#98a2b3';
    title.appendChild(dot);
    title.appendChild(document.createTextNode(phase));
    card.appendChild(title);

    items.forEach(function (op) {
      const item = el('div', 'op-item');
      const name = el('div', 'op-name', op.label + ' ');
      name.appendChild(el('span', 'code', op.name));
      item.appendChild(name);
      item.appendChild(el('div', 'op-meta', op.resource + ' · ' + op.duration));
      card.appendChild(item);
    });
    host.appendChild(card);
  });
}

document.querySelectorAll('[data-action]').forEach(function (button) {
  button.addEventListener('click', function () {
    setAllCollapsed(button.dataset.action === 'collapse');
  });
});
searchInput.addEventListener('input', applySearch);

document.getElementById('stat-tasks').textContent = DATA.stats.tasks;
document.getElementById('stat-operators').textContent = DATA.stats.operators;
document.getElementById('stat-time').textContent = '生成于 ' + DATA.generatedAt;

renderTabs();
renderTrees();
renderCatalog();
setActive(activeType);
</script>
</body>
</html>
"""


def render_html(payload):
    data_json = json.dumps(payload, ensure_ascii=False).replace('</', '<\\/')
    phase_json = json.dumps(PHASE_COLORS, ensure_ascii=False)
    return (
        HTML_TEMPLATE
        .replace('/*__DATA__*/', data_json)
        .replace('/*__PHASE_COLORS__*/', phase_json)
    )


# ==================== 入口 ====================

def generate(case_dir=DEFAULT_CASE_DIR, output_path=None):
    """读取声明并写出 HTML，返回输出路径。"""
    case_dir = os.path.abspath(case_dir)
    methods, operators = _load_registries(case_dir)
    payload = build_payload(methods, operators)

    if output_path is None:
        stamp = datetime.datetime.now().strftime('%m%d_%H_%M_%S')
        output_path = os.path.join(case_dir, 'domain_tree_%s.html' % stamp)

    with open(output_path, 'w', encoding='utf-8') as handle:
        handle.write(render_html(payload))
    return output_path


def main(argv=None):
    parser = argparse.ArgumentParser(description='导出 HTN 声明结构为树形 HTML')
    parser.add_argument(
        'case_dir', nargs='?', default=DEFAULT_CASE_DIR,
        help='case 目录，默认 case/case_unified_t123',
    )
    parser.add_argument('-o', '--output', default=None, help='输出 HTML 路径')
    args = parser.parse_args(argv)

    output_path = generate(args.case_dir, args.output)
    print('HTML:', output_path)
    return output_path


if __name__ == '__main__':
    main()
