from common import *

MATRIX = np.array([[2, 0, 1], [1, 3, 0]])
VECTOR = np.array([1, 2, 3])


class Scene02(Explainer):
    """One row of a matrix times a vector gives one number."""

    def construct(self):
        left, middle, right = main_region(self).columns(3, 1, 1)
        matrix = Grid(MATRIX, WEIGHT, cell=(1.1, 0.9), form="{:.0f}", size=30, row_labels=["row 1", "row 2"])
        vector = Grid(VECTOR.reshape(3, 1), INPUT, cell=(1.1, 0.9), form="{:.0f}", size=30)
        result = Grid((MATRIX @ VECTOR).reshape(2, 1), RESULT, cell=(1.1, 0.9), form="{:.0f}", size=30)
        for grid, region in ((matrix, left), (vector, middle), (result, right)):
            place(grid, region)
        names = {"weights": attach(make_label("weights", color=WEIGHT), matrix.cells), "input": attach(make_label("input", color=INPUT), vector),
                 "output": attach(make_label("output", color=RESULT), result)}
        self.say("Each row of weights makes one output number.", FadeIn(matrix, vector, *names.values()))
        frame = None
        for i in range(2):
            new = SurroundingRectangle(matrix.row(i), color=STYLE["highlight"], buff=0.05)
            self.play(Create(new) if frame is None else ReplacementTransform(frame, new), run_time=0.6)
            frame = new
            pairs = VGroup(*[VGroup(matrix.cell(i, j)[1], vector.cell(j, 0)[1]) for j in range(3)]).copy()
            self.play(FadeOut(pairs, target_position=result.cell(i, 0)), FadeIn(result.cell(i, 0), rate_func=rush_into), run_time=0.9)
        check_layout(self, "product_complete", visual={"matrix": matrix, "vector": vector, "result": result}, labels=names,
                     overlay={"row_frame": frame}, required=["matrix", "vector", "result"])
        self.play(Indicate(result.cell(1, 0), color=RESULT), run_time=0.8)
        self.hold()
