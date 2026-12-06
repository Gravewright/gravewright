"""Versioned randomness for procedural dungeons.

Python's ``random`` helpers only guarantee ``random()`` across versions, so the
generator uses its own PCG32 (XSH RR) streams. Each pipeline stage draws from a
stream named after the stage, so changing one stage's options never moves the
results of another. Identifiers are UUIDv5 values derived from the project ID
and a stable generation path.
"""

import hashlib
import uuid

MASK64 = (1 << 64) - 1
MULTIPLIER = 6364136223846793005
# A fixed namespace keeps derived identifiers stable across releases.
NAMESPACE = uuid.UUID("4f0e2c9a-5b77-5d0e-9a4c-6d2f3b1e8a70")


class Stream:
    """One PCG32 sequence; every method consumes a deterministic number of draws."""

    def __init__(self, seed, sequence):
        self.state = 0
        self.increment = ((sequence << 1) | 1) & MASK64
        self.next32()
        self.state = (self.state + seed) & MASK64
        self.next32()

    def next32(self):
        old = self.state
        self.state = (old * MULTIPLIER + self.increment) & MASK64
        shifted = (((old >> 18) ^ old) >> 27) & 0xFFFFFFFF
        rotation = old >> 59
        return ((shifted >> rotation) | (shifted << ((-rotation) & 31))) & 0xFFFFFFFF

    def below(self, bound):
        """An unbiased integer in ``[0, bound)``."""
        if not isinstance(bound, int) or bound <= 0:
            raise ValueError("bound must be a positive integer")
        threshold = (1 << 32) % bound
        while True:
            value = self.next32()
            if value >= threshold:
                return value % bound

    def between(self, low, high):
        """An integer in ``[low, high]``."""
        if high < low:
            raise ValueError("empty range")
        return low + self.below(high - low + 1)

    def random(self):
        return self.next32() / 4294967296

    def chance(self, probability):
        return self.random() < probability

    def choice(self, values):
        return values[self.below(len(values))]

    def shuffle(self, values):
        for index in range(len(values) - 1, 0, -1):
            other = self.below(index + 1)
            values[index], values[other] = values[other], values[index]
        return values


def stream(generator, seed, name):
    """A named stream for one generator version, seed and pipeline stage."""
    digest = hashlib.sha256(f"{generator}\x00{seed}\x00{name}".encode()).digest()
    return Stream(int.from_bytes(digest[:8], "big"), int.from_bytes(digest[8:16], "big"))


def element_id(project_id, path):
    """A stable identity: the same seed in two projects yields distinct IDs."""
    return str(uuid.uuid5(NAMESPACE, f"{project_id}/{path}"))
