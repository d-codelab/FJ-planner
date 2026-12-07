"""增量式 Z3 时空约束引擎。

设计要点：
- 时间与资源约束统一进一个 Solver；
- 与 HTN 的 DFS 对齐：分支 push()，失败 pop()，成功分支保留；
- 基础约束（时长、窗口、结构性先后、牵引车容量）只加一次；
- 机位互斥与干涉依赖"谁占了哪个位"，在每次 assign 时增量加入。
"""

import z3


class Z3Engine:
    def __init__(self, horizon, interference=None):
        self.horizon = horizon  # 规划时间上界，所有任务的结束时间都必须 <= horizon
        self.interference = {k: tuple(v) for k, v in (interference or {}).items()}
        self.solver = z3.Solver()

        self.vars = {}          # key -> (S, E)
        self.tasks = {}         # key -> duration，E = S + duration
        self.precedences = []   # [(before_key, after_key)]，E[before] <= S[after]
        self.pool = []          # 共享容量资源的成员
        self.pool_capacity = 0

    # ------------------------------------------------------------------
    # 变量与基础约束
    # ------------------------------------------------------------------
    def _var(self, key):
        if key not in self.vars:
            self.vars[key] = (z3.Int('S_%s' % key), z3.Int('E_%s' % key))
        return self.vars[key]

    def _interferes(self, slot_a, slot_b):
        return (slot_b in self.interference.get(slot_a, ())
                or slot_a in self.interference.get(slot_b, ()))

    def declare(self, tasks, precedences, pool_keys, pool_capacity):
        """声明全部任务与结构性约束。只调用一次。"""
        self.tasks = {t['key']: t['duration'] for t in tasks}
        self.precedences = list(precedences)
        self.pool = list(pool_keys)
        self.pool_capacity = pool_capacity

        for key in self.tasks:
            self._var(key)
        self._add_time_constraints(self.solver)
        self._add_pool_constraints(self.solver)

    def _add_time_constraints(self, solver):
        for key, duration in self.tasks.items():
            s, e = self._var(key)
            solver.add(s >= 0, e <= self.horizon, e == s + duration)
        for before, after in self.precedences:
            solver.add(self._var(before)[1] <= self._var(after)[0])

    def _add_pool_constraints(self, solver):
        """共享容量：负载只在任务开始/结束处变化，故在每个开始点检查。"""
        if not self.pool:
            return
        for k in self.pool:
            sk, _ = self._var(k)
            load = z3.Sum([
                z3.If(z3.And(self._var(j)[0] <= sk, sk < self._var(j)[1]), 1, 0)
                for j in self.pool
            ])
            solver.add(load <= self.pool_capacity)

    def _add_assignment_constraints(self, solver, assignment):
        items = list(assignment.items())
        for i in range(len(items)):
            a, slot_a = items[i]
            for j in range(i + 1, len(items)):
                b, slot_b = items[j]
                if slot_a == slot_b or self._interferes(slot_a, slot_b):
                    solver.add(z3.Or(self._var(a)[1] <= self._var(b)[0],
                                     self._var(b)[1] <= self._var(a)[0]))

    # ------------------------------------------------------------------
    # 搜索分支
    # ------------------------------------------------------------------
    def push(self):
        self.solver.push()

    def pop(self):
        self.solver.pop()

    def assign(self, key, slot, prior_assignment):
        """把 key 绑到 slot，并与已分配任务加互斥/干涉约束。"""
        s, e = self._var(key)
        for other, other_slot in prior_assignment.items():
            if other_slot == slot or self._interferes(slot, other_slot):
                other_s, other_e = self._var(other)
                self.solver.add(z3.Or(other_e <= s, e <= other_s))

    def check(self):
        return self.solver.check() == z3.sat

    def model_times(self, keys=None):
        if self.solver.check() != z3.sat:
            return None
        model = self.solver.model()
        keys = list(self.tasks) if keys is None else list(keys)
        return {
            key: (model.eval(self._var(key)[0]).as_long(),
                  model.eval(self._var(key)[1]).as_long())
            for key in keys
        }

    def explain(self):
        """返回当前冲突的约束标签（unsat core 的简化版）。"""
        return self.solver.unsat_core()

    # ------------------------------------------------------------------
    # 终局优化：固定机位分配，最小化 makespan + 外侧优先软约束
    # ------------------------------------------------------------------
    def optimize_fixed(self, assignment, outer_slots=(), inner_slots=(),
                       preference_weight=5, timeout_ms=5000):
        opt = z3.Optimize()
        opt.set('timeout', timeout_ms)

        self._add_time_constraints(opt)
        self._add_pool_constraints(opt)
        self._add_assignment_constraints(opt, assignment)

        makespan = z3.Int('makespan')
        for key in assignment:
            opt.add(makespan >= self._var(key)[1])
        opt.minimize(makespan)

        outer = [k for k, s in assignment.items() if s in outer_slots]
        inner = [k for k, s in assignment.items() if s in inner_slots]
        for ko in outer:
            for ki in inner:
                opt.add_soft(self._var(ko)[0] <= self._var(ki)[0],
                             weight=preference_weight)

        if opt.check() != z3.sat:
            return None
        model = opt.model()
        return {
            key: (model.eval(self._var(key)[0]).as_long(),
                  model.eval(self._var(key)[1]).as_long())
            for key in assignment
        }
