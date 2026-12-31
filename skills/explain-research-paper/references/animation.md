# Efficient and readable animation

Manim calls updaters and `always_redraw` in every frame: 900 times in 30 s of video. A callback that builds objects can take more time than drawing the frame. Build an object once, then change it.

## Choose the method

| Change | Use |
| --- | --- |
| An object moves, grows or changes color once | `self.play(obj.animate...)`, `Transform`, `FadeIn`. No updater. |
| One expression becomes another | `TransformMatchingTex` or `ReplacementTransform` between two objects |
| A value controls several objects | `ValueTracker`, with `follow()` for each object |
| Motion without end, or an object that follows another moving object | `add_updater` |
| The shape changes completely in each step and is cheap: dots, lines, arrows, boxes | `always_redraw`, or `follow()` with `become()` |

Do not replace a cheap redraw only to avoid `always_redraw`. Cost of one update, measured with Manim 0.22.1:

| Object | Build again | Change |
| --- | --- | --- |
| Number | 13 ms, or 4 ms with `DecimalNumber.set_value` | less than 0.1 ms with `Number` |
| Curve with 400 points, `ax.plot` | 11 ms | 0.6 ms from arrays |
| `Text` | 8 ms | less than 0.1 ms to move it |
| `MathTex` | 4 ms, and about 400 ms for each new expression | less than 0.1 ms to move it |
| `DashedLine` | 2.5 ms | 0.1 ms to move it |
| `Arrow` | 1.9 ms | 1.7 ms: no difference |
| `Dot`, `Line`, `Rectangle` | 0.2 to 0.7 ms | less than 0.2 ms |

A real scene with a curve, five bars and seven numbers controlled by two trackers: with these changes, its 1080p30 render took 57 s instead of 110 s, with the same length and content. Scenes without slow callbacks do not gain.

## Values that change

`follow(object, update, *trackers)` calls `update(object)` only in frames in which a tracker changed. `Number` changes only the digits that differ. Both are in `visual.py`.

```python
t = ValueTracker(0)
dot = follow(Dot(color=RED), lambda m: m.move_to(axes.c2p(t.get_value(), np.sin(t.get_value()))), t)
value = Number(0, "{:.2f}", color=RED).to_corner(UR)
follow(value, lambda m: m.set_value(np.sin(t.get_value())), t)
self.add(dot, value)
self.play(t.animate.set_value(3), run_time=2)
release(dot, value)
```

If a label follows another object, use a normal updater: `label.add_updater(lambda m: m.next_to(dot, UP))`. Create text and formulas outside the callback.

Add the object itself to the scene. If you follow with a group but add only its parts, Manim never updates it. `release()` reports this as `FOLLOW_MISSED_CHANGES`.

Give `follow()` every tracker that `update` reads. It does not notice other changes.

## Curves and bars

Calculate all points at once and change the existing object:

```python
x = np.linspace(0, 6, 301)
wave = VMobject(color=BLUE)
follow(wave, lambda m: m.set_points_as_corners(axes.c2p(np.stack([x, np.sin(x + t.get_value())], axis=1))), t)
bar = Rectangle(width=0.6, height=1, fill_opacity=1, stroke_width=0)
follow(bar, lambda m: m.stretch_to_fit_height(max(0.01, t.get_value()), about_edge=DOWN), t)
self.add(wave, bar)
self.play(t.animate.set_value(1), run_time=1)
```

Calculate constant results, such as a softmax of fixed scores, once before the animation. In a callback, calculate only what depends on the tracker. Do not use approximate mathematics to save time.

## Matrices and highlights

Change cells, not the matrix. Move one highlight, do not make a new one for each step:

```python
grid = Grid([[1, 2], [3, 4]])
frame = SurroundingRectangle(grid.cell(0, 0), color=STYLE["highlight"], buff=0.05)
self.add(grid, frame)
self.play(grid.cell(1, 1)[0].animate.set_fill(opacity=1), frame.animate.move_to(grid.cell(0, 1)))
```

## End updates

While an object has an updater, Manim draws it and everything above it again in every frame of every animation. Call `release(dot, value)` when the value is final. For your own updater, use `m.remove_updater(function)`. `clear_updaters()` also removes updaters that belong to other code.

Keep an updater as long as the object must still follow something. `Transform` and `ReplacementTransform` need objects without active updaters.

`self.hold()` shows one frame during reading time. Use `self.wait()` if something must move at that time. Never shorten reading time to render faster.

## Motion at 30 frames per second

- An object that crosses the screen in 0.3 s moves by about 200 pixels in each frame of a 1080p video. Give important objects about 1 s, or a shorter way.
- Keep the default `smooth` rate for a move with a start and an end. Use `linear` if the speed has a meaning, such as time or position.
- Move only what the viewer must follow now. Move the camera only if the new view explains something.
- Show a change as one continuous motion, not as an old picture and a new one.

## Warnings of the preflight

`render.py` names callbacks that build slow objects: `PERF_REDRAW_NUMBER`, `PERF_REDRAW_MATHTEX`, `PERF_REDRAW_TEXT`, `PERF_REDRAW_PLOT`, `PERF_REDRAW_MATRIX`, `PERF_UPDATER_ASSET_LOADING` and `PERF_UPDATER_FILE_IO`. They come from the code, not from a measurement, and never block a render. Use them when you write a scene or change it for another reason. Do not change and render a finished scene only because of such a warning. The render time of each scene is in `summary.md`.

No warning does not prove that a scene is fast. The check does not see slow NumPy code, large numbers of objects, or types that it cannot know.
