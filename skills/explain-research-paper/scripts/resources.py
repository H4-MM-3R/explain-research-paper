"""CPU and memory that this process can use, and the number of renders that fit. See references/performance.md.

A value that the system does not report is None, never a guess.
"""
from __future__ import annotations

import os
from pathlib import Path

MB = 1024 * 1024
SAMPLE_SECONDS = 1.0
# A new render needs some time to reach its full memory use.
SETTLE_SECONDS = 15.0
# With 14 CPUs, 8 renders were faster than 4 for drafts and for final clips. More were not tested.
WORKERS_PER_CPU = 0.6
FALLBACK_WORKERS = 2


def read(path):
    try:
        return Path(path).read_text(encoding='utf-8', errors='replace')
    except OSError:
        return None


def number(text):
    """Parse a limit. "max", -1 and the very large default of cgroup version 1 mean that there is no limit."""
    try:
        value = int((text or '').split()[0])
    except (ValueError, IndexError):
        return None
    return value if 0 <= value < 1 << 60 else None


def cgroup_directories(controller, root):
    """Return the control groups of this process, from its own to the top. Every one of them can set a limit."""
    result = []
    for line in (read(root / 'proc/self/cgroup') or '').splitlines():
        _, controllers, path = line.split(':', 2)
        if controllers == '':  # Version 2
            base = root / 'sys/fs/cgroup'
        elif controller in controllers.split(','):
            base = root / 'sys/fs/cgroup' / controller
        else:
            continue
        directory = base / path.strip('/')
        while True:  # In a container, the path of the host does not exist, but the top does.
            result.append(directory)
            if directory == base:
                break
            directory = directory.parent
    return result


def cpu_capacity(root=Path('/')):
    """Return the number of CPUs that this process can use, after its affinity and its quota."""
    try:
        capacity = float(len(os.sched_getaffinity(0)))
    except (AttributeError, OSError):
        capacity = float(os.cpu_count() or 0) or None
    for directory in cgroup_directories('cpu', root):
        fields = (read(directory / 'cpu.max') or '').split()
        quota, period = fields if len(fields) == 2 else (read(directory / 'cpu.cfs_quota_us'), read(directory / 'cpu.cfs_period_us'))
        quota, period = number(quota), number(period)
        if quota and period:
            capacity = min(capacity or float('inf'), quota / period)
    return capacity


def memory(root=Path('/')):
    """Return total and available bytes. A limit of a control group replaces larger values of the computer."""
    fields = {}
    for line in (read(root / 'proc/meminfo') or '').splitlines():
        name, _, value = line.partition(':')
        fields[name] = number(value)
    total, available = (None if fields.get(k) is None else fields[k] * 1024 for k in ('MemTotal', 'MemAvailable'))
    for directory in cgroup_directories('memory', root):
        limit = number(read(directory / 'memory.max') or read(directory / 'memory.limit_in_bytes'))
        used = number(read(directory / 'memory.current') or read(directory / 'memory.usage_in_bytes'))
        if limit is None or used is None:
            continue
        # The system can release file pages that are not in use.
        cache = next((number(line.split()[1]) for line in (read(directory / 'memory.stat') or '').splitlines()
                      if line.split()[0] in ('inactive_file', 'total_inactive_file')), 0) or 0
        total = min(total or limit, limit)
        free = max(0, limit - used + cache)
        available = free if available is None else min(available, free)
    return {'total_bytes': total, 'available_bytes': available}


def cpu_times(root=Path('/')):
    """Return (all, idle) CPU time of the computer since its start, or None."""
    fields = (read(root / 'proc/stat') or '').split('\n', 1)[0].split()
    if len(fields) < 6 or fields[0] != 'cpu':
        return None
    values = [int(v) for v in fields[1:9]]
    return sum(values), values[3] + values[4]


def cpu_percent(before, after):
    """Return the CPU use of the computer between two results of cpu_times()."""
    if not before or not after or after[0] <= before[0]:
        return None
    return round(100 * (1 - (after[1] - before[1]) / (after[0] - before[0])), 1)


class ProcessTree:
    """CPU time and memory of a process and its descendants, from samples.

    The sandbox hides its processes from the usual counters of the parent, so this reads /proc. The memory value of each process is
    its peak as the kernel measured it. A process that starts and ends between two samples is not seen.
    """

    def __init__(self, pid, root=Path('/')):
        self.pid, self.proc, self.cpu, self.peak = pid, root / 'proc', {}, None

    def sample(self):
        queue = [self.pid]
        while queue:
            pid = queue.pop()
            queue += [int(p) for p in (read(self.proc / f'{pid}/task/{pid}/children') or '').split()]
            fields = (read(self.proc / f'{pid}/stat') or '').rpartition(')')[2].split()
            if len(fields) < 20:
                continue  # The process has ended.
            # The start time tells a new process with the same ID apart.
            self.cpu[pid, fields[19]] = (int(fields[11]) + int(fields[12])) / os.sysconf('SC_CLK_TCK')
            peak = next((number(line.split(':')[1]) for line in (read(self.proc / f'{pid}/status') or '').splitlines()
                         if line.startswith('VmHWM:')), None)
            if peak is not None:
                self.peak = max(self.peak or 0, peak * 1024)

    def result(self):
        return {'cpu_time_ms': round(sum(self.cpu.values()) * 1000) if self.cpu else None, 'peak_process_rss_bytes': self.peak,
                'observed_processes': len(self.cpu) or None}


# --- Policy -----------------------------------------------------------------------

def reserve(total):
    """Return the memory that renders must leave free for the rest of the computer."""
    return max(512 * MB, (total or 0) // 10)


def worker_limit(requested, pending, capacity, state, need):
    """Return the number of renders at the same time, and what decided it. An explicit request is never increased."""
    if requested:
        return min(requested, max(1, pending)), 'requested' if requested <= pending else 'pending_scenes'
    limits = {'pending_scenes': max(1, pending)}
    limits['cpu' if capacity else 'fallback'] = max(1, int(capacity * WORKERS_PER_CPU)) if capacity else FALLBACK_WORKERS
    if state['available_bytes'] is not None:
        limits['memory'] = max(1, (state['available_bytes'] - reserve(state['total_bytes'])) // need)
    reason = min(limits, key=limits.get)
    return limits[reason], reason


def admits(available, need, reserved, growing, paused):
    """Decide if memory permits one more render. Renders that started recently will still use more than they do now.

    After a pause, a little more memory must be free, so that the decision does not change all the time.
    """
    if available is None:
        return True
    return available - need * (growing + 1) >= reserved + (need // 4 if paused else 0)
