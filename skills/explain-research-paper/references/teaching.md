# Plan a lesson that teaches

The goal is that a viewer can explain the mechanism after the video, name it as the paper does, and say what the paper contributed. An explanation of the general topic does not do that, and a summary of the paper does not either. Plan in `lesson.md`, with the structure of `templates/lesson.md`. Complete the plan before you write scenes. `examples/attention/lesson.md` is a full example, `examples/raft/lesson.md` a plan for a systems paper, and `examples/other-papers.md` sketches a mathematical one.

## Three layers

Each central mechanism needs all three, in the video and not only in the plan:

1. **Intuition:** why it is useful, on the running example.
2. **Technical:** its official name, its definition, and its equation, rule or theorem.
3. **Research:** what existed before, what this paper adds, and what supports it.

The usual path is: problem, intuition, official name, mechanism, formal definition, result on the example, role in the paper, benefit or cost. Change the order if it teaches better, but do not leave out the name or the role in the paper. "One server decides the order" can motivate leader election. It cannot replace the term.

## Find the story

1. **Understand** the paper: the problem, the earlier approaches and their real limits, the mechanism, the evidence and the limits. Note the page, section, equation, figure or table of each claim that you will use.
2. **Viewer.** Default: a technical person with basic programming and mathematics who has not read the paper. Write what this person knows, and what you must explain. Explain only what the contribution needs.
3. **Central question.** One question that the contribution answers, in words that the viewer understands before the video. "How does the Transformer work?" is a title. "How can a word use the other words that matter, without reading them one after the other?" is a question. The end must answer it. Remove scenes that do not help to answer it.
4. **Concepts.** List what the viewer must understand, each with the concepts that it needs. Teach in this order. It is usually not the order of the paper.
5. **Running example.** One example that is small enough to see completely and that shows the real mechanism. Use it in all scenes, and let it grow. A second example needs a reason.
6. **Visual vocabulary.** For each important thing: one look, one color, one symbol, in all scenes. Never use one color for two meanings.

## Contributions and terms

**Contributions.** List what the paper contributes, each with the problem, the earlier approach, the proposal, the source, the evidence and its scenes. Mark each as `new`, `adapted` (a known mechanism with a change) or `adopted` (taken over). Most papers build on known parts: do not say or suggest that the authors invented them. Do not make the novelty larger than the paper claims.

**Terms.** List the official terms with the words of the paper, and never invent another name.

- `essential`: the contribution cannot be explained without it. The scene shows the name when the mechanism becomes clear, connects it to its picture, and says or shows what it means.
- `supporting`: a part of the approach. Its name is visible, for example as a label in the diagram, with a few words if needed.
- `background`: known to the viewer, or needed only in passing.

Introduce a term as a short label, an annotation of the formula, or a caption: "This is leader election." Use the term afterwards, also in later scenes. Everyday words are good for the first moment, but the official word must follow in the same scene and then stay. Do not make a glossary: no list of terms, no definition before its motivation, no title card in each scene, and no pause in a running calculation only to show a name.

**The paper on the screen.** The first scene shows the title, the authors in short form and the year for a few seconds, and then the problem. It also says what kind of answer the paper proposes. Name each scene in the plan by its technical subject, if useful together with its question.

## Explain a new term step by step

Simplify the explanation, not the knowledge. The official terms, the mathematics and the parts of the system stay. What changes is how the viewer gets to them.

**What does the viewer need first?** For each new thing in a scene, decide one of these, and write it under `New` in the plan:

- known: an earlier scene explained it, or the viewer in the plan knows it. Write what the scene builds on under `Known`.
- demonstrated: the viewer needs it to follow the mechanism. Show the operation.
- brief definition: one short sentence is sufficient.
- out of scope: do not use it, or say that it is left out.

To understand one advanced concept does not mean to understand the next one. A viewer who can follow the main mechanism may still not know a learned matrix, a quorum or an error metric.

**The steps** for a term that needs a demonstration:

1. Show why something is needed.
2. Take the running example, or a smaller one if its numbers would hide the operation.
3. Do the operation on the screen, with values.
4. Give the official name.
5. Say in one short sentence what it means.
6. Show the formula or rule, and connect each symbol to the picture.
7. Say what it does for the contribution of the paper.

Change the order if it teaches better. Explain one unfamiliar operation before the next one depends on it. Three new terms in one sentence explain nothing.

**A part of a system** needs more than a label: what goes in, what the part does, what comes out, why this is useful, and which part uses the result.

**Depth.** Give each scene one value under `Depth`:

- core: the contribution. Show each step of the operation, with values and the formal definition.
- supporting: needed to understand the contribution or the complete system. Show what it does and why, on one small example.
- background: one sentence or a label.

Two parts with the same depth get a similar treatment. A typical mistake: the first mechanism gets four scenes, and then eight parts share one minute. If a scene must explain more than two or three new things, divide it. A longer video is better than a list of names. There is no fixed number of scenes.

**A measurement is also a new term.** Explain what a metric counts, and what it does not show, before the first result. A smaller number of operations is not the same as less time.

## Simple technical language

Use these rules for captions, labels, definitions and the plan. They follow the principles of simplified technical English, but they are not a formal standard.

- One idea in each sentence, usually at most 25 words, in the active voice. A caption is shorter.
- One name for each thing, in all scenes. Do not change the word for variety.
- Write an abbreviation in full, or explain it, at its first use.
- Say what happens to what: "Multiply x by the matrix", not "a transformation is applied".
- Leave out decoration such as "powerful" or "seamlessly".
- Keep the official term. If the simple words are less exact than the term, show both.

| Weak | Better |
| --- | --- |
| Each head applies independent learned projections to the representations. | Each head multiplies x by its own matrix. This is a learned projection. Training finds the numbers. |
| The concatenated outputs undergo an output projection. | Place the results next to each other: concatenation. One more learned matrix combines them: the output projection. |
| Quorum intersection guarantees that reads observe the latest committed write. | Each write reaches 2 of 3 servers, and each read asks 2 of 3. So at least one server knows the newest value. Such a group is a quorum. |

Check that the better sentence is still correct. Do not copy these sentences into other videos.

Choose the form that fits the subject: vectors and transformations, the execution of an algorithm step by step, messages and states over time, a proof that builds a figure, or a comparison of measurements. Do not force every paper into arrows and matrices.

## Motivate each mechanism

Show the need before the solution:

1. Try the simplest idea on the running example.
2. Let the viewer see where it fails.
3. Name the property that is missing.
4. Introduce the mechanism that has it, and show its effect on the same example.

The failure must be real. Do not make an older method worse than it is, and do not claim that the authors had this reason if the paper does not say so.

For the core contribution, cover what it does, how it works, why it is needed, what changes because of it, and what it costs. Supporting parts need what they do and why.

## Mathematics as part of the picture

- First the operation on visible objects, then its symbol. A viewer must never see a formula with symbols that have no meaning yet.
- Build a formula term by term, at the moment when the picture does that step. Transform the old formula into the new one.
- End with the formula of the paper in its own notation, also if the scene began with a simpler one. Show how the simple symbols become the official ones, what each symbol stands for, its dimensions, and what the result means.
- An algorithm has a precise rule, and a theorem has a statement with its assumptions. Treat them in the same way as a formula.
- Change one input and show what follows. "What if this value were larger?" teaches more than a definition.
- Show large architectures at the end, assembled from parts that the viewer knows.

**Numbers:** put the inputs of the example into `scenes/example.py` and calculate everything else there with NumPy. All scenes import these names. Never type a derived number. Check dimensions, and use the same rounding everywhere. Say in the video that the numbers are invented, and show once how the example relates to the real system, for example "here 4 numbers, in the paper 64". Take the real configuration only from the paper.

## Beats

A scene is a sequence of beats. Each beat has one visual action and one insight, and creates the reason for the next beat. "Show a heading, show a sentence, remove it" is not a beat. If a caption can be deleted because the picture already says it, delete it, but not if it introduces an official term or the role in the paper. If a caption explains something that the picture could show, change the picture.

- Prefer short captions and real questions. Leave a question open for a moment before the picture answers it.
- Introduce one new thing at a time. Keep what the viewer still needs, and remove what is finished.
- Do not add a heading to every scene. Use one only if the viewer would lose orientation.
- Connect each central mechanism to the paper once: a small source note ("Equation 1"), its place in the architecture, or a comparison with the earlier approach.
- Give more time to difficult steps. Do not aim at a fixed length.

## Continuity between scenes

Each scene is a separate clip, but the viewer sees one video. Write for each scene which objects it receives (`Incoming`) and which it leaves (`Outgoing`), with the names of the vocabulary.

- The default is a direct continuation: the next scene starts with the same objects at the same positions. Then nothing disappears without a reason.
- Build this common picture in one function of `common.py`. The scene before ends in it, and the next scene starts with `self.add(...)` of the same objects.
- End such a scene with `self.hand_over()`. It removes only the caption. Do not fade out everything at the end of each scene.
- Start with an empty picture only if the subject really changes. Write `Incoming: nothing` and the reason.

`python <skill>/scripts/video.py boundaries <clips-directory> <output-directory>` makes an image of each boundary: the last frame of a clip beside the first frame of the next one.

## Evidence and limits

For each result, in the video: the task, the metric, what it is compared with, the values and the conditions that matter, then what it shows for the claim of the paper. In the plan also: how large the difference is, and what it does not prove. Use exact values from the paper, and only results that help to answer the central question. Do not compare values from different test sets or settings.

Separate what the authors say, what follows from the mechanism, and later knowledge from other sources. Mark the last two in the plan. Do not add general limits to complete a list.

## Closing

If the paper proposes a system, assemble its real parts under their official names. Do not merge different parts into one box. A part that needs no explanation still gets its label.

The end answers the central question with the official terms: the problem, the proposal, how it works, the evidence, and what remains open. One picture that the viewer knows and two or three captions are sufficient. Do not end with a general phrase about importance.

## Review the plan once

First run `python <skill>/scripts/lesson.py <job>/lesson.md`. It finds missing parts, unknown names, concepts that come before their prerequisites, and scenes that receive an object that the scene before did not leave. It cannot judge the teaching.

Then read the plan as the viewer, one time, and correct what fails:

- Is the central question clear at the start, and answered at the end?
- Does each mechanism solve a problem that the viewer has already seen?
- Is every symbol defined before it is used, and connected to something visible?
- Does the example stay the same, and are its numbers calculated?
- Would the picture still be clear with half of the captions, not counting those that name a term?
- Does each scene end with a reason for the next one?
- Does every claim have a source, and is every invented example marked?
- Does the viewer see which paper this is, what existed before, and what is new?
- Does each essential term have a scene that shows its name, and does each central mechanism reach its formal definition?
- Is each new term known, demonstrated or defined before something depends on it?
- Does each core mechanism show why it exists, and each part its input, operation and output?
- Is the operation visible before its unfamiliar mathematics?
- Does the depth stay the same until the end? Which scene introduces the most new things, and should it be divided?
- Do the simple sentences still have the exact technical meaning?
- Is it clear how the parts depend on each other, and what each one does for the contribution?
- Could the viewer now open the paper and recognize its terms and its main equation, algorithm or theorem?

Then write the scenes. Do not repeat the review to make the plan perfect.
