"""Deterministic 2D simplex noise and fractal sums for outdoor generators."""

import math

GRADIENTS = ((1, 1), (-1, 1), (1, -1), (-1, -1), (1, 0), (-1, 0), (0, 1), (0, -1))
F2 = .5 * (math.sqrt(3) - 1)
G2 = (3 - math.sqrt(3)) / 6


class Simplex:
    """Gustavson's 2D simplex noise with a permutation drawn from a stream."""

    def __init__(self, rng):
        table = rng.shuffle(list(range(256)))
        self.perm = table + table

    def noise(self, x, y):
        s = (x + y) * F2
        i, j = math.floor(x + s), math.floor(y + s)
        t = (i + j) * G2
        x0, y0 = x - (i - t), y - (j - t)
        i1, j1 = (1, 0) if x0 > y0 else (0, 1)
        x1, y1 = x0 - i1 + G2, y0 - j1 + G2
        x2, y2 = x0 - 1 + 2 * G2, y0 - 1 + 2 * G2
        ii, jj = i & 255, j & 255
        total = 0.0
        for dx, dy, gi in ((x0, y0, self.perm[ii + self.perm[jj]]),
                           (x1, y1, self.perm[ii + i1 + self.perm[jj + j1]]),
                           (x2, y2, self.perm[ii + 1 + self.perm[jj + 1]])):
            falloff = .5 - dx * dx - dy * dy
            if falloff > 0:
                gx, gy = GRADIENTS[gi % 8]
                falloff *= falloff
                total += falloff * falloff * (gx * dx + gy * dy)
        return 70 * total  # roughly in [-1, 1]

    def fractal(self, x, y, octaves=4, lacunarity=2.0, gain=.5):
        """Fractal Brownian motion normalized to roughly [-1, 1]."""
        total, amplitude, frequency, norm = 0.0, 1.0, 1.0, 0.0
        for _ in range(octaves):
            total += self.noise(x * frequency, y * frequency) * amplitude
            norm += amplitude
            amplitude *= gain
            frequency *= lacunarity
        return total / norm
