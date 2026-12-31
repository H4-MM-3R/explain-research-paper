"""Render only the scenes whose inputs changed, and reuse valid clips. See references/rendering.md."""
from __future__ import annotations

import argparse
import ast
import contextlib
import hashlib
import importlib.metadata
import json
import os
import platform
import re
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path

import preflight
import resources
import runlog
import video

SCHEMA_VERSION = 1
MANIFEST = 'render-manifest.json'
SCRIPTS = Path(__file__).resolve().parent
QUALITIES = {'l': (854, 480, 15), 'm': (1280, 720, 30), 'h': (1920, 1080, 60), 'p': (2560, 1440, 60),
             'k': (3840, 2160, 60)}
PROFILES = {'draft': (854, 480, 15), 'final': (1920, 1080, 30)}
# x264 starts more threads than CPUs in each render by default. Two are as fast for one render, and leave CPU time for the others.
# The number changes the encoded pixels a little, so it is a fixed value and part of the fingerprint.
ENCODER_THREADS = 2
SCENE_CLASS = r'Scene([0-9][A-Za-z0-9_]*)'
# Generated files are never inputs of a scene.
GENERATED = {'clips', 'media', 'logs', 'frames', '__pycache__', MANIFEST}
DYNAMIC_CODE = {'__import__', 'import_module', 'importlib', 'runpy', 'exec', 'eval', 'execfile'}
FILE_READERS = {'open', 'read_text', 'read_bytes', 'loadtxt', 'genfromtxt', 'fromfile', 'read_csv', 'read_json', 'imread',
                'SVGMobject', 'ImageMobject', 'add_sound', 'listdir', 'scandir', 'walk', 'glob', 'rglob', 'iterdir'}


class RenderError(Exception):
    """The request cannot be processed."""


# --- Render settings -----------------------------------------------------------------

def resolution(text):
    """Parse WIDTHxHEIGHT. Refuse sizes that the encoder or the 16:9 canvas does not support."""
    match = re.fullmatch(r'([0-9]{1,6})x([0-9]{1,6})', text)
    if not match:
        raise argparse.ArgumentTypeError(f'{text!r} is not WIDTHxHEIGHT, for example 1280x720')
    width, height = int(match[1]), int(match[2])
    if not (width and height) or width % 2 or height % 2 or max(width, height) > 16384:
        raise argparse.ArgumentTypeError(f'{text}: H.264 needs an even width and height from 2 to 16384')
    if abs(9 * width - 16 * height) > 9:  # One pixel of width, because 480 lines have no exact 16:9 width.
        raise argparse.ArgumentTypeError(f'{text} is not 16:9, which the scenes are designed for')
    return width, height


def worker_count(text):
    """Parse --jobs. None means automatic."""
    return None if text == 'auto' else runlog.positive(int)(text)


def render_settings(profile, quality=None, size=None, fps=None):
    """Resolve the effective settings: explicit size and frame rate, then the quality preset, then the profile."""
    width, height, rate = QUALITIES[quality] if quality else PROFILES[profile]
    width, height = size or (width, height)
    rate = fps or rate
    rate = int(rate) if rate == int(rate) else rate  # 30 and 30.0 must give the same fingerprint.
    return {'profile': profile, 'width': width, 'height': height, 'fps': rate, 'renderer': 'cairo', 'encoder_threads': ENCODER_THREADS,
            'arguments': ['--renderer', 'cairo', '--resolution', f'{width},{height}', '--fps', str(rate),
                          '--encoder-option', f'threads={ENCODER_THREADS}']}


# --- Scenes and their inputs --------------------------------------------------

def read_config(job):
    """Read the optional scenes.json: {"order": [scene IDs], "dependencies": {scene ID: [paths]}}."""
    path = job / 'scenes.json'
    if not path.exists():
        return {}
    try:
        config = json.loads(path.read_text(encoding='utf-8'))
        order, dependencies = config.get('order', []), config.get('dependencies', {})
        if set(config) - {'order', 'dependencies'} or not all(isinstance(s, str) for s in order):
            raise ValueError('use only "order" and "dependencies", with scene IDs as strings')
        if not all(isinstance(v, list) for v in dependencies.values()):
            raise ValueError('"dependencies" needs a list of paths for each scene')
    except (ValueError, AttributeError) as e:
        raise RenderError(f'Invalid {path}: {e}') from None
    return config


def discover(job, config):
    """Return {scene ID: (file, class name)} in assembly order. Class Scene04 has ID 04, in any file."""
    scenes = {}
    for path in sorted((job / 'scenes').glob('*.py')):
        source = path.read_text(encoding='utf-8', errors='replace')
        try:
            classes = [n for n in ast.parse(source).body if isinstance(n, ast.ClassDef)]
            names = [n.name for n in classes]
        except (SyntaxError, ValueError):  # The preflight reports the error for this scene only.
            names, classes = re.findall(r'^class\s+(\w+)', source, re.M), []
        ids = [m[1] for m in (re.fullmatch(SCENE_CLASS, name) for name in names) if m]
        number = re.match(r'(?:s|scene_?)?([0-9]+)', path.name, re.I)
        # A file such as s07_helpers.py is allowed, but not if it has a scene that would be left out.
        if not ids and number and (path.name[0].isdigit() or any('Scene' in ast.dump(base) for c in classes for base in c.bases)):
            raise RenderError(f'{path} has no scene class with a name such as Scene{number[1]}')
        for scene in ids:
            if scene in scenes:
                raise RenderError(f'Scene {scene} is defined twice: {scenes[scene][0]} and {path}')
            scenes[scene] = (path, 'Scene' + scene)
    if not scenes:
        raise RenderError(f'No scene classes in {job / "scenes"}')
    unknown = set(config.get('dependencies', {})) - set(scenes)
    if unknown:
        raise RenderError(f'scenes.json has dependencies for unknown scenes: {sorted(unknown)}')
    order = config.get('order') or sorted(scenes, key=lambda s: (int(re.match('[0-9]+', s)[0]), s))
    if sorted(order) != sorted(scenes):
        raise RenderError(f'"order" in scenes.json must list every scene once: {sorted(scenes)}')
    return {s: scenes[s] for s in order}


def existing_files(tree, bases):
    """Return the local files that string constants name."""
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and 0 < len(node.value) < 500:
            for base in bases:
                with contextlib.suppress(OSError, ValueError):
                    if (base / node.value).is_file():
                        found.add(base / node.value)
    return found


def inspect_source(path, job):
    """Find local dependencies with static analysis. Report what it cannot resolve."""
    result = {'modules': set(), 'files': set(), 'packages': set(), 'uncertain': set(), 'stateful': False}
    try:
        tree = ast.parse(path.read_text(encoding='utf-8'))
    except (SyntaxError, ValueError, OSError):
        result['uncertain'].add('unreadable source')
        return result
    roots, bases = [job / 'scenes', job], [job, job / 'scenes', path.parent]
    result['files'] = existing_files(tree, bases)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            targets = [(root, alias.name) for alias in node.names for root in roots]
        elif isinstance(node, ast.ImportFrom):
            starts = [path.parents[node.level - 1]] if node.level else roots
            module = node.module or ''
            targets = [(s, name) for s in starts for name in [module] + [f'{module}.{a.name}' for a in node.names]]
        else:
            targets = []
        for base, name in targets:
            result['modules'] |= preflight.local_modules(base, name)
            result['packages'].add(name.split('.')[0])
            result['stateful'] |= 'random' in name.split('.')
            if DYNAMIC_CODE & set(name.split('.')):
                result['uncertain'].add(f'dynamic code: {name}')
        name = node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else None
        if name in DYNAMIC_CODE or (name == 'path' and isinstance(node, ast.Attribute)
                                    and isinstance(node.value, ast.Name) and node.value.id == 'sys'):
            result['uncertain'].add(f'dynamic code: {name}')
        if isinstance(node, ast.Call):
            called = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, 'attr', None)
            numpy_load = called == 'load' and getattr(getattr(node.func, 'value', None), 'id', None) in ('np', 'numpy')
            if (called in FILE_READERS or numpy_load) and not existing_files(node, bases):
                result['uncertain'].add(f'unresolved file: {called}')
        # Manim skips frames of cached animations, which changes the state of such code.
        if name in ('random', 'default_rng') or (isinstance(node, ast.arg) and node.arg == 'dt'):
            result['stateful'] = True
    result['packages'].discard('')
    return result


def job_files(directory):
    """Return every file below a directory, without generated and hidden files."""
    files = set()
    for root, folders, names in os.walk(directory):
        folders[:] = [f for f in folders if f not in GENERATED and not f.startswith('.')]
        files |= {Path(root, n) for n in names if n not in GENERATED and not n.startswith('.')
                  and not n.endswith(('.pyc', '.mp4'))}
    return files


def package_versions(packages):
    """Return versions of Manim, its requirements and the packages that a scene imports."""
    try:
        requirements = importlib.metadata.requires('manim') or []
        versions = {'manim': importlib.metadata.version('manim')}
    except importlib.metadata.PackageNotFoundError:
        raise RenderError('Manim is not installed for this Python. Run render.py with the Python that runs Manim.') from None
    for name in {re.match(r'[\w.-]+', r)[0] for r in requirements} | packages:
        with contextlib.suppress(importlib.metadata.PackageNotFoundError, ValueError):
            versions[name.lower()] = importlib.metadata.version(name)
    return {**versions, 'python': '.'.join(platform.python_version_tuple()[:2])}


def collect_inputs(job, scene, path, class_name, settings, declared, sandboxed):
    """Return everything that can change the clip. Equal inputs give an equal fingerprint."""
    sources, queue = {}, [path]
    while queue:
        current = queue.pop()
        if current not in sources:
            sources[current] = inspect_source(current, job)
            queue += sorted(sources[current]['modules'])
    files = set(sources).union(*(s['files'] for s in sources.values()))
    uncertain = sorted(set().union(*(s['uncertain'] for s in sources.values())))
    for name in declared:
        target = job / name
        if not target.exists():
            raise RenderError(f'Scene {scene} declares a missing dependency: {name}')
        files |= job_files(target) if target.is_dir() else {target}
    if uncertain:
        files |= job_files(job)
    configs = [job / 'manim.cfg', job / 'scenes' / 'manim.cfg']
    if not sandboxed:  # The sandbox hides the home directory.
        configs.append(Path.home() / '.config' / 'manim' / 'manim.cfg')
    files |= {c for c in configs if c.is_file()}

    def label(p):
        p = Path(os.path.abspath(p))
        return p.relative_to(job).as_posix() if p.is_relative_to(job) else runlog.clean_text(str(p))

    inputs = {
        'schema_version': SCHEMA_VERSION, 'class_name': class_name, 'source': label(path),
        'files': {label(p): sha256(p) for p in sorted(files)},
        'render': {k: settings[k] for k in ('width', 'height', 'fps', 'renderer', 'encoder_threads')},
        'versions': package_versions(set().union(*(s['packages'] for s in sources.values()))),
        'uncertain': uncertain}
    return inputs, any(s['stateful'] for s in sources.values())


def sha256(path):
    with open(path, 'rb') as f:
        digest = hashlib.sha256()
        for block in iter(lambda: f.read(1 << 20), b''):
            digest.update(block)
        return digest.hexdigest()


def fingerprint(inputs):
    return 'sha256:' + hashlib.sha256(json.dumps(inputs, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


# --- Layout diagnostics ----------------------------------------------------------------

def layout_results(log):
    """Read the layout lines that a scene printed with visual.py. Scene code can print anything, so check types and limit sizes."""
    checkpoints, findings, spent = 0, [], 0.0
    for line in log.splitlines():
        if not line.startswith('[layout] ') or len(line) > 100_000:
            continue
        try:
            data = json.loads(line[9:])
            name, ms, at = str(data['checkpoint'])[:80], float(data['ms']), data['time']
            entries = [{
                'severity': 'error' if f['severity'] == 'error' else 'warning', 'code': re.sub(r'[^A-Z_]', '', str(f['code']))[:60],
                'message': str(f['message'])[:300], 'objects': [str(o)[:60] for o in f['objects'][:4]], 'role': f['role'] and str(f['role'])[:20],
                'measured': json.loads(json.dumps(f['measured'])[:500]), 'checkpoint': name,
                'time_s': float(at) if isinstance(at, (int, float)) else None} for f in data['findings'][:50]]
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            continue
        checkpoints += at is not None  # Helpers report without a scene, and are not checkpoints.
        spent += ms if 0 <= ms < 1e6 else 0
        findings += entries
    if not checkpoints and not findings:
        return {}
    unique = list({json.dumps([f[k] for k in ('code', 'checkpoint', 'objects', 'message')]): f for f in findings}.values())
    return {'layout_checkpoints': checkpoints, 'layout_errors': sum(f['severity'] == 'error' for f in unique),
            'layout_warnings': sum(f['severity'] == 'warning' for f in unique), 'layout_codes': sorted({f['code'] for f in unique})[:20],
            'layout_ms': round(spent, 1), 'layout_findings': sorted(unique, key=lambda f: f['severity'])[:20]}


def show_layout(scene, layout):
    for f in layout.get('layout_findings', ()):
        at = '' if f['time_s'] is None else f', {f["time_s"]:.1f} s'
        print(f'{f["severity"].upper()} {f["code"]}\n  Scene {scene}, checkpoint {f["checkpoint"]}{at}\n  {f["message"]}', flush=True)


# --- Manifest -------------------------------------------------------------------

class Manifest:
    """State of the reusable clips. It holds {"scenes": {scene ID: {profile: entry}}}."""

    def __init__(self, job):
        self.path = job / MANIFEST

    def read(self):
        """Return (scenes, problem). An unusable manifest never gives a cache hit."""
        try:
            data = json.loads(self.path.read_text(encoding='utf-8'))
            if data['schema_version'] != SCHEMA_VERSION:
                return {}, 'unsupported_manifest_version'
            if not all(isinstance(e, dict) for s in data['scenes'].values() for e in s.values()):
                return {}, 'manifest_unreadable'
            return data['scenes'], None
        except FileNotFoundError:
            return {}, None
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return {}, 'manifest_unreadable'

    def update(self, scene, profile, change):
        """Replace one entry with change(entry). The lock is held only for this read and write."""
        with open(self.path.with_name(f'.{MANIFEST}.lock'), 'a+b') as f, runlog.exclusive(f):
            scenes, problem = self.read()
            if problem:  # Keep the unusable file for inspection.
                os.replace(self.path, self.path.with_name(f'{MANIFEST}.{uuid.uuid4().hex[:8]}.bak'))
            entries = scenes.setdefault(scene, {})
            entries[profile] = change(entries.get(profile, {}))
            runlog.write_atomic(self.path, json.dumps({'schema_version': SCHEMA_VERSION, 'scenes': scenes}, indent=2,
                                                      sort_keys=True) + '\n')


def check_clip(path, render):
    """Check a clip through its metadata. Return its duration."""
    if path.is_symlink() or not path.is_file() or not path.stat().st_size:
        raise video.ValidationError('missing or empty')
    try:
        info = video.probe(path)
        stream = video.stream(info, 'video')
        size, rate = (stream['width'], stream['height']), Fraction(stream['r_frame_rate'])
        duration = float(info['format']['duration'])
    except (subprocess.CalledProcessError, KeyError, TypeError, ValueError, ZeroDivisionError):
        raise video.ValidationError('not a readable video') from None
    # Manim writes rates such as 29.97 as 30000/1001 if they are less than 0.02 apart.
    if size != (render['width'], render['height']) or abs(float(rate) - render['fps']) >= 0.02:
        raise video.ValidationError(f'{size[0]}x{size[1]} at {rate} fps, expected {render["width"]}x{render["height"]} at {render["fps"]} fps')
    if not duration > 0:
        raise video.ValidationError('no duration')
    return duration


def changed_inputs(old, new):
    """Name the inputs that differ and the most specific reason that they support."""
    if not isinstance(old, dict) or not {'files', 'render', 'versions', 'source'} <= set(old):
        return 'fingerprint_changed', []
    files = sorted(k for k in {*old['files'], *new['files']} if old['files'].get(k) != new['files'].get(k))
    others = [k for k in ('render', 'versions', 'class_name', 'source') if old.get(k) != new.get(k)]
    if new['source'] in files:
        reason = 'source_changed'
    elif files:
        reason = 'dependency_resolution_uncertain' if new['uncertain'] else 'dependency_changed'
    else:
        reason = {'render': 'render_config_changed', 'versions': 'renderer_version_changed'}.get(
            others[0] if others else None, 'fingerprint_changed')
    return reason, files + others


def lookup(job, manifest, scene, profile, inputs):
    """Return (entry, None, []) for a reusable clip, otherwise (None, reason, details)."""
    scenes, problem = manifest.read()
    entry = scenes.get(scene, {}).get(profile)
    if problem or not entry:
        return None, problem or 'no_manifest_entry', []
    if entry.get('status') != 'success':
        return None, 'previous_attempt_failed', []
    if entry.get('fingerprint') != fingerprint(inputs):
        return (None, *changed_inputs(entry.get('inputs'), inputs))
    clip = job / 'clips' / profile / f'{scene}.mp4'
    if not clip.exists():
        return None, 'artifact_missing', []
    try:
        check_clip(clip, inputs['render'])
        if sha256(clip) != entry.get('clip_sha256'):
            raise video.ValidationError('content changed after the render')
    except video.ValidationError as e:
        return None, 'artifact_invalid', [str(e)]
    return entry, None, []


# --- Rendering --------------------------------------------------------------------

def manim_command(job, media, path, class_name, settings, cached, sandboxed):
    """Build the Manim command, by default inside bubblewrap without network, home or write access to the job."""
    command = [sys.executable, '-m', 'manim', 'render', *settings['arguments'], '--progress_bar', 'none',
               '--media_dir', str(media), *([] if cached else ['--disable_caching']), str(path.relative_to(job)), class_name]
    # One thread for each scene, because scenes run in parallel. Wide lines keep log messages in one piece.
    env = {'PYTHONPATH': str(job / 'scenes'), 'PYTHONDONTWRITEBYTECODE': '1', 'OMP_NUM_THREADS': '1',
           'OPENBLAS_NUM_THREADS': '1', 'COLUMNS': '200'}
    if not sandboxed:
        return ['env', *(f'{k}={v}' for k, v in env.items()), *command]
    env.update(PATH='/usr/bin:/bin', HOME='/tmp', LANG='C.UTF-8')
    box = ['bwrap', '--unshare-all', '--die-with-parent', '--new-session', '--clearenv']
    for key, value in env.items():
        box += ['--setenv', key, value]
    box += ['--proc', '/proc', '--dev', '/dev', '--tmpfs', '/tmp', '--ro-bind', '/usr', '/usr']
    for name in ('bin', 'sbin', 'lib', 'lib64'):
        root = Path('/', name)
        if root.is_symlink():
            box += ['--symlink', os.readlink(root), str(root)]
        elif root.exists():
            box += ['--ro-bind', str(root), str(root)]
    for path_ in ('/etc/fonts', '/etc/alternatives', '/etc/texmf', '/etc/ld.so.cache', '/var/lib/texmf', '/var/cache/fontconfig'):
        box += ['--ro-bind-try', path_, path_]
    for prefix in sorted({sys.prefix, sys.base_prefix}):
        if not Path(prefix).is_relative_to('/usr'):
            box += ['--ro-bind', prefix, prefix]
    return [*box, '--ro-bind', str(job), str(job), '--bind', str(media), str(media), '--chdir', str(job), *command]


BUSY = 'busy'


class Coordinator:
    def __init__(self, args):
        self.args, self.job = args, Path(args.job_dir).resolve()
        self.run = runlog.Run(args.run_dir)
        if self.run.job_dir != self.job:
            raise RenderError(f'{self.run.dir} is not a run of {self.job}')
        self.profile, self.stage = args.profile, f'render_{args.profile}'
        self.settings = render_settings(args.profile, args.quality, args.resolution, args.fps)
        self.log_settings = {'effective_resolution': f'{self.settings["width"]}x{self.settings["height"]}',
                             'effective_fps': self.settings['fps'], 'quality_preset': args.quality}
        self.config = read_config(self.job)
        self.scenes = discover(self.job, self.config)
        self.manifest = Manifest(self.job)
        self.manim_api = preflight.ApiLoader(self.job)

    def inputs(self, scene):
        path, class_name = self.scenes[scene]
        declared = self.config.get('dependencies', {}).get(scene, [])
        return collect_inputs(self.job, scene, path, class_name, self.settings, declared, not self.args.no_sandbox)

    def meta_arguments(self):
        return [a for k, v in self.log_settings.items() if v is not None for a in ('--meta', f'{k}={v}')]

    def decide(self, scene):
        """Record a cache decision. Return None for a reused clip, BUSY if another process renders the scene, otherwise the
        work to do with its lock held."""
        # The lock covers one scene and profile. After it is free, a second process finds the finished clip.
        media = self.job / 'media' / self.profile / scene
        media.mkdir(parents=True, exist_ok=True)
        lock = open(media.with_name(f'{scene}.lock'), 'a+b')
        try:
            if not runlog.try_lock(lock):
                lock.close()
                return BUSY
            began = time.monotonic()
            inputs, stateful = self.inputs(scene)
            entry, reason, details = lookup(self.job, self.manifest, scene, self.profile, inputs)
            if self.args.force:
                entry, reason, details = None, 'forced_render', []
            metadata = {'render_profile': self.profile, **self.log_settings, 'fingerprint': fingerprint(inputs),
                        'cache_status': 'hit' if entry else 'miss', 'uncertain_dependencies': inputs['uncertain'],
                        'cache_validation_ms': round((time.monotonic() - began) * 1000)}
            if entry:
                metadata.update({k: entry.get(k) for k in ('clip_path', 'render_ms', 'layout_warnings')}, producing_run_id=entry.get('run_id'))
                self.run.append(stage=self.stage, event='skipped', status='skipped', scene_id=scene, metadata=metadata)
                print(f'{scene}: reused {entry["clip_path"]}')
                lock.close()
                return None
            metadata.update(cache_miss_reason=reason, cache_miss_details=details[:20])
            self.run.append(stage=self.stage, event='metric', scene_id=scene, metadata=metadata)
            print(f'{scene}: render, {reason}{": " + ", ".join(details[:5]) if details else ""}', flush=True)
            return {'scene': scene, 'inputs': inputs, 'stateful': stateful, 'media': media, 'lock': lock,
                    'operation': 'op-' + uuid.uuid4().hex[:12]}
        except BaseException:
            lock.close()
            raise

    def preflight(self, scene, inputs, rendering):
        """Check the code of one scene without running it. Return True if it can be rendered."""
        # The result does not depend on the size or frame rate, so the final render reuses the check of the draft.
        identity = fingerprint({**{k: v for k, v in inputs.items() if k != 'render'}, 'preflight': sha256(preflight.__file__)})
        metadata = {'validation_mode': 'static', 'fingerprint': identity, 'manim_version': inputs['versions'].get('manim')}
        entry = self.manifest.read()[0].get(scene, {}).get('preflight', {})
        if entry.get('fingerprint') == identity and not self.args.force:  # Only passed checks are stored.
            self.run.append(stage='preflight', event='skipped', status='skipped', scene_id=scene, metadata={
                **metadata, 'preflight_result': 'passed', 'warning_count': entry.get('warnings'), 'producing_run_id': entry.get('run_id')})
            return True
        attempt, log_path, log = self.run.open_log('preflight', scene)
        base = dict(stage='preflight', scene_id=scene, attempt=attempt, operation_id='op-' + uuid.uuid4().hex[:12],
                    log_path=log_path.relative_to(self.run.dir).as_posix())
        self.run.append(event='start', status='running', metadata=metadata, **base)
        began, loaded = time.monotonic(), self.manim_api.loaded

        def end(**fields):
            self.run.append(elapsed_ms=round((time.monotonic() - began) * 1000), metadata=metadata, **fields, **base)

        with log:
            try:
                findings = preflight.check(self.job, scene, *self.scenes[scene], self.manim_api)
            except BaseException:
                end(event='error', status='interrupted', error_type='interrupted')
                raise
            log.write(('\n\n'.join(map(preflight.describe, findings)) or 'No findings.').encode() + b'\n')
        errors = sum(f['severity'] == preflight.ERROR for f in findings)
        metadata.update(preflight_result='failed' if errors else 'passed', error_count=errors, warning_count=len(findings) - errors,
                        diagnostic_codes=sorted({f['code'] for f in findings}), diagnostics=findings[:20],
                        rendering_blocked=bool(errors and rendering),
                        api_load_ms=self.manim_api.load_ms if self.manim_api.loaded and not loaded else None)
        if errors:
            end(event='error', status='failed', error_type='validation_failed')
            print(f'{scene}: preflight FAILED, {errors} error(s), log {base["log_path"]}', flush=True)
        else:
            end(event='finish', status='success')
            self.manifest.update(scene, 'preflight', lambda _: {
                'status': 'passed', 'fingerprint': identity, 'warnings': len(findings), 'run_id': self.run.id})
        for finding in findings:
            print(preflight.describe(finding), flush=True)
        return not errors

    def check_only(self):
        """Check the requested scenes without a render. Do not change any clip."""
        requested = self.requested()
        passed = [s for s in requested if self.preflight(s, self.inputs(s)[0], rendering=False)]
        failed = len(requested) - len(passed)
        print(f'preflight: {len(requested)} checked, {len(passed)} passed, {failed} failed')
        if self.args.runtime_check and passed:
            self.stage = 'preflight'
            broken = self.run_all([{'scene': s} for s in passed], self.start_runtime_check, self.finish_runtime_check)
            print(f'runtime check: {len(passed)} checked, {len(broken)} failed')
            failed += len(broken)
        return 1 if failed else 0

    def start_runtime_check(self, work):
        """Run the scene code in the sandbox. With -s, Manim skips the frames and keeps only the last one."""
        path, class_name = self.scenes[work['scene']]
        work['media'] = tempfile.TemporaryDirectory(prefix='preflight-')
        settings = {**self.settings, 'arguments': [*self.settings['arguments'], '-s']}
        command = manim_command(self.job, Path(work['media'].name).resolve(), path, class_name, settings, False, not self.args.no_sandbox)
        work['process'] = subprocess.Popen(
            [sys.executable, str(SCRIPTS / 'runlog.py'), 'exec', '--run-dir', str(self.run.dir), '--stage', 'preflight',
             '--scene', work['scene'], '--source', str(path), '--timeout', str(self.args.timeout), '--meta', 'validation_mode=runtime',
             '--', *command], cwd=self.job, stdin=subprocess.DEVNULL)

    def finish_runtime_check(self, work):
        work['media'].cleanup()
        logs = sorted((self.run.dir / 'preflight' / work['scene']).glob('attempt-*.log'))
        layout = layout_results(logs[-1].read_text(encoding='utf-8', errors='replace')) if logs else {}
        show_layout(work['scene'], layout)
        return work['process'].returncode == 0 and not layout.get('layout_errors')

    def start(self, work):
        """Start Manim through the logging wrapper."""
        scene, media, identity = work['scene'], work['media'], fingerprint(work['inputs'])
        path, class_name = self.scenes[scene]
        # Off by default: it slows down a first render and helps only when the same inputs render again.
        cached = self.args.manim_cache and not work['stateful']
        cache_reason = 'requested' if cached else 'stateful_scene' if self.args.manim_cache else 'default'
        if self.args.manim_cache and not cached:
            print(f'{scene}: Manim cache is off, because the code uses random numbers or dt updaters', flush=True)
        segments = self.manifest.read()[0].get(scene, {}).get(self.profile, {}).get('manim_cache')
        if not cached or segments != identity:
            # Manim's own cache keys miss some code changes, and a stopped render leaves partial segments.
            # Therefore segments are reused only for the same inputs after a complete render.
            shutil.rmtree(media)
            media.mkdir()
        self.manifest.update(scene, self.profile, lambda e: {**e, 'manim_cache': None, 'status': e.get('status', 'incomplete')})
        height, fps = work['inputs']['render']['height'], work['inputs']['render']['fps']
        work.update(cached=cached, output=media / 'videos' / path.stem / f'{height}p{fps:g}' / f'{class_name}.mp4')
        work['output'].unlink(missing_ok=True)
        command = manim_command(self.job, media, path, class_name, self.settings, cached, not self.args.no_sandbox)
        # The wrapper inherits the lock, so the scene stays locked if only this process is killed.
        work['process'] = subprocess.Popen(
            [sys.executable, str(SCRIPTS / 'runlog.py'), 'exec', '--run-dir', str(self.run.dir), '--stage', self.stage,
             '--scene', scene, '--profile', self.profile, '--operation-id', work['operation'], '--source', str(path),
             '--output', str(work['output']), '--timeout', str(self.args.timeout), '--meta', f'fingerprint={identity}',
             '--meta', f'cache_config={"enabled" if cached else "disabled"}', '--meta', f'cache_config_reason={cache_reason}',
             '--meta', 'renderer=cairo', *(a for k, v in work['schedule'].items() for a in ('--meta', f'{k}={json.dumps(v)}')),
             *self.meta_arguments(), '--', *command],
            cwd=self.job, stdin=subprocess.DEVNULL, **({'pass_fds': [work['lock'].fileno()]} if os.name == 'posix' else {}))

    def finish(self, work):
        """Validate and publish the clip, then record it. Return True on success."""
        scene, inputs, code = work['scene'], work['inputs'], work['process'].returncode
        events = [e for e in self.run.events()[0] if e['operation_id'] == work['operation']]
        ended = next((e for e in events if e['event'] in ('finish', 'error')), None)
        now = runlog.format_time(datetime.now(timezone.utc))
        error = None if code == 0 else f'exit code {code}'
        log = (self.run.dir / ended['log_path']).read_text(encoding='utf-8', errors='replace') if ended else ''
        layout = layout_results(log)
        show_layout(scene, layout)
        if error and layout:
            self.run.append(stage=self.stage, event='metric', scene_id=scene, operation_id=work['operation'], metadata=layout)
        if not error:
            usage = work['usage'].result()
            metadata, began = {'output_validation': 'passed', **usage, **layout}, time.monotonic()
            played = re.findall(r'Played (\d+) animations', log)
            metadata.update(manim_animations=int(played[-1]) if played else None,
                            manim_cached_animations=len(re.findall(r'Using cached data', log)) if work['cached'] else None)
            try:
                duration = check_clip(work['output'], inputs['render'])
                if layout.get('layout_errors'):
                    raise video.ValidationError(f'{layout["layout_errors"]} layout error(s), see the messages above')
                if fingerprint(self.inputs(scene)[0]) != fingerprint(inputs):
                    raise video.ValidationError('inputs changed during the render')
                digest = sha256(work['output'])
                clip = self.job / 'clips' / self.profile / f'{scene}.mp4'
                clip.parent.mkdir(parents=True, exist_ok=True)
                # After a stop between the next two steps, the old hash does not match, so the scene renders again.
                os.replace(work['output'], clip)
                entry = {'status': 'success', 'fingerprint': fingerprint(inputs), 'inputs': inputs,
                         'clip_path': clip.relative_to(self.job).as_posix(), 'clip_sha256': digest,
                         'duration_seconds': duration, **inputs['render'], 'source_dependencies': sorted(inputs['files']),
                         'completed_at': now, 'run_id': self.run.id, 'render_ms': ended['elapsed_ms'],
                         'layout_warnings': layout.get('layout_warnings'),
                         'peak_process_rss_bytes': usage['peak_process_rss_bytes'],
                         'manim_cache': fingerprint(inputs) if work['cached'] else None}
                self.manifest.update(scene, self.profile, lambda _: entry)
                print(f'{scene}: rendered {entry["clip_path"]} in {ended["elapsed_ms"] / 1000:.1f} s', flush=True)
            except (video.ValidationError, RenderError, OSError) as e:
                error = f'output validation: {e}'
                metadata.update(output_validation='failed', validation_error=str(e))
            metadata['output_validation_ms'] = round((time.monotonic() - began) * 1000)
            self.run.append(stage=self.stage, event='metric', scene_id=scene, operation_id=work['operation'], metadata=metadata)
        if error:
            failure = {'fingerprint': fingerprint(inputs), 'error': error, 'at': now, 'run_id': self.run.id}
            # An older successful clip stays valid for its own fingerprint.
            self.manifest.update(scene, self.profile, lambda e: {
                **e, 'status': 'success' if e.get('status') == 'success' else 'failed', 'last_failure': failure})
            print(f'{scene}: FAILED, {error}, log {ended["log_path"] if ended else "unknown"}', flush=True)
        work['lock'].close()
        return not error

    def requested(self):
        requested = sorted(set(self.args.scene or self.scenes))
        unknown = [s for s in requested if s not in self.scenes]
        if unknown:
            raise RenderError(f'Unknown scene {", ".join(unknown)}. Available: {", ".join(self.scenes)}')
        return requested

    def prepare(self, scenes):
        """Decide about scenes. Return the work that is ready to render and the scenes that another process renders."""
        ready, busy = [], []
        for scene in scenes:
            work = self.decide(scene)
            if work is BUSY:
                busy.append(scene)
            elif not work:
                self.counts['reused'] += 1
            elif self.preflight(scene, work['inputs'], rendering=True):
                self.counts['rendered'] += 1
                ready.append(work)
            else:
                self.counts['blocked'] += 1
                work['lock'].close()
        return ready, busy

    def render(self):
        requested, self.counts = self.requested(), dict.fromkeys(('reused', 'rendered', 'blocked'), 0)
        ready, busy = self.prepare(requested)
        if busy:
            print(f'Another command renders {", ".join(busy)}. The other scenes continue. Start one command for all scenes.', flush=True)
        failed, blocked = self.run_all(ready, self.start, self.finish, busy), self.counts['blocked']
        print(f'{self.profile}: {len(requested)} requested, {self.counts["reused"]} reused, {self.counts["rendered"]} rendered, {len(failed)} failed'
              + (f', {blocked} blocked by preflight' if blocked else ''))
        return 1 if failed or blocked else 0

    def estimate(self, scenes):
        """Return {scene: (milliseconds, source)} from earlier renders. The values only decide the order."""
        entries = self.manifest.read()[0]
        other = next(p for p in PROFILES if p != self.profile)
        own, rest = ({s: e[p]['render_ms'] for s, e in entries.items() if e.get(p, {}).get('render_ms')} for p in (self.profile, other))
        # Bring the times of the other profile to the scale of this one.
        scale = statistics.median([own[s] / rest[s] for s in own if s in rest] or [1])
        return {s: (own[s], f'earlier_{self.profile}_render') if s in own else (round(rest[s] * scale), f'earlier_{other}_render')
                for s in scenes if s in own or s in rest}

    def order(self, waiting):
        """Put long scenes first, so that short ones fill the end. Scenes without an estimate count as average."""
        estimates = self.estimate([w['scene'] for w in waiting])
        average = statistics.median([ms for ms, _ in estimates.values()] or [0])
        for work in waiting:
            work['estimate'] = estimates.get(work['scene'], (None, None))
        waiting.sort(key=lambda w: (-(average if w['estimate'][0] is None else w['estimate'][0]), w['scene']))
        return 'longest_estimated_first' if estimates else 'scene_id'

    def worker_memory(self):
        """Return the memory that one render needs: the largest earlier peak for this size, or a rule from measurements."""
        width, height = self.settings['width'], self.settings['height']
        peaks = [e[self.profile]['peak_process_rss_bytes'] for e in self.manifest.read()[0].values()
                 if e.get(self.profile, {}).get('peak_process_rss_bytes')
                 and (e[self.profile].get('width'), e[self.profile].get('height')) == (width, height)]
        return max(peaks) if peaks else 250 * resources.MB + 200 * width * height

    def run_all(self, waiting, start, finish, busy=()):
        """Keep the workers busy: start the next scene when one ends. Return the scenes that failed."""
        waiting, busy, running, failed = list(waiting), list(busy), [], []
        if not waiting and not busy:
            return failed
        policy, need = self.order(waiting), self.worker_memory()
        capacity, memory = resources.cpu_capacity(), resources.memory()
        limit, reason = resources.worker_limit(self.args.jobs, len(waiting) + len(busy), capacity, memory, need)
        reserve = resources.reserve(memory['total_bytes'])
        self.run.append(stage=self.stage, event='metric', metadata={
            'scheduling': 'start', 'requested_workers': self.args.jobs or 'auto', 'worker_limit': limit, 'worker_limit_reason': reason,
            'cpu_capacity': capacity, 'total_memory_bytes': memory['total_bytes'], 'available_memory_bytes': memory['available_bytes'],
            'memory_per_worker_bytes': need, 'memory_reserve_bytes': reserve, 'pending_scenes': [w['scene'] for w in waiting] + busy,
            'scheduling_policy': policy})
        print(f'{len(waiting) + len(busy)} to render, {limit} at the same time ({reason})', flush=True)
        began = last = sampled = time.monotonic()
        busy_ms = slot_ms = memory_wait = lock_wait = 0.0
        paused, retry, peak, lowest, samples = False, began + 1, 0, memory['available_bytes'], 0
        cpu_first = cpu_last = resources.cpu_times()
        try:
            with open(self.run.dir / 'resources.jsonl', 'a', encoding='utf-8') as log:
                while waiting or running or busy:
                    now = time.monotonic()
                    # Count the time since the last pass with the state of that pass.
                    busy_ms, slot_ms = busy_ms + (now - last) * len(running) * 1000, slot_ms + (now - last) * limit * 1000
                    memory_wait += (now - last) * 1000 if paused else 0
                    lock_wait += (now - last) * 1000 if busy and not waiting and len(running) < limit else 0
                    last = now
                    if busy and now >= retry:
                        more, busy = self.prepare(busy)
                        if more:
                            waiting += more
                            self.order(waiting)
                        retry = time.monotonic() + 1
                    while waiting and len(running) < limit:
                        available = resources.memory()['available_bytes']
                        growing = sum(now - w['started'] < resources.SETTLE_SECONDS for w in running)
                        # One render always runs, so a lack of memory cannot stop the work completely.
                        allowed = not running or resources.admits(available, need, reserve, growing, paused)
                        if allowed == paused:
                            paused = not allowed
                            self.run.append(stage=self.stage, event='metric', metadata={
                                'scheduling': 'paused' if paused else 'resumed', 'reason': 'memory', 'available_memory_bytes': available,
                                'running': len(running), 'queued': len(waiting)})
                            print(f'{"Waiting for" if paused else "Enough"} memory, {len(running)} running, {len(waiting)} queued', flush=True)
                        if not allowed:
                            break
                        work = waiting.pop(0)
                        work.update(started=now, schedule={
                            'queue_wait_ms': round((now - began) * 1000), 'active_workers_at_start': len(running),
                            'estimate_ms': work['estimate'][0], 'estimate_source': work['estimate'][1]})
                        running.append(work)
                        start(work)
                        work['usage'] = resources.ProcessTree(work['process'].pid)
                        peak = max(peak, len(running))
                    if now - sampled >= resources.SAMPLE_SECONDS:
                        cpu, available = resources.cpu_times(), resources.memory()['available_bytes']
                        for work in running:
                            work['usage'].sample()
                        lowest = min((v for v in (lowest, available) if v is not None), default=None)
                        log.write(json.dumps({
                            'timestamp': runlog.format_time(datetime.now(timezone.utc)), 'stage': self.stage, 'running': len(running),
                            'queued': len(waiting), 'paused': paused, 'system_cpu_percent': resources.cpu_percent(cpu_last, cpu),
                            'available_memory_bytes': available}) + '\n')
                        log.flush()
                        cpu_last, sampled, samples = cpu, now, samples + 1
                    for work in [w for w in running if w['process'].poll() is not None]:
                        if not finish(work):
                            failed.append(work['scene'])
                        running.remove(work)
                    if running or busy:
                        time.sleep(0.05)
        finally:
            started = [w['process'] for w in running if 'process' in w]
            for process in started:  # Only after an interruption. The wrapper logs it and stops Manim.
                process.terminate()
            for process in started:
                process.wait()
            self.run.append(stage=self.stage, event='metric', metadata={
                'scheduling': 'end', 'worker_limit': limit, 'peak_workers': peak, 'worker_busy_ms': round(busy_ms),
                'worker_slot_ms': round(slot_ms), 'memory_wait_ms': round(memory_wait), 'lock_wait_ms': round(lock_wait), 'samples': samples,
                'system_cpu_percent': resources.cpu_percent(cpu_first, resources.cpu_times()), 'min_available_memory_bytes': lowest})
        return failed

    def merge(self, output):
        """Join the final clips only if every scene has a valid clip for its current inputs."""
        clips, problems = [], []
        for scene in self.scenes:
            entry, reason, details = lookup(self.job, self.manifest, scene, self.profile, self.inputs(scene)[0])
            if entry:
                clips.append(str(self.job / entry['clip_path']))
            else:
                problems.append(f'scene {scene}: {reason}{" (" + ", ".join(details[:5]) + ")" if details else ""}')
        if problems:
            message = f'Not merged. Render these {self.profile} scenes first: ' + '; '.join(problems)
            self.run.append(stage='merge', event='warning', metadata={'message': message})
            raise RenderError(message)
        clip_list = self.run.dir / 'artifacts' / f'clips-{uuid.uuid4().hex[:8]}.json'
        clip_list.write_text(json.dumps(clips, indent=2), encoding='utf-8')
        return runlog.main(['exec', '--run-dir', str(self.run.dir), '--stage', 'merge', '--output', str(output),
                            '--meta', f'render_profile={self.profile}', *self.meta_arguments(), '--',
                            sys.executable, str(SCRIPTS / 'video.py'), 'merge', str(clip_list), str(output)])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--job-dir', required=True)
    parser.add_argument('--run-dir', required=True)
    parser.add_argument('--profile', choices=PROFILES, required=True)
    parser.add_argument('--scene', action='append', help='scene ID; repeat for more scenes; default: all')
    parser.add_argument('--force', action='store_true', help='render even if a valid clip exists')
    parser.add_argument('--quality', choices=QUALITIES, help='Manim preset, instead of the profile default')
    parser.add_argument('--resolution', type=resolution, metavar='WIDTHxHEIGHT', help='default: 854x480 for draft, 1920x1080 for final')
    parser.add_argument('--fps', type=runlog.positive(float), help='frame rate; default: 15 for draft, 30 for final')
    parser.add_argument('--jobs', type=worker_count, metavar='auto|N', help='scenes at the same time; default: auto, from CPU and memory')
    parser.add_argument('--timeout', type=runlog.positive(float), default=1800, help='seconds for each scene')
    parser.add_argument('--manim-cache', action='store_true', help="use Manim's animation cache for repeated renders of the same inputs")
    parser.add_argument('--preflight-only', action='store_true', help='check the scene code and do not render')
    parser.add_argument('--runtime-check', action='store_true',
                        help='with --preflight-only: also run the code in the sandbox, without its frames')
    parser.add_argument('--no-sandbox', action='store_true', help='only if the whole command already runs in a sandbox')
    parser.add_argument('--merge', metavar='OUTPUT', help='verify the clips of all scenes and join them; do not render')
    args = parser.parse_args(argv)
    try:
        if args.merge and (args.scene or args.force):
            raise RenderError('--merge always uses all scenes and does not render')
        if args.merge and args.preflight_only or args.runtime_check and not args.preflight_only:
            raise RenderError('--preflight-only does not work with --merge, and --runtime-check needs --preflight-only')
        coordinator = Coordinator(args)
        if args.merge:
            return coordinator.merge(Path(args.merge).resolve())
        if args.preflight_only and not args.runtime_check:
            return coordinator.check_only()
        if not args.no_sandbox and not shutil.which('bwrap'):
            raise RenderError('bubblewrap (bwrap) is not installed. Install it, or run this command in another sandbox '
                              'and add --no-sandbox.')
        return coordinator.check_only() if args.preflight_only else coordinator.render()
    except (RenderError, runlog.RunlogError) as e:
        print(f'render.py: {e}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    signal.signal(signal.SIGTERM, lambda number, _frame: sys.exit(128 + number))
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
