"""ByteTrack-style multi-object tracker (Kalman + IoU, two-stage matching).

Pure numpy. Works on OpenEye detection dicts::

    {"label": "person", "confidence": 0.91,
     "bbox": {"x": 0.1, "y": 0.2, "w": 0.3, "h": 0.4}}

Coordinates may be normalized (0-1, as the adapters emit) or pixels — IoU
and the Kalman noise model are scale invariant.

Algorithm (Zhang et al., "ByteTrack", ECCV 2022):

1. Split detections into high (``>= high_thresh``) and low score sets.
2. Predict every tracked + lost track with the Kalman filter.
3. Associate high detections to tracked + lost tracks by IoU.
4. Associate low detections to the remaining *tracked* tracks (recovers
   occluded / blurred objects whose score dipped).
5. Unconfirmed tracks (seen once) get a match against leftover high dets.
6. Unmatched tracks become lost; lost longer than ``track_buffer`` frames
   are removed. Leftover high detections above ``new_track_thresh`` start
   new tracks.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from enum import Enum

import numpy as np

from openeye_ai.tracking.kalman import KalmanFilterXYAH
from openeye_ai.tracking.matching import iou_matrix, linear_assignment


class TrackState(str, Enum):
    NEW = "new"
    TRACKED = "tracked"
    LOST = "lost"
    REMOVED = "removed"


def _bbox_to_xyxy(bbox: dict) -> np.ndarray:
    x, y = float(bbox.get("x", 0.0)), float(bbox.get("y", 0.0))
    return np.array(
        [x, y, x + float(bbox.get("w", 0.0)), y + float(bbox.get("h", 0.0))]
    )


def _xyxy_to_xyah(b: np.ndarray) -> np.ndarray:
    w, h = b[2] - b[0], b[3] - b[1]
    h = max(h, 1e-6)
    return np.array([b[0] + w / 2, b[1] + h / 2, w / h, h])


def _xyah_to_xyxy(m: np.ndarray) -> np.ndarray:
    cx, cy, a, h = m[:4]
    w = a * h
    return np.array([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2])


@dataclass
class Track:
    track_id: int
    label: str
    score: float
    mean: np.ndarray
    cov: np.ndarray
    state: TrackState = TrackState.NEW
    is_activated: bool = False
    hits: int = 1
    start_frame: int = 0
    frame_id: int = 0
    detection: dict = field(default_factory=dict)

    @property
    def xyxy(self) -> np.ndarray:
        return _xyah_to_xyxy(self.mean)


class ByteTracker:
    """Multi-object tracker. Call :meth:`update` once per frame.

    Parameters
    ----------
    high_thresh:
        Detections at or above this score take part in the first association.
    low_thresh:
        Detections below this score are ignored entirely.
    new_track_thresh:
        Minimum score for an unmatched detection to start a new track.
    match_thresh:
        Maximum ``1 - IoU`` cost for the first association.
    track_buffer:
        Frames a lost track is kept around for re-identification
        (scaled by ``frame_rate / 30`` as in the reference implementation).
    class_aware:
        Only associate detections and tracks that share the same label.
    """

    def __init__(
        self,
        *,
        high_thresh: float = 0.5,
        low_thresh: float = 0.1,
        new_track_thresh: float = 0.6,
        match_thresh: float = 0.8,
        second_match_thresh: float = 0.5,
        unconfirmed_match_thresh: float = 0.7,
        track_buffer: int = 30,
        frame_rate: float = 30.0,
        class_aware: bool = True,
    ) -> None:
        self.high_thresh = high_thresh
        self.low_thresh = low_thresh
        self.new_track_thresh = new_track_thresh
        self.match_thresh = match_thresh
        self.second_match_thresh = second_match_thresh
        self.unconfirmed_match_thresh = unconfirmed_match_thresh
        self.max_time_lost = max(1, int(round(frame_rate / 30.0 * track_buffer)))
        self.class_aware = class_aware
        self.kf = KalmanFilterXYAH()
        self.reset()

    # ── public API ────────────────────────────────────────────────────

    def reset(self) -> None:
        self.frame_id = 0
        self._next_id = 1
        self.tracked: list[Track] = []
        self.lost: list[Track] = []

    @property
    def active_tracks(self) -> list[Track]:
        return [t for t in self.tracked if t.is_activated]

    def update(self, detections: list[dict]) -> list[dict]:
        """Feed one frame of detections; return the tracked ones.

        Each returned dict is a shallow copy of the input detection with an
        integer ``track_id`` added. Detections that are not (yet) assigned to
        a confirmed track are omitted.
        """
        self.frame_id += 1
        dets = [
            d for d in detections if float(d.get("confidence", 1.0)) >= self.low_thresh
        ]
        scores = np.array([float(d.get("confidence", 1.0)) for d in dets])
        high_idx = [i for i, s in enumerate(scores) if s >= self.high_thresh]
        low_idx = [i for i, s in enumerate(scores) if s < self.high_thresh]
        boxes = [_bbox_to_xyxy(d.get("bbox", {})) for d in dets]

        unconfirmed = [t for t in self.tracked if not t.is_activated]
        confirmed = [t for t in self.tracked if t.is_activated]
        pool = confirmed + self.lost

        for t in pool + unconfirmed:
            if t.state != TrackState.TRACKED:
                t.mean[7] = 0.0  # freeze height velocity while lost
            t.mean, t.cov = self.kf.predict(t.mean, t.cov)

        activated: list[Track] = []
        refound: list[Track] = []
        newly_lost: list[Track] = []
        removed: list[Track] = []

        # Stage 1: high-score detections vs tracked + lost tracks.
        cost = self._cost(
            pool, [dets[i] for i in high_idx], [boxes[i] for i in high_idx]
        )
        # ByteTrack fuses the score into the first-stage cost.
        if cost.size:
            cost = 1.0 - (1.0 - cost) * scores[high_idx][None, :]
        matches, u_track, u_high = linear_assignment(cost, self.match_thresh)
        for ti, dj in matches:
            t = pool[ti]
            di = high_idx[dj]
            self._apply(t, dets[di], boxes[di])
            (activated if t.state == TrackState.TRACKED else refound).append(t)
            t.state = TrackState.TRACKED

        # Stage 2: low-score detections vs still-unmatched *tracked* tracks.
        remaining = [pool[i] for i in u_track if pool[i].state == TrackState.TRACKED]
        cost = self._cost(
            remaining, [dets[i] for i in low_idx], [boxes[i] for i in low_idx]
        )
        matches, u_rem, _ = linear_assignment(cost, self.second_match_thresh)
        for ti, dj in matches:
            t = remaining[ti]
            di = low_idx[dj]
            self._apply(t, dets[di], boxes[di])
            activated.append(t)
        for ti in u_rem:
            t = remaining[ti]
            t.state = TrackState.LOST
            newly_lost.append(t)

        # Stage 3: unconfirmed tracks vs leftover high detections.
        left_high = [high_idx[j] for j in u_high]
        cost = self._cost(
            unconfirmed, [dets[i] for i in left_high], [boxes[i] for i in left_high]
        )
        if cost.size:
            cost = 1.0 - (1.0 - cost) * scores[left_high][None, :]
        matches, u_unconf, u_new = linear_assignment(
            cost, self.unconfirmed_match_thresh
        )
        for ti, dj in matches:
            t = unconfirmed[ti]
            di = left_high[dj]
            self._apply(t, dets[di], boxes[di])
            self._confirm(t)
            t.state = TrackState.TRACKED
            activated.append(t)
        for ti in u_unconf:
            unconfirmed[ti].state = TrackState.REMOVED
            removed.append(unconfirmed[ti])

        # Start new tracks.
        for j in u_new:
            di = left_high[j]
            if scores[di] < self.new_track_thresh:
                continue
            t = self._start(dets[di], boxes[di])
            activated.append(t)

        # Expire lost tracks.
        still_lost = []
        for t in self.lost + newly_lost:
            if t.state == TrackState.TRACKED:
                continue
            if self.frame_id - t.frame_id > self.max_time_lost:
                t.state = TrackState.REMOVED
                removed.append(t)
            else:
                still_lost.append(t)

        tracked = [t for t in self.tracked if t.state == TrackState.TRACKED]
        seen = {id(t) for t in tracked}
        for t in activated + refound:
            if id(t) not in seen:
                tracked.append(t)
                seen.add(id(t))
        self.tracked = tracked
        self.lost = [t for t in still_lost if id(t) not in seen]
        self._dedupe()

        out = []
        for t in self.tracked:
            if t.is_activated and t.frame_id == self.frame_id:
                d = dict(t.detection)
                d["track_id"] = t.track_id
                out.append(d)
        return out

    # ── internals ─────────────────────────────────────────────────────

    def _cost(
        self, tracks: list[Track], dets: list[dict], boxes: list[np.ndarray]
    ) -> np.ndarray:
        if not tracks or not dets:
            return np.zeros((len(tracks), len(dets)))
        tb = np.stack([t.xyxy for t in tracks])
        db = np.stack(boxes)
        cost = 1.0 - iou_matrix(tb, db)
        if self.class_aware:
            tl = np.array([t.label for t in tracks], dtype=object)
            dl = np.array([d.get("label", "") for d in dets], dtype=object)
            cost[tl[:, None] != dl[None, :]] = 1.0 + 1e-3
        return cost

    def _apply(self, t: Track, det: dict, box: np.ndarray) -> None:
        t.mean, t.cov = self.kf.update(t.mean, t.cov, _xyxy_to_xyah(box))
        t.score = float(det.get("confidence", 1.0))
        t.label = det.get("label", t.label)
        t.detection = copy.copy(det)
        t.hits += 1
        t.frame_id = self.frame_id

    def _start(self, det: dict, box: np.ndarray) -> Track:
        mean, cov = self.kf.initiate(_xyxy_to_xyah(box))
        t = Track(
            track_id=0,  # assigned on confirmation so IDs stay contiguous
            label=det.get("label", ""),
            score=float(det.get("confidence", 1.0)),
            mean=mean,
            cov=cov,
            state=TrackState.TRACKED,
            start_frame=self.frame_id,
            frame_id=self.frame_id,
            detection=copy.copy(det),
        )
        # Tracks born on the very first frame are confirmed immediately,
        # as in the reference implementation; later ones need a 2nd hit.
        if self.frame_id == 1:
            self._confirm(t)
        return t

    def _confirm(self, t: Track) -> None:
        t.is_activated = True
        t.track_id = self._next_id
        self._next_id += 1

    def _dedupe(self) -> None:
        """Drop lost tracks that overlap a tracked one almost entirely."""
        if not self.tracked or not self.lost:
            return
        iou = iou_matrix(
            np.stack([t.xyxy for t in self.tracked]),
            np.stack([t.xyxy for t in self.lost]),
        )
        drop = set(np.nonzero((iou > 0.85).any(axis=0))[0].tolist())
        self.lost = [t for j, t in enumerate(self.lost) if j not in drop]
