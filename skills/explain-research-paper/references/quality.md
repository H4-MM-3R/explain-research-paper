# Educational and visual quality

`teaching.md` explains how to plan. This page is for writing and reviewing scenes.

## Write a scene

- Prefer real state changes: matrices that transform, nodes that update, points that converge, messages that move, or a figure that divides. Motion shows a cause or a relationship. Do not animate for decoration.
- Derive equations by transforming terms in place, with the colors of the objects that they describe. Define symbols and units.
- Keep a stable layout and one meaning for each color, and also use labels or position. One main focus for each beat. Reserve margins and a caption region; fit labels inside their objects. Use groups, regions and positions relative to other objects rather than typed coordinates and arbitrary shifts.
- Prefer a change of the picture to a sentence. Divide dense explanations into beats instead of shrinking text. Keep captions long enough to understand them.
- Make charts from actual data or clearly labeled invented examples. Never fabricate results. Label axes, units, assumptions and approximations. Say what a result means.

## Review of a scene

Look at actual frames of the start, the middle and the end, and of each important change. A render without errors and without layout warnings can still show wrong numbers or teach nothing.

- Why does this scene exist, and is this visible in its first seconds?
- Does the picture show the mechanism, or does only the text describe it?
- Do the numbers and shapes on the screen agree with each other and with `example.py`, also after each change?
- Was every symbol introduced before its use?
- Is a step missing between two states?
- Does the scene continue the picture and the example of the scene before?
- Does it end with an insight, and a reason for the next scene?

Say in the final report which of these you could not check. Looking at frames is not the same as watching the video.
