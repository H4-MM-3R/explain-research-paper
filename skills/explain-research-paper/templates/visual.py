"""Shared visual foundation for scenes: style, text, a few mathematical objects, efficient updates, and layout checks.

This file is a copy that belongs to its job. Import it with "from visual import *". Everything returns normal Manim objects, so use
any Manim method on them. Put colors and helpers of the paper into common.py. See references/visual.md of the skill.
"""
import json
import re
import textwrap
import time

from manim import *
import numpy as np

VISUAL_VERSION = 3

# Defaults for all scenes. common.py can change them with configure().
STYLE = {
    "background": "#10141c", "text": "#e8ecf3", "muted": "#93a0b4", "fill": "#1b2230", "highlight": "#ffd84d", "problem": "#ff6b6b",
    "accents": ("#5aa9ff", "#ffa552", "#5fd39a", "#b79bff", "#4cc9d8", "#ff9ecb"),  # Give each one a fixed meaning in common.py.
    "font": "Sans",  # The default sans-serif font of the system. The sandbox sees only installed fonts.
    "size": 24, "small": 19, "math": 36, "caption": 26,
    "min_text": 16,  # Smaller text is not readable in a 1080p video.
    "line": 3, "gap": 0.25, "margin": 0.35, "caption_height": 1.0,
}


def configure(**changes):
    """Change the style for the whole job. Call it in common.py, before the scenes create objects."""
    unknown = set(changes) - set(STYLE)
    if unknown:
        raise ValueError(f"Unknown style: {sorted(unknown)}. Use: {sorted(STYLE)}")
    STYLE.update(changes)


# --- Regions ------------------------------------------------------------------

class Region:
    """A rectangle in scene units. It is not drawn."""

    def __init__(self, left, right, bottom, top):
        self.left, self.right, self.bottom, self.top = map(float, (left, right, bottom, top))
        self.width, self.height = self.right - self.left, self.top - self.bottom
        self.center = np.array([(self.left + self.right) / 2, (self.bottom + self.top) / 2, 0])

    def inset(self, amount):
        return Region(self.left + amount, self.right - amount, self.bottom + amount, self.top - amount)

    def columns(self, *shares, gap=None):
        """Divide the region from left to right, for example columns(2, 1)."""
        gap = STYLE["gap"] if gap is None else gap
        unit, left, result = (self.width - gap * (len(shares) - 1)) / sum(shares), self.left, []
        for share in shares:
            result.append(Region(left, left + unit * share, self.bottom, self.top))
            left += unit * share + gap
        return result


def frame_region(scene=None):
    """The visible area. With a moving camera, pass the scene to get the area that the camera shows now."""
    frame = getattr(scene.camera, "frame", None) if scene else None
    if frame is None:
        w, h = config.frame_width / 2, config.frame_height / 2
        return Region(-w, w, -h, h)
    return bounds(frame)


def safe_region(scene=None):
    return frame_region(scene).inset(STYLE["margin"])


def caption_region(scene=None):
    safe = safe_region(scene)
    return Region(safe.left, safe.right, safe.bottom, safe.bottom + STYLE["caption_height"])


def main_region(scene=None):
    """The safe area above the caption. Put the mathematics here."""
    safe = safe_region(scene)
    return Region(safe.left, safe.right, safe.bottom + STYLE["caption_height"] + STYLE["gap"], safe.top)


def bounds(*objects):
    """The bounding box of objects."""
    points = np.concatenate([m.points for o in objects for m in o.get_family() if len(m.points)] or [np.full((1, 3), np.nan)])
    low, high = points.min(axis=0), points.max(axis=0)
    return Region(low[0], high[0], low[1], high[1])


# --- Position -------------------------------------------------------------------

def place(mobject, region, side=ORIGIN):
    """Move an object into a region: to its center, or to a side or corner such as LEFT or UR."""
    target = region.center + np.array([side[0] * region.width / 2, side[1] * region.height / 2, 0])
    return mobject.move_to(target, aligned_edge=side)


def fit(mobject, region, side=ORIGIN):
    """Place an object and shrink it if necessary. It never grows, never distorts, and never gets text below the readable minimum.

    If it does not fit at that size, it stays larger than the region and a warning is reported. Then divide the content.
    """
    needed = min(1, region.width / max(mobject.width, 1e-6), region.height / max(mobject.height, 1e-6))
    sizes = [s for _, s in text_sizes(mobject)]
    allowed = min(1, max([STYLE["min_text"] / s for s in sizes], default=0))
    mobject.scale(max(needed, allowed))
    if needed < allowed - 1e-3:
        _report(None, "fit", [_finding("warning", "LAYOUT_DOES_NOT_FIT", "The content needs text below the readable minimum to fit. Divide it "
                                     "or reveal it in steps.", needed_scale=round(needed, 3), readable_scale=round(allowed, 3))])
    return place(mobject, region, side)


# --- Text -----------------------------------------------------------------------

def make_text(string, size=None, color=None, weight=NORMAL):
    """Text with even letter spacing. Tags such as <sub>k</sub> are allowed."""
    size = size or STYLE["size"]
    # Large text that is scaled down has better spacing. Pango breaks lines that are too long at sizes above 48.
    options = {"font": STYLE["font"], "font_size": 48, "color": color or STYLE["text"], "weight": weight}
    result = MarkupText(string, **options) if re.search(r"</\w+>", string) else Text(string, **options)
    return _remember_size(result.scale(size / 48), size)


def make_label(string, at=ORIGIN, size=None, color=None, weight=NORMAL, side=ORIGIN):
    """Short text on a common baseline: labels with the same y line up, with or without letters such as g and p.

    side=LEFT puts the left end at the point, side=RIGHT the right end.
    """
    size = size or STYLE["size"]
    glyphs = Text("|" + string, font=STYLE["font"], font_size=48, color=color or STYLE["text"], weight=weight).scale(size / 48)
    word = VGroup(*glyphs[1:])
    word.shift(UP * (at[1] - glyphs[0].get_center()[1]) + RIGHT * (at[0] - word.get_critical_point(side)[0]))
    return _remember_size(word, size)


def make_equation(*parts, size=None, color=None, colors=None):
    """MathTex from parts that you can address: make_equation("y", "=", "x")[2]. colors={2: KEY} colors parts by index."""
    size = size or STYLE["math"]
    result = MathTex(*parts, font_size=size, color=color or STYLE["text"])
    for index, value in (colors or {}).items():
        result[index].set_color(value)
    return _remember_size(result, size)


def _wrap(string, width, size, lines=2):
    """Divide text into lines of similar length that fit the width. Return None if it needs more lines."""
    visible = re.sub(r"<[^>]*>", "", string)
    if len(string.split()) < 2:
        return [string]
    sample = visible[:60].strip()  # Pango would divide a longer line itself.
    per_letter = 1.03 * make_text(sample, size).width / len(sample)
    for count in range(1, lines + 1):
        for letters in range(len(string) // count, len(string) + 1):
            parts = textwrap.wrap(string, max(letters, 1), break_long_words=False, break_on_hyphens=False)
            if len(parts) <= count:
                if max(len(re.sub(r"<[^>]*>", "", p)) for p in parts) * per_letter <= width:
                    return parts
                break
    return None


def make_caption(string, region=None, size=None, lines=2, background=False):
    """A short explanation in one or two lines, by default at the bottom. It never shrinks; a warning is reported if it is too long."""
    region, size = region or caption_region(), size or STYLE["caption"]
    parts = _wrap(string, region.width, size, lines)
    problem = None
    if parts is None:
        parts = _wrap(string, region.width, size, len(string.split())) or [string]
        problem = f"The caption needs {len(parts)} lines, more than {lines}. Use a shorter sentence or two captions."
    result = VGroup(*[make_text(p, size) for p in parts])
    for i, line in enumerate(result):  # Lines stand on fixed heights, so captions do not jump if their letters change.
        baseline = np.median([m.get_bottom()[1] for m in line.family_members_with_points()])
        line.move_to([region.center[0], line.get_y(), 0]).shift(UP * (region.bottom + size * (0.004 + 0.0175 * (len(parts) - 1 - i)) - baseline))
    if result.width > region.width + 0.05:
        problem = "A line of the caption is wider than its region. Use shorter words or a smaller size."
    if background:
        result.add_to_back(BackgroundRectangle(result, color=STYLE["background"], fill_opacity=0.85, buff=0.1))
    if problem:
        _report(None, "caption", [_finding("warning", "LAYOUT_CAPTION_TOO_LONG", problem, text=string[:60])])
    return result


def reading_time(string):
    """Seconds that a viewer needs to read a text."""
    return max(3.0, len(re.sub(r"<[^>]*>", "", string).split()) / 2.5)


class Explainer(Scene):
    """A scene with captions that stay long enough. It adds no title and no other permanent text."""

    caption = None
    caption_until = 0.0

    def setup(self):
        self.camera.background_color = STYLE["background"]

    def hold(self, extra=1.0):
        """Wait until the caption was readable long enough."""
        self.wait(max(extra, self.caption_until - self.time), frozen_frame=True)  # Nothing moves, so one frame is sufficient.

    def say(self, string, *animations, run_time=1.0):
        """Replace the caption, then play the animations that it explains."""
        if self.caption is not None:
            self.hold()
            self.play(FadeOut(self.caption), run_time=0.25)
        self.caption = make_caption(string, caption_region(self))
        self.play(FadeIn(self.caption), run_time=0.35)
        self.caption_until = self.time + reading_time(string)
        if animations:
            self.play(*animations, run_time=run_time)

    def hand_over(self):
        """End a scene that the next one continues: remove only the caption. The next scene starts with the same objects."""
        self.hold()
        if self.caption is not None:
            self.play(FadeOut(self.caption), run_time=0.25)
            self.caption = None
        self.wait(0.25, frozen_frame=True)


# --- Mathematical objects ---------------------------------------------------------

def make_node(string, color=None, width=None, height=0.55, size=None):
    """A labeled box: node[0] is the box, node[1] the text. The box grows if the text needs it."""
    word = make_label(string, size=size)
    box = RoundedRectangle(width=max(width or 0, word.width + 0.3), height=max(height, word.height + 0.16), corner_radius=0.1,
                           stroke_color=color or STYLE["muted"], stroke_width=2, fill_color=STYLE["fill"], fill_opacity=1)
    return VGroup(box, word)


class Grid(VGroup):
    """Numbers in equal cells: a matrix, or a vector if there is one row or column. A stronger fill means a larger value.

    grid.cell(i, j), grid.row(i) and grid.column(j) are the cells. cell[0] is the box, cell[1] the number, if numbers are shown.
    row_labels and column_labels can be texts or Manim objects.
    """

    def __init__(self, values, color=None, cell=(0.95, 0.65), form="{:.2f}", size=None, largest=None, row_labels=(), column_labels=()):
        super().__init__()
        array = np.array(values, dtype=float)
        self.array = array.reshape(1, -1) if array.ndim == 1 else array
        rows, columns = self.array.shape
        finite = np.abs(self.array[np.isfinite(self.array)])
        largest, color = largest or max(finite, default=1) or 1, color or STYLE["accents"][0]
        self.cells = VGroup()
        for i in range(rows):
            line = VGroup()
            for j in range(columns):
                value = self.array[i, j]
                strength = 0.75 * min(1, abs(value) / largest) if np.isfinite(value) else 0
                box = Rectangle(width=cell[0] - 0.05, height=cell[1] - 0.05, stroke_width=1, stroke_color=STYLE["muted"], fill_color=color,
                                fill_opacity=strength).move_to([(j - (columns - 1) / 2) * cell[0], ((rows - 1) / 2 - i) * cell[1], 0])
                line.add(VGroup(box))
                if form:
                    string = form.format(value) if np.isfinite(value) else ("−∞" if value < 0 else "∞")
                    line[j].add(make_text(string.replace("-", "−"), size or STYLE["small"], readable_on(color, strength)).move_to(box))
            self.cells.add(line)
        self.row_labels = VGroup(*[self.heading(s).next_to(self.cells[i], LEFT, buff=0.2) for i, s in enumerate(row_labels)])
        self.column_labels = VGroup(*[self.heading(s).next_to(self.cells[0][j], UP, buff=0.15) for j, s in enumerate(column_labels)])
        self.add(self.cells, *[g for g in (self.row_labels, self.column_labels) if len(g)])

    @staticmethod
    def heading(item):
        return make_text(item, STYLE["small"]) if isinstance(item, str) else item

    def cell(self, i, j):
        return self.cells[i][j]

    def row(self, i):
        return self.cells[i]

    def column(self, j):
        return VGroup(*[line[j] for line in self.cells])


def readable_on(color, opacity):
    """The text color with more contrast on a filled cell: the normal one, or the background color on a bright fill."""
    def luminance(rgb):
        rgb = np.array(rgb)
        return np.dot(np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4), [0.2126, 0.7152, 0.0722]) + 0.05

    dark, light = (luminance(ManimColor(STYLE[key]).to_rgb()) for key in ("background", "text"))
    fill = luminance(interpolate_color(ManimColor(STYLE["background"]), ManimColor(color), opacity).to_rgb())
    return STYLE["background"] if fill / dark > light / fill else STYLE["text"]


def connect(start, end, *corners, color=None, gap=0.08, width=None):
    """An arrow between the facing sides of two objects. With corners, the line bends there: connect(a, b, [2, 1, 0])."""
    color, width = color or STYLE["muted"], width or STYLE["line"]
    corners = [np.array(c, dtype=float) for c in corners]

    def side(mobject, toward):
        box, way = bounds(mobject), toward - mobject.get_center()
        horizontal = abs(way[0]) * box.height > abs(way[1]) * box.width
        direction = (RIGHT if way[0] > 0 else LEFT) if horizontal else (UP if way[1] > 0 else DOWN)
        return mobject.get_edge_center(direction) + direction * gap

    points = [side(start, corners[0] if corners else end.get_center()), *corners, side(end, corners[-1] if corners else start.get_center())]
    last = Line(points[-2], points[-1], color=color, stroke_width=width)
    last.add_tip(tip_length=min(0.2, last.get_length() / 2), tip_width=0.16)
    return VGroup(VMobject(color=color, stroke_width=width).set_points_as_corners(points[:-1]), last) if corners else last


def attach(mobject, target, side=UP, gap=0.15, avoid=()):
    """Put a label beside its target. If it touches an object in avoid, or leaves the frame, try the other sides.

    A warning is reported if every side is occupied. The label then stays at the requested side.
    """
    safe = safe_region()
    for direction in [side, *[d for d in (UP, RIGHT, DOWN, LEFT) if not np.allclose(d, side)]]:
        mobject.next_to(target, direction, buff=gap)
        box = bounds(mobject)
        inside = box.left >= safe.left and box.right <= safe.right and box.bottom >= safe.bottom and box.top <= safe.top
        if inside and not any(collides(mobject, other) for other in avoid):
            return mobject
    _report(None, "attach", [_finding("warning", "LAYOUT_LABEL_NOT_PLACED", "No side of the target is free for the label.")])
    return mobject.next_to(target, side, buff=gap)


# --- Values that change ---------------------------------------------------------------

def follow(mobject, update, *trackers):
    """Call update(mobject) now, and in each frame in which a tracker has a new value. Return the object.

    A normal updater and always_redraw work in every frame, also while nothing changes. Use them for motion that no tracker controls.
    Call release() when the object does not have to follow any more.
    """
    last = [None]

    def updater(m):
        now = [t.get_value() for t in trackers]
        if now != last[0]:
            last[0] = now
            update(m)

    updater.from_follow = lambda: [t.get_value() for t in trackers] == last[0]
    return mobject.add_updater(updater, call_updater=True)


def release(*mobjects):
    """End follow() for objects and their parts. Other updaters stay. Until then, Manim draws the object and all above it in every frame."""
    for mobject in mobjects:
        for part in mobject.get_family():
            for updater in [u for u in part.updaters if getattr(u, "from_follow", None)]:
                if not updater.from_follow():  # Manim updates only objects in the scene. Parts of a group are not sufficient.
                    _report(None, "release", [_finding("warning", "FOLLOW_MISSED_CHANGES", "An object did not follow its tracker, so the video "
                                              "shows old values. Add the object itself to the scene, for example self.add(group).")])
                part.remove_updater(updater)


class Number(VGroup):
    """A number that can change in every frame at low cost: set_value() only exchanges the digits that differ.

    The left end stays in place, and all digits have the same width, so the number does not shake. form is a Python format,
    such as "{:.2f}" or "{:+.0f}". Signs, digits and points are possible. length is the largest number of characters.
    """

    CHARACTERS = "0123456789.+-"

    def __init__(self, value=0, form="{:.2f}", size=None, color=None, length=None):
        super().__init__()
        self.form, self.value, self.string = form, value, ""
        # LaTeX sets all characters at once, which is much faster than one after the other. Each one keeps its height above the line.
        line = SingleStringMathTex("".join(self.CHARACTERS))
        low = line[0].get_bottom()[1]
        self.glyphs = {c: (part.points - [part.get_left()[0], low, 0], part.width) for c, part in zip(self.CHARACTERS, line)}
        size = size or STYLE["math"]
        self.start = [np.zeros(3), size / 48]  # Lower left corner of the number and its scale, before it has digits.
        for _ in range(length or max(6, len(form.format(value)) + 2)):
            self.add(VMobject(fill_color=color or STYLE["text"], fill_opacity=1, stroke_width=0))
        self.set_value(value)
        self.center()
        _remember_size(self, size)

    def places(self, string):
        """The x position of each character at scale 1."""
        result, x, digit = [], 0.0, max(self.glyphs[c][1] for c in "0123456789")
        for character in string:
            width = self.glyphs[character][1]
            space = digit if character.isdigit() else width
            result.append(x + (space - width) / 2)
            x += space + 0.048
        return result

    def set_value(self, value):
        string = self.form.format(value)
        self.value = value
        if string == self.string:
            return self
        if set(string) - set(self.CHARACTERS):
            raise ValueError(f"Number shows only {self.CHARACTERS}, not {string!r}. Put units and symbols beside it.")
        if len(string) > len(self.submobjects):
            raise ValueError(f"{string} needs more characters than Number(..., length={len(self.submobjects)})")
        if self.string:  # Read position and scale from a character that is shown now, because the number can have moved.
            index = next(i for i, c in enumerate(self.string) if c.isdigit())
            points, now = self.glyphs[self.string[index]][0], self.submobjects[index].points
            scale = np.ptp(now[:, 1]) / np.ptp(points[:, 1])
            self.start = [now.min(axis=0) - scale * np.array([self.places(self.string)[index], points[:, 1].min(), 0]), scale]
        origin, scale = self.start
        same = len(string) == len(self.string) and [c.isdigit() for c in string] == [c.isdigit() for c in self.string]
        for i, (part, x) in enumerate(zip(self.submobjects, self.places(string))):
            if not (same and string[i] == self.string[i]):
                part.points = origin + scale * (self.glyphs[string[i]][0] + [x, 0, 0])
        for part in self.submobjects[len(string):]:
            part.points = np.zeros((0, 3))
        self.string = string
        return self

    def get_value(self):
        return self.value


# --- Layout checks ------------------------------------------------------------------

def check_layout(scene, checkpoint, visual=None, labels=None, overlay=None, required=(), allow=(), region=None, min_text=None):
    """Check a composed state. This reads positions only: it adds no frame and changes nothing.

    visual, labels, overlay: {name: object}. The caption of an Explainer is included. Objects that you do not name are not checked.
    A group counts as one object. Pass a list to compare its members too: labels={"keys": [*keys]} gives "keys 1", "keys 2" and so on.
    overlay: objects that lie on others on purpose, such as a highlight. They are not compared with other objects.
    allow: pairs of names that may touch. A part of a named object never collides with it.
    required: names that must be completely inside region (default: the safe area).
    min_text: smallest text size that this state must have.

    Errors are broken promises: required, min_text, or invalid geometry. render.py does not publish such a clip. All else is a warning:
    look at the frame, and change it only if it is really wrong.
    """
    began = time.perf_counter()
    items, members = {}, {}
    for role, group in (("visual", visual), ("label", labels), ("overlay", overlay)):
        for name, value in (group or {}).items():
            several = isinstance(value, (list, tuple))
            members[name] = [f"{name} {i}" for i in range(1, len(value) + 1)] if several else [name]
            items.update(zip(members[name], [(role, m) for m in (value if several else [value])]))
    shown = getattr(scene, "caption", None)
    if shown is not None and shown in scene.mobjects:
        items.setdefault("caption", ("caption", shown))
        members.setdefault("caption", ["caption"])
    missing = {*required, *(n for pair in allow for n in pair)} - set(members)
    if missing:
        raise ValueError(f"check_layout({checkpoint!r}): no object has the name {sorted(missing)}")
    required = {m for name in required for m in members[name]}
    allow = [(a, b) for first, second in allow for a in members[first] for b in members[second]]
    frame, safe, found, valid = frame_region(scene), region or safe_region(scene), [], {}
    for name, (role, mobject) in items.items():
        points = [m.points for m in mobject.get_family() if len(m.points)]
        if not points or not all(np.isfinite(p).all() for p in points):
            code, message = ("LAYOUT_NOT_FINITE", "has invalid coordinates") if points else ("LAYOUT_EMPTY", "has no points")
            found.append(_finding("error" if points or name in required else "warning", code, f"{name} {message}.", [name], role))
            continue
        valid[name] = role, mobject
        box, area = bounds(mobject), safe if name in required else frame
        beyond = {"left": area.left - box.left, "right": box.right - area.right, "bottom": area.bottom - box.bottom, "top": box.top - area.top}
        beyond = {k: round(float(v), 2) for k, v in beyond.items() if v > 0.02}
        if beyond:
            where = ", ".join(f"{side} by {v}" for side, v in beyond.items())
            found.append(_finding("error", "LAYOUT_REQUIRED_OUT_OF_BOUNDS", f"{name} must be inside the region, but exceeds it: {where} units.",
                                 [name], role, beyond=beyond) if name in required else
                         _finding("warning", "LAYOUT_OUT_OF_FRAME", f"{name} is not completely visible: {where} units.", [name], role, beyond=beyond))
        limit = min_text or STYLE["min_text"]
        smallest = min((s * config.frame_height / frame.height for _, s in text_sizes(mobject)), default=None)
        if smallest is not None and smallest < limit - 0.1:
            found.append(_finding("error" if min_text else "warning", "LAYOUT_TEXT_TOO_SMALL", f"{name} has text of size {smallest:.1f}. "
                                 f"The minimum is {limit}.", [name], role, size=round(float(smallest), 1), minimum=limit))
        if role == "caption" and box.height > 0.2 * frame.height:
            found.append(_finding("warning", "LAYOUT_CAPTION_TOO_TALL", f"The caption uses {box.height / frame.height:.0%} of the height.", [name], role))
    names, allowed = [n for n in valid if valid[n][0] != "overlay"], {frozenset(p) for p in allow}
    codes = {frozenset(("label",)): "LAYOUT_LABEL_OVERLAP", frozenset(("visual",)): "LAYOUT_VISUAL_OVERLAP",
             frozenset(("label", "visual")): "LAYOUT_LABEL_COLLISION"}
    for i, first in enumerate(names):
        for second in names[i + 1:]:
            (role, a), (other, b) = valid[first], valid[second]
            if frozenset((first, second)) in allowed or a in b.get_family() or b in a.get_family():
                continue
            if collides(a, b):
                x, y = bounds(a), bounds(b)
                size = [round(float(min(getattr(x, h), getattr(y, h)) - max(getattr(x, l), getattr(y, l))), 2)
                        for l, h in (("left", "right"), ("bottom", "top"))]
                found.append(_finding("warning", codes.get(frozenset((role, other)), "LAYOUT_CAPTION_COLLISION"), f"{first} and {second} touch. "
                                     f"Their boxes share {size[0]} x {size[1]} units.", [first, second], role, overlap=size))
            elif "caption" in (role, other) and collides(a, b, extra=0.1):
                found.append(_finding("warning", "LAYOUT_CAPTION_CROWDED", f"{first} and {second} are less than 0.1 units apart.", [first, second], role))
    _report(scene, checkpoint, found, len(items), round((time.perf_counter() - began) * 1000, 1))
    return found


def _finding(severity, code, message, objects=(), role=None, **measured):
    return {"severity": severity, "code": code, "message": message, "objects": list(objects), "role": role, "measured": measured}


def _report(scene, checkpoint, found, objects=0, ms=0.0):
    """Print one line. The log of the render keeps it, and render.py reads it there."""
    print("[layout] " + json.dumps({"checkpoint": checkpoint, "time": round(float(scene.time), 2) if scene else None, "objects": objects,
                                    "ms": ms, "findings": found}), flush=True)


def _remember_size(mobject, size):
    mobject.nominal_text = (size, mobject.height)
    return mobject


def text_sizes(mobject):
    """Return (object, font size now) for the text in an object. Manim's own Text and MathTex count too."""
    result, queue = [], [mobject]
    while queue:
        current = queue.pop()
        nominal = getattr(current, "nominal_text", None)
        if nominal and nominal[1] > 0:
            result.append((current, nominal[0] * current.height / nominal[1]))
        elif isinstance(current, (Text, MarkupText, SingleStringMathTex)) and len(current.family_members_with_points()):
            result.append((current, current.font_size))
        else:
            queue += current.submobjects
    return result


def _outline(mobject, count=6):
    """The visible curves of an object as short straight pieces: an array of (start, end) points."""
    steps = np.linspace(0, 1, count)[:, None, None]
    parts = []
    for m in mobject.family_members_with_points():
        if isinstance(m, VMobject) and (m.get_fill_opacity() > 0.02 or (m.get_stroke_opacity() > 0.02 and m.get_stroke_width() > 0)):
            p = m.points[:len(m.points) // 4 * 4].reshape(-1, 4, 3)
            curve = (1 - steps) ** 3 * p[:, 0] + 3 * (1 - steps) ** 2 * steps * p[:, 1] + 3 * (1 - steps) * steps ** 2 * p[:, 2] + steps ** 3 * p[:, 3]
            parts.append(np.stack([curve[:-1], curve[1:]], axis=2).reshape(-1, 2, 3)[:, :, :2])
    return np.concatenate(parts) if parts else np.empty((0, 2, 2))


def _solid_boxes(mobject):
    """Return (box, is_text) for the texts and closed shapes of an object. Lines and curves have no area that can be occupied."""
    texts = [m for m, _ in text_sizes(mobject)]
    inside = {id(part) for m in texts for part in m.get_family()}
    result = [(bounds(m), True) for m in texts]
    for m in mobject.family_members_with_points():
        if id(m) not in inside and isinstance(m, VMobject) and np.allclose(m.points[0], m.points[-1], atol=1e-3):
            result.append((bounds(m), False))
    return result


def collides(a, b, extra=-0.03):
    """True if one object runs through a text or a closed shape of the other. An object completely inside a shape does not collide."""
    x, y = bounds(a), bounds(b)
    apart = -max(extra, 0)  # A straight line has a box without height, so an overlap of 0 is not sufficient to exclude it.
    if min(x.right, y.right) - max(x.left, y.left) < apart or min(x.top, y.top) - max(x.bottom, y.bottom) < apart:
        return False
    for first, second in ((a, b), (b, a)):
        pieces = _outline(second)
        for box, is_text in _solid_boxes(first) if len(pieces) else ():
            low, high = np.array([box.left - extra, box.bottom - extra]), np.array([box.right + extra, box.top + extra])
            if (low >= high).any():
                continue
            if not is_text and ((pieces > low) & (pieces < high)).all():
                continue
            # The part of each piece between two parallel sides, for x and y. The piece enters the box if both parts overlap.
            start, way = pieces[:, 0], pieces[:, 1] - pieces[:, 0]
            way = np.where(np.abs(way) < 1e-9, 1e-9, way)
            one, two = (low - start) / way, (high - start) / way
            enter, leave = np.minimum(one, two).max(axis=1), np.maximum(one, two).min(axis=1)
            if (np.maximum(enter, 0) < np.minimum(leave, 1)).any():
                return True
    return False
