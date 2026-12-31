"""Look of the lesson, and the pictures in which two scenes meet."""
from visual import *

from example import *

ASK, LABEL, OFFER, SHARE, MEANING = "#5aa9ff", "#ffa552", "#5fd39a", STYLE["highlight"], "#ffffff"
ROWS = [1.15, 0.2, -0.75]
WORD_X, KEY_X, SCORE_X, BAR_X, BAR_WIDTH = -6.0, -4.0, -2.45, -1.9, 1.7
ORIGIN_POINT, UNIT = np.array([1.75, -1.75, 0]), 1.05


def at(point):
    """A meaning, as a position in the plane."""
    return ORIGIN_POINT + UNIT * np.array([point[0], point[1], 0])


def arrow(point, color=OFFER, start=(0, 0), width=5):
    line = Line(at(start), at(point), color=color, stroke_width=width)
    return line.add_tip(tip_length=min(0.2, line.get_length() / 2), tip_width=0.16)


def cells(numbers, color):
    return Grid(numbers, color, cell=(0.45, 0.45), form="{:.0f}", size=20, largest=3)


def words():
    return VGroup(*[make_node(w, width=1.1).move_to([WORD_X, y, 0]) for w, y in zip(WORDS, ROWS)])


def plane():
    axes = VGroup(*[Arrow(at((0, 0)), at(end), buff=0, stroke_width=2, color=STYLE["muted"], max_tip_length_to_length_ratio=0.04)
                    for end in ((4.7, 0), (0, 4.4))])
    names = VGroup(make_text("animal", 20, STYLE["muted"]).next_to(axes[0].get_end(), DOWN, buff=0.12).align_to(axes[0], RIGHT),
                   make_text("sport", 20, STYLE["muted"]).next_to(axes[1].get_end(), LEFT, buff=0.12))
    return VGroup(axes, names)


def values():
    """One arrow with its name for each word."""
    arrows = [arrow(v) for v in V]
    names = [make_text(w, 18, OFFER) for w in WORDS]
    names[0].next_to(arrows[0].get_end(), UP, buff=0.1)
    names[1].next_to(arrows[1].get_end(), UR, buff=0.05)
    names[2].next_to(at(V[2] / 2), DOWN, buff=0.12)
    return VGroup(*[VGroup(a, n) for a, n in zip(arrows, names)])


def dim(offers):
    """Keep the offered arrows in the background, with readable names."""
    return [a for offer in offers for a in (offer[0].animate.set_opacity(0.2), offer[1].animate.set_opacity(0.6))]


def meaning(point=V[ASKING]):
    return arrow(point, MEANING, width=8)


def query():
    return VGroup(cells(Q[ASKING], ASK).move_to([KEY_X, 2.15, 0]), make_label("query q", [WORD_X, 2.15, 0], 20, ASK))


def keys():
    return VGroup(*[cells(k, LABEL).move_to([KEY_X, y, 0]) for k, y in zip(K, ROWS)])


def names():
    """The official names of the vectors, each beside its picture. The name of the query is part of query()."""
    return VGroup(make_label("keys k", [KEY_X, -1.35, 0], 20, LABEL), make_label("values v", [5.3, -0.6, 0], 20, OFFER))


def question_and_labels():
    """The end of scene 02 and the start of scene 03."""
    return {"words": words(), "plane": plane(), "values": values(), "meaning": meaning(), "query": query(), "keys": keys(), "names": names()}
