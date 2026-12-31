# Preflight

`render.py` checks the code of each scene before it renders the scene. A check takes milliseconds, plus about one second for each command to import Manim. It finds errors that otherwise appear only after many seconds of rendering. A scene with an error is not rendered. The other scenes continue, and the command returns 1.

The check reads the code and never runs it. It is not a security check: review the code and use the sandbox as before. A scene that passes can still fail or look wrong.

## Commands

The normal render command includes the check. Use a separate check only to examine new code without a render:

```sh
python <skill>/scripts/render.py --job-dir <job> --run-dir <run> --profile draft --preflight-only
python <skill>/scripts/render.py --job-dir <job> --run-dir <run> --profile draft --preflight-only --scene 07

# Also run the scene code in the sandbox, without its frames.
python <skill>/scripts/render.py --job-dir <job> --run-dir <run> --profile draft --preflight-only --runtime-check --scene 07
```

Exit status: 0 if all scenes passed, 1 if a scene failed, 2 if the request is not valid. A missing or duplicate scene class is an invalid request.

`--runtime-check` runs Manim with `-s`: all scene code runs, but Manim skips the frames between the start and the end of each animation. It finds errors that depend on values, and LaTeX errors. It took 23 to 44 s for a scene of a full lesson, about one third of a draft render, so use it only to find a specific problem. Updaters run fewer times than in a render. It writes to a temporary directory and never makes a clip valid. The option `--dry_run` of Manim is not used, because it calculates every frame.

## Findings

Each finding has a severity, a code, the scene, the file, line and column, and the name. Correct errors in the scene code. If the finding suggests other classes, choose the one that fits the geometry of the scene.

| Code | Meaning |
| --- | --- |
| `SYNTAX_ERROR`, `INVALID_INDENTATION` | Python cannot compile the file |
| `NOT_A_SCENE`, `MISSING_CONSTRUCT`, `INVALID_CONSTRUCT` | The class cannot be rendered as a scene |
| `SCENE_NUMBER_MISMATCH` | Warning: class and file name have different numbers. The class decides. |
| `MISSING_MODULE`, `UNKNOWN_LOCAL_NAME` | An import of a module or name that does not exist |
| `MISSING_FILE` | A constant relative path in `open`, `SVGMobject` or `ImageMobject` that does not exist |
| `UNDEFINED_NAME` | A name that nothing in the file or its imports defines |
| `MANIM_UNKNOWN_SYMBOL`, `MANIM_UNKNOWN_METHOD`, `MANIM_INVALID_ARGUMENTS` | The installed Manim version does not have this name or method, or cannot accept these arguments |
| `LOCAL_MODULE_SHADOWS_MANIM` | A file of the job has the name `manim` |
| `PERF_...` | Warning: a callback builds slow objects in every frame. See `animation.md`. |
| `CHECK_INCOMPLETE` | Warning: the check itself stopped. The scene is rendered. |

A finding is an error only if the code certainly runs and the type is certain. In code that possibly does not run (`if`, `try`, `while`, after a possible early return), it is a warning. Warnings do not block a render. Functions that the scene does not use are not checked.

## What the check knows

The installed Manim package is the only source of rules. The check follows constructors, aliases, imports (also `from common import *`), loops, functions of the job that the scene uses, and methods that Manim declares to return the same object.

The type stays unknown, and nothing is reported, for:

- parameters and return values of functions, attributes such as `self.box`, items of a group, and `.animate`
- variables with different types in different branches
- objects of classes that the job defines, except the methods of `self`
- animations, because Manim can replace them when they are created
- keyword arguments that a class accepts as `**kwargs`. For example, `Square(sidelength=3)` fails only when it runs.

The check cannot find overlaps, text that is too wide, wrong content, wrong timing, numerical errors or LaTeX errors.

## Reuse

A passed check is stored in `render-manifest.json` with a fingerprint of the code, its dependencies, the package versions and the check itself. It is reused until one of them changes, so a final render does not repeat the check of its draft. `--force` checks again. Failed checks are not stored.

## Common mistakes

- `VMobject` has no `add_tip()`. This stopped a real render after 46 s: `VMobject().set_points_as_corners(points).add_tip()`. Use `Arrow` or `Line` for a straight arrow. For a bent path, add a small `Triangle` at its end.
- Names from ManimGL, such as `ShowCreation` and `TextMobject`, do not exist in Manim Community. Use `Create` and `Text`.
- A method that exists for one class can be missing in another. Verify methods that are specific to an object type.
- A method chain does not always keep the object. `shift()` returns the object, but `get_center()` returns a point.
- A successful import does not prove that a method call is valid.
