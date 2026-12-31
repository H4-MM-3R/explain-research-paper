# A short plan for a mathematical paper

`raft/lesson.md` is a complete plan for a systems paper, with sources. This sketch shows how the same planning fits a proof. It is written from general knowledge, not from the paper. Before you use it, check every claim against the paper and add the sources.

## A mathematical result: random projection (Johnson and Lindenstrauss, 1984)

- **Central question:** How can points from a space with thousands of dimensions keep their distances in a much smaller space, if the directions are chosen at random?
- **On the screen:** the paper, and its result as a lemma, not as a system or an experiment.
- **Contribution and terms:** the lemma is the contribution. Essential terms: random projection, distortion, the Johnson-Lindenstrauss lemma. Projection and distance are background.
- **Formal core:** the statement of the lemma with its assumptions: any n points, allowed distortion ε, a number of dimensions that grows with log(n)/ε². The scene shows what n, ε and the dimension are in the picture before it shows the statement.
- **Viewer:** knows distance and projection to a line. Needs an explanation of concentration: averages of many random numbers hardly vary.
- **Concepts:** `distance` → `projection` → `one-direction-fails` → `average` → `concentration` → `all-pairs`
- **Running example:** the same six points, and one pair of them with a marked distance.
- **Form:** geometry first, then a distribution that becomes narrow. The proof is the story.
- **Vocabulary:** point, marked pair (line between two points), random direction (arrow), estimate of the distance (position on a scale), allowed error (band on the scale).
- **Simple idea that fails:** project on one random direction. Turn the direction: the marked distance changes between almost 0 and its full length.
- **Mechanism:** use many directions and average the squares. The estimates on the scale move together, into the band. The formula grows with the picture: one term for each direction.
- **Change one input:** add points. The number of pairs grows quickly, but the necessary number of directions grows only with its logarithm.
- **Evidence:** a proof, not a measurement. Show the step that carries it: the probability of a bad estimate for one pair is so small that all pairs together are still safe.
- **Limits:** keeps distances approximately, not coordinates. For few points or few dimensions it saves nothing.
- **Boundary example:** the scale with the band stays, while one estimate becomes a hundred.
