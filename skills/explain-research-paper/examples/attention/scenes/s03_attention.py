from common import *


class Scene03(Explainer):
    """The match of query and keys becomes attention weights, and the weights turn the arrow. Then the operation gets its name and formula."""

    def construct(self):
        start = question_and_labels()
        sentence, asked, labels, offers, bat = (start[n] for n in ("words", "query", "keys", "values", "meaning"))
        sentence[ASKING][0].set_stroke(MEANING, 3)
        self.add(sentence, start["plane"], bat, offers, asked, labels, start["names"])

        parts = {"q": ASK, "k_i": LABEL, "v_i": OFFER}
        steps = [("q", r"\cdot", "k_i"), (r"\mathrm{softmax}(", "q", r"\cdot", "k_i", ")"),
                 (r"\mathrm{softmax}(", "q", r"\cdot", "k_i", r"/\sqrt{d_k}", ")"),
                 (r"\textstyle\sum_i", r"\mathrm{softmax}(", "q", r"\cdot", "k_i", r"/\sqrt{d_k}", ")", "v_i")]
        formulas = [make_equation(*s, size=38, colors={i: parts[p] for i, p in enumerate(s) if p in parts}).move_to([KEY_X - 2.5, 3.1, 0], LEFT)
                    for s in steps]

        # The query meets each key.
        scores = VGroup(*[Number(s, "{:.0f}", size=36, color=ASK).move_to([SCORE_X, y, 0]) for s, y in zip(SCORES, ROWS)])
        self.say("How well does the query match each key? The dot product gives a score.", FadeIn(formulas[0]))
        for i, y in enumerate(ROWS):
            moving = asked[0].copy()
            self.play(moving.animate.move_to([KEY_X, y + 0.46, 0]), run_time=0.6)
            pairs = make_equation("+".join(rf"{a}\cdot{b}" for a, b in zip(Q[ASKING], K[i])), size=28).move_to([SCORE_X + 1.1, y, 0])
            self.play(FadeIn(pairs), run_time=0.3)
            self.wait(0.9 if i == 2 else 0.4)
            self.play(FadeOut(moving), FadeOut(pairs, target_position=scores[i]), FadeIn(scores[i]), run_time=0.6)

        self.say("A good match gives a high score.", Indicate(VGroup(sentence[2][1], scores[2]), color=SHARE))

        # Scores become attention weights. The divisor goes from 1 to the square root of d_k.
        divisor = ValueTracker(1)
        bars = VGroup(*[Rectangle(width=1, height=0.34, stroke_width=0, fill_color=SHARE, fill_opacity=0.9).move_to([BAR_X, y, 0], LEFT)
                        for y in ROWS])
        shares = VGroup(*[Number(0, size=26, color=SHARE) for _ in ROWS])

        def fill(group):
            for bar, share, weight in zip(*group, softmax(SCORES / divisor.get_value())):
                bar.stretch_to_fit_width(max(0.02, BAR_WIDTH * weight), about_edge=LEFT)
                share.set_value(weight).next_to(bar, RIGHT, buff=0.12)

        title = make_label("attention weights", [BAR_X, 1.7, 0], 20, SHARE, side=LEFT)
        chart = follow(VGroup(bars, shares), fill, divisor)
        self.say("Softmax turns the scores into attention weights, which add up to 1.", TransformMatchingTex(formulas[0], formulas[1]),
                 *[GrowFromEdge(b, LEFT) for b in bars], FadeIn(shares, title), run_time=1.5)
        self.add(chart)  # Only an object in the scene can follow.
        self.say("With high scores, one word gets nearly everything. The authors suspect that softmax then has very small gradients.")
        self.say(f"So the scores are scaled by the root of d<sub>k</sub>, the length of a key: √{D_K} = {np.sqrt(D_K):.0f}.", TransformMatchingTex(formulas[1], formulas[2]))
        for score in scores:
            follow(score, lambda m, s=score.get_value(): m.set_value(s / divisor.get_value()), divisor)
        self.play(divisor.animate.set_value(np.sqrt(D_K)), run_time=2.5)
        release(chart, scores)
        assert np.allclose([s.get_value() for s in shares], WEIGHTS), "the picture must show the calculated weights"
        check_layout(self, "weights", visual={"words": sentence, "keys": [*labels], "scores": scores, "bars": bars}, labels={"weights": [*shares], "title": title, "formula": formulas[2]},
                     required=["words", "keys", "weights", "title", "formula"])

        # The weights scale the arrows, and the arrows join.
        def chain(offered):
            ends = np.vstack([[0, 0], np.cumsum(WEIGHTS[:, None] * offered, axis=0)])
            return VGroup(*[arrow(ends[i + 1], start=ends[i]) for i in range(3)])

        before = bat.copy().set_opacity(0.3)
        joined = chain(V)
        self.add(before, bat)
        self.say("The weighted sum of the values is the output.", TransformMatchingTex(formulas[2], formulas[3]), *dim(offers),
                 *[TransformFromCopy(offers[i][0], joined[i]) for i in range(3)], run_time=2)
        self.play(Transform(bat, meaning(OUTPUT)), run_time=1.5)
        result = make_text(f"output ({OUTPUT[0]:.2f}, {OUTPUT[1]:.2f})", 20, MEANING).next_to(at(OUTPUT), UP, buff=0.15)
        self.say("The output of “bat” points to “animal”. It now contains the context from “flew”.", FadeIn(result), Indicate(start["plane"][1][0], color=MEANING))

        # The name, and what each part of it means in the formula.
        name = VGroup(*[make_label(w, [0, 0, 0], 28, weight=BOLD) for w in ("Scaled", "Dot-Product", "Attention")]).arrange(RIGHT, buff=0.16, aligned_edge=DOWN)
        name.move_to([-6.5, -1.95, 0], LEFT)
        self.say("This is Scaled Dot-Product Attention.", Write(name), run_time=1.2)
        line = formulas[3]
        for word, part, color in ((name[1], line[2:5], ASK), (name[0], line[5], MEANING), (name[2], VGroup(line[0], line[1], line[6], line[7]), SHARE)):
            self.play(Indicate(word, color=color, scale_factor=1.08), Indicate(part, color=color, scale_factor=1.05 if word is name[2] else 1.25), run_time=1.3)
        check_layout(self, "name", visual={"words": sentence, "keys": [*labels], "plane": start["plane"], "output": bat},
                     labels={"name": name, "formula": line, "result": result, "title": title, "names": [*start["names"]]}, allow=[("plane", "output")],
                     required=["name", "formula", "result"])
        self.play(FadeOut(result), run_time=0.3)

        # Another value, the same match.
        broke = make_node("broke", width=1.1).move_to(sentence[2])
        other = VGroup(a := arrow(V_BROKE), make_text("broke", 18, OFFER).next_to(a.get_end(), RIGHT, buff=0.3).set_opacity(0.6))
        a.set_opacity(0.2)
        changed = chain(np.array([V[0], V[1], V_BROKE]))
        self.say("Same query, same attention weights. Only one value changes.", ReplacementTransform(sentence[2], broke), ReplacementTransform(offers[2], other),
                 ReplacementTransform(joined, changed), Transform(bat, meaning(OUTPUT_BROKE)), run_time=2.5)
        check_layout(self, "other_value", visual={"plane": start["plane"], "meaning": bat, "bars": bars, "word": broke},
                     labels={"weights": [*shares], "formula": formulas[3], "name": name}, allow=[("plane", "meaning")], required=["meaning", "formula"])
        self.say("The weights decide how much. The values decide what.")

        # The official formula, its sizes, and its place in the paper.
        whole = make_equation(r"\mathrm{Attention}(", "Q", ",", "K", ",", "V", ")", "=", r"\mathrm{softmax}\Big(", "{Q", r"K^T", r"\over", r"\sqrt{d_k}}", r"\Big)", "V", size=34)
        for index, color in ((1, ASK), (3, LABEL), (5, OFFER), (9, ASK), (10, LABEL), (14, OFFER)):
            whole[index].set_color(color)
        whole.move_to([3.5, 2.3, 0])
        source = make_text("Equation 1 of the paper", 18, STYLE["muted"]).next_to(whole, DOWN, buff=0.15)
        self.say("For all words at once: each row of Q, K and V belongs to one word.", FadeOut(start["plane"], before, bat, changed, offers[0], offers[1], other, start["names"][1]),
                 ReplacementTransform(broke, words()[2]), FadeTransform(line.copy(), whole), run_time=1.8)
        self.play(FadeIn(source), run_time=0.5)
        cells_of = [("", "this example", "the paper"), ("length of q and k: d<sub>k</sub>", str(D_K), str(PAPER_D_K)), ("length of v: d<sub>v</sub>", str(D_V), str(PAPER_D_V))]
        table = VGroup(*[make_text(string, 20, STYLE["muted"] if y > 0.5 else STYLE["text"]).move_to([x, y, 0], LEFT if x == 0.7 else ORIGIN)
                         for row, y in zip(cells_of, (0.85, 0.3, -0.25)) for string, x in zip(row, (0.7, 4.3, 6.0)) if string])
        self.say("Our example is small. In the paper, the vectors are longer, but the operation is the same.", FadeIn(table), run_time=1)
        check_layout(self, "formula", visual={"words": sentence[:2], "keys": [*labels], "bars": bars}, labels={"formula": whole, "source": source, "table": [*table], "weights": [*shares],
                     "name": name}, required=["formula", "source", "table", "name"])
        nodes = VGroup(make_node("Scaled Dot-Product Attention", OFFER), make_node("Multi-Head Attention (8 ×)"), make_node("Transformer", MEANING)).arrange(RIGHT, buff=0.6)
        nodes.move_to([0, -1.95, 0])
        links = VGroup(*[connect(a, b) for a, b in zip(nodes, nodes[1:])])
        self.say("The Transformer builds on this operation, without recurrence or convolution.", FadeOut(start["names"][0]), FadeTransform(name, nodes[0]), run_time=1)
        for link, node in zip(links, nodes[1:]):
            self.play(Create(link), FadeIn(node), run_time=0.8)
        check_layout(self, "place_in_the_paper", visual={"nodes": [*nodes], "bars": bars, "words": sentence[:2]}, labels={"table": [*table]}, required=["nodes"])
        self.say("The paper did not invent attention. It added the scaling, and built a whole model on attention.")
        self.hand_over()
