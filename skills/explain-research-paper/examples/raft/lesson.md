# Lesson: Raft

A plan for a systems paper, without scene code. It has the same parts as the plan of a neural network, but its formal core is a set of rules, and its picture is an execution.

## Source
- Paper: "In Search of an Understandable Consensus Algorithm (Extended Version)", Diego Ongaro and John Ousterhout, 2014
- URL: https://raft.github.io/raft.pdf
- On screen: "In Search of an Understandable Consensus Algorithm", Ongaro and Ousterhout, 2014, scene 01
- In scope: leader election, log replication, the election restriction, results. Out of scope: membership changes and log compaction, because the central question does not need them.

## Research problem
- Problem: several servers must keep the same log of commands, although some of them can fail. Source: p. 2, Section 2
- Before: Paxos. It is proven, efficient in the normal case, and the base of most implementations. Source: p. 2, Section 3
- Limit: Paxos is "exceptionally difficult to understand", and practical systems need large changes to it. Source: p. 1 and 2, Sections 1 and 3
- Proposal: Raft, a consensus algorithm designed for understandability, with separate parts for leader election, log replication and safety. Source: p. 1, Section 1

## Contributions
- `C1` (new) Raft. Problem: consensus that people can understand and build. Before: Paxos, and Viewstamped Replication, which is similar in many ways. Proposes: one algorithm divided into leader election, log replication and safety, with a strong leader: log entries flow only from the leader to the others. Source: p. 1, Section 1. Evidence: user study, p. 1 and Section 9.1. Scenes: 01, 03, 04
- `C2` (new) Randomized election timeout. Problem: several candidates divide the votes, and nobody wins. Before: heartbeats, which every consensus algorithm already needs. Proposes: each server waits for a random time before it becomes a candidate. Source: p. 6, Section 5.2. Evidence: p. 15, Figure 16. Scenes: 02, 04
- `C3` (adopted) Majority. Problem: two groups must not decide differently. Before: known from earlier consensus algorithms. Proposes: nothing new, Raft uses it for votes and for commitment. Source: p. 2, Section 2; p. 6, Section 5.2. Evidence: none. Scenes: 02, 03

## Viewer
- Knows: servers, messages, that computers can stop.
- Needs an explanation of: replicated log, majority, term, commitment.

## Central question
How can five servers agree on one list of commands, although any of them can stop at any time?

Short answer at the end: The servers elect one leader for each term with a majority of votes. The leader replicates its log, and an entry is committed when a majority stores it. Any two majorities share a server, so a new leader has every committed entry.

## Concepts
1. `log`: every server stores the same commands in the same order. Needs: nothing.
2. `majority`: more than half, so two majorities always share a server. Needs: `log`.
3. `term`: a number for each period with at most one leader. Needs: `majority`.
4. `election`: a candidate becomes leader with the votes of a majority. Needs: `term`.
5. `replication`: the leader copies its entries to the others. Needs: `election`.
6. `commitment`: an entry on a majority is safe. Needs: `replication`, `majority`.
7. `restriction`: only a server with an up-to-date log can win. Needs: `election`, `commitment`.

## Terms
| Term | Role | Meaning | Notation | Source | Picture | Scene |
| --- | --- | --- | --- | --- | --- | --- |
| Consensus | essential | servers agree and survive failures of some members | - | p. 1, Section 1 | equal `rows` | 01 |
| Replicated log | essential | the same commands in the same order on each server | - | p. 2, Section 2 | `rows` | 01 |
| Raft | essential | the consensus algorithm of the paper | - | p. 1, Section 1 | `rows` with `leader` | 01 |
| Paxos | background | the established algorithm before | - | p. 2, Section 3 | - | 01 |
| Term | essential | numbered period with at most one leader | T | p. 5, Section 5.1 | number at the `clock` | 02 |
| Leader election | essential | choice of a leader by votes of a majority | RequestVote | p. 6, Section 5.2 | `votes` | 02 |
| Election timeout | essential | time without a message after which a server starts an election | 150–300 ms | p. 6, Section 5.2 | `clock` | 02 |
| Candidate | supporting | server that asks for votes | - | p. 6, Section 5.2 | marked row | 02 |
| Heartbeat | supporting | empty message of the leader that prevents elections | AppendEntries | p. 6, Section 5.2 | moving dot | 02 |
| Log replication | essential | the leader sends its entries to the others | AppendEntries | p. 6, Section 5.3 | boxes that move | 03 |
| Committed | essential | stored on a majority, and safe to apply | commitIndex | p. 7, Section 5.3 | `line` | 03 |
| Election restriction | essential | a voter refuses a candidate whose log is less up-to-date | - | p. 8, Section 5.4.1 | crossed vote | 03 |

## Running example
Five servers, S1 to S5, receive x=1, x=2, x=3. The same five rows stay in the same places in all scenes. The commands, the times of the clocks and the crash are invented. The paper also measures with five servers.

## Formal core
- Rule for votes: a candidate wins if it receives votes from a majority of the full cluster for the same term, and each server votes for at most one candidate in a term. Symbols: majority = 3 of 5. Property: Election Safety, at most one leader in a term. Source: p. 5, Figure 3; p. 6, Section 5.2. Scene: 02
- Rule for commitment: an entry is committed once the leader that created it has replicated it on a majority. Example: 3 of 5 rows. Entries of earlier terms need more care, p. 8 and 9, Section 5.4.2: the video mentions this and does not show it. Source: p. 7, Section 5.3. Scene: 03

## Visual vocabulary
| ID | Stands for | Look | Color | Symbol |
| --- | --- | --- | --- | --- |
| `rows` | servers with their logs | five rows, the log grows to the right, a box for each entry with its term | color of the term | S1 to S5 |
| `leader` | leader of the term | marked row | gold | - |
| `clock` | election timeout | bar that runs out | gray | - |
| `votes` | votes for a candidate | marks beside the rows | blue | 3/5 |
| `line` | committed entries | vertical line through the logs | green | commitIndex |
| `chart` | time without a leader | points on a time axis | white | ms |

## Story
Five servers should store the same commands. If each one accepts commands alone, two commands cross and the logs differ. The servers need consensus. Paxos solves this, but the authors find it very hard to understand, so they propose Raft: one leader decides the order. The leader stops, and random election timeouts and a majority of votes choose the next one. The leader replicates its log, and an entry on a majority is committed. The next leader must have these entries, because two majorities share a server. Students understood this better than Paxos, and a new leader is found quickly.

## Scenes

### Scene 01: Why do servers need consensus?
- Purpose: shows the failure without agreement and asks the central question
- Paper: C1. Title, authors and year at the start. Raft is named as the proposal, and Paxos as the established algorithm that already solves the problem
- Teaches: `log`
- Known: what a server is, and that it can fail
- New: consensus, replicated log (demonstrated), Raft, Paxos (only the name)
- Depth: supporting
- Incoming: nothing
- Beats:
  1. The name of the paper stands above five empty `rows` → one paper, one problem.
  2. Two commands arrive at two servers and cross. The first different box lights up → the replicated logs disagree.
  3. The word Consensus joins the wish for equal rows → the central question.
  4. One row becomes the `leader`, and all commands go through it, with the name Raft → one leader decides the order.
- Mathematics: none
- Source: p. 1 to 3, Sections 1 to 5; invented example
- Outgoing: `rows`, `leader`
- Next: the leader stops. Who decides now?

### Scene 02: Leader election
- Purpose: shows how a new leader is found without a judge
- Paper: C2 and C3. The random time is the change that the paper adds to heartbeats
- Teaches: `majority`, `term`, `election`
- Known: replicated log, leader
- New: term, election timeout, candidate, vote, majority (demonstrated)
- Depth: core
- Incoming: `rows`, `leader`
- Beats:
  1. The leader turns gray and its heartbeats stop. The `clock` of each server runs → an election timeout detects the failure.
  2. All clocks are equal: all servers become candidates, and each votes for itself → the `votes` are divided, nobody has 3 of 5.
  3. Random clocks: S3 is first, increases the term, and collects `votes` until 3 of 5 → leader election.
  4. Two groups of three are drawn over the five rows. They always share a row → at most one leader in a term.
- Mathematics: majority of n is floor(n/2) + 1; for n = 5, 3 + 3 > 5
- Source: p. 5 and 6, Section 5.2, Figure 3; invented example
- Outgoing: `rows`, `leader`, `votes`
- Next: the new leader has a log. When is an entry safe?

### Scene 03: Log replication and commitment
- Purpose: completes the algorithm and answers the question
- Paper: C1 and C3. The rule for commitment and the election restriction are the safety part of Raft
- Teaches: `replication`, `commitment`, `restriction`
- Known: leader election, majority
- New: log replication, committed, election restriction (demonstrated one after the other)
- Depth: core
- Incoming: `rows`, `leader`, `votes`
- Beats:
  1. x=3 moves from the leader to two other rows → log replication.
  2. The third copy arrives and the `line` moves over the entry → committed, although two servers are slow.
  3. The leader stops. S5, without x=3, asks for votes, and a server with x=3 refuses → election restriction.
  4. S2, with x=3, wins → a committed entry survives the change of the leader.
  5. Three of five servers stop, and the line stays → Raft waits instead of giving a wrong answer.
- Mathematics: rule for commitment
- Source: p. 6 to 9, Sections 5.3 and 5.4; majority needed for progress: p. 8, Section 5.3; invented example
- Outgoing: `rows`, `line`
- Next: is it easier to understand, and is it fast?

### Scene 04: Results and limits of Raft
- Purpose: connects the evidence to both claims, and answers the central question
- Paper: C1 and C2, each with its own evidence
- Teaches: `commitment`
- Known: the complete algorithm
- New: median (brief definition)
- Depth: supporting
- Incoming: nothing, because measurements replace the servers
- Beats:
  1. 43 marks for students, 33 of them change color → better answers about Raft than about Paxos.
  2. A `chart` with the time until a new leader: more than 10 s without random times, a median of 287 ms with 5 ms of randomness → the small random part is what helps.
  3. Five `rows` return with leader, votes and line → the recap below.
- Mathematics: none
- Source: p. 1, Abstract; p. 15, Section 9.3, Figure 16; limits: p. 2, Section 2, and p. 16, Section 10
- Outgoing: `rows`, `line`
- Next: the end

## Evidence
- 33 of 43 students answered questions about Raft better than questions about Paxos, after they learned both. Shows: easier to learn in this study. Does not show: fewer errors in real systems, or higher speed. Source: p. 1, Abstract; Section 9.1.
- Time to detect and replace a crashed leader, five servers, broadcast time about 15 ms: more than 10 s without randomness, median 287 ms with 5 ms of randomness. Compared with the same algorithm without random timeouts, not with Paxos. Source: p. 15, Section 9.3, Figure 16.

## Limits
- Needs a majority of working servers. Servers that send wrong messages on purpose are not covered. Origin: p. 2, Section 2, "non-Byzantine conditions".
- All entries go through one leader, which excludes some optimizations. Origin: p. 16, Section 10.

## Recap
Servers must agree on one replicated log although some fail. Paxos solves this but is hard to understand. Raft divides consensus into leader election, log replication and safety. A majority elects a leader for each term, an entry is committed on a majority, and the election restriction keeps it. A study supports the claim of understandability, and measurements show fast elections with random timeouts. Raft waits if there is no majority.
