"""Tests for the skill's scripts/resources.py. Files in a temporary directory stand in for /proc and /sys."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from test_render import resources

GB = 1 << 30


class DiscoveryTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        patch = mock.patch.object(os, 'sched_getaffinity', lambda _: set(range(14)), create=True)
        patch.start()
        self.addCleanup(patch.stop)

    def write(self, **files):
        for name, text in files.items():
            path = self.root / name.replace('__', '/').replace('_dot_', '.')
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)

    def host(self, cgroup='0::/a/b\n'):
        self.write(proc__meminfo='MemTotal:       16777216 kB\nMemFree: 1 kB\nMemAvailable:    8388608 kB\n', proc__self__cgroup=cgroup)

    def test_computer_without_limits(self):
        self.host()
        self.write(sys__fs__cgroup__a__b__cpu_dot_max='max 100000\n', sys__fs__cgroup__a__b__memory_dot_max='max\n')
        self.assertEqual(resources.cpu_capacity(self.root), 14)
        self.assertEqual(resources.memory(self.root), {'total_bytes': 16 * GB, 'available_bytes': 8 * GB})

    def test_limits_of_a_control_group_and_its_parents(self):
        self.host()
        self.write(sys__fs__cgroup__a__cpu_dot_max='250000 100000\n', sys__fs__cgroup__a__b__cpu_dot_max='max 100000\n',
                   sys__fs__cgroup__a__memory_dot_max=str(4 * GB), sys__fs__cgroup__a__memory_dot_current=str(3 * GB),
                   sys__fs__cgroup__a__memory_dot_stat=f'anon 1\ninactive_file {GB}\n')
        self.assertEqual(resources.cpu_capacity(self.root), 2.5)
        self.assertEqual(resources.memory(self.root), {'total_bytes': 4 * GB, 'available_bytes': 2 * GB})

    def test_version_1_in_a_container(self):
        self.host('5:memory:/docker/x\n4:cpu,cpuacct:/docker/x\n')
        self.write(sys__fs__cgroup__cpu__cpu_dot_cfs_quota_us='400000\n', sys__fs__cgroup__cpu__cpu_dot_cfs_period_us='100000\n',
                   sys__fs__cgroup__memory__memory_dot_limit_in_bytes=str(2 * GB), sys__fs__cgroup__memory__memory_dot_usage_in_bytes=str(GB))
        self.assertEqual(resources.cpu_capacity(self.root), 4)
        self.assertEqual(resources.memory(self.root)['available_bytes'], GB)

    def test_unavailable_values_are_none(self):
        self.assertEqual(resources.memory(self.root), {'total_bytes': None, 'available_bytes': None})
        self.assertIsNone(resources.cpu_times(self.root))
        self.assertIsNone(resources.cpu_percent(None, (1, 1)))
        self.write(proc__stat='cpu  10 0 10 70 10 0 0 0 0 0\ncpu0 1\n')
        self.assertEqual(resources.cpu_times(self.root), (100, 80))
        self.assertEqual(resources.cpu_percent((100, 80), (200, 130)), 50.0)

    def test_sampling_is_cheap(self):
        began = time.monotonic()
        for _ in range(100):
            resources.cpu_times()
            resources.memory()
        self.assertLess(time.monotonic() - began, 1, 'one sample for each second must take less than 1% of the time')


@unittest.skipUnless(Path('/proc/self/task').is_dir(), 'needs /proc')
class ProcessTreeTest(unittest.TestCase):
    def test_processes_in_the_sandbox_are_measured(self):
        """The counters of the parent process miss the memory of a process in bubblewrap."""
        code = 'x = bytearray(200 << 20); import time; end = time.process_time() + 0.3\nwhile time.process_time() < end: pass\nprint("ready", flush=True); time.sleep(30)'
        command = [sys.executable, '-c', code]
        if shutil.which('bwrap'):
            command = ['bwrap', '--unshare-all', '--die-with-parent', '--ro-bind', '/', '/', '--proc', '/proc', *command]
        process = subprocess.Popen(command, stdout=subprocess.PIPE)
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        process.stdout.readline()
        tree = resources.ProcessTree(process.pid)
        self.assertEqual(tree.result(), {'cpu_time_ms': None, 'peak_process_rss_bytes': None, 'observed_processes': None})
        tree.sample()
        self.assertGreater(tree.result()['peak_process_rss_bytes'], 200 << 20)
        self.assertGreaterEqual(tree.result()['cpu_time_ms'], 300)


class PolicyTest(unittest.TestCase):
    def limit(self, requested=None, pending=20, capacity=14, available=60 * GB, need=GB, total=64 * GB):
        return resources.worker_limit(requested, pending, capacity, {'total_bytes': total, 'available_bytes': available}, need)

    def test_smallest_limit_decides(self):
        self.assertEqual(self.limit(), (int(14 * resources.WORKERS_PER_CPU), 'cpu'))
        self.assertEqual(self.limit(capacity=1.5)[0], max(1, int(1.5 * resources.WORKERS_PER_CPU)))
        self.assertEqual(self.limit(available=4 * GB, total=8 * GB), (3, 'memory'))
        self.assertEqual(self.limit(available=0), (1, 'memory'))
        self.assertEqual(self.limit(pending=2), (2, 'pending_scenes'))

    def test_unknown_values_use_a_fallback(self):
        self.assertEqual(self.limit(capacity=None, available=None), (resources.FALLBACK_WORKERS, 'fallback'))
        self.assertEqual(self.limit(available=None)[1], 'cpu')

    def test_request_is_kept(self):
        self.assertEqual(self.limit(requested=12, available=GB), (12, 'requested'))
        self.assertEqual(self.limit(requested=12, pending=3), (3, 'pending_scenes'))

    def test_admission(self):
        self.assertTrue(resources.admits(None, GB, GB, 5, True))
        self.assertTrue(resources.admits(2 * GB, GB, GB, 0, False))
        self.assertFalse(resources.admits(2 * GB, GB, GB, 1, False), 'a new render will still grow')
        self.assertFalse(resources.admits(2 * GB, GB, GB, 0, True), 'after a pause, more memory must be free')
        self.assertTrue(resources.admits(2.25 * GB, GB, GB, 0, True))


if __name__ == '__main__':
    unittest.main()
