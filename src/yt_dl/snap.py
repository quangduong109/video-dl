"""Move a cut point to where the music actually changes."""

import subprocess
from pathlib import Path

import numpy as np

_SR, _FRAME, _HOP = 16000, 1024, 160
_SEARCH = 2.0  # how far a cut point may move, seconds
_SIDE = 4.0  # audio compared on each side of a candidate, seconds
_MIN_SCORE = 1.0  # below this the sound is essentially unchanged
_MIN_RATIO = 1.2  # a change must stand out from its surroundings
_BEAT_REACH = 0.4  # how far after a change to look for the first beat


def _decode(path: Path, start: float, length: float) -> np.ndarray:
    done = subprocess.run(
        [
            "ffmpeg", "-v", "error", "-ss", str(start), "-t", str(length),
            "-i", str(path), "-map", "0:a:0", "-ac", "1", "-ar", str(_SR),
            "-f", "f32le", "-",
        ],
        capture_output=True,
    )
    if done.returncode:
        raise ValueError(done.stderr.decode(errors="replace").strip())
    return np.frombuffer(done.stdout, np.float32)


def _bands(samples: np.ndarray) -> np.ndarray:
    """Log energy in frequency bands, one row every 10 ms."""
    padded = np.pad(samples, (_FRAME // 2, _FRAME // 2))
    frames = np.lib.stride_tricks.sliding_window_view(padded, _FRAME)[::_HOP]
    spec = np.abs(np.fft.rfft(frames * np.hanning(_FRAME), axis=1))
    edges = np.unique(np.geomspace(3, _FRAME // 2, 33).astype(int))
    return np.log1p(
        np.stack([spec[:, a:b].sum(1) for a, b in zip(edges, edges[1:])], axis=1)
    )


def snap(path: str | Path, time: float, is_start: bool) -> float:
    """Return the musical change near time, or time itself if there is none.

    A start point is then moved onto the first beat after the change.
    """
    first = max(0.0, time - _SEARCH - _SIDE)
    bands = _bands(_decode(Path(path), first, time + _SEARCH + _SIDE - first))
    side = int(_SIDE * _SR / _HOP)
    short = side // 4  # accept less context near the file's edges
    times, scores = [], []
    for i in range(short, len(bands) - short):
        before = bands[max(0, i - side) : i].mean(0)
        after = bands[i : i + side].mean(0)
        times.append(first + i * _HOP / _SR)
        scores.append(float(np.linalg.norm(before - after)))
    near = [i for i, t in enumerate(times) if abs(t - time) <= _SEARCH]
    if not near:
        return time
    best = max(near, key=scores.__getitem__)
    if scores[best] < max(_MIN_SCORE, _MIN_RATIO * float(np.median(scores))):
        return time
    change = times[best]
    if not is_start:
        return change

    flux = np.r_[0.0, np.maximum(np.diff(bands, axis=0), 0).sum(1)]
    threshold = np.percentile(flux, 95)
    frame = int(round((change - first) * _SR / _HOP))
    for k in range(frame, min(frame + int(_BEAT_REACH * _SR / _HOP), len(flux) - 1)):
        if flux[k] > threshold and flux[k] >= flux[k - 1] and flux[k] > flux[k + 1]:
            # Start a hair early so the attack of the beat is not clipped.
            return max(change, first + k * _HOP / _SR - 0.03)
    return change


_SHIFT = 0.7  # how far a join may move to land on the beat, seconds
_COMPARE = 6.0  # how much of the following music is compared, seconds
_MIN_HIT = 3.0  # weaker than this is not a drum hit or a new note


def _onsets(path: Path, start: float, length: float) -> np.ndarray:
    """Where notes and drum hits begin, per frequency band, every 10 ms."""
    bands = _bands(_decode(path, start, length))
    # The silence padded around the clip looks like a hit: drop those frames.
    edge = _FRAME // 2 // _HOP + 1
    return np.maximum(np.diff(bands[edge:-edge], axis=0), 0)


def align(path: str | Path, leave: float, enter: float) -> tuple[float, float]:
    """Adjust `leave` so that jumping from it to `enter` stays on the beat.

    The music that would have followed `leave` should hit in the same places as
    the music that follows `enter`. Returns (new leave time, match from 0 to 1);
    a match of 0 means there was nothing to line up and `leave` is unchanged.
    """
    path = Path(path)
    first = max(0.0, leave - _SHIFT)
    here = _onsets(path, first, _COMPARE + 2 * _SHIFT)
    there = _onsets(path, enter, _COMPARE)
    frame = _HOP / _SR
    size = min(len(there), len(here) - int(2 * _SHIFT / frame))
    if size < int(2.0 / frame):  # too close to the end of the file
        return leave, 0.0
    if there[:size].sum(1).max() < _MIN_HIT:  # a drone or silence: no beat
        return leave, 0.0
    target = there[:size] - there[:size].mean()
    best_score, best_match, best_time = 0.0, 0.0, leave
    for i in range(len(here) - size + 1):
        time = first + i * frame
        if abs(time - leave) > _SHIFT:
            continue
        part = here[i : i + size] - here[i : i + size].mean()
        norm = float(np.linalg.norm(part) * np.linalg.norm(target))
        match = float((part * target).sum()) / norm if norm > 1e-6 else 0.0
        score = match - 0.03 * abs(time - leave)  # prefer the smaller move
        if score > best_score:
            best_score, best_match, best_time = score, match, time
    if best_match < 0.1:
        return leave, 0.0
    return best_time, min(best_match, 1.0)
