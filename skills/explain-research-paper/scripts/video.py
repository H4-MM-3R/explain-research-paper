"""Small deterministic helpers; no LLM calls or generated-code execution."""
import argparse
import contextlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
from fractions import Fraction
from pathlib import Path
from urllib.parse import urlsplit


def run(args):
    return subprocess.run(args, check=True, capture_output=True, text=True).stdout


def probe(path):
    return json.loads(run(['ffprobe', '-v', 'error', '-show_streams', '-show_format', '-show_data_hash', 'sha256', '-of', 'json', str(path)]))


def fetch(source, output):
    output.mkdir(parents=True, exist_ok=True)
    pdf = output / 'paper.pdf'
    parsed = urlsplit(source)
    if parsed.scheme in ('http', 'https'):
        match = re.fullmatch(r'/(?:abs|pdf)/((?:\d{4}\.\d{4,5}|[a-zA-Z.\-]+/\d{7})(?:v\d+)?)(?:\.pdf)?/?', parsed.path)
        if parsed.hostname not in ('arxiv.org', 'www.arxiv.org') or not match:
            raise ValueError('Expected an arxiv.org abs/pdf URL')
        url = 'https://arxiv.org/pdf/' + match[1]
        if not pdf.exists():
            req = urllib.request.Request(url, headers={'User-Agent': 'local-paper-manim/1.0'})
            with urllib.request.urlopen(req, timeout=90) as response:
                data = response.read(100 * 1024 * 1024 + 1)
            if len(data) > 100 * 1024 * 1024 or not data.startswith(b'%PDF-'):
                raise ValueError('Invalid or oversized PDF')
            pdf.write_bytes(data)
    else:
        path = Path(source).resolve(strict=True)
        if path != pdf.resolve():
            if pdf.exists() and path.read_bytes() != pdf.read_bytes():
                raise ValueError('Output already contains a different PDF')
            if not pdf.exists():
                shutil.copyfile(path, pdf)
    meta = output / 'source.txt'
    if meta.exists() and meta.read_text(encoding='utf-8') != source:
        raise ValueError('Output directory belongs to another source')
    meta.write_text(source, encoding='utf-8')
    text = run(['pdftotext', '-layout', '-enc', 'UTF-8', str(pdf), '-'])
    pages = text.split('\f')
    (output / 'paper.txt').write_text('\n'.join(f'\n--- PAGE {i} ---\n{p}' for i, p in enumerate(pages, 1) if p.strip()), encoding='utf-8')
    print(pdf)


def frames(video, output):
    output.mkdir(parents=True, exist_ok=True)
    duration = float(probe(video)['format']['duration'])
    for i, fraction in enumerate((.05, .2, .4, .6, .8, .95), 1):
        run(['ffmpeg', '-v', 'error', '-y', '-ss', str(duration * fraction), '-i', str(video), '-frames:v', '1', str(output / f'frame-{i:02}.png')])
    print(output)


def boundaries(source, output):
    """Save one image for each pair of clips: the last frame of a clip beside the first frame of the next one."""
    clips = sorted(source.glob('*.mp4'))
    if len(clips) < 2:
        raise MergeError(f'Boundaries need at least two clips; found {len(clips)} in {source}')
    output.mkdir(parents=True, exist_ok=True)
    for before, after in zip(clips, clips[1:]):
        target = output / f'boundary-{before.stem}-{after.stem}.png'
        with tempfile.TemporaryDirectory() as tmp:
            last = Path(tmp) / 'last.png'
            run(['ffmpeg', '-v', 'error', '-y', '-sseof', '-0.5', '-i', str(before), '-update', '1', str(last)])
            run(['ffmpeg', '-v', 'error', '-y', '-i', str(last), '-i', str(after), '-filter_complex',
                 '[0]scale=960:-2[a];[1]scale=960:-2[b];[a][b]hstack', '-frames:v', '1', str(target)])
        print(target)


class MergeError(Exception):
    """The clips cannot be merged."""


class ValidationError(MergeError):
    """The merged file does not match its input clips."""


# Stream copying joins packets under the first clip's configuration, so these values must agree.
# A clip without an essential value is not known to be compatible. Optional values are compared as reported.
ESSENTIAL = {
    'video': ('codec_name', 'profile', 'extradata_hash', 'width', 'height', 'pix_fmt', 'time_base', 'r_frame_rate'),
    'audio': ('codec_name', 'sample_rate', 'channels', 'time_base')}
OPTIONAL = {
    'video': ('sample_aspect_ratio', 'codec_tag_string', 'color_range', 'color_space', 'color_transfer', 'color_primaries'),
    'audio': ('profile', 'channel_layout', 'sample_fmt', 'extradata_hash')}


def stream(info, kind):
    return next((s for s in info['streams'] if s.get('codec_type') == kind), None)


def inspect_clips(clips):
    """Probe every clip. Report unusable input here, because no merge strategy can repair it."""
    infos = []
    for clip in clips:
        try:
            info = probe(clip)
        except subprocess.CalledProcessError as e:
            raise MergeError(f'Cannot read clip {clip}: {(e.stderr or "").strip()}') from None
        kinds = [s.get('codec_type') for s in info.get('streams', [])]
        if kinds.count('video') != 1 or kinds.count('audio') > 1:
            raise MergeError(f'Clip {clip} needs one video stream and at most one audio stream, found: {kinds}')
        try:
            float(info['format']['duration'])
            video = stream(info, 'video')
            video['width'], video['height'], 1 / Fraction(video['r_frame_rate'])
        except (KeyError, ValueError, ZeroDivisionError):
            raise MergeError(f'Clip {clip} has no duration, size or frame rate') from None
        infos.append(info)
    return infos


def incompatibilities(clips, infos):
    """Return the reasons that prevent stream copying. An empty list means that the clips look compatible."""
    def value(s, key):
        v = s.get(key)
        if v in (None, '', 'unknown', 'N/A', '0/0', '0:1'):
            return '1:1' if key == 'sample_aspect_ratio' else None  # Players show an unset ratio as square.
        return v

    reasons = []
    for clip, info in zip(clips, infos):
        for kind in ('video', 'audio'):
            current, first = stream(info, kind), stream(infos[0], kind)
            if (current is None) != (first is None):
                reasons.append(f'{clip.name}: {kind} stream {"missing" if current is None else "not in first clip"}')
            if current is None or first is None:
                continue
            reasons += [f'{clip.name}: {kind} {key} unavailable' for key in ESSENTIAL[kind] if value(current, key) is None]
            reasons += [f'{clip.name}: {kind} {key} is {value(current, key)}, first clip has {value(first, key)}'
                        for key in ESSENTIAL[kind] + OPTIONAL[kind]
                        if value(current, key) != value(first, key)
                        and not (key in ESSENTIAL[kind] and value(current, key) is None)]
    return reasons


def validate(path, infos, copied):
    """Compare the merged file with its inputs through metadata only, without decoding.

    FFmpeg can exit with 0 after it drops a clip, so the exit status is not sufficient.
    """
    if not path.is_file() or not path.stat().st_size:
        raise ValidationError('Output is missing or empty')
    try:
        info = probe(path)
        duration = float(info['format']['duration'])
    except (subprocess.CalledProcessError, KeyError, ValueError) as e:
        raise ValidationError(f'Output is not readable: {(getattr(e, "stderr", None) or str(e)).strip()}') from None
    video, first = stream(info, 'video'), stream(infos[0], 'video')
    if video is None:
        raise ValidationError('Output has no video stream')
    if (video['width'], video['height']) != (first['width'], first['height']):
        raise ValidationError(f"Output is {video['width']}x{video['height']}, expected {first['width']}x{first['height']}")
    rate = Fraction(first['r_frame_rate'])
    # Audio that is longer than its video shifts the next clip and can change r_frame_rate, but hardly the average.
    average = Fraction(video['avg_frame_rate']) if video.get('avg_frame_rate', '0/0') != '0/0' else 0
    if video.get('r_frame_rate') != first['r_frame_rate'] and abs(average - rate) > rate / 100:
        raise ValidationError(f"Output has {video.get('r_frame_rate')} frames/s, expected {first['r_frame_rate']}")
    has_audio = any(stream(i, 'audio') for i in infos)
    if (stream(info, 'audio') is not None) != has_audio:
        raise ValidationError(f'Output audio stream: {not has_audio}, expected: {has_audio}')
    if copied:
        counts = [stream(i, 'video').get('nb_frames') for i in infos]
        if all(counts) and video.get('nb_frames') and int(video['nb_frames']) != sum(map(int, counts)):
            raise ValidationError(f"Output has {video['nb_frames']} frames, expected {sum(map(int, counts))}")
    # Tolerance: 0.1 s, plus one video frame and, with audio, 50 ms of encoder padding at each clip boundary.
    expected = sum(float(i['format']['duration']) for i in infos)
    tolerance = 0.1 + len(infos) * (float(1 / rate) + (0.05 if has_audio else 0))
    if abs(duration - expected) > tolerance:
        raise ValidationError(f'Output lasts {duration:.3f} s, expected {expected:.3f} s within {tolerance:.3f} s')
    return info


@contextlib.contextmanager
def step(name, timings, command=None):
    """Time one part of a merge and give it its own diagnostic log, inside the current run if there is one."""
    began = time.monotonic()
    try:
        if os.environ.get('RUNLOG_RUN_DIR'):
            import runlog
            with runlog.nested('merge', name, command) as log:
                yield log
        else:
            with tempfile.TemporaryFile() as log:
                try:
                    yield log
                except subprocess.CalledProcessError:
                    log.seek(0)
                    sys.stderr.write(log.read().decode('utf-8', 'replace'))
                    raise
    finally:
        timings[name] = round((time.monotonic() - began) * 1000)


def execute(command, log):
    """Run FFmpeg and stream its messages to the log."""
    subprocess.run(command, check=True, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)


def concat_command(files, manifest, output, audio):
    """Write the concat manifest and return the stream-copy command."""
    lines = []
    for path in map(str, files):
        if '\n' in path or '\r' in path:
            raise MergeError(f'Clip path contains a line break: {path!r}')
        lines.append("file '" + path.replace("'", "'\\''") + "'\n")
    manifest.write_text(''.join(lines), encoding='utf-8')
    return ['ffmpeg', '-hide_banner', '-nostdin', '-v', 'warning', '-y', '-f', 'concat', '-safe', '0', '-i', str(manifest),
            '-map', '0:v:0', *(['-map', '0:a:0'] if audio else []), '-c', 'copy', '-movflags', '+faststart', str(output)]


def reencode(clips, infos, root, output, log):
    """Normalize every clip to the format of the first one, then join the results."""
    first = stream(infos[0], 'video')
    width, height, rate = first['width'], first['height'], first['r_frame_rate']
    audio = next((stream(i, 'audio') for i in infos if stream(i, 'audio')), None)
    parts = []
    for i, (clip, info) in enumerate(zip(clips, infos)):
        parts.append(root / f'{i:04}.mp4')
        inputs, sound = ['-i', str(clip)], ['-map', '0:v:0', '-an']
        if audio:
            sample_rate, channels = audio.get('sample_rate', '48000'), str(audio.get('channels', 2))
            sound = ['-map', '0:v:0', '-map', '0:a:0', '-c:a', 'aac', '-ar', sample_rate, '-ac', channels]
            if stream(info, 'audio') is None:  # Every part needs the same streams, so add silence.
                inputs += ['-f', 'lavfi', '-i', f'anullsrc=r={sample_rate}']
                sound[3] = '1:a:0'
                sound.append('-shortest')
        execute(['ffmpeg', '-nostdin', '-v', 'error', '-y', *inputs, *sound, '-vf',
                 f'scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1',
                 '-r', rate, '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(parts[-1])], log)
    execute(concat_command(parts, root / 'parts.txt', output, audio), log)


def merge(source, output):
    """Join the clips of a directory in filename order, or of a JSON list of paths in its order. Copy the streams if possible, otherwise re-encode once."""
    began = time.monotonic()
    source, output = source.resolve(), output.resolve()
    if source.is_file():
        clips = [Path(p) for p in json.loads(source.read_text(encoding='utf-8'))]
    else:
        clips = sorted(source.glob('*.mp4'))
    if not clips or output in [p.resolve() for p in clips]:
        raise MergeError(f'Provide scene clips in a separate directory; found {len(clips)} in {source}')
    numbers = [int(c.stem) for c in clips if c.stem.isdecimal() and source.is_dir()]
    missing = sorted(set(range(min(numbers), max(numbers))) - set(numbers)) if numbers else []
    if missing:
        print(f'Warning: no clip for scene number(s) {missing[:20]}', file=sys.stderr)
    details = dict.fromkeys(('merge_strategy', 'fallback_reason', 'ffmpeg_ms', 'validation_ms'))
    details.update(input_count=len(clips), missing_scene_numbers=missing[:20])
    timings = {}
    try:
        infos = inspect_clips(clips)
        reasons = incompatibilities(clips, infos)
        details.update(input_bytes=sum(c.stat().st_size for c in clips), compatible=not reasons,
                       compatibility_reasons=reasons[:20], compatibility_ms=round((time.monotonic() - began) * 1000))
        output.parent.mkdir(parents=True, exist_ok=True)
        # Work beside the output, so that the final replacement is atomic.
        with tempfile.TemporaryDirectory(prefix='.merge-', dir=output.parent) as tmp:
            result = Path(tmp) / 'result.mp4'

            def attempt(strategy, command=None):
                with step(strategy, timings, command) as log:
                    if command:
                        execute(command, log)
                    else:
                        reencode(clips, infos, Path(tmp), result, log)
                with step('validation', timings):
                    info = validate(result, infos, copied=strategy == 'stream_copy')
                details.update(merge_strategy=strategy, ffmpeg_ms=timings[strategy], validation_ms=timings['validation'],
                               video_codec=stream(info, 'video')['codec_name'], has_audio=stream(info, 'audio') is not None)

            if reasons:
                details['fallback_reason'] = 'incompatible_streams: ' + '; '.join(reasons[:3])
            else:
                try:
                    attempt('stream_copy', concat_command(clips, Path(tmp) / 'clips.txt', result, stream(infos[0], 'audio')))
                except subprocess.CalledProcessError as e:
                    details['fallback_reason'] = f'copy_failed: exit code {e.returncode}'
                except ValidationError as e:
                    details['fallback_reason'] = f'validation_failed: {e}'
            if details['fallback_reason']:
                print(f"Re-encoding the clips. {details['fallback_reason']}", file=sys.stderr)
                result.unlink(missing_ok=True)
                attempt('reencode')
            os.replace(result, output)
    finally:
        details['merge_ms'] = round((time.monotonic() - began) * 1000)
        if os.environ.get('RUNLOG_RUN_DIR'):
            import runlog
            runlog.annotate(details)
    print(f"Merged {len(clips)} clips with {details['merge_strategy']} in {details['merge_ms'] / 1000:.1f} s", file=sys.stderr)
    print(output)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    for name in ('fetch', 'frames', 'boundaries', 'merge'):
        p = sub.add_parser(name)
        p.add_argument('source')
        p.add_argument('output', type=Path)
    args = parser.parse_args(argv)
    try:
        {'fetch': fetch, 'frames': lambda s, o: frames(Path(s), o), 'boundaries': lambda s, o: boundaries(Path(s), o),
         'merge': lambda s, o: merge(Path(s), o)}[args.command](args.source, args.output)
    except subprocess.CalledProcessError as e:
        parser.exit(1, (e.stderr or str(e)) + '\n')
    except MergeError as e:
        parser.exit(1, f'{e}\n')


if __name__ == '__main__':
    # Turn a stop request into an exception, so that temporary files are removed.
    signal.signal(signal.SIGTERM, lambda number, _frame: sys.exit(128 + number))
    main()
