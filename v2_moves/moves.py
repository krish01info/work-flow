"""Deterministic pose cues. Times are in seconds, relative to each episode."""
from bisect import bisect_right
from math import isfinite

from art2 import smooth


class Track:
    def __init__(self, library, cues, fade=0.24):
        self.cues = tuple(cues or ())
        if not self.cues or self.cues[0][0] != 0:
            raise ValueError("The first movement must start at zero")
        if not isfinite(fade) or fade <= 0:
            raise ValueError("Expected a positive transition duration")
        self.fade = fade
        self.times = []
        for start, name in self.cues:
            if name not in library:
                raise ValueError(f"Unknown movement: {name}")
            if not isfinite(start) or (self.times and start <= self.times[-1]):
                raise ValueError("Movement times must increase")
            self.times.append(start)

    def sample(self, t, *, centered=False):
        if not isfinite(t) or t < 0:
            raise ValueError("Expected a non-negative playhead time")
        # Anticipate story beats without advancing the gesture's own clock.
        blend_time = t + self.fade / 2 if centered else t
        i = bisect_right(self.times, blend_time) - 1
        start, name = self.cues[i]
        if i == 0:
            return {name: (1.0, t)}
        duration = self.fade
        if i + 1 < len(self.times):
            duration = min(duration, self.times[i + 1] - start)
        weight = smooth(0, duration, blend_time - start)
        previous, old_name = self.cues[i - 1]
        active = {}
        if weight < 1 and old_name != name:
            active[old_name] = (1 - weight, t - previous)
        active[name] = (weight if old_name != name else 1.0, max(0, t - start))
        return active

