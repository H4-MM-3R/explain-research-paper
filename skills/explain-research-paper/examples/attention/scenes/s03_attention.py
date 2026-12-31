from common import *


class Scene03(Explainer):
    """The question becomes shares, and the shares turn the arrow."""

    def construct(self):
        start = question_and_labels()
        sentence, asked, labels, offers, bat = (start[n] for n in ("words", "query", "keys", "values", "meaning"))
        sentence[ASKING][0].set_stroke(MEANING, 3)
        self.add(sentence, start["plane"], bat, offers, asked, labels)

        parts = {"q": ASK, "k_i": LABEL, "v_i": OFFER}
        steps = [("q", r"\cdot", "k_i"), (r"\mathrm{softmax}(", "q", r"\cdot", "k_i", ")"),
                 (r"\mathrm{softmax}(", "q", r"\cdot", "k_i", r"/\sqrt{d_k}", ")"),
                 (r"\textstyle\sum_i", r"\mathrm{softmax}(", "q", r"\cdot", "k_i", r"/\sqrt{d_k}", ")", "v_i")]
        formulas = [make_equation(*s, size=38, colors={i: parts[p] for i, p in enumerate(s) if p in parts}).move_to([KEY_X - 2.5, 3.1, 0], LEFT)
                    for s in steps]

        # The question meets each label.
        scores = VGroup(*[Number(s, "{:.0f}", size=36, color=ASK).move_to([SCORE_X, y, 0]) for s, y in zip(SCORES, ROWS)])
        self.say("Does the question match the label?", FadeIn(formulas[0]))
        for i, y in enumerate(ROWS):
            moving = asked[0].copy()
            self.play(moving.animate.move_to([KEY_X, y + 0.46, 0]), run_time=0.6)
            pairs = make_equation("+".join(rf"{a}\cdot{b}" for a, b in zip(Q[ASKING], K[i])), size=28).move_to([SCORE_X + 1.1, y, 0])
            self.play(FadeIn(pairs), run_time=0.3)
            self.wait(0.9 if i == 2 else 0.4)
            self.play(FadeOut(moving), FadeOut(pairs, target_position=scores[i]), FadeIn(scores[i]), run_time=0.6)

        self.say("A good match gives a large number.", Indicate(VGroup(sentence[2][1], scores[2]), color=SHARE))

        # Scores become shares. The divisor goes from 1 to the square root of d_k.
        divisor = ValueTracker(1)
        bars = VGroup(*[Rectangle(width=1, height=0.34, stroke_width=0, fill_color=SHARE, fill_opacity=0.9).move_to([BAR_X, y, 0], LEFT)
                        for y in ROWS])
        shares = VGroup(*[Number(0, size=26, color=SHARE) for _ in ROWS])

        def fill(group):
            for bar, share, weight in zip(*group, softmax(SCORES / divisor.get_value())):
                bar.stretch_to_fit_width(max(0.02, BAR_WIDTH * weight), about_edge=LEFT)
                share.set_value(weight).next_to(bar, RIGHT, buff=0.12)

        chart = follow(VGroup(bars, shares), fill, divisor)
        self.say("Scores are not shares yet. Softmax makes shares that add up to 1.", TransformMatchingTex(formulas[0], formulas[1]),
                 *[GrowFromEdge(b, LEFT) for b in bars], FadeIn(shares), run_time=1.5)
        self.add(chart)  # Only an object in the scene can follow.
        self.say("Nearly everything goes to one word. Smaller scores leave room for the others.", TransformMatchingTex(formulas[1], formulas[2]))
        for score in scores:
            follow(score, lambda m, s=score.get_value(): m.set_value(s / divisor.get_value()), divisor)
        self.play(divisor.animate.set_value(np.sqrt(D_K)), run_time=2.5)
        release(chart, scores)
        assert np.allclose([s.get_value() for s in shares], WEIGHTS), "the picture must show the calculated shares"
        check_layout(self, "shares", visual={"words": sentence, "keys": [*labels], "scores": scores, "bars": bars}, labels={"shares": [*shares], "formula": formulas[2]},
                     required=["words", "keys", "shares", "formula"])

        # The shares scale the arrows, and the arrows join.
        def chain(offered):
            ends = np.vstack([[0, 0], np.cumsum(WEIGHTS[:, None] * offered, axis=0)])
            return VGroup(*[arrow(ends[i + 1], start=ends[i]) for i in range(3)])

        before = bat.copy().set_opacity(0.3)
        joined = chain(V)
        self.add(before, bat)
        self.say("Each word gives its arrow in this share.", TransformMatchingTex(formulas[2], formulas[3]), *dim(offers),
                 *[TransformFromCopy(offers[i][0], joined[i]) for i in range(3)], run_time=2)
        self.play(Transform(bat, meaning(OUTPUT)), run_time=1.5)
        self.say("Now “bat” is an animal.", Indicate(start["plane"][1][0], color=MEANING))

        # Another value, the same match.
        broke = make_node("broke", width=1.1).move_to(sentence[2])
        other = VGroup(a := arrow(V_BROKE), make_text("broke", 18, OFFER).next_to(a.get_end(), RIGHT, buff=0.3).set_opacity(0.6))
        a.set_opacity(0.2)
        changed = chain(np.array([V[0], V[1], V_BROKE]))
        self.say("Same question, same shares. Only this arrow changes.", ReplacementTransform(sentence[2], broke), ReplacementTransform(offers[2], other),
                 ReplacementTransform(joined, changed), Transform(bat, meaning(OUTPUT_BROKE)), run_time=2.5)
        check_layout(self, "other_value", visual={"plane": start["plane"], "meaning": bat, "bars": bars, "word": broke},
                     labels={"shares": [*shares], "formula": formulas[3]}, allow=[("plane", "meaning")], required=["meaning", "formula"])
        self.say("The match decides how much. The arrow decides what.")
        self.hand_over()
