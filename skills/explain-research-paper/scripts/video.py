"""Small deterministic helpers; no LLM calls or generated-code execution."""
import argparse
import json
import re
import shutil
import subprocess
import tempfile
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit


def run(args):
    return subprocess.run(args, check=True, capture_output=True, text=True).stdout


def probe(path):
    return json.loads(run(['ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(path)]))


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


def merge(directory, output):
    clips = sorted(directory.glob('*.mp4'))
    if not clips or output.resolve() in [p.resolve() for p in clips]:
        raise ValueError('Provide scene clips in a separate directory')
    if output.exists():
        raise FileExistsError('Output already exists; use a new filename or explicitly remove the old result')
    output.parent.mkdir(parents=True, exist_ok=True)
    first = next(s for s in probe(clips[0])['streams'] if s['codec_type'] == 'video')
    width, height = first['width'], first['height']
    rate = first['r_frame_rate']
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for i, clip in enumerate(clips):
            cmd = ['ffmpeg', '-v', 'error', '-y', '-i', str(clip.resolve()), '-map', '0:v:0', '-an', '-vf', f'scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1', '-r', rate, '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(root / f'{i:04}.mp4')]
            run(cmd)
        manifest = root / 'concat.txt'
        manifest.write_text(''.join(f"file '{i:04}.mp4'\n" for i in range(len(clips))), encoding='utf-8')
        result = root / 'result.mp4'
        run(['ffmpeg', '-v', 'error', '-f', 'concat', '-safe', '1', '-i', str(manifest), '-c', 'copy', '-movflags', '+faststart', str(result)])
        probe(result)
        shutil.copyfile(result, output)
    print(output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    for name in ('fetch', 'frames', 'merge'):
        p = sub.add_parser(name)
        p.add_argument('source')
        p.add_argument('output', type=Path)
    args = parser.parse_args()
    try:
        {'fetch': fetch, 'frames': lambda s, o: frames(Path(s), o), 'merge': lambda s, o: merge(Path(s), o)}[args.command](args.source, args.output)
    except subprocess.CalledProcessError as e:
        parser.exit(1, (e.stderr or str(e)) + '\n')
