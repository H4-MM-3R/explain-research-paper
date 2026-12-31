from common import *


class Scene01(Explainer):
    """The mean becomes a weighted mean: the equation changes in place."""

    def construct(self):
        area = main_region(self)
        mean = make_equation("m", "=", r"\tfrac{1}{3}", "x_1", "+", r"\tfrac{1}{3}", "x_2", "+", r"\tfrac{1}{3}", "x_3", size=56,
                        colors={0: RESULT, 2: WEIGHT, 3: INPUT, 5: WEIGHT, 6: INPUT, 8: WEIGHT, 9: INPUT})
        weighted = make_equation("m", "=", "w_1", "x_1", "+", "w_2", "x_2", "+", "w_3", "x_3", size=56,
                            colors={0: RESULT, 2: WEIGHT, 3: INPUT, 5: WEIGHT, 6: INPUT, 8: WEIGHT, 9: INPUT})
        for formula in (mean, weighted):
            fit(formula, area)
        self.say("A mean gives every value the same weight.", Write(mean))
        self.say("Let each value have its own weight.", *[Transform(mean[i], weighted[i]) for i in range(len(mean))])
        rule = make_equation("w_1", "+", "w_2", "+", "w_3", "=", "1", colors={0: WEIGHT, 2: WEIGHT, 4: WEIGHT})
        attach(rule, mean, DOWN, gap=0.7)
        self.play(*[TransformFromCopy(mean[a], rule[b]) for a, b in ((2, 0), (5, 2), (8, 4))], FadeIn(rule[1], rule[3], rule[5:]))
        check_layout(self, "weighted_mean", visual={"formula": mean}, labels={"rule": rule}, required=["formula", "rule"])
        self.hold()
