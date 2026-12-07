"""最小 HTN 搜索：按任务顺序枚举目标机位候选，Z3 增量判可行。

与 TIR_Pyhop 的对应关系：
- `decompose` 相当于 search_methods；
- `candidates` 相当于 _build_candidates；
- 每次候选尝试 push / 失败 pop，相当于 _apply_candidate；
- 全部任务分配完毕即得到可行计划。
"""


def solve(engine, tasks, candidates_fn, state):
    """返回 {task_key: slot}；无解返回 None。

    成功分支不 pop，engine 的栈里保留整条解，供 model_times 提取。
    """
    assignment = {}

    def dfs(index):
        if index == len(tasks):
            return True

        task = tasks[index]
        key = task['key']
        for slot in candidates_fn(state, task):
            if slot in assignment.values():
                continue

            engine.push()
            engine.assign(key, slot, assignment)
            if engine.check():
                assignment[key] = slot
                if dfs(index + 1):
                    return True
                del assignment[key]
            engine.pop()
        return False

    if not dfs(0):
        return None
    return dict(assignment)
