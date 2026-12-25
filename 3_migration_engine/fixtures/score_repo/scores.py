import numpy as np


def score(x, w):
    if len(x) != len(w):
        raise ValueError("length_mismatch: %d != %d" % (len(x), len(w)))
    return float(np.dot(np.asarray(x, dtype=float), np.asarray(w, dtype=float)))
