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

# Check the environment.
<runlog> exec --run-dir <run> --stage setup -- ffmpeg -version

# Extract frames. Do this before you start visual_qa, so that the time is not in two operations.
<runlog> exec --run-dir <run> --stage visual_qa --scene 03 -- \
    python <skill>/scripts/video.py frames <draft.mp4> <frame-directory>

# Record a fact that is not an operation. Types: warning, skipped, metric.
<runlog> event --run-dir <run> --type skipped --stage render_draft --scene 02 --message "Clip exists"

# End the run, then write the summaries. If there is no accepted video, add --status failed.
<runlog> finish --run-dir <run> --operation-id run
<runlog> summary --run-dir <run>
```

`render.py` starts `exec` itself for each render and for the merge. See `rendering.md`.

If the run fails, end it with `--status failed`, then write the summaries. `summary` also works on a run that did not end. You can run it again at any time.

### Stage boundaries

| Stage | Starts | Ends | Does not include |
| --- | --- | --- | --- |
| `setup` | before the environment checks | the environment is checked | fetching the paper |
| `paper_ingestion` | before the paper is fetched | its text is available | interpretation |
| `paper_analysis` | before you read the technical content | concepts, mechanisms, assumptions and evidence are known | lesson planning |
| `lesson_planning` | before you design the sequence | `lesson.md` is complete | scene code |
| `scene_generation` | before you write the first scene files | the files are ready to render | rendering |
| `preflight` | `render.py` checks scene code | its findings are known | rendering |
| `render_draft`, `render_final` | `render.py` starts Manim | Manim ends | clip checks (`cache_validation_ms`), inspection, merge |
| `visual_qa` | immediately before you inspect clips or frames | the defects are known | corrections, renders, merge, final validation |
| `scene_repair` | a defect is known | the corrected files are ready to render | rendering and inspection |
| `merge` | the merge command starts | the video is validated and in place | review of the video |
| `final_validation` | after the merge | the video is accepted or rejected | everything else |
| `run` | `init` | `finish --operation-id run` | |

A correction cycle has separate operations. Never keep one `visual_qa` open for the whole cycle:

```text
start visual_qa, inspect, finish     start scene_repair, edit, finish     render.py     start visual_qa, inspect, finish
```

A command that starts while a manual operation of another stage is open prints a warning.

### End of the run

`finish --operation-id run` refuses `success` with status 125 if an operation has not ended, the last merge did not succeed, the video is missing, or the last `final_validation` failed. Correct the problem or use `--status failed`. An earlier failure followed by a successful retry or merge fallback does not prevent `success`, and stays in "Failures". The check is mechanical: it says nothing about the quality of the lesson. A run without this command stays `incomplete`.

### Rules for `exec`

- Put the wrapper outside the sandbox. The sandboxed code then does not need write access to the logs.
- The wrapper does not use a shell. Pipes, redirections and `&&` do not work in the command.
- Do not pipe the wrapper or `render.py` through `tail`, `head`, `grep` or `tee`. The shell then returns the status of the last command, and a failure looks like a success. The log still records the failure.
- Do not redirect the output of the command. The wrapper writes stdout and stderr to the attempt log.
- Use a new attempt number for each retry. If you omit `--attempt`, the wrapper takes the next free number. It refuses a number that is already used and does not run the command.
- Use `scene_repair` for the time spent on a code change, not for the render after it.
- Use `--timeout` instead of an external `timeout` command. Only `--timeout` is recorded as a timeout.
- `--source`, `--output`, `--input-dir` and `--meta KEY=VALUE` add data to the log. They do not change the command.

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
├── resources.jsonl                   CPU and memory during renders, one line for each second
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
| `stage` | string | `setup`, `paper_ingestion`, `paper_analysis`, `lesson_planning`, `scene_generation`, `preflight`, `render_draft`, `visual_qa`, `scene_repair`, `render_final`, `merge`, `final_validation`, `run` |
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

The start event of the run has the environment: versions, operating system, CPU count, and `skill_version` (if `SKILL.md` declares one), `skill_commit`, `skill_modified` (uncommitted changes in the skill). A copied skill has no commit: `skill_commit` is null and `skill_commit_unavailable` gives the reason. The commit of another repository that contains the copy is not used.

`finish` and `error` are terminal events. An operation without one is incomplete, and is never counted as successful. `python_exception` means that the command failed and its log contains a Python traceback.

## Clip reuse

`render.py` records one decision for each requested scene:

- Reused clip: a `skipped` event with `cache_status` `hit`, the fingerprint, `clip_path`, `producing_run_id` and the earlier `render_ms`. It has no `elapsed_ms`, because nothing was rendered.
- Render: a `metric` event with `cache_status` `miss`, `cache_miss_reason` and `cache_miss_details`. The start and terminal events of the attempt follow. A second `metric` event with the same `operation_id` has `output_validation` and the number of Manim animations. If the validation fails, the summary counts the render as failed.

The events for a decision, a render and a merge have the requested settings: `effective_resolution`, `effective_fps` and, if used, `quality_preset`. `resolution` and `frame_rate` are the values that FFprobe measured in the output file.

A changed scene also has a `preflight` operation before its render:

- `validation_mode` is `static`, or `runtime` for `--runtime-check`.
- `preflight_result`, `error_count`, `warning_count`, `diagnostic_codes`, `diagnostics` (at most 20) and `rendering_blocked` give the result. The complete findings are in the attempt log.
- `api_load_ms` is the time to import Manim. Only the first check of a command has it, and it is part of the time of that check.
- A failed check is an `error` event with `error_type` `validation_failed`. No render operation follows it.
- A reused result is a `skipped` event without `elapsed_ms`.

The time of a check is never part of a render. "Manim renders prevented" is a count. The time that a prevented render would have taken is not known.

`render.py` also records how it used its workers:

- A `metric` event with `scheduling` `start` has `requested_workers`, `worker_limit`, `worker_limit_reason`, `cpu_capacity`, `available_memory_bytes`, `memory_per_worker_bytes`, `scheduling_policy` and `pending_scenes`.
- `paused` and `resumed` events show when renders waited for memory.
- The `end` event has `worker_busy_ms`, `worker_slot_ms`, `memory_wait_ms`, `lock_wait_ms`, `system_cpu_percent` and `min_available_memory_bytes`. It is also written after an interruption.
- The start event of a render has `queue_wait_ms`, `active_workers_at_start`, `estimate_ms` and `estimate_source`. An estimate only decides the order.
- The `metric` event after a successful render has `cpu_time_ms` (all observed processes of the render) and `peak_process_rss_bytes` (the largest single process). They come from samples, once each second. A shorter process is not seen. If no sample exists, the values are null.
- `resources.jsonl` in the run directory has one sample for each second of rendering.

`performance.md` explains these values.

If a scene uses `check_layout`, the `metric` event after its render has `layout_checkpoints`, `layout_errors`, `layout_warnings`, `layout_codes`, `layout_ms` and `layout_findings` (at most 20). The scene prints them as `[layout]` lines, and the attempt log has all of them. This work is inside the render, so its time is part of the render. A layout error makes the render `validation_failed`. Layout checks are not `visual_qa`.

`cache_validation_ms` is the time to calculate the fingerprint and check the clip. "Avoided work" in the summary is an estimate from earlier render times, not a measured saving.

`cache_config` is the setting of Manim's own cache: `enabled` or `disabled`. `cache_config_reason` is `default` (off), `requested` (`--manim-cache`) or `stateful_scene` (requested, but off because of random numbers or `dt` updaters). `manim_cached_animations` counts the reuse messages in Manim's log. Token counts are not recorded.

## Merge

`video.py merge` compares the clips with FFprobe. Compatible clips are joined with FFmpeg stream copying, which is fast and keeps the original video quality. The output is approximately as large as all clips together, so it can be larger than a re-encoded file. The clips are re-encoded once to the format of the first clip if:

- their streams differ, or essential stream data is unavailable
- stream copying fails, or its output fails validation

Bitrate, duration and file size do not affect the decision. A clip that cannot be read stops the merge with an error. If one clip has audio and another does not, the re-encoded clip gets a silent audio track.

Validation reads metadata only. It checks size, frame rate, audio presence and duration, and for copied streams the number of frames. The duration tolerance is 0.1 s plus one video frame for each clip, plus 50 ms for each clip if there is audio. The new file replaces an existing output only after it passes.

When `exec --stage merge` runs the helper, the helper adds more data to the log:

- A `metric` event with the `operation_id` of the merge. Its metadata has `merge_strategy` (`stream_copy` or `reencode`, null if the merge failed), `fallback_reason`, `compatible`, `compatibility_reasons`, `compatibility_ms`, `ffmpeg_ms`, `validation_ms`, `merge_ms`, `video_codec` and `has_audio`.
- Start and terminal events for each step. Their metadata has `step` and `parent_operation_id`. A step is part of its parent, so the summary does not add its time to the times of stages or the run. A failed step stays in "Failures" even if the fallback succeeds.

`merge_ms` is the time inside the helper. `elapsed_ms` of the merge also includes the Python start.

## Times in the summary

For each stage:

- **Active time** (`active_ms`): time with at least one operation of the stage. Parallel operations count once. Use this value to compare stages.
- **Aggregate work** (`aggregate_ms`): the sum of all operations. With parallel renders it is larger than the active time.
- **Span** (`span_ms`): first start to last end. It includes the time between operations, so it is not work time.
- **Reliability** (`reliability`): `partial` if an operation has no valid duration or its events are inconsistent. `includes other stages` if a manual operation was open during another stage.

Example: renders at 0–10, 2–12 and 20–25 s have 25 s of aggregate work, 17 s of active time and a span of 25 s.

For the run:

- `total_wall_ms`: start to end. Null if the run did not end.
- `observed_ms`: the same, or start to the last event if the run did not end.
- `measured_ms`: time with at least one operation of any stage.
- `unmeasured_ms`: `observed_ms` minus `measured_ms`. The logger cannot know if this was reasoning, waiting or an unlogged command. It includes the time of incomplete operations.
- `stage_overlap_ms`, `stage_overlaps`: time with operations of different stages, in total and for each pair. Such an overlap can be correct, for example frame extraction for one scene during the render of another.

The times of stages do not add up to the run if stages overlap. A stage without completed measurements is "Unmeasured". An incomplete operation has no duration and is never counted as successful.

`summary.json` has its own `schema_version`. Version 2 replaced `active_wall_ms` and `interval_ms` with the names above.

### Diagnostics

The summary reports problems in the log. It never changes, closes or corrects an event.

| Type | Meaning |
| --- | --- |
| `suspicious_overlap` | A manual operation contains an operation of another stage, or an operation was open during a merge. Its duration is too long, and the correct value cannot be recovered. |
| `validation_before_output` | `final_validation` started before a video was merged |
| `completed_without_result` | The run is recorded as completed, but has open operations, no merged video or a failed final validation. Only older logs can have this. |
| `orphan_terminal`, `duplicate_terminal`, `duplicate_start`, `missing_operation_id` | An event that does not fit its operation. It is ignored. The first start and the first terminal event count. |
| `missing_elapsed`, `negative_elapsed`, `end_before_start`, `clock_mismatch` | A duration is missing or not reliable, usually after a change of the system clock |
| `outside_run` | An operation is not inside the run |
| `invalid_record`, `missing_run_start` | A line is not valid or has an unsupported schema version. All values can be partial. |

To examine a run, read "Diagnostics", "Failures" and "Incomplete operations" in `summary.md`, then the attempt logs that they name.

Logs of older versions stay readable. The summary uses the events as recorded, so the times of old operations with wrong boundaries stay wrong and are marked.

## Privacy

Logs are never sent anywhere. The logger redacts recognizable secrets in structured fields and shortens home paths. It truncates long values. This is a best effort: it cannot recognize every secret. Do not put prompts, paper text or credentials in `--message` or `--meta`.

Raw attempt logs are not filtered. They can contain anything that generated code or external tools print. Read them before you share them.

## Limits

- Writers take a file lock for each event. Use a local filesystem. Locks can be unreliable on network filesystems. Native Windows uses a different lock and has not been tested.
- `exec` uses a monotonic clock. `start` and `finish` are separate processes, so they use the system clock. A clock change affects them. If the clock moves back past the start, `elapsed_ms` is null.
- Manual stages include any time that you wait for the user or for other tools.
- If the wrapper is killed with SIGKILL or the computer stops, the operation stays incomplete. The output already written is kept, but the command can continue to run.
