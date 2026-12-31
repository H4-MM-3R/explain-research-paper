# Short plans for other subjects

`raft/lesson.md` is a complete plan for a systems paper, with sources. The first sketch shows how the same planning fits a proof. The second one shows how unfamiliar terms get their meaning from one execution. Both are written from general knowledge, not from the paper. Before you use it, check every claim against the paper and add the sources.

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

## Unfamiliar terms in one execution: voting for replicated data (Gifford, 1979)

A list of the words replication, quorum, consistency and failure recovery explains nothing. One execution with three servers A, B and C gives each word a meaning, and each one is needed by the next.

| Beat | What happens on the screen | Term | Short definition | What the viewer needs |
| --- | --- | --- | --- | --- |
| 1 | Only A has x = 1. A stops, and nobody can read x | - | the need | a server can stop |
| 2 | A, B and C each have x = 1. A stops, B answers | replication (demonstrated) | the same data on several servers | beat 1 |
| 3 | A write x = 2 reaches only A. A read asks C and gets 1 | consistency (demonstrated) | here: a read returns the newest complete write | copies can differ |
| 4 | Each value gets a version number. The write waits for A and B. A read asks B and C, and takes the higher version: 2 | quorum (demonstrated) | a group that is large enough for a read or a write | versions, beat 3 |
| 5 | All pairs of groups are drawn: a group of 2 and a group of 2 always share a server | rule R + W > N | read group + write group is more than all servers | the example 2 + 2 > 3 |
| 6 | B stops. A and C still form a quorum, and C gets the newest value from A | failure recovery (demonstrated) | a server returns to the current state | quorum |
| 7 | A stops too. One server is no quorum, and the write waits | the cost | no progress without a quorum | rule of beat 5 |

- **Depth:** quorum is core, so it gets the picture, the versions, the rule and the failure. Replication and recovery are supporting. Network protocols are out of scope.
- **Order:** the rule R + W > N comes after the viewer has seen two groups that share a server. Each letter then has a number in the picture: 2, 2 and 3.
- **Weak:** "Quorum intersection guarantees strong consistency." **Better:** "Two groups of two always share one of three servers. So a read always finds the newest version."
- **Check in the paper:** its own terms, the exact conditions of the rule, and what happens with simultaneous writes. The sketch leaves the last point out.
