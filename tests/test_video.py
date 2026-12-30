"""Tests for merging in the skill's scripts/video.py. Unit tests replace FFmpeg; integration tests use it."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent.parent / 'skills' / 'explain-research-paper' / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import runlog  # noqa: E402
import video  # noqa: E402

VIDEO = dict(codec_type='video', codec_name='h264', profile='High', extradata_hash='SHA256:aa', width=1920, height=1080,
             pix_fmt='yuv420p', time_base='1/15360', r_frame_rate='60/1', avg_frame_rate='60/1')
AUDIO = dict(codec_type='audio', codec_name='aac', profile='LC', sample_rate='48000', channels=1, channel_layout='mono',
             time_base='1/48000')


class FakeTools:
    """Clips are JSON files with probe data. FFmpeg calls combine that data."""

    def __init__(self):
        self.commands, self.manifests = [], []
        self.fail_copy = self.fail_encoder = self.drop_last_clip = False

    def probe(self, path):
        try:
            return json.loads(Path(path).read_text())
        except (OSError, ValueError):
            raise subprocess.CalledProcessError(1, 'ffprobe', stderr=f'{path}: Invalid data') from None

    def execute(self, command, log):
        self.commands.append(command)
        encoding = 'libx264' in command
        log.write(b'fake encoder\n' if encoding else b'fake copy\n')
        if self.fail_encoder if encoding else self.fail_copy:
            raise subprocess.CalledProcessError(9, command)
        source = command[command.index('-i') + 1]
        if encoding:
            info = self.probe(source)
        else:
            self.manifests.append(Path(source).read_text())
            files = [line[6:-1].replace("'\\''", "'") for line in self.manifests[-1].splitlines()]
            infos = [self.probe(f) for f in files][:-1 if self.drop_last_clip else None]
            info = infos[0]
            info['format']['duration'] = str(sum(float(i['format']['duration']) for i in infos))
            info['streams'][0]['nb_frames'] = str(sum(int(i['streams'][0]['nb_frames']) for i in infos))
        if '-an' in command:
            info['streams'] = info['streams'][:1]
        if encoding:
            size = command[command.index('-vf') + 1].split(':')
            info['streams'][0].update(width=int(size[0][6:]), height=int(size[1]))
        Path(command[-1]).write_text(json.dumps(info))

    @property
    def encoded(self):
        return [c for c in self.commands if 'libx264' in c]


class MergeTestCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="it's a job ")
        self.addCleanup(temporary.cleanup)
        self.job = Path(temporary.name).resolve()
        self.clips = self.job / "scene's clips"
        self.clips.mkdir()
        self.output = self.job / 'explanation.mp4'

    def start_run(self):
        self.run_log = runlog.Run.create(self.job)

    def assert_clean(self):
        self.assertEqual(list(self.job.glob('.merge-*')), [])


class MergeUnitTest(MergeTestCase):
    def setUp(self):
        super().setUp()
        self.tools = FakeTools()
        for patch in (mock.patch.object(video, 'probe', self.tools.probe),
                      mock.patch.object(video, 'execute', self.tools.execute)):
            patch.start()
            self.addCleanup(patch.stop)

    def clip(self, name, duration=2.0, audio=None, bit_rate='1000', **changes):
        stream = {k: v for k, v in {**VIDEO, 'nb_frames': str(round(duration * 60)), 'bit_rate': bit_rate, **changes}.items()
                  if v is not None}
        streams = [stream] + ([{**AUDIO, **audio}] if audio is not None else [])
        (self.clips / name).write_text(json.dumps({'streams': streams, 'format': {'duration': str(duration)}}))

    def merge(self):
        """Return (exit status, stderr). Run inside an exec operation if start_run was called."""
        env = {}
        if hasattr(self, 'run_log'):
            self.operation = 'op-parent'
            self.run_log.append(stage='merge', event='start', operation_id=self.operation, status='running', attempt=1)
            env = {'RUNLOG_RUN_DIR': str(self.run_log.dir), 'RUNLOG_OPERATION_ID': self.operation}
        errors, code = io.StringIO(), 0
        with mock.patch.dict(os.environ, env), contextlib.redirect_stderr(errors), \
                contextlib.redirect_stdout(io.StringIO()):
            try:
                video.main(['merge', str(self.clips), str(self.output)])
            except SystemExit as e:
                code = e.code
        if env:
            self.run_log.append(stage='merge', event='error' if code else 'finish', operation_id=self.operation, attempt=1,
                                status='failed' if code else 'success', elapsed_ms=50, exit_code=code)
        self.assert_clean()
        return code, errors.getvalue()

    def assert_strategy(self, strategy):
        code, errors = self.merge()
        self.assertEqual(code, 0, errors)
        self.assertIn(f'with {strategy} ', errors)
        self.assertEqual(bool(self.tools.encoded), strategy == 'reencode')
        return errors

    # Strategy selection

    def test_compatible_silent_clips_are_copied_without_encoder(self):
        self.clip('01.mp4', 2, bit_rate='1000')
        self.clip('02.mp4', 7.5, bit_rate='99000')  # Duration and bitrate do not matter.
        self.assert_strategy('stream_copy')
        self.assertEqual(len(self.tools.commands), 1)
        self.assertNotIn('0:a:0', self.tools.commands[0])
        self.assertEqual(self.tools.commands[0][-5:-1], ['-c', 'copy', '-movflags', '+faststart'])

    def test_compatible_audio_is_copied(self):
        self.clip('01.mp4', audio={})
        self.clip('02.mp4', audio={})
        self.assert_strategy('stream_copy')
        self.assertEqual(len(json.loads(self.output.read_text())['streams']), 2)

    def test_unset_and_square_aspect_ratio_are_equal(self):
        self.clip('01.mp4')
        self.clip('02.mp4', sample_aspect_ratio='1:1')
        self.assert_strategy('stream_copy')

    def test_different_video_streams_are_reencoded(self):
        for change in (dict(width=1280, height=720), dict(codec_name='hevc'), dict(time_base='1/90000'),
                       dict(profile='Main'), dict(extradata_hash='SHA256:bb'), dict(pix_fmt='yuv444p'),
                       dict(r_frame_rate='30/1'), dict(sample_aspect_ratio='4:3')):
            with self.subTest(change):
                self.tools.commands.clear()
                self.clip('01.mp4')
                self.clip('02.mp4', **change)
                errors = self.assert_strategy('reencode')
                self.assertIn(f'02.mp4: video {next(iter(change))} is', errors)

    def test_different_audio_streams_are_reencoded_with_audio(self):
        for change in (dict(sample_rate='44100'), dict(channels=2, channel_layout='stereo'), dict(codec_name='mp3'),
                       dict(time_base='1/44100')):
            with self.subTest(change):
                self.tools.commands.clear()
                self.clip('01.mp4', audio={})
                self.clip('02.mp4', audio=change)
                self.assert_strategy('reencode')
                self.assertTrue(all('aac' in c and '-an' not in c for c in self.tools.encoded))

    def test_missing_essential_metadata_is_reencoded(self):
        for key in ('extradata_hash', 'pix_fmt', 'time_base'):
            with self.subTest(key):
                self.tools.commands.clear()
                self.clip('01.mp4', **{key: None})
                self.clip('02.mp4', **{key: None})
                self.assertIn(f'video {key} unavailable', self.assert_strategy('reencode'))

    # Input

    def test_unusable_input_is_reported_and_not_merged(self):
        self.assertIn('found 0', self.merge()[1])
        self.clip('01.mp4')
        (self.clips / '02.mp4').symlink_to(self.job / 'gone.mp4')
        code, errors = self.merge()
        self.assertEqual(code, 1)
        self.assertIn('02.mp4', errors)
        (self.clips / '02.mp4').unlink()
        (self.clips / '02.mp4').write_text('corrupt')
        code, errors = self.merge()
        self.assertEqual(code, 1)
        self.assertIn('Invalid data', errors)
        self.assertEqual(self.tools.commands, [])
        self.assertFalse(self.output.exists())

    def test_gap_in_scene_numbers_is_reported(self):
        self.clip('01.mp4')
        self.clip('03.mp4')
        self.assertIn('no clip for scene number(s) [2]', self.assert_strategy('stream_copy'))

    def test_order_and_quoting_in_the_manifest(self):
        for name in ('10.mp4', '02.mp4', "01 it's.mp4"):
            self.clip(name)
        before = {p: p.read_bytes() for p in self.clips.iterdir()}
        self.assert_strategy('stream_copy')
        prefix = str(self.clips).replace("'", "'\\''")
        self.assertEqual(self.tools.manifests[0].splitlines(),
                         [f"file '{prefix}/{n}'" for n in ("01 it'\\''s.mp4", '02.mp4', '10.mp4')])
        self.assertEqual({p: p.read_bytes() for p in self.clips.iterdir()}, before)

    # Fallback and publication

    def test_failed_copy_falls_back_and_keeps_both_logs(self):
        self.clip('01.mp4')
        self.clip('02.mp4')
        self.tools.fail_copy = True
        self.start_run()
        with mock.patch.object(video, 'reencode', side_effect=lambda clips, infos, root, output, log: (
                log.write(b'encoder output\n'), output.write_text(json.dumps({
                    'streams': [VIDEO], 'format': {'duration': '4'}})))) as encoder:
            code, errors = self.merge()
        self.assertEqual((code, encoder.call_count), (0, 1))
        self.assertIn('copy_failed: exit code 9', errors)
        self.assertIn('fake copy', (self.run_log.dir / 'merge/stream_copy/attempt-001.log').read_text())
        self.assertIn('encoder output', (self.run_log.dir / 'merge/reencode/attempt-001.log').read_text())

        summary = runlog.summarize(self.run_log)
        self.assertEqual([(s['step'], s['status']) for s in summary['merge']['steps']],
                         [('stream_copy', 'failed'), ('reencode', 'success'), ('validation', 'success')])
        self.assertEqual([(f['step'], f['exit_code'], f['error_type']) for f in summary['failures']],
                         [('stream_copy', 9, 'nonzero_exit')])
        self.assertEqual(summary['merge']['merge_strategy'], 'reencode')

    def test_dropped_clip_fails_validation_and_falls_back(self):
        # FFmpeg can drop a clip and still exit with 0.
        self.clip('01.mp4', 2)
        self.clip('02.mp4', 0.05)
        self.tools.drop_last_clip = True
        infos = [self.tools.probe(self.clips / n) for n in ('01.mp4', '02.mp4')]
        with self.assertRaisesRegex(video.ValidationError, 'has 120 frames, expected 123'):
            video.validate(self.clips / '01.mp4', infos, copied=True)
        self.start_run()
        self.merge()
        steps = runlog.summarize(self.run_log)['merge']['steps']
        self.assertEqual([(s['step'], s['status'], s['error_type']) for s in steps[:3]],
                         [('stream_copy', 'success', None), ('validation', 'failed', 'validation_failed'),
                          ('reencode', 'success', None)])

    def test_both_strategies_fail_and_existing_output_is_kept(self):
        self.clip('01.mp4')
        self.clip('02.mp4')
        self.output.write_text('previous video')
        self.tools.fail_copy = self.tools.fail_encoder = True
        self.start_run()
        self.assertNotEqual(self.merge()[0], 0)
        self.assertEqual(self.output.read_text(), 'previous video')
        self.assertEqual(len(self.tools.commands), 2)  # One copy and one encoder call. No retries.
        merge = runlog.summarize(self.run_log)['merge']
        self.assertEqual((merge['status'], merge['merge_strategy']), ('failed', None))

    def test_success_replaces_existing_output(self):
        self.clip('01.mp4')
        self.output.write_text('previous video')
        self.assert_strategy('stream_copy')
        self.assertNotIn('previous', self.output.read_text())

    def test_validation_rejects_wrong_output(self):
        self.clip('01.mp4', 10, audio={})
        infos = [self.tools.probe(self.clips / '01.mp4')]
        for error, change in (('lasts', dict(duration=9.5, nb_frames=None)), ('expected 1920x1080', dict(width=1280)),
                              ('frames/s', dict(r_frame_rate='30/1', avg_frame_rate='30/1')), ('audio', dict(audio=None))):
            with self.subTest(error):
                self.clip('out.mp4', **{'duration': 10, 'audio': {}, **change})
                with self.assertRaisesRegex(video.ValidationError, error):
                    video.validate(self.clips / 'out.mp4', infos, copied=False)
        self.clip('out.mp4', 10.1, audio={})
        video.validate(self.clips / 'out.mp4', infos, copied=False)
        (self.clips / 'out.mp4').write_text('')
        with self.assertRaisesRegex(video.ValidationError, 'empty'):
            video.validate(self.clips / 'out.mp4', infos, copied=False)

    def test_summary_shows_strategy_and_counts_steps_once(self):
        self.clip('01.mp4')
        self.clip('02.mp4')
        self.start_run()
        self.merge()
        summary = runlog.summarize(self.run_log)
        stage = next(s for s in summary['stages'] if s['stage'] == 'merge')
        self.assertEqual((stage['operations'], stage['aggregate_ms']), (1, 50))
        self.assertEqual((summary['merge']['merge_strategy'], summary['merge']['compatible']), ('stream_copy', True))
        for key in ('compatibility_ms', 'ffmpeg_ms', 'validation_ms', 'merge_ms'):
            self.assertGreaterEqual(summary['merge'][key], 0)
        self.assertIn('- Strategy: stream_copy', runlog.to_markdown(summary))


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg and FFprobe are not installed')
class MergeIntegrationTest(MergeTestCase):
    def ffmpeg(self, *args):
        return subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', *map(str, args)], check=True,
                              capture_output=True, text=True, timeout=60).stdout

    def clip(self, name, color, duration=0.5, size='160x90', rate=30, audio=None):
        sound = ['-f', 'lavfi', '-i', f'sine=f=440:r={audio}:d={duration}', '-c:a', 'aac'] if audio else []
        source = f'testsrc=s={size}:r={rate}:d={duration},drawbox=c={color}:t=fill:w=iw/2'
        self.ffmpeg('-f', 'lavfi', '-i', source, *sound, '-c:v', 'libx264', '-pix_fmt', 'yuv420p', self.clips / name)

    def merge(self):
        """Merge through the logger, as the skill does, and return the summary."""
        self.start_run()
        command = [sys.executable, str(SCRIPTS / 'runlog.py'), 'exec', '--run-dir', str(self.run_log.dir), '--stage', 'merge',
                   '--input-dir', str(self.clips), '--output', str(self.output), '--',
                   sys.executable, str(SCRIPTS / 'video.py'), 'merge', str(self.clips), str(self.output)]
        result = subprocess.run(command, capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, (self.run_log.dir / 'merge/attempt-001.log').read_text())
        self.assert_clean()
        self.ffmpeg('-xerror', '-i', self.output, '-f', 'null', '-')  # The whole output decodes.
        return runlog.summarize(self.run_log)['merge']

    def frame_hashes(self, path):
        lines = self.ffmpeg('-i', path, '-map', '0:v:0', '-f', 'framemd5', '-').splitlines()
        return [line.split(',')[-1].strip() for line in lines if not line.startswith('#')]

    def assert_output(self, duration, size='160x90', rate='30/1', audio=False):
        info = video.probe(self.output)
        stream = video.stream(info, 'video')
        self.assertAlmostEqual(float(info['format']['duration']), duration, delta=0.15)
        self.assertEqual((f"{stream['width']}x{stream['height']}", stream['r_frame_rate']), (size, rate))
        self.assertEqual(video.stream(info, 'audio') is not None, audio)

    def test_silent_clips_keep_every_frame_in_order(self):
        for name, color, duration in (('01.mp4', 'red', 0.5), ('02.mp4', 'green', 0.8), ('03.mp4', 'blue', 0.3)):
            self.clip(name, color, duration)
        merge = self.merge()
        self.assertEqual((merge['merge_strategy'], merge['video_codec'], merge['has_audio']), ('stream_copy', 'h264', False))
        self.assert_output(1.6)
        expected = [h for clip in sorted(self.clips.iterdir()) for h in self.frame_hashes(clip)]
        self.assertEqual(len(expected), 48)
        self.assertEqual(self.frame_hashes(self.output), expected)

    def test_clips_with_audio(self):
        self.clip('01.mp4', 'red', 1, audio=48000)
        self.clip('02.mp4', 'green', 0.7, audio=48000)
        self.assertEqual(self.merge()['merge_strategy'], 'stream_copy')
        self.assert_output(1.7, audio=True)
        self.assertEqual(self.frame_hashes(self.output),
                         self.frame_hashes(self.clips / '01.mp4') + self.frame_hashes(self.clips / '02.mp4'))

    def test_different_clips_are_normalized(self):
        self.clip('01.mp4', 'red', 0.5)
        self.clip('02.mp4', 'green', 0.6, size='320x240', rate=25)
        self.clip('03.mp4', 'blue', 0.4, audio=44100)  # Its audio must survive.
        merge = self.merge()
        self.assertEqual(merge['merge_strategy'], 'reencode')
        self.assertIn('incompatible_streams', merge['fallback_reason'])
        self.assert_output(1.5, audio=True)
        # A pixel near the left edge shows the scene order.
        colors = [self.ffmpeg('-ss', t, '-i', self.output, '-frames:v', '1', '-vf', 'crop=2:2:30:44',
                              '-f', 'framemd5', '-').splitlines()[-1].split(',')[-1] for t in (0.2, 0.8, 1.3)]
        self.assertEqual(len(set(colors)), 3)

    @unittest.skipUnless(os.name == 'posix', 'POSIX signals')
    def test_stopped_merge_leaves_no_temporary_files(self):
        self.clip('01.mp4', 'red')
        self.output.write_text('previous video')
        tools = self.job / 'bin'
        tools.mkdir()
        (tools / 'ffmpeg').write_text('#!/bin/sh\nexec sleep 30\n')
        (tools / 'ffmpeg').chmod(0o755)
        process = subprocess.Popen([sys.executable, str(SCRIPTS / 'video.py'), 'merge', str(self.clips), str(self.output)],
                                   stderr=subprocess.DEVNULL, env={**os.environ, 'PATH': f"{tools}:{os.environ['PATH']}"})
        deadline = time.monotonic() + 20
        while not list(self.job.glob('.merge-*/clips.txt')) and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertEqual(len(list(self.job.glob('.merge-*'))), 1)
        process.terminate()
        self.assertEqual(process.wait(20), 143)
        self.assert_clean()
        self.assertEqual(self.output.read_text(), 'previous video')


if __name__ == '__main__':
    unittest.main()
