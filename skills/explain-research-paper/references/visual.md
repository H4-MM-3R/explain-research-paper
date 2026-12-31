# Visual module and layout checks

`templates/visual.py` has the parts that every job needs: style, text, captions, a few mathematical objects and layout checks. It returns normal Manim objects, so use all methods and animations of Manim. It is not a template for scenes: compose each explanation for its idea. The mathematics is the picture, and text only supports it. Do not add titles, panels or frames that explain nothing.

## Set up a job

Copy the module once, before you write scenes. The copy belongs to the job:

```sh
[ -e <job>/scenes/visual.py ] || cp <skill>/templates/visual.py <job>/scenes/
```

A later version of the skill does not change the job. To update a job on purpose, copy the file again: all scenes that import it then render again. A job without this file works as before.

Write `scenes/common.py` for the vocabulary of the paper. Give each color one meaning and keep it in all scenes. Also use labels, position or shape, not only color.

```python
from visual import *

configure(font="Inter")  # Optional. Use only installed fonts.
QUERY, KEY, WEIGHT = STYLE["accents"][0], STYLE["accents"][1], STYLE["highlight"]
```

`configure()` changes any value of `STYLE`: colors, `font`, text sizes, `min_text` (16), `margin`, `gap`, `line` and `caption_height`. Scenes import `from common import *`. `templates/demo/` has three complete short scenes.

## Parts

| Use | For |
| --- | --- |
| `Explainer` | Base class with `self.say(caption, *animations)` and `self.hold()`. Each caption stays long enough to read. No title. |
| `make_text`, `make_label` | Text with even spacing. `make_label` puts words on a common baseline at a point. |
| `make_equation("y", "=", "x", colors={2: KEY})` | MathTex whose parts have an index, for colors and transformations. Divide a long equation into parts or lines yourself. |
| `make_caption` | One or two lines of similar length. It never shrinks. |
| `Grid(values, color, row_labels=, column_labels=)` | A matrix or vector with a fill for the size of each value. `cell(i, j)`, `row(i)`, `column(j)`. `form=None` hides the numbers. |
| `make_node`, `connect(a, b, *corners)` | A labeled box, and an arrow between two objects, straight or with corners |
| `main_region(self)`, `.columns(2, 1)` | The area above the caption, and parts of it |
| `place(object, region, side)`, `fit(object, region)` | Position. `fit` also shrinks, but not below readable text. |
| `Number(value, form)`, `follow(object, update, *trackers)`, `release(...)` | Values that change during an animation. See `animation.md`. |
| `attach(label, target, UP, avoid=[...])` | A label beside its target. It tries the other sides if the first one is occupied. |

Use Manim directly for all else, such as `arrange`, `next_to`, `align_to`, axes and curves. Do not use a part that makes the code harder to read.

Positions are in Manim units, so drafts and final clips have the same composition. With a moving camera, use `class Scene04(Explainer, MovingCameraScene)` and pass the scene to `main_region(self)`: regions then follow the camera. A caption that is already on the screen does not follow it.

## Layout checks

Add a check after each important composed state, usually one to three for each scene:

```python
check_layout(self, "scores_complete", visual={"scores": grid}, labels={"keys": [*keys], "name": name},
             overlay={"row": highlight}, required=["scores"])
```

- `visual` and `labels` are compared with each other. The caption of an `Explainer` is included.
- A group counts as one object, so touching members are not found. Pass a list to compare them.
- `overlay` is for objects that lie on others on purpose. `allow=[("a", "b")]` permits one pair.
- `required` objects must be inside the safe area, or inside `region=`.
- Objects that you do not name are not checked, for example objects that wait outside the frame.

The check reads the real geometry when the scene runs. It adds no frame and takes about 5 to 50 ms. Text inside a box, a line that ends at a box, and crossing lines are not problems. A line through text, text across the edge of a box, and overlapping texts or boxes are.

| Severity | Codes | Effect |
| --- | --- | --- |
| error | `LAYOUT_REQUIRED_OUT_OF_BOUNDS`, `LAYOUT_NOT_FINITE`, `LAYOUT_EMPTY` for a required object, `LAYOUT_TEXT_TOO_SMALL` with `min_text=` | The render ends, but its clip is not used. An older valid clip stays. |
| warning | `LAYOUT_LABEL_OVERLAP`, `LAYOUT_LABEL_COLLISION`, `LAYOUT_VISUAL_OVERLAP`, `LAYOUT_CAPTION_COLLISION`, `LAYOUT_CAPTION_CROWDED`, `LAYOUT_CAPTION_TOO_TALL`, `LAYOUT_OUT_OF_FRAME`, `LAYOUT_TEXT_TOO_SMALL`, `LAYOUT_EMPTY` | Nothing is blocked |
| warning from a part | `LAYOUT_CAPTION_TOO_LONG`, `LAYOUT_DOES_NOT_FIT`, `LAYOUT_LABEL_NOT_PLACED` | The object stays readable, but needs another composition |

For a warning, look at the frame at the reported time. Change the scene only if the defect is visible. Declare a correct overlap with `overlay` or `allow`.

## Limits

- The checks know only the states and objects that you name. They do not see states between two checks.
- They use boxes for text and closed shapes, so the corners of a circle can give a false warning.
- After `Transform(a, b)`, the text size of `a` can be wrong. Use `ReplacementTransform` for text that you check.
- No warning does not mean a good scene. Motion, meaning, pace and use of space need inspection.
