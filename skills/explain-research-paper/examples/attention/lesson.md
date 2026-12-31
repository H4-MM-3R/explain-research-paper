# Lesson: Attention Is All You Need

## Source
- Paper: "Attention Is All You Need", Vaswani et al., 2017, version 7
- URL: https://arxiv.org/abs/1706.03762
- On screen: "Attention Is All You Need", Vaswani et al., 2017, scene 01
- In scope: why and how attention works, many words at once, several heads, word order, how the parts form the Transformer, main results. Out of scope: training details, byte-pair encoding, parsing experiment, because the central question does not need them.

## Research problem
- Problem: sequence transduction, such as translation, with models that can use distant words and train in parallel. Source: p. 1 and 2, Abstract and Section 1
- Before: recurrent networks, "firmly established as state of the art". Convolutional models such as ByteNet and ConvS2S already compute positions in parallel. Attention already existed, nearly always together with a recurrent network. Source: p. 2, Sections 1 and 2
- Limit: a recurrent state needs the state before it, so one sentence cannot be computed in parallel. In the convolutional models, the number of operations between two positions grows with their distance. Source: p. 2, Sections 1 and 2
- Proposal: the Transformer, an encoder-decoder that relies entirely on attention, without recurrence and convolution. Source: p. 2, Section 1

## Contributions
- `C1` (new) Transformer. Problem: sequential computation. Before: recurrent or convolutional encoder-decoders, with attention as an addition. Proposes: an encoder-decoder of attention and feed-forward layers only; to the best knowledge of the authors the first one. Source: p. 2, Section 2; p. 3, Figure 1. Evidence: p. 8, Table 2. Scenes: 01, 07
- `C2` (adapted) Scaled Dot-Product Attention. Problem: large dot products push softmax into regions with very small gradients, as the authors suspect. Before: dot-product attention, identical except for the scaling factor. Proposes: divide by √d_k. Source: p. 4, Section 3.2.1, Equation 1. Evidence: none of its own. Scenes: 02, 03, 04
- `C3` (new) Multi-Head Attention. Problem: one weighted average mixes information of different kinds. Before: a single attention function. Proposes: h attention functions in parallel, on learned projections. Source: p. 4 and 5, Section 3.2.2. Evidence: p. 9, Table 3 (A). Scenes: 05
- `C4` (adapted) Positional Encoding. Problem: attention does not know the order. Before: learned and fixed encodings of positions. Proposes: sine and cosine waves of different frequencies, added to the embeddings. Source: p. 6, Section 3.5. Evidence: learned ones are nearly identical, p. 9, Table 3 (E). Scenes: 06
- `C5` (adopted) Self-Attention, residual connections, layer normalization, embeddings. Problem: parts that the model needs. Before: earlier work, cited in the paper. Proposes: nothing new alone, only their combination. Source: p. 2, Section 2; p. 3, Section 3.1; p. 5, Section 3.4. Evidence: none. Scenes: 04, 07

## Viewer
- Knows: programming, vectors as lists of numbers and as arrows, adding vectors, averages.
- Needs an explanation of: dot product as a measure of match, softmax, query, key and value, what a head is.

## Central question
How can a word take in the meaning of the other words that matter, without reading the sentence word after word?

Short answer at the end: With Self-Attention. The query of each word is compared with the keys of all words at the same time, and the attention weights mix their values. The Transformer builds a complete translation model from this, without recurrence or convolution.

## Concepts
In teaching order. A concept can need only concepts above it.
1. `context`: the meaning of a word depends on other words. Needs: nothing.
2. `mixing`: a word can take in context as a weighted average of vectors. Needs: `context`.
3. `query-key`: the match of a query and a key decides how much a word counts. Needs: `mixing`.
4. `value`: what a word contributes is separate from how well it matches. Needs: `query-key`.
5. `softmax`: scores become attention weights that add up to 1. Needs: `query-key`.
6. `scaling`: large scores give nearly everything to one word, so they are divided first. Needs: `softmax`.
7. `matrix-form`: all words ask at once, in one matrix product. Needs: `value`, `scaling`.
8. `mask`: a word that is being written cannot look at later words. Needs: `matrix-form`.
9. `heads`: several queries for each word, each with its own attention weights. Needs: `matrix-form`.
10. `position`: a weighted sum does not know the order, so the position is added to the input. Needs: `matrix-form`.
11. `transformer`: layers of attention and small networks for each word. Needs: `heads`, `mask`, `position`.

## Terms
| Term | Role | Meaning | Notation | Source | Picture | Scene |
| --- | --- | --- | --- | --- | --- | --- |
| Transformer | essential | encoder-decoder built on attention only | - | p. 2, Section 1 | `block` | 01 |
| Attention | essential | weighted sum of values, with weights from a query and keys | Attention(Q, K, V) | p. 3, Section 3.2 | `query` meets `keys` | 02 |
| Query | essential | vector with which a word looks for information | q, Q | p. 3, Section 3.2 | `query` | 02 |
| Key | essential | vector with which a word can be found | k, K | p. 3, Section 3.2 | `keys` | 02 |
| Value | essential | vector that a word contributes | v, V | p. 3, Section 3.2 | `values` | 02 |
| Softmax | essential | turns scores into positive weights with the sum 1 | softmax | p. 4, Equation 1 | `weights` | 03 |
| Attention weights | essential | part of each value in the output | softmax(...) | p. 4, Section 3.2.1 | `weights` | 03 |
| Scaled Dot-Product Attention | essential | dot products, divided by √d_k, softmax, weighted sum | Equation 1 | p. 4, Section 3.2.1 | `formula` | 03 |
| Self-Attention | essential | queries, keys and values come from the same sentence | - | p. 2, Section 2 | `grid` | 04 |
| Masked | supporting | no attention to later positions | −∞ | p. 5, Section 3.2.3 | `grid` with −∞ | 04 |
| Multi-Head Attention | essential | several attention functions in parallel | MultiHead(Q, K, V) | p. 4, Section 3.2.2 | two, then eight `grid` | 05 |
| Positional Encoding | essential | pattern for each position, added to the embedding | PE | p. 6, Section 3.5 | pattern added to `words` | 06 |
| Encoder | essential | reads the input sentence | - | p. 3, Section 3.1 | left stack | 07 |
| Decoder | essential | writes the output, one word at a time | - | p. 3, Section 3.1 | right stack | 07 |
| Encoder-decoder attention | supporting | queries from the decoder, keys and values from the encoder | - | p. 5, Section 3.2.3 | arrow between the stacks | 07 |
| Position-wise Feed-Forward Network | supporting | the same small network for each position | FFN(x) | p. 5, Section 3.3 | `block` | 07 |
| Residual connection | supporting | adds the input of a part to its output | x + Sublayer(x) | p. 3, Section 3.1 | line around a part | 07 |
| Layer normalization | supporting | normalizes the sum | LayerNorm | p. 3, Section 3.1 | `block` | 07 |
| Embedding | supporting | learned vector for each token | - | p. 5, Section 3.4 | box below the stacks | 07 |
| Recurrent network | background | reads word after word | h_t | p. 2, Section 1 | chain | 01 |
| Convolution | background | combines neighbors | - | p. 2, Section 2 | - | 01 |

## Running example
"the **bat** flew". The word "bat" can be an animal or sports equipment, and one other word decides it. Three words are enough to show every number of the calculation. All inputs are in `scenes/example.py`, with d_k = 4 and values of two numbers, so that they are arrows in a plane. The numbers are invented, and the video says so. The paper uses d_k = d_v = 64 in each of 8 heads, and real vectors have no named directions. Scene 03 shows both sizes side by side.

It grows: one word asks (02, 03), all three words ask (04), two heads (05), another order of the words (06). "broke" replaces "flew" once, to show that the value decides what arrives.

Calculated: scores 0, 2, 6. Attention weights without scaling 0.00, 0.02, 0.98. With scaling 0.04, 0.11, 0.84. New arrow for "bat" (3.62, 0.28). With "broke" (0.25, 3.65). Weights in the video have two decimals, so their sum can show 0.99.

## Formal core
- Attention(Q, K, V) = softmax(QKᵀ/√d_k)V. Symbols: one row of Q, K and V for each word; d_k numbers in a query and a key, d_v in a value. Example: 3 words, d_k = 4, d_v = 2. Paper: d_k = d_v = 64. Source: p. 4, Equation 1; p. 5, Section 3.2.2. Scene: 03 for one word and the official form, 04 for all words
- MultiHead(Q, K, V) = Concat(head₁, ..., head_h)Wᴼ, headᵢ = Attention(QWᵢ, KWᵢ, VWᵢ). Symbols: learned matrices W. Example: 2 heads. Paper: h = 8, d_model = 512. Source: p. 5, Section 3.2.2. Scene: 05
- PE(pos, 2i) = sin(pos/10000^(2i/d_model)), and cos for 2i + 1. Symbols: pos is the position, i the pair of dimensions. Source: p. 6, Section 3.5. Scene: 06
- LayerNorm(x + Sublayer(x)). Symbols: x is the input of the part. Source: p. 3, Section 3.1. Scene: 07

## Visual vocabulary
| ID | Stands for | Look | Color | Symbol |
| --- | --- | --- | --- | --- |
| `words` | the words of the sentence | boxes in a column at the left, always in the same rows | gray | - |
| `plane` | possible meanings | two axes, "animal" and "sport", at the right | gray | - |
| `values` | what a word contributes | arrows in the plane | green | v |
| `meaning` | the vector of "bat" with context | thick arrow in the plane | white | output |
| `query` | what a word looks for | row of four cells above the words | blue | q |
| `keys` | how each word can be found | row of four cells beside the word | orange | k |
| `scores` | match of query and key | numbers beside the keys | blue | q·k |
| `weights` | attention weight of each word | bars beside the scores | yellow | softmax |
| `formula` | the calculation so far | grows at the top | colors of its parts | - |
| `grid` | attention weights of all words for all words | matrix: one row for each query | yellow | softmax(QKᵀ/√d_k) |
| `block` | one layer of the Transformer | box that contains the known pictures | gray | - |

## Story
A word such as "bat" means little without its neighbors. Reading word after word can carry the context along, but then every step waits for the one before. What if a word could simply mix in the others? An equal mixture leaves "bat" between both meanings, because words that do not matter count as much as "flew". So the weights must depend on what "bat" needs: this is attention. The query of "bat" meets the key of each word. The dot products give scores, scaling and softmax make attention weights from them, and the values are mixed: Scaled Dot-Product Attention. Because no word waits for another one, all words can do this at once, as one matrix product: Self-Attention. Multi-Head Attention, Positional Encoding and feed-forward networks complete the Transformer, the proposal of the paper. It translated better than earlier models with less training, but the number of attention weights grows with the square of the length.

## Scenes

### Scene 01: Why do we need attention?
- Purpose: makes the viewer ask the central question
- Paper: C1. The first seconds show title, authors and year. The proposal of the paper is named as the possible answer: the Transformer
- Teaches: `context`
- Incoming: nothing
- Beats:
  1. Title, authors and year of the paper stand above the two words "the bat", then leave → this video explains one paper.
  2. `words` stay: "the bat". The arrow of "bat" lies between "animal" and "sport" in the `plane` → the word alone does not decide.
  3. "flew" appears, the viewer guesses the animal. "broke" replaces it, the arrow should turn the other way → other words carry the meaning.
  4. A state moves from word to word, as in a recurrent network. A long gap appears between two words that belong together → context can arrive, but only step after step.
  5. The chain stops: each step waits for the one before → the central question appears.
  6. The chain fades, and direct links between all words appear with the name Transformer → the paper proposes a model with attention only, without recurrence and convolution.
- Mathematics: none
- Source: sequential states and parallel training: p. 2, Section 1; path length: p. 6, Table 1; proposal: p. 2, Section 1; invented example
- Outgoing: `words`, `plane`, `meaning`
- Next: if a word may look at all others directly, how much should it take from each?

### Scene 02: Attention with Query, Key and Value
- Purpose: creates the need for weights, and names the mechanism that finds them
- Paper: C2. The scene ends with the name Attention, which earlier models already used
- Teaches: `mixing`
- Incoming: `words`, `plane`, `meaning`
- Beats:
  1. Each word sends an arrow into the plane, its value: `values` → words can add to a meaning.
  2. "bat" takes one third of each. Its arrow stops between both meanings → equal weights are not sufficient.
  3. The weights get question marks. "flew" lights up → "flew" must count more, but who decides?
  4. "bat" gets a `query`, and each word gets one of the `keys`, with their names → the query looks for a match.
  5. The name Attention appears with its definition → this is the established term for a weighted sum whose weights come from a query and keys.
- Mathematics: average (1/3)(v₁ + v₂ + v₃)
- Source: weighted sum with weights from query and key: p. 3 and 4, Section 3.2; earlier use of attention: p. 2, Section 1; invented example
- Outgoing: `words`, `plane`, `values`, `meaning`, `query`, `keys`
- Next: the query and the keys are lists of numbers. How do they become weights?

### Scene 03: Scaled Dot-Product Attention
- Purpose: shows the complete mechanism for one word, its name and its official formula
- Paper: C2. The scene ends with Equation 1, the sizes in the paper, and the way from this operation to the Transformer
- Teaches: `query-key`, `softmax`, `scaling`, `value`
- Incoming: `words`, `plane`, `values`, `meaning`, `query`, `keys`
- Beats:
  1. The query moves over each key. Equal places multiply and add up: `scores` 0, 2, 6 → the dot product measures the match. `formula`: q·k.
  2. The scores become bars that fill one whole: `weights` → softmax makes attention weights. "flew" takes 98 %. `formula`: softmax(q·k).
  3. The scores shrink from 0, 2, 6 to 0, 1, 3 while the bars change → scaling by √d_k keeps the other words in the mixture. `formula`: softmax(q·k/√d_k).
  4. Each value arrow shrinks to its weight, and the arrows join → the weighted sum is the output (3.62, 0.28). `formula`: Σ softmax(...) v.
  5. The output of "bat" points to "animal" → it now contains context from "flew".
  6. The name Scaled Dot-Product Attention appears below the calculation, and each part of the name lights up with its part of the `formula` → the name says what happens.
  7. "broke" replaces "flew". Query, keys and weights stay, only one value changes, and the output turns to "sport" → the weights decide how much, the value decides what.
  8. The plane leaves. The `formula` for one word grows into Attention(Q, K, V) = softmax(QKᵀ/√d_k)V → this is Equation 1 of the paper, one row for each word.
  9. The sizes of the example stand beside those of the paper, and the name becomes the first box of a line to Multi-Head Attention and the Transformer → a small example, the same operation, and its place in the paper.
- Mathematics: output = Σ softmax(q·k/√d_k) v, then Attention(Q, K, V) = softmax(QKᵀ/√d_k)V
- Source: p. 4, Section 3.2.1, Equation 1. Sizes: p. 5, Section 3.2.2. Dot-product attention without the factor existed before, p. 4. Reason for the scaling: the authors "suspect" very small gradients of softmax for large scores, p. 4. The scene does not claim more. Invented example
- Outgoing: `words`, `query`, `keys`, `weights`, `formula`
- Next: only "bat" has a new vector. The other words need context too.

### Scene 04: Self-Attention: all words at once
- Purpose: answers "without reading word after word"
- Paper: C2 and C5. Equation 1 is recognized in the grid, and the chain of earlier models is compared
- Teaches: `matrix-form`, `mask`
- Incoming: `words`, `query`, `keys`, `weights`, `formula`
- Beats:
  1. The bars of "bat" lie down and become one row of a `grid` → a row has the attention weights of one query.
  2. "the" and "flew" send queries too, and two more rows fill at the same moment → no row needs another row.
  3. The name Self-Attention appears: Q, K and V come from the same sentence. The `formula` with Q, K and V lies over the grid → Equation 1 is this picture.
  4. The chain of scene 01 appears small beside the grid, and still counts steps → the grid needs one.
  5. For writing a sentence, the cells of later words get −∞ before softmax, and the rest of the row grows. Label: masked → no look into the future.
- Mathematics: softmax(QKᵀ/√d_k)V
- Source: p. 4, Equation 1; constant number of sequential operations: p. 6, Table 1; mask: p. 5, Section 3.2.3; invented example
- Outgoing: `words`, `grid`, `formula`
- Next: each word has one set of attention weights. Can one mixture serve two purposes?

### Scene 05: Multi-Head Attention: more than one query
- Purpose: shows what a single mixture cannot do
- Paper: C3. Table 3 compares one head with eight
- Teaches: `heads`
- Incoming: `words`, `grid`, `formula`
- Beats:
  1. "bat" would like to know what it does and which "bat" it is. One row must divide its weights → averaging mixes both.
  2. The grid divides into two smaller grids with different weights. The name Multi-Head Attention appears → each head has its own query, from its own learned matrices.
  3. Two grids become eight small ones, 8 × 64 = 512 → many heads for about the cost of one large one.
  4. The results join, and one more matrix mixes them → one vector for each word again.
- Mathematics: MultiHead(Q, K, V) = Concat(head₁, ..., head₈)Wᴼ
- Source: p. 5, Section 3.2.2. The authors see different behavior of heads in examples, p. 7 and 15. The video does not give a head a fixed meaning. 1 head: 24.9 BLEU, 8 heads: 25.8, p. 9, Table 3 (A)
- Outgoing: `words`, `grid`
- Next: something in this calculation is still missing. Exchange two words and look.

### Scene 06: Positional Encoding: attention does not know the order
- Purpose: shows the price of looking at all words at once
- Paper: C4. The waves are the choice of the authors, and learned patterns were nearly identical
- Teaches: `position`
- Incoming: `words`, `grid`
- Beats:
  1. "the" and "flew" change places. The rows and columns of the grid move with them, and the result for "bat" stays equal → attention does not see the order.
  2. A small pattern for each place is added to each word, with the name Positional Encoding → the same word now differs by place.
  3. The pattern is a set of hands that turn at different speeds. A step of k places is always the same turn → distances can be learned.
- Mathematics: PE(pos, 2i) = sin(pos/10000^(2i/d_model)); PE(pos + k) is a linear function of PE(pos)
- Source: p. 6, Section 3.5. The authors chose waves because they may extend to longer sentences, and learned patterns gave nearly identical results, p. 6. Invented example
- Outgoing: `words`, `grid`
- Next: all parts are known. Put them together.

### Scene 07: Building the Transformer, results and limits
- Purpose: answers the central question for the complete model, with evidence and limits
- Paper: C1. The viewer sees Figure 1 of the paper with its official names, then its results
- Teaches: `transformer`
- Incoming: `words`, `grid`
- Beats:
  1. The grid shrinks into a `block` with the label Multi-Head Attention. A Position-wise Feed-Forward Network follows, then a residual connection and layer normalization around each part → one layer: exchange, then work on each word alone.
  2. Embeddings and Positional Encoding stand below. Six layers form the encoder. The decoder has Masked Multi-Head Attention and encoder-decoder attention, then a linear layer and softmax for the next word → the viewer reads Figure 1 of the paper.
  3. Translation, English to German, WMT 2014: BLEU on one axis, training cost on the other, against the best earlier models → better quality, and the base model with the least training.
  4. The sentence doubles, and the grid becomes four times larger → the price of looking everywhere.
  5. "the bat flew" returns, with its arrow at "animal" and the name Transformer → the recap below.
- Mathematics: LayerNorm(x + Sublayer(x))
- Source: p. 3, Figure 1 and Section 3.1; p. 5, Sections 3.2.3 and 3.3; results: p. 8, Table 2; limits: p. 6, Table 1, and p. 10, Section 7
- Outgoing: `words`, `block`
- Next: the end

## Evidence
- 28.4 BLEU, English to German, WMT 2014: measured the similarity to human translations, compared with 26.36 of the best earlier ensemble, difference 2.0. Shows: better translation on this test. Does not show: which part causes it, or quality for other tasks. Source: p. 8, Table 2.
- 3.3 · 10¹⁸ operations for the training of the base model (27.3 BLEU): compared with 9.6 · 10¹⁸ for ConvS2S (25.16 BLEU), about one third. The authors estimated the numbers from training time and hardware. Shows: less training for a better result. Source: p. 8, Table 2 and Section 6.1.

## Limits
- The number of attention weights grows with the square of the sentence length. Origin: O(n² · d) for each layer, p. 6, Table 1. The authors want to study restricted attention, p. 10.
- Writing is still word after word. Origin: p. 10, Section 7.
- The large results are for translation. Parsing is the only other task. Origin: p. 9, Section 6.3.

## Recap
Recurrent models wait for each word before the next. The paper proposes the Transformer: an encoder-decoder with attention only. Scaled Dot-Product Attention mixes the values of all words by the match of queries and keys, Multi-Head Attention does this several times, and Positional Encoding adds the order. It reached 28.4 BLEU, 2.0 above the best earlier result, with less training for the base model than the earlier models in the table. Open: the cost for long sentences, and writing word after word.
