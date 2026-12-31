from common import *


class Scene02(Explainer):
    """An equal mixture fails, so the word needs attention."""

    def construct(self):
        end = question_and_labels()
        sentence, bat, offers = end["words"], end["meaning"], end["values"]
        self.add(sentence, end["plane"], bat)
        sentence[ASKING][0].set_stroke(MEANING, 3)
        self.say("Is this “bat” an animal, or for sport?", Indicate(sentence[ASKING][1], color=SHARE))
        self.say("Every word offers a vector, its value v. (Invented numbers.)",
                 LaggedStart(*[FadeIn(a, target_position=w, scale=0.3) for w, a in zip(sentence, offers)], lag_ratio=0.5),
                 FadeIn(end["names"][1]), run_time=2)

        thirds = VGroup(*[make_text("1/3", 22, SHARE).move_to([BAR_X, y, 0]) for y in ROWS])
        steps = np.vstack([[0, 0], np.cumsum(V / 3, axis=0)])
        chain = VGroup(*[arrow(steps[i + 1], start=steps[i]) for i in range(3)])
        before = bat.copy().set_opacity(0.3)
        self.add(before, bat)
        self.say("Give each value the same weight.", FadeIn(thirds), *dim(offers),
                 *[TransformFromCopy(offers[i][0], chain[i]) for i in range(3)], run_time=1.6)
        self.play(Transform(bat, meaning(MEAN)), run_time=1.2)
        check_layout(self, "equal_mixture", visual={"words": sentence, "weights": thirds, "meaning": bat}, required=["words", "meaning"])

        marks = VGroup(*[make_text("?", 26, SHARE).move_to(t) for t in thirds])
        self.say("Better, but still between both. “flew” should count more. Who decides the weights?", FadeOut(chain), ReplacementTransform(thirds, marks),
                 Indicate(sentence[2][1], color=SHARE), run_time=1.4)
        self.play(Transform(bat, meaning()), FadeOut(before), offers.animate.set_opacity(1), run_time=0.8)
        self.say("“bat” sends a query q: what does it look for? Every word has a key k, to be found.", FadeOut(marks), FadeIn(end["query"], target_position=sentence[ASKING], scale=0.3), run_time=1.2)
        self.play(LaggedStart(*[FadeIn(k, target_position=w, scale=0.3) for w, k in zip(sentence, end["keys"])], lag_ratio=0.3), FadeIn(end["names"][0]), run_time=1.5)
        name = make_text("Attention", 32, weight=BOLD).move_to([-4.6, 3.1, 0])
        self.say("This is attention: compare the query with all keys, and weight the values by the match.", Write(name), run_time=1)
        check_layout(self, "question_and_labels", visual={"words": sentence, "query": end["query"], "keys": [*end["keys"]], "plane": end["plane"]},
                     labels={"name": name, "names": [*end["names"]]}, required=["words", "query", "keys", "name"])
        self.say("Earlier models used it too, mostly together with a recurrent network.")
        self.play(FadeOut(name), run_time=0.4)
        self.hand_over()
