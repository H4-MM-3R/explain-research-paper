# Rendering performance

Use the default, `--jobs auto`, and one render command for all scenes. Set `--jobs` only for tests, or if the computer must stay free for other work.

## Number of renders at the same time

`auto` takes the smallest of these limits:

| Limit | Rule |
| --- | --- |
| `pending_scenes` | Scenes that need a render |
| `cpu` | 0.6 for each CPU that the process can use, after its affinity and the quota of its container |
| `memory` | (Available memory - reserve) / memory for one render |
| `fallback` | 2, if the number of CPUs is unknown |

The reserve is 10% of the memory, at least 512 MB. The memory for one render is the largest peak of earlier renders with the same size. Without such a render it is 250 MB + 200 bytes for each pixel: about 330 MB for 480p and 650 MB for 1080p.

`--jobs N` is never increased. It can use fewer workers for some time if memory is low.

If memory is low, the next scene waits. Running scenes always continue, and one scene always runs, so the work cannot stop completely. A render counts with its full need during its first 15 seconds.

## Order

A free worker immediately takes the next scene. The longest scene starts first, so that short scenes fill the end. The estimate is the time of the last render of the scene, for the same profile or else for the other one. Scenes without an estimate count as average. Without any estimate, the order is the scene ID. The order never changes the video.

## Encoder threads

By default, x264 starts more threads than the computer has CPUs, in each render. In a 1080p render, the encoder used 64 of 76 seconds of CPU time. `render.py` sets two encoder threads. The quality setting is unchanged, but the encoded pixels differ a little, so this value is part of the fingerprint.

## Measurements

Eight scenes of a real lesson, Intel Core Ultra 5 135U (14 logical CPUs, laptop), 7.7 GB memory, WSL2. One run for each row, so differences below about 10% are not reliable.

| Profile | Workers | Encoder threads | Total | Aggregate work | Parallelism | CPU use | Lowest free memory |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Draft | 1 | default | 274 s | 270 s | 0.98 | 13% | 4.8 GB |
| Draft | 2 | default | 180 s | 347 s | 1.93 | 23% | 4.7 GB |
| Draft | 4 | default | 146 s | 525 s | 3.61 | 39% | 4.4 GB |
| Draft | 6 | default | 144 s | 693 s | 4.81 | 50% | 4.1 GB |
| Draft | 8 | default | 116 s | 656 s | 5.68 | 53% | 3.6 GB |
| Draft | 4 | 2 | 119 s | 429 s | 3.60 | 34% | 4.4 GB |
| Draft | 8 | 2 | 108 s | 610 s | 5.64 | 52% | 3.7 GB |
| Final | 4 | default | 409 s | 1419 s | 3.47 | 45% | 2.9 GB |
| Final | 4 | 2 | 341 s | 1130 s | 3.32 | 39% | 3.0 GB |
| Final | 8 | 2 | 249 s | 1484 s | 5.97 | 61% | 0.9 GB |
| Final | 7 (`auto`) | 2 | 247 s | 1363 s | 5.58 | 58% | 1.6 GB |

For the final clips, `auto` was as fast as 8 workers and left more memory free. The decoded frames were identical, so the number of workers does not change the video.

More workers are not always faster. Each render becomes slower if others run: with 8 workers, a draft took 2.4 times as long as alone. The longest scene also sets a minimum for the total time. More than 8 workers were not tested.

The code of a scene can matter more than the number of workers. See `animation.md` for objects that change in every frame.

## Reading the summary

- **Parallelism**: aggregate work / active time. It is not a speedup, because renders slow each other down. For a speedup, compare the total times of the same work.
- **Occupancy**: used worker time / (worker limit x time). A low value means that few scenes were left, or that renders waited.
- **CPU use of the computer** includes other programs. High occupancy with low CPU use is normal, because Manim draws with one thread.
- **Largest render process**: peak memory of one process. Do not add these values, because processes share memory.
- **Memory wait** or a small **lowest available memory**: the computer needs more memory or fewer workers.
- **Lock wait**: another command rendered the same scenes. Use one command.

CPU time and memory of renders are samples, once each second. Processes that end between two samples are not seen.

## Limits

- Control group limits, free memory and process values need Linux. On other systems they are null, and only the CPU count limits the workers.
- Each command has its own limit. Two commands at the same time do not know about each other.
