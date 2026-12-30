"""Local structured run logs; no LLM calls, network access or third-party packages. See references/logging.md."""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import platform
import re
import signal
import subprocess
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import video

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None
    import msvcrt

SCHEMA_VERSION = 1
RENDER_STAGES = ('render_draft', 'render_final')
STAGES = ('setup', 'paper_ingestion', 'paper_analysis', 'lesson_planning', 'scene_generation', 'render_draft',
          'visual_qa', 'scene_repair', 'render_final', 'merge', 'final_validation', 'run')
ERROR_TYPES = ('nonzero_exit', 'executable_not_found', 'permission_denied', 'interrupted', 'timeout',
               'python_exception', 'validation_failed', 'unknown')
FIELDS = ('schema_version', 'timestamp', 'run_id', 'event_id', 'operation_id', 'stage', 'event', 'scene_id',
          'attempt', 'status', 'elapsed_ms', 'exit_code', 'error_type', 'log_path', 'command', 'metadata')
RUN_OPERATION = 'run'
# Wrapper exit statuses, following timeout(1) and env(1).
EXIT_TIMEOUT, EXIT_WRAPPER, EXIT_CANNOT_RUN, EXIT_NOT_FOUND = 124, 125, 126, 127


class RunlogError(Exception):
    """Invalid use of the logger."""


# --- Sanitization -----------------------------------------------------------

REDACTED = '[REDACTED]'
SECRET_NAME = re.compile(
    r'(?i)api[_-]?key|access[_-]?key|private[_-]?key|token(?!s|_count)|secret|passw(?:or)?d|credential|'
    r'(?<![a-z])auth(?:orization)?(?![a-z])')
SECRET_VALUES = (
    (re.compile(r'(?i)\b(bearer|basic)\s+[^\s"\']+'), r'\1 ' + REDACTED),
    (re.compile(r'(://)[^/\s@]+@'), r'\1' + REDACTED + '@'),
    (re.compile(r'\b(?:sk-|gh[opsur]_|github_pat_|xox[a-z]-|hf_|AKIA|AIza)[\w-]{8,}'), REDACTED),
    (re.compile(r'\beyJ[\w-]+\.[\w-]+\.[\w-]+'), REDACTED),
)
ASSIGNMENT = re.compile(r'(?<![\w.-])([\w.-]+)(\s*[=:]\s*)("[^"]*"|\'[^\']*\'|[^\s&,;]+)')


def clean_text(text, job_dir=None, limit=1000):
    """Redact recognizable secrets and shorten personal paths."""
    truncated = len(text) > limit
    text = text[:4 * limit]  # Bound the matching time. The margin keeps secrets at the limit recognizable.
    for pattern, replacement in SECRET_VALUES:
        text = pattern.sub(replacement, text)
    text = ASSIGNMENT.sub(lambda m: m[1] + m[2] + REDACTED if SECRET_NAME.search(m[1]) else m[0], text)
    if job_dir:
        text = '.' if text == str(job_dir) else text.replace(str(job_dir) + os.sep, '')
    home = str(Path.home())
    if len(home) > 1:
        text = re.sub(re.escape(home) + r'(?=[/\\:]|$)', '~', text)
    return text[:limit] + ('...[truncated]' if truncated else '')


def clean_command(command, job_dir=None):
    result = []
    for i, arg in enumerate(command):
        previous = command[i - 1] if i else ''
        after_flag = previous.startswith('-') and '=' not in previous and not arg.startswith('-')
        after_setenv = i > 1 and command[i - 2] == '--setenv'
        if arg and (after_flag or after_setenv) and SECRET_NAME.search(previous):
            result.append(REDACTED)
        elif '=' in arg and SECRET_NAME.search(arg.split('=', 1)[0]):
            result.append(arg.split('=', 1)[0] + '=' + REDACTED)
        else:
            result.append(clean_text(arg, job_dir))
    return result


def clean_metadata(value, job_dir=None):
    if isinstance(value, dict):
        return {k: REDACTED if v is not None and SECRET_NAME.search(k) else clean_metadata(v, job_dir)
                for k, v in value.items()}
    if isinstance(value, list):
        return [clean_metadata(v, job_dir) for v in value]
    return clean_text(value, job_dir) if isinstance(value, str) else value


# --- Event storage ----------------------------------------------------------

def parse_time(text):
    return datetime.fromisoformat(text.replace('Z', '+00:00'))


def format_time(value):
    return value.astimezone(timezone.utc).isoformat(timespec='microseconds').replace('+00:00', 'Z')


def milliseconds(delta):
    return round(delta.total_seconds() * 1000)


def lock(f):
    """Wait for an exclusive lock on an open file. The system releases it when the file is closed."""
    if fcntl:
        fcntl.flock(f, fcntl.LOCK_EX)
        return
    while True:
        f.seek(2**31 - 2)  # Windows locks are mandatory, so lock a byte beyond the data.
        try:
            return msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
        except OSError:  # Windows stops waiting after 10 seconds.
            continue


@contextlib.contextmanager
def exclusive(f):
    lock(f)
    try:
        yield
        f.flush()
    finally:
        if fcntl:
            fcntl.flock(f, fcntl.LOCK_UN)
        else:
            f.seek(2**31 - 2)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


class Run:
    def __init__(self, run_dir):
        self.dir = Path(run_dir).resolve()
        self.id = self.dir.name
        self.job_dir = self.dir.parent.parent
        self.events_path = self.dir / 'events.jsonl'
        if not self.events_path.is_file():
            raise RunlogError(f'Not a run directory: {run_dir}')

    @classmethod
    def create(cls, job_dir):
        run_id = f'{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{uuid.uuid4().hex[:8]}'
        run_dir = Path(job_dir).resolve() / 'logs' / run_id
        run_dir.mkdir(parents=True)
        (run_dir / 'artifacts').mkdir()
        (run_dir / 'events.jsonl').touch(exist_ok=False)
        run = cls(run_dir)
        run.append(stage='run', event='start', status='running', operation_id=RUN_OPERATION,
                   metadata=environment())
        return run

    @contextlib.contextmanager
    def locked(self):
        """Open the event file with an exclusive lock shared by all writers and readers."""
        with open(self.events_path, 'a+b') as f, exclusive(f):
            yield f

    @staticmethod
    def parse(f):
        """Return valid events and the number of malformed lines, such as a line cut by a crash."""
        f.seek(0)
        events, malformed = [], 0
        for line in f:
            try:
                event = json.loads(line)
                parse_time(event['timestamp'])
                events.append(event)
            except (ValueError, KeyError, TypeError, AttributeError):
                malformed += 1
        return events, malformed

    def write(self, f, fields):
        event = dict.fromkeys(FIELDS)
        event.update(schema_version=SCHEMA_VERSION, timestamp=format_time(datetime.now(timezone.utc)),
                     run_id=self.id, event_id=uuid.uuid4().hex)
        event.update(fields)
        event['metadata'] = clean_metadata(event['metadata'] or {}, self.job_dir)
        line = json.dumps(event, ensure_ascii=False).encode('utf-8', 'replace') + b'\n'
        if f.seek(0, os.SEEK_END):
            f.seek(-1, os.SEEK_END)
            if f.read(1) != b'\n':  # Isolate a line cut by a crash.
                line = b'\n' + line
        f.write(line)
        return event

    def append(self, **fields):
        with self.locked() as f:
            return self.write(f, fields)

    def events(self):
        with self.locked() as f:
            return self.parse(f)

    def start(self, stage, scene=None):
        operation_id = 'op-' + uuid.uuid4().hex[:12]
        self.append(stage=stage, event='start', scene_id=scene, status='running', operation_id=operation_id)
        return operation_id

    def finish(self, operation_id, status='success', error_type=None, metadata=None):
        """End a manual operation. Elapsed time comes from the recorded boundaries."""
        with self.locked() as f:
            events = [e for e in self.parse(f)[0] if e['operation_id'] == operation_id]
            if not events:
                raise RunlogError(f'Unknown operation: {operation_id}')
            if any(e['event'] in ('finish', 'error') for e in events):
                raise RunlogError(f'Operation already ended: {operation_id}')
            start = events[0]
            if start['log_path'] is not None:
                raise RunlogError('An exec operation is ended only by its wrapper')
            elapsed = milliseconds(datetime.now(timezone.utc) - parse_time(start['timestamp']))
            failed = status != 'success'
            return self.write(f, dict(
                stage=start['stage'], scene_id=start['scene_id'], operation_id=operation_id,
                event='error' if failed else 'finish', status=status, metadata=metadata,
                elapsed_ms=elapsed if elapsed >= 0 else None,  # The system clock moved back.
                error_type=(error_type or ('interrupted' if status == 'interrupted' else 'unknown')) if failed else None))

    def open_log(self, stage, scene=None, attempt=None):
        """Create an attempt log. Exclusive creation makes attempt numbers unique across processes."""
        directory = self.dir / stage / scene if scene else self.dir / stage
        directory.mkdir(parents=True, exist_ok=True)
        number = attempt or 1 + max((int(p.stem[8:]) for p in directory.glob('attempt-*.log')), default=0)
        while True:
            path = directory / f'attempt-{number:03}.log'
            try:
                return number, path, open(path, 'xb')
            except FileExistsError:
                if attempt:
                    raise RunlogError(f'Attempt log already exists: {path}. Use a new attempt number.') from None
                number += 1


# --- Metadata ---------------------------------------------------------------

def tool_output(*command):
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL)
        return result.stdout.strip() if result.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return None


def environment():
    import importlib.metadata  # Slow to load, and only init needs it.
    try:
        manim = importlib.metadata.version('manim')
    except importlib.metadata.PackageNotFoundError:
        match = re.search(r'v?(\d+\.\d+\S*)', tool_output('manim', '--version') or '')
        manim = match[1] if match else None
    ffmpeg = re.match(r'ffmpeg version (\S+)', tool_output('ffmpeg', '-version') or '')
    skill = str(Path(__file__).resolve().parent.parent)
    # Ignore a parent repository that does not track the skill.
    tracked = tool_output('git', '-C', skill, 'ls-files', '--error-unmatch', 'SKILL.md') is not None
    commit = tool_output('git', '-C', skill, 'describe', '--always', '--dirty', '--abbrev=40', '--exclude=*')
    return {'os': platform.platform(), 'python_version': platform.python_version(), 'cpu_count': os.cpu_count(),
            'skill_commit': commit if tracked else None, 'manim_version': manim,
            'ffmpeg_version': ffmpeg[1] if ffmpeg else None}


def file_state(path):
    try:
        stat = os.stat(path)
        return stat.st_ino, stat.st_mtime_ns, stat.st_size
    except (OSError, TypeError):
        return None


def input_metadata(stage, command, args, run):
    metadata = {}
    if stage in RENDER_STAGES:
        renderer = next((command[i + 1] for i, a in enumerate(command[:-1]) if a == '--renderer'), None)
        renderer = renderer or next((a.split('=', 1)[1] for a in command if a.startswith('--renderer=')), None)
        run_start = next((e for e in run.events()[0] if e['operation_id'] == RUN_OPERATION), {})
        metadata.update(render_profile=args.profile or stage[len('render_'):], renderer=renderer,
                        cache_config='disabled' if '--disable_caching' in command else None,
                        cache_status='unknown', manim_version=run_start.get('metadata', {}).get('manim_version'))
    if args.source:
        try:
            digest = hashlib.sha256(Path(args.source).read_bytes()).hexdigest()
        except OSError:
            digest = None
        metadata.update(source_path=str(Path(args.source).resolve()), source_sha256=digest)
    if args.input_dir:
        sizes = [p.stat().st_size for p in Path(args.input_dir).glob('*.mp4')]
        metadata.update(input_count=len(sizes), input_bytes=sum(sizes))
    return metadata


def output_metadata(path, state_before):
    """Measure the output only if this command wrote it."""
    state = file_state(path)
    metadata = dict.fromkeys(('output_bytes', 'duration_s', 'resolution', 'frame_rate'))
    metadata['output_path'] = str(Path(path).resolve())
    if state is None or state == state_before:
        return metadata
    metadata['output_bytes'] = state[2]
    try:
        info = video.probe(path)
        metadata['duration_s'] = float(info['format']['duration'])
        stream = next(s for s in info['streams'] if s['codec_type'] == 'video')
        metadata['resolution'] = f"{stream['width']}x{stream['height']}"
        metadata['frame_rate'] = stream['r_frame_rate']
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, StopIteration):
        pass  # ffprobe is missing or the file is not a video.
    return metadata


# --- Subprocess wrapper -----------------------------------------------------

class Interrupted(BaseException):
    def __init__(self, number):
        self.number = number


def on_signal(number, _frame):
    raise Interrupted(number)


def handle_signals(handler):
    for name in ('SIGINT', 'SIGTERM', 'SIGHUP'):
        number = getattr(signal, name, None)
        # Keep an ignored signal ignored, as nohup and background shells expect.
        if number is not None and signal.getsignal(number) != signal.SIG_IGN:
            signal.signal(number, handler)


def stop(process):
    """Stop the command and its children, first politely."""
    def send(force):
        with contextlib.suppress(ProcessLookupError, PermissionError):
            if os.name == 'posix':
                os.killpg(process.pid, signal.SIGKILL if force else signal.SIGTERM)
            elif force:
                process.kill()
            else:
                process.terminate()
    send(False)
    try:
        process.wait(5)
    except subprocess.TimeoutExpired:
        pass
    send(True)
    process.wait()


def has_traceback(path):
    with open(path, 'rb') as f:
        return any(b'Traceback (most recent call last)' in line for line in f)


def execute(run, args, command):
    """Run a command, stream its output to a new attempt log and return its exit status."""
    metadata = {**input_metadata(args.stage, command, args, run), **dict(args.meta)}
    state_before = file_state(args.output)
    attempt, log_path, log = run.open_log(args.stage, args.scene, args.attempt)
    base = dict(operation_id=args.operation_id or 'op-' + uuid.uuid4().hex[:12], stage=args.stage, scene_id=args.scene, attempt=attempt,
                log_path=log_path.relative_to(run.dir).as_posix(), command=clean_command(command, run.job_dir))
    process = exit_code = error_type = message = None
    status = 'failed'
    handle_signals(on_signal)
    began = time.monotonic()
    with log:
        try:
            run.append(event='start', status='running', metadata=metadata, **base)
            began = time.monotonic()
            # Only the merge helper records nested steps. Generated scene code does not get the log location.
            env = {**os.environ, 'RUNLOG_RUN_DIR': str(run.dir), 'RUNLOG_OPERATION_ID': base['operation_id']}
            process = subprocess.Popen(command, env=env if args.stage == 'merge' else None, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                       start_new_session=os.name == 'posix')
            returncode = process.wait(args.timeout)
            handle_signals(signal.SIG_IGN)
            if returncode < 0:
                metadata['signal'] = -returncode
                returncode = 128 - returncode
            result = exit_code = returncode
            if returncode == 0:
                status = 'success'
        except subprocess.TimeoutExpired:
            handle_signals(signal.SIG_IGN)
            stop(process)
            result, error_type, message = EXIT_TIMEOUT, 'timeout', f'Stopped after {args.timeout:g} s'
        except Interrupted as e:
            handle_signals(signal.SIG_IGN)
            if process:
                stop(process)
            result, status, error_type = 128 + e.number, 'interrupted', 'interrupted'
            message = f'Interrupted by signal {e.number}'
        except OSError as e:
            handle_signals(signal.SIG_IGN)
            if isinstance(e, FileNotFoundError):
                result, error_type = EXIT_NOT_FOUND, 'executable_not_found'
            else:
                result = EXIT_CANNOT_RUN
                error_type = 'permission_denied' if isinstance(e, PermissionError) else 'unknown'
            message = f'Cannot run command: {e.strerror}'
        elapsed = round((time.monotonic() - began) * 1000)
        if message:
            log.write(f'\n[runlog] {message}\n'.encode())
            metadata['message'] = message
    if exit_code:
        error_type = 'python_exception' if has_traceback(log_path) else 'nonzero_exit'
    if args.output:
        metadata.update(output_metadata(args.output, state_before))
    label = ' '.join(filter(None, (args.stage, args.scene, f'attempt {attempt}')))
    print(f'[runlog] {label}: {error_type or status}, exit {result}, {elapsed / 1000:.1f} s, log {log_path}',
          file=sys.stderr)
    try:
        run.append(event='finish' if status == 'success' else 'error', status=status, elapsed_ms=elapsed,
                   exit_code=exit_code, error_type=error_type, metadata=metadata, **base)
    except OSError as e:
        print(f'[runlog] Cannot record the result: {e}', file=sys.stderr)
        return result or EXIT_WRAPPER
    return result


@contextlib.contextmanager
def nested(stage, step, command=None):
    """Record one step of the exec operation that started this process, with its own attempt log."""
    run = Run(os.environ['RUNLOG_RUN_DIR'])
    attempt, log_path, log = run.open_log(stage, step)
    base = dict(operation_id='op-' + uuid.uuid4().hex[:12], stage=stage, attempt=attempt,
                log_path=log_path.relative_to(run.dir).as_posix(),
                command=clean_command(command, run.job_dir) if command else None)
    metadata = {'parent_operation_id': os.environ['RUNLOG_OPERATION_ID'], 'step': step}
    run.append(event='start', status='running', metadata=metadata, **base)
    began = time.monotonic()

    def end(**fields):
        run.append(elapsed_ms=round((time.monotonic() - began) * 1000), metadata=metadata, **fields, **base)

    with log:
        try:
            yield log
        except BaseException as e:
            log.write(f'\n[runlog] {type(e).__name__}: {e}\n'.encode())
            metadata['message'] = str(e)
            code = None
            if isinstance(e, subprocess.CalledProcessError):
                code, error = e.returncode if e.returncode >= 0 else 128 - e.returncode, 'nonzero_exit'
            elif isinstance(e, (KeyboardInterrupt, SystemExit)):
                error = 'interrupted'
            elif isinstance(e, FileNotFoundError):
                error = 'executable_not_found'
            elif isinstance(e, PermissionError):
                error = 'permission_denied'
            else:
                error = 'validation_failed' if step == 'validation' else 'unknown'
            end(event='error', status='interrupted' if error == 'interrupted' else 'failed', exit_code=code,
                error_type=error)
            raise
    end(event='finish', status='success', exit_code=0 if step != 'validation' else None)


def annotate(metadata):
    """Add measured facts to the exec operation that started this process."""
    Run(os.environ['RUNLOG_RUN_DIR']).append(
        stage='merge', event='metric', operation_id=os.environ['RUNLOG_OPERATION_ID'], metadata=metadata)


# --- Summary ----------------------------------------------------------------

def collect_operations(events):
    """Join start and terminal events. An operation without a terminal event stays incomplete."""
    operations = {}
    for event in events:
        key = event['operation_id']
        if key and event['event'] == 'start':
            operations[key] = {**event, 'status': 'incomplete', 'begin': parse_time(event['timestamp']), 'end': None}
        elif key in operations and event['event'] in ('finish', 'error'):
            op = operations[key]
            op.update({k: event[k] for k in ('status', 'elapsed_ms', 'exit_code', 'error_type')})
            op['metadata'] = {**op['metadata'], **event['metadata']}
            if op['elapsed_ms'] is not None:
                op['end'] = op['begin'] + timedelta(milliseconds=op['elapsed_ms'])
        elif key in operations and event['event'] == 'metric':
            operations[key]['metadata'] = {**operations[key]['metadata'], **event['metadata']}
            if event['metadata'].get('output_validation') == 'failed':  # Manim ended normally, but the clip is unusable.
                operations[key].update(status='failed', error_type='validation_failed')
    return operations


def total(values):
    values = [v for v in values if v is not None]
    return sum(values) if values else None


def active_wall(operations):
    """Time with at least one operation running. Overlapping operations count once."""
    spans = sorted((op['begin'], op['end']) for op in operations if op['end'])
    if not spans:
        return None
    result, (begin, end) = timedelta(), spans[0]
    for b, e in spans[1:]:
        if b > end:
            result, begin = result + (end - begin), b
        end = max(end, e)
    return milliseconds(result + end - begin)


def stage_summary(operations, events, stage):
    ops = [op for op in operations if op['stage'] == stage]
    ended = [op for op in ops if op['end']]
    return {
        'stage': stage, 'measured': bool(ended), 'operations': len(ops),
        'successful': sum(op['status'] == 'success' for op in ops),
        'failed': sum(op['status'] in ('failed', 'interrupted') for op in ops),
        'incomplete': sum(op['status'] == 'incomplete' for op in ops),
        'skipped': sum(e['event'] == 'skipped' and e['stage'] == stage for e in events),
        'aggregate_ms': total(op['elapsed_ms'] for op in ops), 'active_wall_ms': active_wall(ops),
        'interval_ms': milliseconds(max(op['end'] for op in ended) - min(op['begin'] for op in ended)) if ended else None}


def scene_summary(operations, events, scene):
    ops = [op for op in operations if op['scene_id'] == scene]
    renders = [op for op in ops if op['stage'] in RENDER_STAGES]
    result = {'scene_id': scene, 'attempts': len(renders),
              'failed_attempts': sum(op['status'] in ('failed', 'interrupted') for op in renders)}
    for stage in RENDER_STAGES:
        stage_ops = [op for op in renders if op['stage'] == stage]
        done = [op['elapsed_ms'] for op in stage_ops if op['status'] == 'success']
        result[stage] = {'attempts': len(stage_ops), 'successful_ms': done[-1] if done else None,
                         'all_attempts_ms': total(op['elapsed_ms'] for op in stage_ops)}
    last = renders[-1] if renders else None
    reused = [e for e in events if e['scene_id'] == scene and e['event'] == 'skipped'
              and e['metadata'].get('cache_status') == 'hit']
    result['reused'] = len(reused)
    result.update(repair_ms=total(op['elapsed_ms'] for op in ops if op['stage'] == 'scene_repair'),
                  cache_config=last['metadata'].get('cache_config') if last else None,
                  cache_status=last['metadata'].get('cache_status') if last else None,
                  final_status=last['status'] if last else None, final_status_stage=last['stage'] if last else None)
    if reused and (not last or parse_time(reused[-1]['timestamp']) > last['begin']):
        result.update(final_status='reused', final_status_stage=reused[-1]['stage'])
    return result


def cache_summary(operations, events, stage):
    """Count cache decisions of render.py. Only the avoided time is an estimate."""
    decisions = [e for e in events if e['stage'] == stage and e['metadata'].get('cache_status') in ('hit', 'miss')
                 and e['event'] in ('skipped', 'metric')]
    if not decisions:
        return None
    hits = [e['metadata'] for e in decisions if e['metadata']['cache_status'] == 'hit']
    reasons = {}
    for e in decisions:
        reason = e['metadata'].get('cache_miss_reason')
        if reason:
            reasons[reason] = reasons.get(reason, 0) + 1
    renders = [op for op in operations if op['stage'] == stage]
    return {
        'requested': len(decisions), 'reused': len(hits), 'hit_rate': len(hits) / len(decisions),
        'renders': len(renders), 'failed_renders': sum(op['status'] in ('failed', 'interrupted') for op in renders),
        'invalid_entries': sum(n for r, n in reasons.items() if r in (
            'artifact_missing', 'artifact_invalid', 'unsupported_manifest_version', 'manifest_unreadable')),
        'miss_reasons': reasons, 'validation_ms': total(e['metadata'].get('cache_validation_ms') for e in decisions),
        'render_ms': total(op['elapsed_ms'] for op in renders),
        'estimated_avoided_render_ms': total(h.get('render_ms') for h in hits)}


def merge_summary(operations, steps):
    """Describe the latest merge. Its steps are parts of elapsed_ms, not additional time."""
    merges = [op for op in operations if op['stage'] == 'merge']
    if not merges:
        return None
    op = merges[-1]
    result = {k: op[k] for k in ('operation_id', 'status', 'elapsed_ms', 'exit_code', 'log_path')}
    result.update({k: op['metadata'].get(k) for k in (
        'merge_strategy', 'fallback_reason', 'compatible', 'compatibility_reasons', 'compatibility_ms', 'ffmpeg_ms',
        'validation_ms', 'merge_ms', 'input_count', 'input_bytes', 'missing_scene_numbers', 'output_bytes', 'duration_s',
        'resolution', 'frame_rate', 'video_codec', 'has_audio')})
    result['steps'] = [{'step': s['metadata']['step'], **{k: s[k] for k in (
        'attempt', 'status', 'elapsed_ms', 'exit_code', 'error_type', 'log_path')}}
        for s in steps if s['metadata']['parent_operation_id'] == op['operation_id']]
    return result


def summarize(run):
    events, malformed = run.events()
    by_id = collect_operations(events)
    run_op = by_id.pop(RUN_OPERATION, None)
    recorded = list(by_id.values())
    # A nested step runs inside its parent, so only the parent counts in stage and wall times.
    operations = [op for op in recorded if not op['metadata'].get('parent_operation_id')]
    steps = [op for op in recorded if op['metadata'].get('parent_operation_id')]
    scenes = [scene_summary(operations, events, s) for s in sorted({e['scene_id'] for e in events if e['scene_id']})]
    stages = [stage_summary(operations, events, s) for s in STAGES if s != 'run']
    outputs = [op['metadata'] for op in operations if op['stage'] == 'merge' and op['status'] == 'success']
    output = outputs[-1] if outputs else {}
    ended = run_op and run_op['end']
    active = active_wall(operations)
    status = run_op['status'] if run_op else 'incomplete'

    def brief(op):
        return {**{k: op[k] for k in ('operation_id', 'stage', 'scene_id', 'attempt', 'log_path')},
                'step': op['metadata'].get('step')}

    def slowest(stage):
        ranked = [{'scene_id': s['scene_id'], 'elapsed_ms': s[stage]['successful_ms']} for s in scenes
                  if s[stage]['successful_ms'] is not None]
        return sorted(ranked, key=lambda s: -s['elapsed_ms'])[:5]

    return {
        'schema_version': SCHEMA_VERSION,
        'run': {
            'run_id': run.id, 'status': 'completed' if status == 'success' else status,
            'started_at': format_time(run_op['begin']) if run_op else None,
            'finished_at': format_time(run_op['end']) if ended else None,
            'total_wall_ms': run_op['elapsed_ms'] if run_op else None,
            'active_wall_ms': active,
            'last_event_at': events[-1]['timestamp'] if events else None,
            'scenes_observed': len(scenes), 'output_path': output.get('output_path'),
            'output_bytes': output.get('output_bytes'), 'output_duration_s': output.get('duration_s'),
            'malformed_lines': malformed, 'environment': run_op['metadata'] if run_op else {}},
        'stages': stages, 'scenes': scenes, 'merge': merge_summary(operations, steps),
        'render_cache': {stage: cache_summary(operations, events, stage) for stage in RENDER_STAGES},
        'bottlenecks': {
            'slowest_draft_scenes': slowest('render_draft'), 'slowest_final_scenes': slowest('render_final'),
            'most_expensive_stages': sorted(
                ({k: s[k] for k in ('stage', 'active_wall_ms', 'aggregate_ms')} for s in stages if s['measured']),
                key=lambda s: -s['active_wall_ms'])[:5],
            'repeated_failures': [s['scene_id'] for s in scenes if s['failed_attempts'] > 1],
            'incomplete_operations': [brief(op) for op in recorded if op['status'] == 'incomplete']},
        'failures': [{**brief(op), 'exit_code': op['exit_code'], 'error_type': op['error_type'],
                      'elapsed_ms': op['elapsed_ms']}
                     for op in recorded if op['status'] in ('failed', 'interrupted')],
        'warnings': [{'stage': e['stage'], 'scene_id': e['scene_id'], 'message': e['metadata'].get('message')}
                     for e in events if e['event'] == 'warning']}


def to_markdown(summary):
    def seconds(ms):
        return 'Unmeasured' if ms is None else f'{ms / 1000:.1f} s'

    def shown(value):
        return 'Unavailable' if value is None else str(value)

    def table(header, rows):
        return ['| ' + ' | '.join(r) + ' |' for r in (header, ['---'] * len(header), *rows)] + ['']

    def label(item):
        scene = f" scene {item['scene_id']}" if item['scene_id'] else ''
        attempt = f" attempt {item['attempt']}" if item['attempt'] else ''
        step = f" {item['step']}" if item['step'] else ''
        return item['stage'] + step + scene + attempt

    run, slow = summary['run'], summary['bottlenecks']
    duration = run['output_duration_s']
    lines = [
        '# Generation Run Summary', '',
        f"- Run: {run['run_id']}", f"- Status: {run['status']}",
        f"- Started: {shown(run['started_at'])}", f"- Finished: {shown(run['finished_at'])}",
        f"- Total wall time: {seconds(run['total_wall_ms'])}",
        f"- Wall time in measured stages: {seconds(run['active_wall_ms'])}",
        f"- Scenes observed: {run['scenes_observed']}", f"- Output: {shown(run['output_path'])}",
        f"- Output duration: {'Unavailable' if duration is None else f'{duration:.1f} s'}", '']
    if run['malformed_lines']:
        lines += [f"Warning: {run['malformed_lines']} malformed event line(s) were ignored.", '']
    lines += ['## Timing', '',
              'Wall time counts overlapping operations once. Aggregate work adds all operations. '
              'Interval is from the first start to the last end, with idle time.', '']
    lines += table(['Stage', 'Wall time', 'Aggregate work', 'Interval', 'OK', 'Failed', 'Incomplete'],
                   [[s['stage'], seconds(s['active_wall_ms']), seconds(s['aggregate_ms']), seconds(s['interval_ms']),
                     str(s['successful']), str(s['failed']), str(s['incomplete'])] for s in summary['stages']])
    if summary['scenes']:
        lines += ['## Scenes', '', 'Render times are for the latest successful attempt.', '']
        lines += table(['Scene', 'Draft', 'Final', 'Attempts', 'Failed', 'Reused', 'Repair', 'Manim cache', 'Final status'],
                       [[s['scene_id'], seconds(s['render_draft']['successful_ms']),
                         seconds(s['render_final']['successful_ms']), str(s['attempts']), str(s['failed_attempts']), str(s['reused']),
                         seconds(s['repair_ms']), shown(s['cache_config'] or s['cache_status']),
                         f"{s['final_status']} ({s['final_status_stage']})" if s['final_status'] else 'Not rendered']
                        for s in summary['scenes']])
    caches = {stage: c for stage, c in summary['render_cache'].items() if c}
    if caches:
        lines += ['## Clip reuse', '', 'Avoided work is an estimate: the earlier render times of the reused clips.', '']
        lines += table(['Stage', 'Requested', 'Reused', 'Hit rate', 'Renders', 'Failed', 'Invalid entries', 'Checks',
                        'Render work', 'Avoided work (estimate)'],
                       [[stage, str(c['requested']), str(c['reused']), f"{c['hit_rate']:.0%}", str(c['renders']),
                         str(c['failed_renders']), str(c['invalid_entries']), seconds(c['validation_ms']),
                         seconds(c['render_ms']), seconds(c['estimated_avoided_render_ms'])] for stage, c in caches.items()])
        lines += [f"- {stage} renders because of {reason}: {n}" for stage, c in caches.items()
                  for reason, n in sorted(c['miss_reasons'].items())] + ['']
    merge = summary['merge']
    if merge:
        def size(value):
            return 'Unavailable' if value is None else f'{value / 1e6:.2f} MB'

        lines += ['## Merge', '', f"- Strategy: {shown(merge['merge_strategy'])}",
                  f"- Time: {seconds(merge['elapsed_ms'])} (check {seconds(merge['compatibility_ms'])}, "
                  f"FFmpeg {seconds(merge['ffmpeg_ms'])}, validation {seconds(merge['validation_ms'])})",
                  f"- Input: {shown(merge['input_count'])} clips, {size(merge['input_bytes'])}",
                  f"- Output: {size(merge['output_bytes'])}"]
        if merge['fallback_reason']:
            lines.append(f"- Fallback reason: {merge['fallback_reason']}")
        lines += [f"- Step {s['step']} attempt {s['attempt']}: {s['error_type'] or s['status']}, "
                  f"{seconds(s['elapsed_ms'])}, log {s['log_path']}" for s in merge['steps']] + ['']
    for title, key in (('Slowest draft scenes', 'slowest_draft_scenes'), ('Slowest final scenes', 'slowest_final_scenes')):
        if slow[key]:
            lines += [f'## {title}', '']
            lines += [f"{i}. Scene {s['scene_id']}: {seconds(s['elapsed_ms'])}" for i, s in enumerate(slow[key], 1)] + ['']
    if slow['most_expensive_stages']:
        lines += ['## Most expensive measured stages', '']
        lines += [f"{i}. {s['stage']}: {seconds(s['active_wall_ms'])}"
                  for i, s in enumerate(slow['most_expensive_stages'], 1)] + ['']
    if slow['repeated_failures']:
        lines += ['## Scenes with repeated failures', '', ', '.join(slow['repeated_failures']), '']
    if summary['failures']:
        lines += ['## Failures', '']
        lines += [f"- {label(f)}: {f['error_type']}, exit code {shown(f['exit_code'])}, log {shown(f['log_path'])}"
                  for f in summary['failures']] + ['']
    if slow['incomplete_operations']:
        lines += ['## Incomplete operations', '']
        lines += [f"- {label(o)} ({o['operation_id']}), log {shown(o['log_path'])}"
                  for o in slow['incomplete_operations']] + ['']
    if summary['warnings']:
        lines += ['## Warnings', '']
        lines += [f"- {w['stage']}{' scene ' + w['scene_id'] if w['scene_id'] else ''}: {shown(w['message'])}"
                  for w in summary['warnings']] + ['']
    return '\n'.join(lines)


def write_atomic(path, text):
    temporary = path.with_name(f'.{path.name}.{uuid.uuid4().hex}')
    try:
        temporary.write_text(text, encoding='utf-8')
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def write_summary(run):
    summary = summarize(run)
    write_atomic(run.dir / 'summary.json', json.dumps(summary, indent=2, ensure_ascii=False) + '\n')
    write_atomic(run.dir / 'summary.md', to_markdown(summary))
    return run.dir / 'summary.md'


# --- Command line -----------------------------------------------------------

class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(EXIT_WRAPPER, f'{self.prog}: error: {message}\n')


def scene_id(text):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}', text):
        raise argparse.ArgumentTypeError('use letters, digits, "_" and "-"')
    return text


def positive(kind):
    def convert(text):
        value = kind(text)
        if not 0 < value < 1e9:
            raise ValueError
        return value
    convert.__name__ = f'positive {kind.__name__}'
    return convert


def key_value(text):
    key, separator, value = text.partition('=')
    if not key or not separator:
        raise argparse.ArgumentTypeError('use KEY=VALUE')
    try:
        return key, json.loads(value)
    except ValueError:
        return key, value


def build_parser():
    parser = Parser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    sub.add_parser('init', help='create a run and print its directory').add_argument('--job-dir', required=True)

    def add(name, text):
        p = sub.add_parser(name, help=text)
        p.add_argument('--run-dir', required=True)
        return p

    stages = [s for s in STAGES if s != 'run']
    start = add('start', 'start a manual stage and print its operation ID')
    finish = add('finish', 'end a manual stage, or the run with --operation-id run')
    finish.add_argument('--operation-id', required=True)
    finish.add_argument('--status', choices=('success', 'failed', 'interrupted'), default='success')
    finish.add_argument('--error-type', choices=ERROR_TYPES)
    event = add('event', 'record a warning, skipped or metric event')
    event.add_argument('--type', choices=('warning', 'skipped', 'metric'), required=True)
    execute_ = add('exec', 'run and measure the command after "--"')
    for p in (finish, event):
        p.add_argument('--message')
    for p in (finish, event, execute_):
        p.add_argument('--meta', type=key_value, action='append', default=[], metavar='KEY=VALUE')
    for p in (start, event, execute_):
        p.add_argument('--stage', choices=stages, required=True)
        p.add_argument('--scene', type=scene_id)
    execute_.add_argument('--operation-id', type=scene_id, help='default: a new ID')
    execute_.add_argument('--attempt', type=positive(int), help='default: the next free number')
    execute_.add_argument('--profile', help='render profile name')
    execute_.add_argument('--source', help='scene source file')
    execute_.add_argument('--output', help='file that the command writes')
    execute_.add_argument('--input-dir', help='directory of input clips')
    execute_.add_argument('--timeout', type=positive(float), help='seconds')
    add('summary', 'write summary.json and summary.md')
    return parser


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    command = []
    if argv[:1] == ['exec'] and '--' in argv:
        split = argv.index('--')
        argv, command = argv[:split], argv[split + 1:]
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.action == 'exec':
        if not command:
            parser.error('exec needs a command after "--"')
        if args.stage in RENDER_STAGES and not args.scene:
            parser.error(f'{args.stage} needs --scene')
    if args.action == 'finish' and args.error_type and args.status == 'success':
        parser.error('--error-type needs --status failed or interrupted')
    try:
        if args.action == 'init':
            print(Run.create(args.job_dir).dir)
            return 0
        run = Run(args.run_dir)
        if args.action == 'exec':
            return execute(run, args, command)
        if args.action == 'start':
            print(run.start(args.stage, args.scene))
        elif args.action == 'summary':
            print(write_summary(run))
        else:
            metadata = dict(args.meta, **({'message': args.message} if args.message else {}))
            if args.action == 'finish':
                run.finish(args.operation_id, args.status, args.error_type, metadata)
            else:
                run.append(stage=args.stage, event=args.type, scene_id=args.scene, metadata=metadata,
                           status='skipped' if args.type == 'skipped' else None)
        return 0
    except (RunlogError, OSError) as e:
        print(f'[runlog] {e}', file=sys.stderr)
        return EXIT_WRAPPER


if __name__ == '__main__':
    sys.exit(main())
