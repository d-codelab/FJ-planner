"""规划搜索日志：把搜索进度、失败原因和高频任务汇总写入文本文件。

只由 TIR_Pyhop 在显式传入 log_path 时启用；未启用时没有额外开销。
"""

from __future__ import annotations

import time
from collections import Counter


class SearchLimitExceeded(RuntimeError):
    """搜索节点超过 max_nodes 时抛出。"""


def _short(value, limit=120):
    text = repr(value)
    if len(text) <= limit:
        return text
    return text[:limit - 3] + '...'


def task_brief(task):
    if not isinstance(task, dict):
        return _short(task)
    name = task.get('TaskName', '?')
    params = task.get('Parameters') or ()
    parts = [_short(value, 70) for value in params[:3]]
    if len(params) > 3:
        parts.append('...')
    return '%s(%s)' % (name, ', '.join(parts))


class SearchLog:
    def __init__(self, path, summary_every=200, detail=False,
                 max_nodes=None, max_failure_lines=20000):
        self.path = path
        self.fh = open(path, 'w', encoding='utf-8', buffering=1)
        self.start = time.perf_counter()
        self.last_progress_at = 0.0
        self.summary_every = max(1, int(summary_every or 1))
        self.detail = bool(detail)
        self.max_nodes = max_nodes
        self.max_failure_lines = int(max_failure_lines or 0)
        self.nodes = 0
        self.failures = Counter()
        self.task_attempts = Counter()
        self.failure_lines = 0
        self._truncated = False

    def elapsed(self):
        return time.perf_counter() - self.start

    def write(self, line):
        self.fh.write(line + '\n')
        self.fh.flush()

    def header(self, state_name='', task_type='', task_count=0):
        self.write('# TIR_Pyhop search log')
        self.write('# state=%s task_type=%s root_tasks=%s' % (
            state_name, task_type, task_count))
        self.write('# summary_every=%s detail=%s max_nodes=%s' % (
            self.summary_every, self.detail, self.max_nodes))

    def tick(self):
        self.nodes += 1
        if self.max_nodes is not None and self.nodes > self.max_nodes:
            raise SearchLimitExceeded(
                'search nodes %d exceeded max_nodes %d' % (
                    self.nodes, self.max_nodes))
        return self.nodes

    def note_task(self, task_name):
        self.task_attempts[task_name] += 1

    def failure(self, depth, task, reason, detail=''):
        name = task.get('TaskName', '?') if isinstance(task, dict) else str(task)
        self.failures[(name, reason)] += 1
        if self.failure_lines >= self.max_failure_lines:
            if not self._truncated:
                self.write(
                    '# failure lines truncated at %d; remaining failures are '
                    'only counted in summaries' % self.max_failure_lines)
                self._truncated = True
            return
        line = 'FAIL t=%.3f node=%d depth=%s task=%s reason=%s' % (
            self.elapsed(), self.nodes, depth, task_brief(task), reason)
        if detail:
            line += ' detail=' + str(detail).replace('\n', ' ')
        self.write(line)
        self.failure_lines += 1

    def progress(self, depth, plan_len, remaining_len, backtrack_stats):
        now = self.elapsed()
        if not (
            self.nodes == 1
            or self.nodes % self.summary_every == 0
            or now - self.last_progress_at >= 1.0
        ):
            return
        self.last_progress_at = now
        top_failures = self.failures.most_common(6)
        fail_text = ', '.join(
            '%s:%s=%d' % (name, reason, count)
            for (name, reason), count in top_failures
        )
        top_tasks = self.task_attempts.most_common(6)
        task_text = ', '.join(
            '%s=%d' % (name, count) for name, count in top_tasks
        )
        self.write(
            'PROGRESS t=%.3f node=%d depth=%s plan=%s remaining=%s '
            'elapsed=%.3f backtracks=%s failures=%d top_failures=[%s] '
            'top_tasks=[%s]' % (
                self.elapsed(), self.nodes, depth, plan_len, remaining_len,
                self.elapsed(), backtrack_stats, sum(self.failures.values()),
                fail_text, task_text,
            ))

    def finish(self, status, plan_len=None):
        self.write(
            'END status=%s t=%.3f node=%d elapsed=%.3f plan_len=%s '
            'failures=%d top_failures=[%s] top_tasks=[%s]' % (
                status, self.elapsed(), self.nodes, self.elapsed(), plan_len,
                sum(self.failures.values()),
                ', '.join(
                    '%s:%s=%d' % (name, reason, count)
                    for (name, reason), count in self.failures.most_common(10)
                ),
                ', '.join(
                    '%s=%d' % (name, count)
                    for name, count in self.task_attempts.most_common(10)
                ),
            ))

    def close(self):
        if self.fh is not None:
            try:
                self.fh.flush()
            finally:
                self.fh.close()
                self.fh = None
