"""The running example: "the bat flew". The numbers are invented for teaching. All other numbers are calculated from them."""
import numpy as np

WORDS = ["the", "bat", "flew"]
Q = np.array([[0, 1, 1, 0], [2, 0, 2, 0], [1, 1, 1, 0]])  # One query for each word, d_k = 4.
K = np.array([[0, 1, 0, 1], [1, 0, 0, 1], [2, 1, 1, 0]])
V = np.array([[0.4, 1.2], [2, 2], [4, 0]])  # First number: like an animal. Second number: like sports equipment.
V_BROKE = np.array([0, 4])  # The value of "broke", which replaces "flew". Its key is the same.

ASKING = 1  # The word "bat".
D_K, D_V = K.shape[1], V.shape[1]
PAPER_D_K = PAPER_D_V = 64  # Sizes of the paper, for each of its 8 heads: p. 5, Section 3.2.2.


def softmax(scores):
    powers = np.exp(scores - np.max(scores, axis=-1, keepdims=True))
    return powers / powers.sum(axis=-1, keepdims=True)


SCORES = K @ Q[ASKING]
RAW_WEIGHTS = softmax(SCORES)
WEIGHTS = softmax(SCORES / np.sqrt(D_K))
MEAN = V.mean(axis=0)
OUTPUT = WEIGHTS @ V
OUTPUT_BROKE = WEIGHTS @ np.array([V[0], V[1], V_BROKE])
