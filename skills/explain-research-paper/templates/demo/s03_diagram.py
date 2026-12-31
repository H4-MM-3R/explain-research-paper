from common import *


class Scene03(Explainer):
    """A value takes two ways through a function and meets itself again."""

    def construct(self):
        start, inner, end = [place(make_node(s, c, width=1.5, height=0.8), r) for s, c, r in zip(
            ("x", "f(x)", "x + f(x)"), (INPUT, WEIGHT, RESULT), main_region(self).columns(1, 1, 1))]
        path = [connect(start, inner), connect(inner, end)]
        height = start.get_y() + 1.6
        around = connect(start, end, [start.get_x(), height, 0], [end.get_x(), height, 0], color=INPUT)
        self.say("The input goes through the function.", FadeIn(start), LaggedStart(Create(path[0]), FadeIn(inner), lag_ratio=0.6))
        self.say("A copy goes around it, and both are added.", Create(around), Create(path[1]), FadeIn(end))
        name = attach(make_label("residual connection", color=INPUT), around[0], UP, avoid=[start, inner, end])
        self.play(FadeIn(name))
        check_layout(self, "residual", visual={"start": start, "function": inner, "end": end, "bypass": around}, labels={"name": name},
                     required=["start", "function", "end", "name"])
        dot = Dot(start.get_center(), color=INPUT)
        self.play(MoveAlongPath(dot, around[0]), run_time=1.2)
        self.play(FadeOut(dot, target_position=end), run_time=0.4)
        self.hold()
