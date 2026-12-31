# Educational and visual quality

`teaching.md` explains how to plan. This page is for writing and reviewing scenes.

## Write a scene

- Prefer real state changes: matrices that transform, nodes that update, points that converge, messages that move, or a figure that divides. Motion shows a cause or a relationship. Do not animate for decoration.
- Derive equations by transforming terms in place, with the colors of the objects that they describe. Define symbols and units. When the mechanism is clear, show its official name beside the picture or the formula, and use it from then on.
- Keep a stable layout and one meaning for each color, and also use labels or position. One main focus for each beat. Reserve margins and a caption region; fit labels inside their objects. Use groups, regions and positions relative to other objects rather than typed coordinates and arbitrary shifts.
- Prefer a change of the picture to a sentence. Divide dense explanations into beats instead of shrinking text. Keep captions long enough to understand them.
- Make charts from actual data or clearly labeled invented examples. Never fabricate results. Label axes, units, assumptions and approximations. Say what a result means.

## Review of a scene

Look at actual frames of the start, the middle and the end, and of each important change. A render without errors and without layout warnings can still show wrong numbers or teach nothing.

- Why does this scene exist, and is this visible in its first seconds?
- Does the picture show the mechanism, or does only the text describe it?
- Do the numbers and shapes on the screen agree with each other and with `example.py`, also after each change?
- Was every symbol introduced before its use?
- Can the viewer read the official name of the mechanism, long enough, and see what it refers to?
- Does an everyday word replace an official term that the viewer needs?
- Does the scene explain each new term, or only show it? Is the operation visible, and does its result have correct numbers?
- Does the viewer have everything that this step needs from earlier scenes?
- Are there too many new things or too much text at one time? Then divide the beat or the scene.
- Is there enough time for a difficult step?
- Is a step missing between two states?
- Does the scene continue the picture and the example of the scene before?
- Does it end with an insight, and a reason for the next scene?

## Review of the paper

Answer once for the whole video, from frames and not from the code or the plan:

- Which paper is this? Are its title, authors and year on the screen?
- What did the authors contribute, and what did they take from earlier work?
- Is each essential term visible in its scene, and connected to the picture?
- Is each central equation, rule or theorem explained in the notation of the paper?
- Is the small example clearly different from the real system?
- Do the assembled parts have their official names, and did the viewer see what each one does?
- Is the second half explained as carefully as the first?
- Is each metric explained before its results?
- Do the results name task, metric and comparison, and claim no more than they show?
- Does the end answer the central question and state the contribution?

A frame for a term: `ffmpeg -ss <seconds> -i <clip> -frames:v 1 <image>`. A defect in the video needs a repair. A weakness that you see only in the plan is a note for the report.

Say in the final report which of these you could not check, and which answers come from the source code and not from rendered frames. Looking at frames is not the same as watching the video.
