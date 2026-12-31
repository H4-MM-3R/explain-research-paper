# Lesson: Attention Is All You Need

## Source
- Paper: "Attention Is All You Need", Vaswani et al., 2017, version 7
- URL: https://arxiv.org/abs/1706.03762
- In scope: why and how attention works, many words at once, several heads, word order, how the parts form the Transformer, main results. Out of scope: training details, byte-pair encoding, parsing experiment, because the central question does not need them.

## Viewer
- Knows: programming, vectors as lists of numbers and as arrows, adding vectors, averages.
- Needs an explanation of: dot product as a measure of match, softmax, query, key and value, what a head is.

## Central question
How can a word take in the meaning of the other words that matter, without reading the sentence word after word?

Short answer at the end: Each word asks a question of all words at the same time, and mixes what they offer in the proportion in which they match. No step has to wait for another word.

## Concepts
In teaching order. A concept can need only concepts above it.
1. `context`: the meaning of a word depends on other words. Needs: nothing.
2. `mixing`: a word can take in context as a weighted average of vectors. Needs: `context`.
3. `query-key`: the match of a question and a label decides how much a word counts. Needs: `mixing`.
4. `value`: what a word contributes is separate from how well it matches. Needs: `query-key`.
5. `softmax`: scores become shares that add up to 1. Needs: `query-key`.
6. `scaling`: large scores give nearly everything to one word, so they are divided first. Needs: `softmax`.
7. `matrix-form`: all words ask at once, in one matrix product. Needs: `value`, `scaling`.
8. `mask`: a word that is being written cannot look at later words. Needs: `matrix-form`.
9. `heads`: several questions for each word, each with its own shares. Needs: `matrix-form`.
10. `position`: a weighted sum does not know the order, so the position is added to the input. Needs: `matrix-form`.
11. `transformer`: layers of attention and small networks for each word. Needs: `heads`, `mask`, `position`.

## Running example
"the **bat** flew". The word "bat" can be an animal or sports equipment, and one other word decides it. Three words are enough to show every number of the calculation. All inputs are in `scenes/example.py`, with d_k = 4 and values of two numbers, so that they are arrows in a plane. The numbers are invented, and the video says so. The paper uses d_k = 64, and real vectors have no named directions.

It grows: one word asks (02, 03), all three words ask (04), two questions for each word (05), another order of the words (06). "broke" replaces "flew" once, to show that the value decides what arrives.

Calculated: scores 0, 2, 6. Shares without scaling 0.00, 0.02, 0.98. With scaling 0.04, 0.11, 0.84. New arrow for "bat" (3.62, 0.28). With "broke" (0.25, 3.65). Shares in the video have two decimals, so their sum can show 0.99.

## Visual vocabulary
| ID | Stands for | Look | Color | Symbol |
| --- | --- | --- | --- | --- |
| `words` | the words of the sentence | boxes in a column at the left, always in the same rows | gray | - |
| `plane` | possible meanings | two axes, "animal" and "sport", at the right | gray | - |
| `values` | what a word contributes | arrows in the plane | green | v |
| `meaning` | the vector of "bat" with context | thick arrow in the plane | white | output |
| `query` | the question of a word | row of four cells above the words | blue | q |
| `keys` | the label of each word | row of four cells beside the word | orange | k |
| `scores` | match of query and key | numbers beside the keys | blue | q·k |
| `weights` | share of each word | bars beside the scores | yellow | softmax |
| `formula` | the calculation so far | grows at the top | colors of its parts | - |
| `grid` | shares of all words for all words | matrix: one row for each question | yellow | softmax(QKᵀ/√d_k) |
| `block` | one layer of the Transformer | box that contains the known pictures | gray | - |

## Story
A word such as "bat" means little without its neighbors. Reading word after word can carry the context along, but then every step waits for the one before. What if a word could simply mix in the others? An equal mixture leaves "bat" between both meanings, because words that do not matter count as much as "flew". So the shares must depend on what "bat" needs: it asks a question, and each word has a label. The match gives scores, softmax makes shares from them, and the values are mixed in these shares. Because no word waits for another one, all words can do this at once, as one matrix product. Several questions, the position, and a small network complete the Transformer. It translated better than earlier models with less training, but the number of shares grows with the square of the length.

## Scenes

### Scene 01: One word changes another
- Purpose: makes the viewer ask the central question
- Teaches: `context`
- Incoming: nothing
- Beats:
  1. `words` appear: "the bat". The arrow of "bat" lies between "animal" and "sport" in the `plane` → the word alone does not decide.
  2. "flew" appears, the viewer guesses the animal. "broke" replaces it, the arrow should turn the other way → other words carry the meaning.
  3. A state moves from word to word, as in a recurrent network. A long gap appears between two words that belong together → context can arrive, but only step after step.
  4. The chain stops: each step waits for the one before → the central question appears.
- Mathematics: none
- Source: sequential states and parallel training: p. 2, Section 1; path length: p. 6, Table 1; invented example
- Outgoing: `words`, `plane`, `meaning`
- Next: if a word may look at all others directly, how much should it take from each?

### Scene 02: Not every word matters equally
- Purpose: creates the need for query and key
- Teaches: `mixing`
- Incoming: `words`, `plane`, `meaning`
- Beats:
  1. Each word sends an arrow into the plane: `values` → words can add to a meaning.
  2. "bat" takes one third of each. Its arrow stops between both meanings → an equal mixture is not sufficient.
  3. The shares get question marks. "flew" lights up → "flew" must count more, but who decides?
  4. "bat" gets a `query`, and each word gets one of the `keys` → the word itself asks, and all words can answer at the same time.
- Mathematics: average (1/3)(v₁ + v₂ + v₃)
- Source: weighted sum with weights from query and key: p. 3 and 4, Section 3.2; invented example
- Outgoing: `words`, `plane`, `values`, `meaning`, `query`, `keys`
- Next: the query and the keys are lists of numbers. How do they become shares?

### Scene 03: The question turns the arrow
- Purpose: shows the complete mechanism for one word
- Teaches: `query-key`, `softmax`, `scaling`, `value`
- Incoming: `words`, `plane`, `values`, `meaning`, `query`, `keys`
- Beats:
  1. The query moves over each key. Equal places multiply and add up: `scores` 0, 2, 6 → a good match gives a large number. `formula`: q·k.
  2. The scores become bars that fill one whole: `weights`. "flew" takes 98 % → these are shares, but nearly nothing is mixed. `formula`: softmax(q·k).
  3. The scores shrink from 0, 2, 6 to 0, 1, 3 while the bars change → division by √d_k keeps the other words in the mixture. `formula`: softmax(q·k/√d_k).
  4. Each value arrow shrinks to its share, and the arrows join → the sum is the new meaning. `formula`: Σ softmax(...) v.
  5. The arrow of "bat" turns to "animal" → the question of scene 01 has an answer for one word.
  6. "broke" replaces "flew". Query, keys and shares stay, only one value changes, and the arrow turns to "sport" → the match decides how much, the value decides what.
- Mathematics: output = Σ softmax(q·k/√d_k) v
- Source: p. 4, Section 3.2.1, Equation 1. Reason for the scaling: the authors "suspect" very small gradients of softmax for large scores, p. 4. The scene shows the large scores and the nearly full share, and does not claim more. Invented example
- Outgoing: `words`, `query`, `keys`, `weights`, `formula`
- Next: only "bat" has asked. The other words need context too.

### Scene 04: Everyone asks at once
- Purpose: answers "without reading word after word"
- Teaches: `matrix-form`, `mask`
- Incoming: `words`, `query`, `keys`, `weights`, `formula`
- Beats:
  1. The bars of "bat" lie down and become one row of a `grid` → a row is one question.
  2. "the" and "flew" ask, and two more rows fill at the same moment → no row needs another row.
  3. q, k and v in the `formula` grow to Q, K and V → the matrix form is the same calculation, written once.
  4. The chain of scene 01 appears small beside the grid, and still counts steps → the grid needs one.
  5. For writing a sentence, the cells of later words get −∞ before softmax, and the rest of the row grows → no look into the future.
- Mathematics: softmax(QKᵀ/√d_k)V
- Source: p. 4, Equation 1; constant number of sequential operations: p. 6, Table 1; mask: p. 5, Section 3.2.3; invented example
- Outgoing: `words`, `grid`, `formula`
- Next: each word has one set of shares. Can one mixture serve two purposes?

### Scene 05: More than one question
- Purpose: shows what a single mixture cannot do
- Teaches: `heads`
- Incoming: `words`, `grid`, `formula`
- Beats:
  1. "bat" would like to know what it does and which "bat" it is. One row must divide its shares → averaging mixes both.
  2. The grid divides into two smaller grids with different shares → each head has its own question.
  3. Two grids become eight small ones, 8 × 64 = 512 → many heads for about the cost of one large one.
  4. The results join, and one more matrix mixes them → one vector for each word again.
- Mathematics: Concat(head₁, ..., head₈)Wᴼ
- Source: p. 5, Section 3.2.2. The authors see different behavior of heads in examples, p. 7 and 15. The video does not give a head a fixed meaning. 1 head: 24.9 BLEU, 8 heads: 25.8, p. 9, Table 3 (A)
- Outgoing: `words`, `grid`
- Next: something in this calculation is still missing. Exchange two words and look.

### Scene 06: The sum does not know the order
- Purpose: shows the price of looking at all words at once
- Teaches: `position`
- Incoming: `words`, `grid`
- Beats:
  1. "the" and "flew" change places. The rows and columns of the grid move with them, and the result for "bat" stays equal → attention does not see the order.
  2. A small pattern for each place is added to each word → the same word now differs by place.
  3. The pattern is a set of hands that turn at different speeds. A step of k places is always the same turn → distances can be learned.
- Mathematics: PE(pos + k) is a linear function of PE(pos)
- Source: p. 6, Section 3.5. The authors chose waves because they may extend to longer sentences, and learned patterns gave nearly identical results, p. 6. Invented example
- Outgoing: `words`, `grid`
- Next: all parts are known. Put them together.

### Scene 07: The parts become the Transformer
- Purpose: answers the central question for the complete model, with evidence and limits
- Teaches: `transformer`
- Incoming: `words`, `grid`
- Beats:
  1. The grid shrinks into a `block`. A small network for each word follows, and a way around each part → one layer: exchange, then think alone.
  2. Six layers form the encoder. The decoder has the masked grid and a second grid that asks the encoder → the viewer recognizes every box.
  3. Two results against the best earlier ones, on an axis of quality and an axis of training cost → better and cheaper.
  4. The sentence doubles, and the grid becomes four times larger → the price of looking everywhere.
  5. "the bat flew" returns, with its arrow at "animal" → the central question and its answer.
- Mathematics: LayerNorm(x + Sublayer(x))
- Source: p. 3, Figure 1 and Section 3.1; p. 5, Sections 3.2.3 and 3.3; results: p. 8, Table 2; limits: p. 6, Table 1, and p. 10, Section 7
- Outgoing: `words`, `block`
- Next: the end

## Evidence
- 28.4 BLEU, English to German, WMT 2014: measured the similarity to human translations, compared with 26.36 of the best earlier ensemble, difference 2.0. Shows: better translation on this test. Does not show: which part causes it, or quality for other tasks. Source: p. 8, Table 2.
- 3.3 · 10¹⁸ operations for the training of the base model (27.3 BLEU): compared with 9.6 · 10¹⁸ for ConvS2S (25.16 BLEU), about one third. The authors estimated the numbers from training time and hardware. Shows: less training for a better result. Source: p. 8, Table 2 and Section 6.1.

## Limits
- The number of shares grows with the square of the sentence length. Origin: O(n² · d) for each layer, p. 6, Table 1. The authors want to study restricted attention, p. 10.
- Writing is still word after word. Origin: p. 10, Section 7.
- The large results are for translation. Parsing is the only other task. Origin: p. 9, Section 6.3.
