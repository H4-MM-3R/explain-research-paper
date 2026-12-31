# Short plans for other kinds of papers

These sketches show how the same planning fits other subjects. They are written from general knowledge, not from the papers. Before you use one, check every claim against its paper and add the sources.

## A distributed system: Raft ("In Search of an Understandable Consensus Algorithm", Ongaro and Ousterhout, 2014)

- **Central question:** How can several computers agree on one list of commands, although any of them can stop at any time?
- **Viewer:** knows servers and messages. Needs an explanation of majority, term and log.
- **Concepts:** `copies` → `disagreement` → `majority` → `leader` → `term` → `log-replication` → `commit`
- **Running example:** five servers that store one value, x. The same five servers, in the same places, receive the commands x=1, x=2, x=3 in all scenes.
- **Form:** a timeline of states and messages. No vectors. Each server is a row, its log grows to the right, and messages move between the rows.
- **Vocabulary:** server (row), log entry (box with its term as a number and a color), message (moving dot), leader (marked row), stopped server (gray row), commit line (vertical line through the logs).
- **Simple idea that fails:** each server accepts commands from everyone. Two commands cross, and two servers have different lists. The viewer sees the first different box.
- **Mechanism:** one leader decides the order. It stops, and nobody decides. The others elect a new one, and only a majority can do that. Two majorities of five always share one server: show this by overlapping both groups.
- **Change one input:** three of five servers stop. Nothing is committed any more. The system waits instead of giving a wrong answer.
- **Evidence:** the user study on understandability and the measured election times. Say what was measured, and that it does not show higher speed than other algorithms.
- **Limits:** needs a majority, and all commands go through one leader. Servers that lie are not covered.
- **Boundary example:** scene 2 ends with five rows, one gray leader and logs of different length. Scene 3 starts with this picture and asks who may lead now.

## A mathematical result: random projection (Johnson and Lindenstrauss, 1984)

- **Central question:** How can points from a space with thousands of dimensions keep their distances in a much smaller space, if the directions are chosen at random?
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
