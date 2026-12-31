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
- `C1` (new) Transformer. Problem: sequential computation. Before: recurrent or convolutional encoder-decoders, with attention as an addition. Proposes: an encoder-decoder of attention and feed-forward layers only; to the best knowledge of the authors the first one. Source: p. 2, Section 2; p. 3, Figure 1. Evidence: p. 8, Table 2. Scenes: 01, 11, 12, 13, 14, 15
- `C2` (adapted) Scaled Dot-Product Attention. Problem: large dot products push softmax into regions with very small gradients, as the authors suspect. Before: dot-product attention, identical except for the scaling factor. Proposes: divide by √d_k. Source: p. 4, Section 3.2.1, Equation 1. Evidence: none of its own. Scenes: 02, 03, 04
- `C3` (new) Multi-Head Attention. Problem: one weighted average mixes information of different kinds. Before: a single attention function. Proposes: h attention functions in parallel, on learned projections. Source: p. 4 and 5, Section 3.2.2. Evidence: p. 9, Table 3 (A). Scenes: 05, 06, 14
- `C4` (adapted) Positional Encoding. Problem: attention does not know the order. Before: learned and fixed encodings of positions. Proposes: sine and cosine waves of different frequencies, added to the embeddings. Source: p. 6, Section 3.5. Evidence: learned ones are nearly identical, p. 9, Table 3 (E). Scenes: 07, 08
- `C5` (adopted) Self-Attention, feed-forward networks, residual connections, layer normalization, embeddings. Problem: parts that the model needs. Before: earlier work, cited in the paper. Proposes: nothing new alone, only their combination. Source: p. 2, Section 2; p. 3, Section 3.1; p. 5, Section 3.4. Evidence: none. Scenes: 04, 07, 09, 10

## Viewer
- Knows: programming, vectors as lists of numbers and as arrows, adding vectors, averages.
- Needs an explanation of: dot product as a measure of match, softmax, query, key and value, vector times matrix, sine and cosine as curves, mean and spread, how a translation is written and measured.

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
9. `heads`: several attention operations at the same time, each with its own weights. Needs: `matrix-form`.
10. `projection`: a learned matrix makes a new vector from a vector, so each head can compare in its own way. Needs: `heads`.
11. `joining`: the results of the heads become one vector again. Needs: `projection`.
12. `position`: attention does not know the order, so a vector for the position is added to the input. Needs: `matrix-form`.
13. `frequency`: curves of different speed show short and long distances. Needs: `position`.
14. `network`: a small network calculates with the vector of each word alone. Needs: `projection`.
15. `residual`: the input is added to the result of a part. Needs: `network`.
16. `normalization`: mean and spread are removed, so sizes stay under control. Needs: `residual`.
17. `encoder`: layers of attention and network read the input. Needs: `joining`, `frequency`, `normalization`.
18. `decoder`: writes one word at a time, and sees only earlier words. Needs: `mask`, `encoder`.
19. `cross-attention`: queries of the decoder meet keys and values of the encoder. Needs: `decoder`.
20. `output`: scores for all words become probabilities. Needs: `softmax`, `decoder`.
21. `transformer`: all these parts together. Needs: `cross-attention`, `output`.
22. `result`: better translation with less training calculation. Needs: `transformer`.
23. `price`: the cost grows with the square of the length. Needs: `matrix-form`.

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
| Multi-Head Attention | essential | several attention operations in parallel | MultiHead(Q, K, V) | p. 4, Section 3.2.2 | `heads` | 05 |
| Head | essential | one of these attention operations | headᵢ | p. 5, Section 3.2.2 | one of the `heads` | 05 |
| Learned projection | essential | multiplication by a matrix that training finds | W | p. 4, Section 3.2.2 | `vector` meets `matrix` | 05 |
| Concatenation | supporting | places vectors next to each other | Concat | p. 5, Section 3.2.2 | joined `vector` | 06 |
| Output projection | supporting | learned matrix that combines the heads | Wᴼ | p. 5, Section 3.2.2 | `matrix` | 06 |
| Embedding | supporting | learned vector for each word | - | p. 5, Section 3.4 | `vector` | 07 |
| Positional Encoding | essential | vector for each position, added to the embedding | PE | p. 6, Section 3.5 | `position` | 07 |
| Frequency | supporting | how often a curve repeats | - | p. 6, Section 3.5 | curves of different speed | 08 |
| ReLU | supporting | negative numbers become 0 | max(0, x) | p. 5, Section 3.3 | cells that become 0 | 09 |
| Position-wise Feed-Forward Network | supporting | matrix, ReLU, matrix, for each word alone | FFN(x) | p. 5, Section 3.3 | one lane for each word | 09 |
| Residual connection | supporting | adds the input of a part to its output | x + Sublayer(x) | p. 3, Section 3.1 | line around a part | 10 |
| Layer normalization | supporting | removes mean and spread of one vector, then learned scale and shift | LayerNorm | p. 3, Section 3.1 | two `vector` rows | 10 |
| Encoder | essential | reads the input sentence | - | p. 3, Section 3.1 | left stack | 11 |
| Decoder | essential | writes the output, one word at a time | - | p. 3, Section 3.1 | right stack | 12 |
| Auto-regressive | supporting | each output becomes part of the next input | - | p. 2, Section 3 | word that moves to the input | 12 |
| Encoder-decoder attention | supporting | queries from the decoder, keys and values from the encoder | - | p. 5, Section 3.2.3 | `grid` with two languages | 12 |
| Linear layer | supporting | matrix that gives a score for each word | Linear | p. 5, Section 3.4 | `matrix` | 13 |
| BLEU | supporting | agreement of word sequences with human translations | BLEU | p. 8, Table 2 | counted words | 14 |
| Floating-point operations | supporting | number of calculations in the training | FLOPs | p. 8, Table 2 | axis of the chart | 14 |
| Recurrent network | background | reads word after word | h_t | p. 2, Section 1 | chain | 01 |
| Convolution | background | combines neighbors | - | p. 2, Section 2 | - | 01 |

## Running example
"the **bat** flew". The word "bat" can be an animal or sports equipment, and one other word decides it. Three words are enough to show every number of the calculation. All inputs are in `scenes/example.py`, with d_k = 4 and values of two numbers, so that they are arrows in a plane. The numbers are invented, and the video says so. The paper uses d_k = d_v = 64 in each of 8 heads, and real vectors have no named directions. Scene 03 shows both sizes side by side.

It grows: one word asks (02, 03), all three words ask (04), two heads (05, 06), another order of the words (07), three words in an encoder (11), and the translation "die Fledermaus flog" (12, 13). "broke" replaces "flew" once, to show that the value decides what arrives. The second half needs more invented inputs: vectors with d_model = 4 and learned matrices. The matrices of head 1 give exactly the queries and keys of scene 03. Two small examples are separate, because the numbers of the sentence would hide the operation: (2, 1) for the Feed-Forward Network (09) and (4, 0, 4, 0) for normalization (10).

Calculated: scores 0, 2, 6. Attention weights without scaling 0.00, 0.02, 0.98. With scaling 0.04, 0.11, 0.84. New arrow for "bat" (3.62, 0.28). With "broke" (0.25, 3.65). Weights in the video have two decimals, so their sum can show 0.99.

## Formal core
- Attention(Q, K, V) = softmax(QKᵀ/√d_k)V. Symbols: one row of Q, K and V for each word; d_k numbers in a query and a key, d_v in a value. Example: 3 words, d_k = 4, d_v = 2. Paper: d_k = d_v = 64. Source: p. 4, Equation 1; p. 5, Section 3.2.2. Scene: 03 for one word and the official form, 04 for all words
- headᵢ = Attention(QWᵢᑫ, KWᵢᴷ, VWᵢⱽ). Symbols: learned matrices of head i. Example: 4 numbers in x, 4 in a query. Paper: 512 and 64. Source: p. 5, Section 3.2.2. Scene: 05
- MultiHead(Q, K, V) = Concat(head₁, ..., head_h)Wᴼ. Example: 2 heads, 2 + 2 numbers. Paper: h = 8, 8 × 64 = 512. Source: p. 5, Section 3.2.2. Scene: 06
- PE(pos, 2i) = sin(pos/10000^(2i/d_model)), and cos for 2i + 1. Symbols: pos is the position, i the pair of dimensions. Source: p. 6, Section 3.5. Scene: 08
- FFN(x) = max(0, xW₁ + b₁)W₂ + b₂. Example: 2, 4, 2 numbers. Paper: 512, 2048, 512. Source: p. 5, Equation 2. Scene: 09
- LayerNorm(x + Sublayer(x)). Symbols: x is the input of the part. Source: p. 3, Section 3.1. Scene: 10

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
| `heads` | results of several heads | grids or rows below each other | yellow | headᵢ |
| `vector` | the numbers of one word | row of cells | gray, white for results | x |
| `matrix` | learned numbers | table of cells | color of what it makes | W |
| `position` | Positional Encoding | violet rows, hands and curves | violet | PE |
| `block` | a part of the Transformer | labeled box, stacked as in Figure 1 | color of its content | - |

## Story
A word such as "bat" means little without its neighbors. Reading word after word can carry the context along, but then every step waits for the one before. What if a word could simply mix in the others? An equal mixture leaves "bat" between both meanings, because words that do not matter count as much as "flew". So the weights must depend on what "bat" needs: this is attention. The query of "bat" meets the key of each word. The dot products give scores, scaling and softmax make attention weights from them, and the values are mixed: Scaled Dot-Product Attention. Because no word waits for another one, all words can do this at once, as one matrix product: Self-Attention. Multi-Head Attention, Positional Encoding and feed-forward networks complete the Transformer, the proposal of the paper. It translated better than earlier models with less training, but the number of attention weights grows with the square of the length.

## Scenes

### Scene 01: Why do we need attention?
- Purpose: makes the viewer ask the central question
- Paper: C1. The first seconds show title, authors and year. The proposal of the paper is named as the possible answer: the Transformer
- Teaches: `context`
- Known: vectors as arrows
- New: recurrent network and convolution (brief definition), Transformer (only the name)
- Depth: supporting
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
- Known: arrows for meanings, average
- New: query, key, value, Attention (demonstrated)
- Depth: core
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
- Known: query, key, value
- New: dot product, softmax, scaling (demonstrated), matrix form (demonstrated)
- Depth: core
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
- Known: Scaled Dot-Product Attention for one word
- New: Self-Attention, mask (demonstrated)
- Depth: core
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

### Scene 05: Multi-Head Attention: heads and learned projections
- Purpose: shows what one set of attention weights cannot do, and where different weights come from
- Paper: C3. The official equation for headᵢ
- Teaches: `heads`, `projection`
- Known: attention weights, Scaled Dot-Product Attention
- New: head (demonstrated), learned projection (demonstrated as vector times matrix)
- Depth: core
- Incoming: `words`, `grid`, `formula`
- Beats:
  1. The row of "bat" lights up: most weight goes to "flew" → more weight for one word is less for the others.
  2. A second `grid` with other weights appears beside the first (`heads`). Names: head 1, head 2, Multi-Head Attention → two operations on the same words.
  3. The vector x of "bat" (`vector`) meets a learned `matrix`. One column after the other gives one number of the query → a query is calculated, and it is the query of scene 03.
  4. The same x meets a second matrix and gives another query. Name: learned projection → different matrices make different heads. Training finds them.
  5. Each head makes queries, keys and values, does the known attention, and has its own weights and output → nothing in the operation itself is new.
  6. headᵢ = Attention(QWᵢ, KWᵢ, VWᵢ) lights up with its matrices → the formula of the paper is this picture.
- Mathematics: xW₁ᑫ = q with all numbers; headᵢ = Attention(QWᵢᑫ, KWᵢᴷ, VWᵢⱽ). Here Q, K and V are the word vectors
- Source: p. 4 and 5, Section 3.2.2. The video does not claim that a real head has a fixed meaning. Invented example
- Outgoing: `heads`
- Next: "bat" now has two results, but the model needs one vector.

### Scene 06: Concatenation and output projection
- Purpose: completes Multi-Head Attention
- Paper: C3. The official equation for MultiHead, and the sizes in the paper
- Teaches: `joining`
- Known: the outputs of two heads, vector times matrix
- New: Concatenation, output projection (demonstrated one after the other)
- Depth: core
- Incoming: `heads`
- Beats:
  1. The results of both heads move next to each other: 2 + 2 = 4 numbers. Name: Concatenation → each half still knows only one head.
  2. The learned `matrix` Wᴼ multiplies the joined vector. The first result is written out → each new number can use both heads. Name: output projection.
  3. The result stands beside the input x: both have 4 numbers → another layer can use it.
  4. MultiHead(Q, K, V) = Concat(head₁, ..., head_h)Wᴼ. Each term lights up with its part of the picture → the definition can be read.
  5. The example stands beside the paper: 2 and 8 heads, 2 and 64 numbers, 4 and 512 numbers → the same operation in its real size.
- Mathematics: MultiHead(Q, K, V) = Concat(head₁, ..., head_h)Wᴼ
- Source: p. 5, Section 3.2.2, sizes and cost. Invented example
- Outgoing: `words`, `grid`
- Next: something is still missing. Exchange two words and look.

### Scene 07: Positional Encoding: the order of the words
- Purpose: shows the price of looking at all words at once, and the repair
- Paper: C4. The encoding is added to the input embeddings
- Teaches: `position`
- Known: attention weights, outputs, vectors of the words
- New: embedding (defined), Positional Encoding (demonstrated)
- Depth: core
- Incoming: `words`, `grid`
- Beats:
  1. "the" and "flew" change places. Rows and columns move, and the output of "bat" stays equal → without a mask and with the same vectors, attention does not see the order.
  2. "bat" stands at two positions with the same `vector` → the model cannot see the difference.
  3. Another vector for each position (`position`) is added → the sums are different. Name: Positional Encoding.
  4. Embedding + Positional Encoding = input, for all three words → this happens once, before the first attention.
- Mathematics: input = embedding + PE
- Source: p. 5, Section 3.4; p. 6, Section 3.5. The exchange follows from the mechanism. Invented embeddings
- Outgoing: `position`
- Next: the numbers are not random. How does the paper choose them?

### Scene 08: Positional Encoding: sine and cosine
- Purpose: makes the formula readable before it appears
- Paper: C4. The authors chose waves. Learned vectors gave nearly the same results
- Teaches: `frequency`
- Known: one vector for each position
- New: sine, cosine, frequency (demonstrated)
- Depth: core
- Incoming: `position`
- Beats:
  1. A hand turns by the same angle for each position. Its height and its distance to the right are two numbers → names: sine and cosine.
  2. Both numbers draw curves. The values at 0, 1 and 2 are the first two columns of the table → the table comes from the hand.
  3. The hand returns to its start → one hand cannot mark many positions.
  4. Three curves with different speeds. Positions 3 and 4 differ in the fast one, 3 and 15 in the slow one → why different frequencies are useful.
  5. The formula appears below the curves. pos and the divisor light up, and i = 0, 32, 64 stand at the curves → each symbol has a picture.
  6. A step of 3 positions turns the hand by the same angle from two starts → why the authors expected relative positions to be easy to learn.
- Mathematics: PE(pos, 2i) = sin(pos/10000^(2i/d_model)); PE(pos, 2i+1) = cos(pos/10000^(2i/d_model))
- Source: p. 6, Section 3.5. Relative positions are a hypothesis of the authors. Learned vectors: p. 9, Table 3 (E)
- Outgoing: `words`, `vector`
- Next: the input is complete. What happens to the results of the attention?

### Scene 09: Feed-Forward Network
- Purpose: explains the second operation of each layer
- Paper: C5. Equation 2
- Teaches: `network`
- Known: vector times matrix, learned numbers
- New: ReLU, Feed-Forward Network, position-wise (demonstrated), bias (brief definition)
- Depth: supporting
- Incoming: `words`, `vector`
- Beats:
  1. A short `vector` (2, 1) meets a `matrix` and becomes longer: (3, −1, −2, 2) → the same operation as before.
  2. Negative numbers become 0. Name: ReLU → without it, two matrices could do no more than one.
  3. A second matrix makes the vector short again. Name and formula FFN(x) → the formula is these three steps.
  4. The three words go through the same matrices in separate lanes. Name: position-wise → attention moves information between words, this network works on each word alone.
- Mathematics: FFN(x) = max(0, xW₁ + b₁)W₂ + b₂. Example: 2, 4 and 2 numbers. Paper: 512, 2048 and 512
- Source: p. 5, Section 3.3, Equation 2. That two matrices without ReLU equal one matrix is general knowledge. Invented example
- Outgoing: `vector`
- Next: the model repeats these operations many times. What does it need for that?

### Scene 10: Residual connection and layer normalization
- Purpose: explains Add & Norm
- Paper: C5. LayerNorm(x + Sublayer(x)), in the order of the paper
- Teaches: `residual`, `normalization`
- Known: Multi-Head Attention and Feed-Forward Network as operations on a vector
- New: residual connection, layer normalization (demonstrated one after the other), standard deviation (brief definition)
- Depth: supporting
- Incoming: `vector`
- Beats:
  1. x goes around the sub-layer and is added to its result: 3 + 1 = 4. Name: residual connection → the sub-layer calculates only a change, and training signals have a direct path.
  2. After many additions, numbers can become large. A vector and one ten times larger stand below each other → the pattern is the same, the size is not.
  3. Subtract the mean, divide by the spread: both become (1, −1, 1, −1). Name: layer normalization → the size is under control. A learned scale and shift follow. It uses one word only.
  4. The formula lights up in three steps beside the `block` with Add & Norm → calculate, add, normalize.
- Mathematics: LayerNorm(v) = γ(v − μ)/σ + β; LayerNorm(x + Sublayer(x))
- Source: p. 3, Section 3.1. Details of layer normalization, its scale and shift, and the benefit for training are general knowledge: He et al. and Ba et al., which the paper cites. Invented example
- Outgoing: `block`
- Next: this is one finished sub-layer. How do they form a model?

### Scene 11: The encoder
- Purpose: shows what one layer and six layers do to three words
- Paper: C1. The left half of Figure 1
- Teaches: `encoder`
- Known: all parts of a layer
- New: encoder layer, encoder (demonstrated)
- Depth: supporting
- Incoming: `block`
- Beats:
  1. Three vectors enter. Lines connect all words in the attention sub-layer, and only equal words in the Feed-Forward Network → exchange, then separate work.
  2. Three vectors of the same length come out → another layer can follow.
  3. Six layers stand above each other, and the pattern of each vector changes → a later layer uses earlier results. Name: encoder.
- Mathematics: none
- Source: p. 3, Section 3.1 and Figure 1. The patterns come from a very small encoder with random matrices
- Outgoing: `block`
- Next: the encoder only reads. What writes the translation?

### Scene 12: The decoder
- Purpose: shows how a translation is written, and where queries, keys and values come from
- Paper: C1. Two uses of attention in the decoder
- Teaches: `decoder`, `cross-attention`
- Known: encoder, mask, Q, K and V
- New: decoder, auto-regressive, encoder-decoder attention (demonstrated)
- Depth: supporting
- Incoming: `block`
- Beats:
  1. The decoder writes "die", and "die" moves into its input. Then "Fledermaus", then "flog" → each word uses the earlier ones. Name: auto-regressive.
  2. Input and output rows are compared → the input is the output, shifted right.
  3. A `grid` for the translated words with crossed cells: Masked Multi-Head Attention → known from scene 04, now with its purpose.
  4. A second grid: queries from the decoder at the left, keys and values from the encoder above. After "die", 0.84 goes to "bat" → the next word is "Fledermaus". Name: encoder-decoder attention.
- Mathematics: none new
- Source: p. 2 and 3, Section 3.1; p. 5, Section 3.2.3. Invented weights
- Outgoing: `block`
- Next: the decoder has a vector. How does it become a word?

### Scene 13: The next word, and the complete Transformer
- Purpose: explains the output, then assembles only known parts
- Paper: C1. Figure 1 with its official names
- Teaches: `output`, `transformer`
- Known: vector times matrix, softmax, all sub-layers
- New: linear layer (demonstrated)
- Depth: supporting
- Incoming: `block`
- Beats:
  1. A vector meets a matrix with one column for each word: scores 1, 4, 2, 1, 0. Name: linear layer → a score for each word.
  2. Softmax makes probabilities. "Fledermaus" gets 0.80, "Schläger" 0.11 → the two meanings of "bat" from scene 01 are two different German words.
  3. The parts of the decoder go to their places, each with one short reminder → Figure 1. Name: Transformer, and what is new.
- Mathematics: softmax(xW)
- Source: p. 3, Figure 1; p. 5, Section 3.4; vocabulary: p. 7, Section 5.1. Invented scores
- Outgoing: `block`
- Next: does a model with attention only translate well?

### Scene 14: Results: BLEU and training cost
- Purpose: gives the evidence, after the measurements are clear
- Paper: C1 and C3. Table 2 and Table 3 (A)
- Teaches: `result`
- Known: the complete model, heads
- New: BLEU, training cost in floating-point operations (demonstrated or defined before the chart)
- Depth: supporting
- Incoming: `block`
- Beats:
  1. Two translations stand below a human one. Equal words and pairs of words are counted → BLEU measures agreement of words, not meaning.
  2. The empty chart gets its axes one after the other → what better and cheaper mean.
  3. Earlier models appear, then the big and the base Transformer → 2.0 BLEU above the best earlier result, about one third of the calculations of ConvS2S. This is not one third of the time.
  4. BLEU for 1 to 32 heads → several heads help, but more is not always better.
- Mathematics: none
- Source: p. 8, Table 2 and Section 6.1; p. 9, Table 3 (A), development set. How BLEU works is general knowledge: Papineni et al., 2002. Invented translations
- Outgoing: `words`, `grid`
- Next: looking at all words has a price.

### Scene 15: The price, and the answer
- Purpose: shows the limits, and answers the central question
- Paper: C1. Table 1, the open questions of the authors, then the contribution with title and authors
- Teaches: `price`
- Known: one attention weight for each pair of words
- New: O(n² · d) (demonstrated)
- Depth: supporting
- Incoming: `words`, `grid`
- Beats:
  1. 3 words need 9 weights, 8 need 64, 16 need 256 → twice as many words, four times as many weights.
  2. O(n² · d) appears, with operations for 100 and 1000 words beside a recurrent layer → cheaper for sentences, expensive for long texts, if every word looks at every word.
  3. "the bat flew" returns. The parts of the model appear beside it, and the arrow of "bat" turns to "animal" → the recap below.
- Mathematics: n² · d and n · d² operations
- Source: p. 6 and 7, Table 1 and Section 4; p. 10, Section 7. The numbers follow from Table 1 without constant factors
- Outgoing: `words`, `plane`, `meaning`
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
