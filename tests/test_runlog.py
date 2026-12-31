"""Tests for the skill's scripts/runlog.py. Small Python commands stand in for renders."""
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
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

    def merge(self, code='open(sys.argv[1], "w").write("video")'):
        output = self.job / 'out.mp4'
        return self.cli('exec', '--run-dir', self.run_dir, '--stage', 'merge', '--output', output, '--', sys.executable, '-c',
                        f'import sys; {code}', output)

    def start(self, stage):
        return self.cli('start', '--run-dir', self.run_dir, '--stage', stage).stdout.strip()

    def finish(self, operation, *options):
        return self.cli('finish', '--run-dir', self.run_dir, '--operation-id', operation, *options)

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
        self.assertEqual(summary['run']['invalid_records'], 1)
        self.assertEqual([d['type'] for d in summary['diagnostics']], ['invalid_record'])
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
        self.assertLess(stage['active_ms'], stage['aggregate_ms'])
        self.assertEqual(summary['diagnostics'], [])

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

    def test_scene_3_failure_survives_a_successful_retry(self):
        for scene in ('01', '02'):
            self.assertEqual(self.render(f'print("original {scene}")', scene=scene).returncode, 0)
        failed = self.render('raise ValueError("SCENE3-DIAGNOSTIC")', '--attempt', '1', scene='03')
        self.assertEqual(failed.returncode, 1)
        original = self.log('03', 1).read_bytes()
        self.assertEqual(self.render('print("fixed")', '--attempt', '2', scene='03').returncode, 0)
        self.assertEqual(self.merge().returncode, 0)
        self.assertEqual(self.finish('run').returncode, 0)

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

    # Completion and failures

    def test_run_is_completed_only_with_an_accepted_video(self):
        def refused(text):
            result = self.finish('run')
            self.assertEqual(result.returncode, 125)
            self.assertIn(text, result.stderr)

        refused('no final video')
        self.merge('sys.exit(3)')
        refused('last merge did not succeed')
        self.merge()
        operation = self.start('final_validation')
        refused(f'{operation} has not ended')
        self.finish(operation, '--status', 'failed')
        refused('final validation did not succeed')
        self.finish(self.start('final_validation'))
        (self.job / 'out.mp4').rename(self.job / 'other.mp4')
        refused('final video is missing')
        (self.job / 'other.mp4').rename(self.job / 'out.mp4')
        self.assertEqual(self.finish('run').returncode, 0)
        summary, _ = self.summary()
        self.assertEqual((summary['run']['status'], len(summary['failures']), summary['diagnostics']), ('completed', 2, []))

    def test_open_manual_stage_gives_a_warning(self):
        operation = self.start('visual_qa')
        for result in (self.render(OK), self.merge(), self.cli('start', '--run-dir', self.run_dir, '--stage', 'scene_repair')):
            self.assertEqual(result.returncode, 0)
            self.assertIn(f'visual_qa {operation} is still open', result.stderr)
        self.finish(operation)
        self.assertNotIn('visual_qa', self.render(OK).stderr)

    @unittest.skipUnless(os.name == 'posix', 'POSIX shell')
    def test_output_filter_cannot_hide_a_failure_from_the_log(self):
        code = 'print("DIAGNOSTIC"); raise SystemExit(9)'
        command = [sys.executable, str(SCRIPTS / 'runlog.py'), *map(str, self.exec_args(code))]
        self.assertEqual(self.render(code).returncode, 9)
        filtered = subprocess.run(['sh', '-c', '"$@" 2>&1 | tail -n 1', 'sh', *command], capture_output=True, text=True)
        self.assertEqual(filtered.returncode, 0, 'the shell returns the status of tail')
        self.assertIn('exit 9', filtered.stdout)
        self.assertIn('DIAGNOSTIC', self.log(attempt=2).read_text())
        self.assertEqual([e['exit_code'] for e in self.events(event='error')], [9, 9])
        self.assertEqual(self.finish('run').returncode, 125)

    def test_skill_version(self):
        def environment(name, version=''):
            skill = self.job / name / 'skill'
            shutil.copytree(SCRIPTS, skill / 'scripts', ignore=shutil.ignore_patterns('__pycache__'))
            (skill / 'SKILL.md').write_text(f'---\nname: x\n{version}---\n')
            code = f'import sys, json; sys.path.insert(0, {str(skill / "scripts")!r}); import runlog; print(json.dumps(runlog.environment()))'
            return skill, lambda **env: json.loads(subprocess.run(
                [sys.executable, '-B', '-c', code], capture_output=True, text=True, check=True, env={**os.environ, **env}).stdout)

        skill, read = environment('copied', 'version: 1.2\n')
        without = read(PATH='')
        self.assertEqual((without['skill_version'], without['skill_commit'], without['skill_commit_unavailable']),
                         ('1.2', None, 'Git is not installed'))
        if not shutil.which('git'):
            self.skipTest('needs Git')

        def git(*args):
            return subprocess.run(['git', '-C', str(skill.parent), '-c', 'user.name=x', '-c', 'user.email=x@example.org', *args],
                                  capture_output=True, text=True, check=True).stdout.strip()

        git('init', '-q')
        git('commit', '-q', '--allow-empty', '-m', 'unrelated project')
        other = read()
        self.assertEqual((other['skill_commit'], other['skill_modified']), (None, None))
        self.assertIn('no Git repository', other['skill_commit_unavailable'])
        git('add', '.')
        git('commit', '-q', '-m', 'skill')
        known = read()
        self.assertEqual((known['skill_commit'], known['skill_modified'], known['skill_commit_unavailable']),
                         (git('rev-parse', 'HEAD'), False, None))
        (skill / 'SKILL.md').write_text('changed')
        self.assertTrue(read()['skill_modified'])


class TimingTest(unittest.TestCase):
    """Synthetic logs. Times are in seconds after the start of the run."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.run_log = runlog.Run.create(Path(temporary.name))
        self.run_log.events_path.write_text('')
        self.count = 0

    def event(self, second, stage, event, operation, **fields):
        fields = {'metadata': {}, **fields}
        line = {**dict.fromkeys(runlog.FIELDS), 'schema_version': 1, 'stage': stage, 'event': event, 'operation_id': operation,
                'timestamp': runlog.format_time(datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=second)), **fields}
        with open(self.run_log.events_path, 'a') as f:
            f.write(json.dumps(line) + '\n')

    def operation(self, stage, begin, end, scene=None, operation=None, **fields):
        self.count += 1
        operation = operation or f'op-{self.count}'
        if scene or stage == 'merge':
            fields = {'log_path': f'{stage}/{self.count}.log', **fields}
        self.event(begin, stage, 'start', operation, scene_id=scene, **fields)
        if end is not None:
            self.event(end, stage, 'finish', operation, scene_id=scene, status='success', elapsed_ms=(end - begin) * 1000, **fields)
        return operation

    def summary(self):
        before = self.run_log.events_path.read_bytes()
        runlog.write_summary(self.run_log)
        self.assertEqual(self.run_log.events_path.read_bytes(), before, 'the evidence must not change')
        summary = json.loads((self.run_log.dir / 'summary.json').read_text())
        summary['stages'] = {s['stage']: s for s in summary['stages']}
        return summary

    def times(self, summary, stage):
        return tuple(None if v is None else v / 1000 for v in map(summary['stages'][stage].get, ('active_ms', 'aggregate_ms', 'span_ms')))

    def diagnostics(self, summary):
        return [(d['type'], d['operation_id']) for d in summary['diagnostics']]

    def generation(self):
        for stage, begin, end, *scene in (
                ('run', 0, 100), ('paper_analysis', 0, 10), ('lesson_planning', 10, 20), ('scene_generation', 20, 30),
                ('render_draft', 30, 45, '01'), ('render_draft', 32, 47, '02'), ('visual_qa', 47, 55), ('scene_repair', 55, 60),
                ('render_draft', 60, 65, '02'), ('visual_qa', 65, 70), ('render_final', 70, 85, '01'),
                ('render_final', 72, 87, '02'), ('merge', 87, 90), ('final_validation', 90, 95)):
            self.operation(stage, begin, end, *scene, operation='run' if stage == 'run' else None)

    def test_mandatory_timeline(self):
        self.generation()
        summary = self.summary()
        run = summary['run']
        self.assertEqual([run[k] for k in ('total_wall_ms', 'measured_ms', 'unmeasured_ms', 'stage_overlap_ms')],
                         [100000, 95000, 5000, 0])
        self.assertEqual(self.times(summary, 'render_draft'), (22, 35, 35))
        self.assertEqual(self.times(summary, 'visual_qa'), (13, 13, 23))
        self.assertEqual(self.times(summary, 'render_final'), (17, 30, 17))
        self.assertEqual(self.times(summary, 'merge'), (3, 3, 3))
        self.assertEqual((summary['diagnostics'], summary['stage_overlaps']), ([], []))

    def test_visual_qa_that_stays_open_is_reported(self):
        self.generation()
        wrong = self.operation('visual_qa', 65, 90)
        summary = self.summary()
        self.assertEqual(self.diagnostics(summary), [('suspicious_overlap', wrong)])
        self.assertIn('render_final (17.0 s), merge (3.0 s)', summary['diagnostics'][0]['message'])
        self.assertIn({'stages': ['visual_qa', 'merge'], 'overlap_ms': 3000}, summary['stage_overlaps'])
        self.assertEqual(summary['run']['stage_overlap_ms'], 20000)
        self.assertEqual(self.times(summary, 'merge'), (3, 3, 3))
        self.assertEqual(self.times(summary, 'visual_qa'), (33, 38, 43), 'recorded values, without a correction')
        self.assertEqual(summary['stages']['visual_qa']['reliability'], ['includes other stages'])
        self.assertIn('suspicious_overlap: visual_qa', (self.run_log.dir / 'summary.md').read_text())

    def test_render_performance(self):
        self.operation('run', 0, 50, operation='run')
        for begin, end, scene in ((0, 10, '01'), (0, 20, '02'), (10, 20, '03'), (40, 45, '04')):
            self.operation('render_final', begin, end, scene, metadata={'queue_wait_ms': begin * 1000})
        self.event(46, 'render_final', 'metric', None, metadata={'scheduling': 'end', 'worker_busy_ms': 45000, 'worker_slot_ms': 50000})
        performance = self.summary()['render_performance']['render_final']
        self.assertEqual([performance[k] for k in ('peak_concurrency', 'effective_parallelism', 'worker_occupancy', 'max_queue_wait_ms')],
                         [2, 45 / 25, 0.9, 40000])
        self.assertEqual((performance['worker_limit'], performance['peak_process_rss_bytes'], performance['memory_wait_ms']), (None, None, None))

    def test_steps_are_not_counted_twice(self):
        self.operation('run', 0, 20, operation='run')
        parent = self.operation('merge', 0, 10)
        for begin, end in ((1, 7), (7, 9)):
            self.operation('merge', begin, end, metadata={'parent_operation_id': parent, 'step': 'x'})
        self.operation('merge', 12, 14, metadata={'parent_operation_id': 'op-unknown'})
        summary = self.summary()
        self.assertEqual(self.times(summary, 'merge'), (12, 12, 14), 'a step without its parent is not hidden')
        self.assertEqual(summary['run']['unmeasured_ms'], 8000)

    def test_concurrent_work_is_not_suspicious(self):
        self.operation('run', 0, 30, operation='run')
        self.operation('render_draft', 0, 10, '01')
        self.operation('render_draft', 0, 20, '02')
        self.operation('visual_qa', 11, 12, '01')  # Frame extraction while another scene renders.
        self.operation('merge', 20, 25)
        summary = self.summary()
        self.assertEqual((summary['diagnostics'], summary['run']['stage_overlap_ms']), ([], 1000))

    def test_incomplete_run_and_operation(self):
        self.event(0, 'run', 'start', 'run')
        self.operation('render_draft', 0, 10, '01')
        self.operation('render_draft', 5, None, '02')
        self.event(30, 'render_draft', 'warning', None)
        summary = self.summary()
        run = summary['run']
        self.assertEqual([run[k] for k in ('status', 'total_wall_ms', 'observed_ms', 'measured_ms', 'unmeasured_ms', 'incomplete_operations')],
                         ['incomplete', None, 30000, 10000, 20000, 1])
        self.assertEqual(self.times(summary, 'render_draft'), (10, 10, 10))
        self.assertEqual(summary['stages']['render_draft']['reliability'], ['partial'])

    def test_inconsistent_events_are_reported(self):
        self.event(0, 'run', 'start', 'run')
        first = self.operation('setup', 1, 2)
        self.event(1, 'setup', 'start', first)
        self.event(9, 'setup', 'error', first, status='failed', elapsed_ms=8000)
        self.event(3, 'merge', 'finish', 'op-orphan', status='success', elapsed_ms=5)
        self.event(10, 'paper_analysis', 'start', 'op-back')
        self.event(8, 'paper_analysis', 'finish', 'op-back', status='success', elapsed_ms=-2000)
        self.event(10, 'lesson_planning', 'start', 'op-none')
        self.event(12, 'lesson_planning', 'finish', 'op-none', status='success')
        self.event(10, 'scene_repair', 'start', 'op-slept')
        self.event(40, 'scene_repair', 'finish', 'op-slept', status='success', elapsed_ms=1000)
        self.event(50, 'run', 'finish', 'run', status='success', elapsed_ms=50000)
        self.operation('visual_qa', 49, 60)
        summary = self.summary()
        self.assertEqual(self.diagnostics(summary), [
            ('duplicate_start', first), ('duplicate_terminal', first), ('orphan_terminal', 'op-orphan'),
            ('end_before_start', 'op-back'), ('negative_elapsed', 'op-back'), ('missing_elapsed', 'op-none'),
            ('clock_mismatch', 'op-slept'), ('outside_run', 'op-2'), ('completed_without_result', 'run')])
        self.assertEqual(self.times(summary, 'setup'), (1, 1, 1))
        self.assertEqual((summary['stages']['setup']['failed'], self.times(summary, 'paper_analysis')), (0, (None,) * 3))

    def test_invalid_records_do_not_prevent_a_summary(self):
        self.operation('setup', 0, 1)
        self.event(2, 'setup', 'start', 'op-new', schema_version=2)
        self.event(3, 'setup', 'start', 'op-x', timestamp=None)
        self.event(3, 'setup', 'start', 'op-y', timestamp='2026-01-01T00:00:00')
        with open(self.run_log.events_path, 'a') as f:
            f.write('5\n{"schema_version": 1}\n{"cut')
        summary = self.summary()
        self.assertEqual([d['type'] for d in summary['diagnostics']], ['invalid_record'] * 6 + ['missing_run_start'])
        self.assertIn('line 3: unsupported schema version 2', summary['diagnostics'][0]['message'])
        self.assertEqual((summary['run']['invalid_records'], self.times(summary, 'setup')), (6, (1, 1, 1)))
        self.run_log.events_path.write_text('')
        self.assertIsNone(self.summary()['run']['observed_ms'])

    def test_older_events_without_newer_fields(self):
        self.operation('run', 0, 9, operation='run')
        for event in ('start', 'finish'):
            with open(self.run_log.events_path, 'a') as f:
                f.write(json.dumps({'schema_version': 1, 'timestamp': '2026-01-01T00:00:05Z', 'stage': 'visual_qa', 'event': event,
                                    'operation_id': 'op-old', 'status': 'success', 'elapsed_ms': 0}) + '\n')
        summary = self.summary()
        self.assertEqual(self.times(summary, 'visual_qa'), (0, 0, 0))
        self.assertIsNone(summary['render_cache']['render_final'])

    def test_validation_before_the_video(self):
        self.operation('run', 0, 30, operation='run')
        early = self.operation('final_validation', 1, 2)
        self.operation('merge', 3, 4)
        self.operation('final_validation', 5, 6)
        self.assertEqual(self.diagnostics(self.summary()), [('validation_before_output', early)])

    def test_large_log_is_summarized_quickly(self):
        lines = []
        for i in range(10000):
            base = {'schema_version': 1, 'stage': ('render_draft', 'visual_qa')[i % 2], 'operation_id': f'op-{i}', 'scene_id': f'{i % 20:02}',
                    'timestamp': f'2026-01-01T{i // 3600:02}:{i // 60 % 60:02}:{i % 60:02}Z', 'log_path': None if i % 2 else 'x'}
            lines += [json.dumps({**base, 'event': 'start'}), json.dumps({**base, 'event': 'finish', 'status': 'success', 'elapsed_ms': 900})]
        self.run_log.events_path.write_text('\n'.join(lines) + '\n')
        began = time.monotonic()
        self.assertEqual(self.times(self.summary(), 'render_draft')[1], 4500)
        self.assertLess(time.monotonic() - began, 10)


if __name__ == '__main__':
    unittest.main()
