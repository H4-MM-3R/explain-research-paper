# Plan a lesson that teaches

The goal is that a viewer can explain the mechanism after the video. A summary of the paper does not do that. Plan in `lesson.md`, with the structure of `templates/lesson.md`. Complete the plan before you write scenes. `examples/attention/lesson.md` is a full example, and `examples/other-papers.md` shows two other kinds of papers.

## Find the story

1. **Understand** the paper: the problem, the mechanism, the evidence and the limits. Note the page, section, equation, figure or table of each claim that you will use.
2. **Viewer.** Default: a technical person with basic programming and mathematics who has not read the paper. Write what this person knows, and what you must explain. Explain only what the contribution needs.
3. **Central question.** One question that the contribution answers, in words that the viewer understands before the video. "How does the Transformer work?" is a title. "How can a word use the other words that matter, without reading them one after the other?" is a question. The end must answer it. Remove scenes that do not help to answer it.
4. **Concepts.** List what the viewer must understand, each with the concepts that it needs. Teach in this order. It is usually not the order of the paper.
5. **Running example.** One example that is small enough to see completely and that shows the real mechanism. Use it in all scenes, and let it grow. A second example needs a reason.
6. **Visual vocabulary.** For each important thing: one look, one color, one symbol, in all scenes. Never use one color for two meanings.

Choose the form that fits the subject: vectors and transformations, the execution of an algorithm step by step, messages and states over time, a proof that builds a figure, or a comparison of measurements. Do not force every paper into arrows and matrices.

## Motivate each mechanism

Show the need before the solution:

1. Try the simplest idea on the running example.
2. Let the viewer see where it fails.
3. Name the property that is missing.
4. Introduce the mechanism that has it, and show its effect on the same example.

The failure must be real. Do not make an older method worse than it is, and do not claim that the authors had this reason if the paper does not say so.

For the core contribution, cover what it does, how it works, why it is needed, what changes because of it, and what it costs. Minor parts need less.

## Mathematics as part of the picture

- First the operation on visible objects, then its symbol. A viewer must never see a formula with symbols that have no meaning yet.
- Build a formula term by term, at the moment when the picture does that step. Transform the old formula into the new one.
- Change one input and show what follows. "What if this value were larger?" teaches more than a definition.
- Show large architectures at the end, assembled from parts that the viewer knows.

**Numbers:** put the inputs of the example into `scenes/example.py` and calculate everything else there with NumPy. All scenes import these names. Never type a derived number. Check dimensions, and use the same rounding everywhere. Say in the video that the numbers are invented.

## Beats

A scene is a sequence of beats. Each beat has one visual action and one insight, and creates the reason for the next beat. "Show a heading, show a sentence, remove it" is not a beat. If a caption can be deleted because the picture already says it, delete it. If a caption explains something that the picture could show, change the picture.

- Prefer short captions and real questions. Leave a question open for a moment before the picture answers it.
- Introduce one new thing at a time. Keep what the viewer still needs, and remove what is finished.
- Do not add a heading to every scene. Use one only if the viewer would lose orientation.
- Give more time to difficult steps. Do not aim at a fixed length.

## Continuity between scenes

Each scene is a separate clip, but the viewer sees one video. Write for each scene which objects it receives (`Incoming`) and which it leaves (`Outgoing`), with the names of the vocabulary.

- The default is a direct continuation: the next scene starts with the same objects at the same positions. Then nothing disappears without a reason.
- Build this common picture in one function of `common.py`. The scene before ends in it, and the next scene starts with `self.add(...)` of the same objects.
- End such a scene with `self.hand_over()`. It removes only the caption. Do not fade out everything at the end of each scene.
- Start with an empty picture only if the subject really changes. Write `Incoming: nothing` and the reason.

`python <skill>/scripts/video.py boundaries <clips-directory> <output-directory>` makes an image of each boundary: the last frame of a clip beside the first frame of the next one.

## Evidence and limits

For each result: what was measured, why it matters, what it is compared with, how large the difference is, and what it does not prove. Use exact values from the paper, and only results that help to answer the central question.

Separate what the authors say, what follows from the mechanism, and later knowledge from other sources. Mark the last two in the plan. Do not add general limits to complete a list.

## Review the plan once

First run `python <skill>/scripts/lesson.py <job>/lesson.md`. It finds missing parts, unknown names, concepts that come before their prerequisites, and scenes that receive an object that the scene before did not leave. It cannot judge the teaching.

Then read the plan as the viewer, one time, and correct what fails:

- Is the central question clear at the start, and answered at the end?
- Does each mechanism solve a problem that the viewer has already seen?
- Is every symbol defined before it is used, and connected to something visible?
- Does the example stay the same, and are its numbers calculated?
- Would the story still be clear with half of the captions?
- Does each scene end with a reason for the next one?
- Does every claim have a source, and is every invented example marked?

Then write the scenes. Do not repeat the review to make the plan perfect.
