# Run logging

`scripts/runlog.py` records what each generation run did and how long it took. It uses only the Python standard library. All data stays in the job directory. The script measures all times. Do not calculate, estimate or edit them.

Run it with the same Python that runs Manim, so that it can read the Manim version. In the examples, `<runlog>` is `python <skill>/scripts/runlog.py`. `<run>` is the path that `init` prints. Shell variables can be lost between tool calls, so write the full path each time. Quote paths that contain spaces.

## Commands

```sh
# Start a run. This prints the absolute run directory.
<runlog> init --job-dir output/<paper-id>

# Measure work that you do yourself. start prints an operation ID.
<runlog> start --run-dir <run> --stage lesson_planning
<runlog> finish --run-dir <run> --operation-id <id>
<runlog> finish --run-dir <run> --operation-id <id> --status failed --message "Section 3 is unreadable"

# Fetch the paper.
<runlog> exec --run-dir <run> --stage paper_ingestion -- \
    python <skill>/scripts/video.py fetch <source> <job>

# Render a scene. For a final render, use render_final, -qh and the final paths.
<runlog> exec --run-dir <run> --stage render_draft --scene 03 --attempt 1 --timeout 1500 \
    --source scenes/03.py --output draft/03/videos/03/480p15/Scene03.mp4 -- \
    python -m manim -ql --disable_caching --media_dir draft/03 scenes/03.py Scene03

# Extract frames for inspection.
<runlog> exec --run-dir <run> --stage visual_qa --scene 03 -- \
    python <skill>/scripts/video.py frames <draft.mp4> <frame-directory>

# Merge the clips.
<runlog> exec --run-dir <run> --stage merge --input-dir clips --output explanation.mp4 -- \
    python <skill>/scripts/video.py merge clips explanation.mp4

# Record a fact that is not an operation. Types: warning, skipped, metric.
<runlog> event --run-dir <run> --type skipped --stage render_draft --scene 02 --message "Clip exists"

# End the run, then write the summaries.
<runlog> finish --run-dir <run> --operation-id run
<runlog> summary --run-dir <run>
```

If the run fails, end it with `--status failed`, then write the summaries. `summary` also works on a run that did not end. You can run it again at any time.

### Rules for `exec`

- Put the wrapper outside the sandbox: `<runlog> exec ... -- bwrap ... python -m manim ...`. The sandboxed code then does not need write access to the logs.
- The wrapper does not use a shell. Pipes, redirections and `&&` do not work in the command. To render scenes in parallel, start one `exec` for each scene.
- Do not redirect the output of the command. The wrapper writes stdout and stderr to the attempt log.
- Use a new attempt number for each retry. If you omit `--attempt`, the wrapper takes the next free number. It refuses a number that is already used and does not run the command.
- After a repair, render with `render_draft` or `render_final` again. Use `scene_repair` for the time spent on the code change.
- Use `--timeout` instead of an external `timeout` command. Only `--timeout` is recorded as a timeout.
- `--source`, `--output` and `--input-dir` add file sizes, video properties and the source hash. They do not change the command.

### Exit status of `exec`

| Status | Meaning |
| --- | --- |
| Status of the command | The command ran. A command that a signal stopped gives 128 + signal number. |
| 124 | `--timeout` stopped the command |
| 125 | Logger error, such as a used attempt number or a bad argument |
| 126 | The command could not be started, for example because of permissions |
| 127 | The executable was not found |
| 128 + signal number | A signal interrupted the wrapper. The wrapper stopped the command. |

A command can also return 124 to 127 itself. In that case its event has an `exit_code`. If the wrapper stopped the command or could not start it, `exit_code` is null.

## Files

```text
logs/<run-id>/
├── events.jsonl                      all events, append-only
├── summary.json, summary.md          written by summary
├── <stage>/attempt-001.log           commands without a scene
├── <stage>/<scene>/attempt-001.log   commands for one scene
├── merge/<step>/attempt-001.log      steps inside a merge: stream_copy, reencode, validation
└── artifacts/                        diagnostic files that you want to keep
```

Stage directories appear when they are first used. To find a failure, read "Failures" in `summary.md`, then open the log that it names. The log is the authoritative evidence.

## Event schema, version 1

Every event has all of these fields. A value that is not available is null, never zero.

| Field | Type | Content |
| --- | --- | --- |
| `schema_version` | integer | 1 |
| `timestamp` | string | UTC time, ISO 8601 |
| `run_id`, `event_id` | string | Unique identifiers |
| `operation_id` | string/null | Joins a start event and its terminal event. The run itself uses `run`. |
| `stage` | string | `setup`, `paper_ingestion`, `paper_analysis`, `lesson_planning`, `scene_generation`, `render_draft`, `visual_qa`, `scene_repair`, `render_final`, `merge`, `final_validation`, `run` |
| `event` | string | `start`, `finish`, `error`, `warning`, `skipped`, `metric` |
| `scene_id` | string/null | Scene |
| `attempt` | integer/null | Attempt number for this stage and scene |
| `status` | string/null | `running`, `success`, `failed`, `interrupted`, `skipped` |
| `elapsed_ms` | integer/null | Measured time |
| `exit_code` | integer/null | Exit status of the command |
| `error_type` | string/null | `nonzero_exit`, `executable_not_found`, `permission_denied`, `interrupted`, `timeout`, `python_exception`, `validation_failed`, `unknown` |
| `log_path` | string/null | Attempt log, relative to the run directory |
| `command` | array/null | Sanitized arguments |
| `metadata` | object | Other data, such as versions, source hash, resolution, clip size and duration |

`finish` and `error` are terminal events. An operation without one is incomplete, and is never counted as successful. `python_exception` means that the command failed and its log contains a Python traceback.

`cache_config` is `disabled` when the command has `--disable_caching`. `cache_status` is always `unknown`, because Manim gives no reliable machine-readable evidence. CPU use, memory use and token counts are not recorded.

## Merge

`video.py merge` compares the clips with FFprobe. Compatible clips are joined with FFmpeg stream copying, which is fast and keeps the original video quality. The output is approximately as large as all clips together, so it can be larger than a re-encoded file. The clips are re-encoded once to the format of the first clip if:

- their streams differ, or essential stream data is unavailable
- stream copying fails, or its output fails validation

Bitrate, duration and file size do not affect the decision. A clip that cannot be read stops the merge with an error. If one clip has audio and another does not, the re-encoded clip gets a silent audio track.

Validation reads metadata only. It checks size, frame rate, audio presence and duration, and for copied streams the number of frames. The duration tolerance is 0.1 s plus one video frame for each clip, plus 50 ms for each clip if there is audio. The new file replaces an existing output only after it passes.

When `exec --stage merge` runs the helper, the helper adds more data to the log:

- A `metric` event with the `operation_id` of the merge. Its metadata has `merge_strategy` (`stream_copy` or `reencode`, null if the merge failed), `fallback_reason`, `compatible`, `compatibility_reasons`, `compatibility_ms`, `ffmpeg_ms`, `validation_ms`, `merge_ms`, `video_codec` and `has_audio`.
- Start and terminal events for each step. Their metadata has `step` and `parent_operation_id`. A step is part of its parent, so the summary does not add its time to stage or wall times. A failed step stays in "Failures" even if the fallback succeeds.

`merge_ms` is the time inside the helper. `elapsed_ms` of the merge also includes the Python start.

## Times in the summary

- **Wall time** (`active_wall_ms`): time with at least one operation running. Parallel renders count once.
- **Aggregate work** (`aggregate_ms`): the sum of all operations. With parallel renders it is larger than the wall time.
- **Interval** (`interval_ms`): first start to last end. It includes idle time between operations.

A stage without completed measurements is "Unmeasured".

## Privacy

Logs are never sent anywhere. The logger redacts recognizable secrets in structured fields and shortens home paths. It truncates long values. This is a best effort: it cannot recognize every secret. Do not put prompts, paper text or credentials in `--message` or `--meta`.

Raw attempt logs are not filtered. They can contain anything that generated code or external tools print. Read them before you share them.

## Limits

- Writers take a file lock for each event. Use a local filesystem. Locks can be unreliable on network filesystems. Native Windows uses a different lock and has not been tested.
- `exec` uses a monotonic clock. `start` and `finish` are separate processes, so they use the system clock. A clock change affects them. If the clock moves back past the start, `elapsed_ms` is null.
- Manual stages include any time that you wait for the user or for other tools.
- If the wrapper is killed with SIGKILL or the computer stops, the operation stays incomplete. The output already written is kept, but the command can continue to run.
- `renderer` is recorded only if the command has `--renderer`.
