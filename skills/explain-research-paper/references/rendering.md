# Rendering

`scripts/render.py` renders scenes and decides which ones it can reuse. It reuses a clip only if every known input is the same and the clip is valid. Run it with the Python that runs Manim. It uses only the standard library.

## Commands

```sh
# Render or reuse all drafts. Run the same command after every correction.
python <skill>/scripts/render.py --job-dir <job> --run-dir <run> --profile draft

# One scene. Repeat --scene for more.
python <skill>/scripts/render.py --job-dir <job> --run-dir <run> --profile draft --scene 04

# Final clips, then the final video.
python <skill>/scripts/render.py --job-dir <job> --run-dir <run> --profile final
python <skill>/scripts/render.py --job-dir <job> --run-dir <run> --profile final --merge <job>/explanation.mp4

# Final video at 1080p60. Use the same options for --merge.
python <skill>/scripts/render.py --job-dir <job> --run-dir <run> --profile final --fps 60
python <skill>/scripts/render.py --job-dir <job> --run-dir <run> --profile final --fps 60 --merge <job>/explanation.mp4
```

| Option | Effect |
| --- | --- |
| `--force` | Render even if a valid clip exists |
| `--fps N` | Frame rate, for example `60` or `29.97` |
| `--resolution WxH` | Size, for example `1280x720` |
| `--quality l\|m\|h\|p\|k` | Manim preset. See "Profiles". |
| `--jobs auto\|N` | Scenes at the same time. Default: `auto`, from the CPUs and the free memory. See `performance.md`. |
| `--timeout S` | Seconds for each scene. Default: 1800. |
| `--manim-cache` | Use Manim's own animation cache. Default: off. See "Manim's own cache". |
| `--preflight-only` | Check the code of the scenes and do not render. See `preflight.md`. |
| `--runtime-check` | With `--preflight-only`: also run the code in the sandbox, without its frames |
| `--no-sandbox` | Do not start bubblewrap. Use this only if the whole command already runs in a sandbox. |

Do not pipe this command through `tail` or another filter, because the shell then hides its exit status. The complete output of Manim is in the attempt logs.

Exit status: 0 if all requested scenes have valid clips, 1 if a scene failed or the preflight blocked it, 2 if the request is not valid or the merge is refused. An interruption gives 128 + signal number.

By default each scene runs in bubblewrap (`bwrap`): no network, no home directory, no environment variables, a read-only job directory, and write access only to its own media directory. If `bwrap` is missing, the command stops. Fonts must be in the system font directories.

## Profiles

| Profile | Size | Frame rate |
| --- | --- | --- |
| `draft` | 854x480 | 15 |
| `final` | 1920x1080 | 30 |

The script finds each value in this order:

1. `--resolution` and `--fps`
2. `--quality`: `l` 854x480 at 15, `m` 1280x720 at 30, `h` 1920x1080 at 60, `p` 2560x1440 at 60, `k` 3840x2160 at 60
3. the profile

For example, `--profile final --quality h` gives 1080p60, and `--quality h --fps 30` gives 1080p30. Manim receives only the resulting size and frame rate, not the preset.

Limits, checked before a render starts:

- Width and height must be even and at most 16384, because H.264 needs this.
- The size must be 16:9 within one pixel of width, because the scenes are designed for this canvas.
- The frame rate must be a positive number. Manim writes a rate near an NTSC rate as that rate: `29.97` gives 30000/1001. Therefore a clip can differ by less than 0.02 frames per second.

Use the same options for `--merge`. A clip with another size or frame rate is refused, so clips with different settings are never mixed. Each profile keeps one clip for each scene: after a change from 30 to 60 frames per second, all final clips render again, and the new ones replace the old ones. Different options with the same result, such as `--profile final` and `--profile final --fps 30`, reuse the same clips.

A higher frame rate gives smoother motion, but it does not make text or diagrams sharper. It needs more frames, so the render takes longer. Animations keep their length, but Manim rounds each one up to a whole number of frames. A scene can therefore be up to one frame longer for each animation. A `dt` updater runs once for each frame. Motion in proportion to `dt` keeps its speed. A simulation in steps, or code that counts frames, can give a different result, so inspect such scenes in the final clip.

## Scenes

The class name gives the scene ID: `Scene04` has ID `04`, in any file directly in `scenes/`. A file can have more than one scene. Two classes with the same ID are an error. `from common import *` finds `scenes/common.py`.

The assembly order is the numeric order of the IDs. The optional file `scenes.json` in the job directory can change the order and declare files or directories that the code analysis cannot find:

```json
{"order": ["01", "03", "02"], "dependencies": {"04": ["assets/attention.json"]}}
```

A new order does not make clips invalid.

## Files

```text
<job>/
├── scenes/, scenes.json (optional)
├── clips/draft/04.mp4, clips/final/04.mp4    valid clips
├── media/<profile>/<scene>/                  Manim working files, separate for each scene and profile
├── render-manifest.json                      reusable clips and their inputs
└── logs/<run-id>/                            what happened in each run
```

A manifest entry is at `scenes.<ID>.<profile>`:

| Field | Content |
| --- | --- |
| `status` | `success`, `failed` or `incomplete`. Only `success` can be reused. |
| `fingerprint` | SHA-256 of `inputs` |
| `inputs` | Class name, file hashes, render settings, package versions and unresolved dependencies |
| `clip_path`, `clip_sha256`, `duration_seconds`, `width`, `height`, `fps` | The clip |
| `source_dependencies` | Files in the fingerprint |
| `completed_at`, `run_id`, `render_ms` | The render that made the clip |
| `manim_cache` | Fingerprint for which Manim segments are complete, or null |
| `last_failure` | Latest failure after the last success |

`scenes.<ID>.preflight` has the fingerprint of the last code check that passed. It never makes a clip valid.

An entry is written immediately after its clip passes validation, so an interrupted run loses only the scenes that were still rendering. A failed render keeps the older clip and its entry. That clip is not used for the new source.

## What makes a clip invalid

The fingerprint contains the scene file, its local dependencies, size, frame rate, renderer, number of encoder threads, `manim.cfg` files, and the versions of Python, Manim, Manim's requirements and imported packages. It does not contain times, run IDs, output paths, `--jobs` or the order of renders.

Before reuse, the clip must exist, be readable, have the expected size and frame rate, and have the recorded SHA-256.

Reasons for a render: `no_manifest_entry`, `source_changed`, `dependency_changed`, `dependency_resolution_uncertain`, `render_config_changed`, `renderer_version_changed`, `fingerprint_changed`, `artifact_missing`, `artifact_invalid`, `previous_attempt_failed` (failed or interrupted), `forced_render`, `unsupported_manifest_version`, `manifest_unreadable`. An unusable manifest is kept as a `.bak` file.

A clip is also not used if a scene reports a layout error. See `visual.md`.

### Dependencies

The script reads the code without running it. It follows local imports, including relative and indirect imports and imports in functions. It adds every local file whose path is a text constant in the code.

If the code uses dynamic imports, `exec`, `eval`, `sys.path`, or reads a file whose path is not a constant, the dependencies are uncertain. The fingerprint then includes all files of the job except generated files. This can cause unnecessary renders, but not an old clip. To prevent it, use constant paths.

The analysis cannot see:

- system fonts, LaTeX packages and other files outside the job. Use `--force` after you change them.
- file access through functions that it does not know, if no path constant names the file. Declare these files in `scenes.json`.

## Manim's own cache

This cache is off by default (`--disable_caching`). It is separate from the reuse of complete clips, which is always on.

Manim can reuse segments of a scene, but it must calculate a key for each animation. In four comparisons on three real draft scenes, this made a first render 10% to 28% slower. Its cache keys do not include all code. In tests with Manim 0.22.1, a changed method gave old frames, and a text change gave a clip with a different length than a clean render. A stopped render can also leave incomplete segments.

Therefore `--manim-cache` keeps segments only for a repeated render of the same inputs after a complete render, for example with `--force` or after a clip was deleted. They are removed before every other render. They are also removed by a render without `--manim-cache`. To benefit from the cache, use the option for the first render and for the repeated render.

Even with `--manim-cache`, the cache is off for scenes that use random numbers or `dt` updaters, because skipped frames change their state.

## Parallel use and limits

- Each scene and profile has a lock during its render. A second command renders its other scenes first, then reuses the clip of the locked scene. Each command has its own worker limit, so two commands at the same time can overload the computer. Use one command for all scenes. The manifest is locked only for each short update.
- Locks need a local filesystem. The script needs Linux for bubblewrap. With `--no-sandbox` it needs a POSIX system.
- If a render is killed with SIGKILL and `--no-sandbox` is used, Manim can continue to run without its lock.
- `--merge` checks all scenes again. It refuses missing, old and damaged clips.
