"""Tests for the skill's scripts/runlog.py. Small Python commands stand in for renders."""
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / 'skills' / 'explain-research-paper' / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import runlog  # noqa: E402

OK = 'print("rendered")'


class RunlogTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='job with spaces ')
        self.addCleanup(temporary.cleanup)
        self.job = Path(temporary.name).resolve() / 'paper 1'
        self.run_dir = self.init()

    def cli(self, *args):
        return subprocess.run([sys.executable, str(SCRIPTS / 'runlog.py'), *map(str, args)],
                              capture_output=True, text=True, timeout=60)

    def init(self):
        result = self.cli('init', '--job-dir', self.job)
        self.assertEqual(result.returncode, 0, result.stderr)
        return Path(result.stdout.strip())

    def exec_args(self, code, *options, scene='01', stage='render_draft'):
        scene_options = ['--scene', scene] if scene else []
        return ['exec', '--run-dir', self.run_dir, '--stage', stage, *scene_options, *options,
                '--', sys.executable, '-c', code]

    def render(self, code, *options, **kwargs):
        return self.cli(*self.exec_args(code, *options, **kwargs))

    def events(self, **match):
        lines = (self.run_dir / 'events.jsonl').read_text(encoding='utf-8').splitlines()
        events = [json.loads(line) for line in lines]
        return [e for e in events if all(e[k] == v for k, v in match.items())]

    def log(self, scene='01', attempt=1, stage='render_draft'):
        return self.run_dir / stage / scene / f'attempt-{attempt:03}.log'

    def summary(self):
        result = self.cli('summary', '--run-dir', self.run_dir)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(list(self.run_dir.glob('.summary*')), [])
        return (json.loads((self.run_dir / 'summary.json').read_text(encoding='utf-8')),
                (self.run_dir / 'summary.md').read_text(encoding='utf-8'))

    def wait_for(self, condition):
        deadline = time.monotonic() + 20
        while not condition():
            self.assertLess(time.monotonic(), deadline, 'condition not reached')
            time.sleep(0.02)

    # Runs and events

    def test_runs_of_one_paper_are_separate(self):
        self.render(OK)
        before = (self.run_dir / 'events.jsonl').read_bytes()
        other = self.init()
        self.assertNotEqual(other, self.run_dir)
        self.assertEqual(other.parent, self.job / 'logs')
        self.assertEqual((self.run_dir / 'events.jsonl').read_bytes(), before)
        self.assertTrue(self.log().exists())

    def test_events_follow_the_schema(self):
        self.render(OK)
        events = self.events()
        self.assertEqual([e['event'] for e in events], ['start', 'start', 'finish'])
        for event in events:
            self.assertEqual(tuple(event), runlog.FIELDS)
            self.assertEqual(event['schema_version'], 1)
            self.assertEqual(event['run_id'], self.run_dir.name)
            self.assertTrue(event['timestamp'].endswith('Z'))
        self.assertEqual(len({e['event_id'] for e in events}), 3)
        self.assertIsNone(events[1]['elapsed_ms'])
        self.assertIsNone(events[1]['exit_code'])
        self.assertIn('cpu_count', events[0]['metadata'])

    def test_manual_stage_is_measured_and_ends_once(self):
        ids = [self.cli('start', '--run-dir', self.run_dir, '--stage', s).stdout.strip()
               for s in ('lesson_planning', 'paper_analysis')]
        for operation in reversed(ids):
            self.assertEqual(self.cli('finish', '--run-dir', self.run_dir, '--operation-id', operation).returncode, 0)
        for operation, stage in zip(ids, ('lesson_planning', 'paper_analysis')):
            start, finish = self.events(operation_id=operation)
            self.assertEqual((start['stage'], finish['stage'], finish['event']), (stage, stage, 'finish'))
            self.assertGreaterEqual(finish['elapsed_ms'], 0)
        for operation in (ids[0], 'op-missing'):
            self.assertEqual(self.cli('finish', '--run-dir', self.run_dir, '--operation-id', operation).returncode, 125)
        self.assertEqual(len(self.events()), 5)

    def test_line_cut_by_a_crash_does_not_damage_later_events(self):
        with open(self.run_dir / 'events.jsonl', 'ab') as f:
            f.write(b'{"schema_version": 1, "time')
        self.assertEqual(self.render(OK).returncode, 0)
        summary, _ = self.summary()
        self.assertEqual(summary['run']['malformed_lines'], 1)
        self.assertEqual(summary['scenes'][0]['final_status'], 'success')

    # Subprocess wrapper

    def test_success_captures_stdout_and_stderr(self):
        result = self.render('import sys; print("to stdout"); print("to stderr", file=sys.stderr)')
        self.assertEqual(result.returncode, 0)
        self.assertIn('to stdout', self.log().read_text())
        self.assertIn('to stderr', self.log().read_text())
        start, finish = self.events(scene_id='01')
        self.assertEqual(start['operation_id'], finish['operation_id'])
        self.assertEqual((finish['event'], finish['status'], finish['exit_code']), ('finish', 'success', 0))
        self.assertGreaterEqual(finish['elapsed_ms'], 0)
        self.assertEqual(finish['log_path'], 'render_draft/01/attempt-001.log')

    def test_failures_are_categorized_and_exit_code_is_returned(self):
        self.assertEqual(self.render('raise SystemExit(7)').returncode, 7)
        self.assertEqual(self.render('raise ValueError("bad shape")').returncode, 1)
        errors = self.events(event='error')
        self.assertEqual([(e['exit_code'], e['error_type']) for e in errors],
                         [(7, 'nonzero_exit'), (1, 'python_exception')])

    def test_command_that_cannot_start(self):
        plain = self.job / 'not executable'
        plain.write_text('x')
        for command, code, error in (('no-such-tool-xyz', 127, 'executable_not_found'),
                                     (plain, 126, 'permission_denied')):
            result = self.cli('exec', '--run-dir', self.run_dir, '--stage', 'merge', '--', command)
            self.assertEqual(result.returncode, code)
            event = self.events(event='error')[-1]
            self.assertEqual((event['error_type'], event['exit_code']), (error, None))

    def test_timeout_keeps_output(self):
        result = self.render('import time; print("partial", flush=True); time.sleep(60)', '--timeout', '2')
        self.assertEqual(result.returncode, 124)
        self.assertEqual(self.events(event='error')[0]['error_type'], 'timeout')
        self.assertIn('partial', self.log().read_text())

    @unittest.skipUnless(os.name == 'posix', 'POSIX signals')
    def test_interruption_is_recorded_and_stops_the_command(self):
        code = 'import os, time; print(os.getpid(), flush=True); time.sleep(60)'
        wrapper = subprocess.Popen([sys.executable, str(SCRIPTS / 'runlog.py'), *map(str, self.exec_args(code))],
                                   stderr=subprocess.DEVNULL)
        self.wait_for(lambda: self.log().exists() and self.log().read_text().endswith('\n'))
        child = int(self.log().read_text())
        wrapper.send_signal(signal.SIGTERM)
        self.assertEqual(wrapper.wait(20), 128 + signal.SIGTERM)
        event = self.events(event='error')[0]
        self.assertEqual((event['status'], event['error_type']), ('interrupted', 'interrupted'))
        self.assertTrue(self.log().read_text().startswith(f'{child}\n'))
        with self.assertRaises(ProcessLookupError):
            os.kill(child, 0)

    def test_duplicate_attempt_is_refused_without_running(self):
        self.render('print("original")', '--attempt', '1')
        marker = self.job / 'ran'
        result = self.render(f'open({str(marker)!r}, "w")', '--attempt', '1')
        self.assertEqual(result.returncode, 125)
        self.assertFalse(marker.exists())
        self.assertIn('original', self.log().read_text())
        self.assertEqual(len(self.events(scene_id='01')), 2)

    def test_invalid_arguments_use_the_wrapper_status(self):
        for options in (dict(scene='../escape'), dict(scene=None), dict(stage='unknown')):
            self.assertEqual(self.render(OK, **options).returncode, 125)
        self.assertEqual(self.render(OK, '--attempt', '0').returncode, 125)
        self.assertEqual(len(self.events()), 1)

    # Concurrency

    def test_concurrent_event_writes_from_processes(self):
        code = (f'import sys; sys.path.insert(0, {str(SCRIPTS)!r}); import runlog\n'
                'run = runlog.Run(sys.argv[1])\n'
                'for i in range(50): run.append(stage="setup", event="metric", metadata={"n": i, "pad": "x" * 900})')
        writers = [subprocess.Popen([sys.executable, '-c', code, str(self.run_dir)]) for _ in range(8)]
        self.assertEqual([w.wait(60) for w in writers], [0] * 8)
        events = self.events(event='metric')
        self.assertEqual(len(events), 400)
        self.assertEqual(len({e['event_id'] for e in events}), 400)

    def test_concurrent_scenes_overlap_and_attempts_do_not_collide(self):
        scenes = ['01', '02', '03', '03', '03', '03']
        with ThreadPoolExecutor(len(scenes)) as pool:
            results = list(pool.map(lambda s: self.render('import time; time.sleep(1.5)', scene=s), scenes))
        self.assertEqual([r.returncode for r in results], [0] * len(scenes))
        self.assertEqual(sorted(e['attempt'] for e in self.events(scene_id='03', event='finish')), [1, 2, 3, 4])
        summary, _ = self.summary()
        stage = next(s for s in summary['stages'] if s['stage'] == 'render_draft')
        self.assertEqual(stage['successful'], len(scenes))
        self.assertGreaterEqual(stage['aggregate_ms'], 1500 * len(scenes))
        self.assertLess(stage['active_wall_ms'], stage['aggregate_ms'])

    # Metadata and privacy

    def test_render_and_merge_metadata(self):
        source, clips = self.job / 'my scene.py', self.job / 'clips'
        source.write_text('scene')
        clips.mkdir()
        (clips / '01.mp4').write_bytes(b'1234')
        output = self.job / 'out.mp4'
        write = f'open({str(output)!r}, "wb").write(b"abc")'
        self.render(write, '--source', source, '--output', output)
        self.render(OK, '--output', output, scene='02')
        self.render(OK, '--input-dir', clips, scene=None, stage='merge')
        first, stale, merge = [e['metadata'] for e in self.events(event='finish')]
        self.assertEqual((first['source_path'], first['output_path']), ('my scene.py', 'out.mp4'))
        self.assertEqual(len(first['source_sha256']), 64)
        self.assertEqual((first['output_bytes'], first['cache_status'], first['duration_s']), (3, 'unknown', None))
        self.assertIsNone(stale['output_bytes'], 'an old file is not output of this command')
        self.assertEqual((merge['input_count'], merge['input_bytes']), (1, 4))

    def test_secrets_are_redacted(self):
        self.cli('exec', '--run-dir', self.run_dir, '--stage', 'merge', '--', sys.executable, '-c', 'pass',
                 '--api-key', 'hunter1', '--token=hunter2', 'DB_PASSWORD=hunter3', '--setenv', 'MY_SECRET', 'hunter4',
                 'https://user:hunter5@example.org/x', 'Authorization: Bearer hunter6', '--author', 'Ada')
        self.cli('event', '--run-dir', self.run_dir, '--type', 'warning', '--stage', 'setup',
                 '--message', 'password=hunter7', '--meta', 'api_key=hunter8', '--meta', 'input_tokens=5')
        text = (self.run_dir / 'events.jsonl').read_text()
        self.assertNotIn('hunter', text)
        self.assertEqual(self.events(event='finish')[0]['command'][-2:], ['--author', 'Ada'])
        self.assertEqual(self.events(event='warning')[0]['metadata']['input_tokens'], 5)

    def test_long_text_is_truncated_quickly(self):
        began = time.monotonic()
        text = runlog.clean_text('password=hunter ' + 'x' * 1_000_000)
        self.assertLess(time.monotonic() - began, 2)
        self.assertNotIn('hunter', text)
        self.assertLess(len(text), 1100)

    # Summary

    def test_summary_of_incomplete_run(self):
        operation = self.cli('start', '--run-dir', self.run_dir, '--stage', 'scene_repair', '--scene', '04').stdout.strip()
        summary, text = self.summary()
        self.assertEqual(summary['run']['status'], 'incomplete')
        for key in ('finished_at', 'total_wall_ms', 'output_path', 'output_duration_s'):
            self.assertIsNone(summary['run'][key])
        stages = {s['stage']: s for s in summary['stages']}
        self.assertEqual((stages['scene_repair']['incomplete'], stages['scene_repair']['successful']), (1, 0))
        self.assertIsNone(stages['merge']['aggregate_ms'])
        self.assertIsNone(summary['scenes'][0]['repair_ms'])
        self.assertIn(operation, text)
        self.assertRegex(text, r'\| merge \| Unmeasured \| Unmeasured')

    def test_failed_run_status(self):
        self.cli('finish', '--run-dir', self.run_dir, '--operation-id', 'run', '--status', 'failed')
        self.assertEqual(self.summary()[0]['run']['status'], 'failed')

    def test_wall_time_counts_overlap_once(self):
        run = runlog.Run(self.run_dir)
        # Seconds: 0-10 and 5-15 overlap, 20-25 is separate.
        with open(run.events_path, 'a') as f:
            for i, (begin, end) in enumerate(((0, 10), (5, 15), (20, 25))):
                base = dict(dict.fromkeys(runlog.FIELDS), stage='render_final', scene_id=f'0{i}', attempt=1,
                            operation_id=f'op-{i}', metadata={})
                f.write(json.dumps({**base, 'event': 'start', 'timestamp': f'2026-01-01T00:00:{begin:02}Z'}) + '\n')
                f.write(json.dumps({**base, 'event': 'finish', 'timestamp': f'2026-01-01T00:00:{end:02}Z',
                                    'status': 'success', 'elapsed_ms': (end - begin) * 1000}) + '\n')
        stage = next(s for s in runlog.summarize(run)['stages'] if s['stage'] == 'render_final')
        self.assertEqual((stage['aggregate_ms'], stage['active_wall_ms'], stage['interval_ms']), (25000, 20000, 25000))

    def test_scene_3_failure_survives_a_successful_retry(self):
        for scene in ('01', '02'):
            self.assertEqual(self.render(f'print("original {scene}")', scene=scene).returncode, 0)
        failed = self.render('raise ValueError("SCENE3-DIAGNOSTIC")', '--attempt', '1', scene='03')
        self.assertEqual(failed.returncode, 1)
        original = self.log('03', 1).read_bytes()
        self.assertEqual(self.render('print("fixed")', '--attempt', '2', scene='03').returncode, 0)
        self.cli('finish', '--run-dir', self.run_dir, '--operation-id', 'run')

        self.assertEqual(self.log('03', 1).read_bytes(), original)
        self.assertIn(b'SCENE3-DIAGNOSTIC', original)
        self.assertEqual(self.log('03', 2).read_text(), 'fixed\n')
        for scene in ('01', '02'):
            self.assertEqual(self.log(scene).read_text(), f'original {scene}\n')
        self.assertEqual([(e['attempt'], e['event']) for e in self.events(scene_id='03')],
                         [(1, 'start'), (1, 'error'), (2, 'start'), (2, 'finish')])

        summary, text = self.summary()
        scene = next(s for s in summary['scenes'] if s['scene_id'] == '03')
        self.assertEqual((scene['attempts'], scene['failed_attempts'], scene['final_status']), (2, 1, 'success'))
        self.assertEqual(summary['run']['status'], 'completed')
        self.assertEqual([(f['scene_id'], f['attempt'], f['exit_code'], f['log_path']) for f in summary['failures']],
                         [('03', 1, 1, 'render_draft/03/attempt-001.log')])
        self.assertIn('render_draft/03/attempt-001.log', text)


if __name__ == '__main__':
    unittest.main()
