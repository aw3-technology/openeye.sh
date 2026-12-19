"""Constant-velocity Kalman filter over (cx, cy, aspect, height) — pure numpy.

This is the same motion model ByteTrack / DeepSORT use: an 8-dim state
``[cx, cy, a, h, vx, vy, va, vh]`` where ``a = w / h``. Process and
measurement noise scale with the box height so the filter behaves the same
for normalized (0-1) and pixel coordinates.
"""

from __future__ import annotations

import numpy as np

_STD_POSITION = 1.0 / 20
_STD_VELOCITY = 1.0 / 160


class KalmanFilterXYAH:
    ndim = 4

    def __init__(self) -> None:
        dt = 1.0
        self._motion = np.eye(2 * self.ndim)
        for i in range(self.ndim):
            self._motion[i, self.ndim + i] = dt
        self._update = np.eye(self.ndim, 2 * self.ndim)

    def initiate(self, measurement: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        mean = np.r_[measurement, np.zeros(self.ndim)]
        h = measurement[3]
        std = [
            2 * _STD_POSITION * h,
            2 * _STD_POSITION * h,
            1e-2,
            2 * _STD_POSITION * h,
            10 * _STD_VELOCITY * h,
            10 * _STD_VELOCITY * h,
            1e-5,
            10 * _STD_VELOCITY * h,
        ]
        return mean, np.diag(np.square(std))

    def predict(
        self, mean: np.ndarray, cov: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray]:
        h = mean[3]
        std = [
            _STD_POSITION * h,
            _STD_POSITION * h,
            1e-2,
            _STD_POSITION * h,
            _STD_VELOCITY * h,
            _STD_VELOCITY * h,
            1e-5,
            _STD_VELOCITY * h,
        ]
        q = np.diag(np.square(std))
        mean = self._motion @ mean
        cov = self._motion @ cov @ self._motion.T + q
        return mean, cov

    def project(
        self, mean: np.ndarray, cov: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray]:
        h = mean[3]
        std = [_STD_POSITION * h, _STD_POSITION * h, 1e-1, _STD_POSITION * h]
        r = np.diag(np.square(std))
        return self._update @ mean, self._update @ cov @ self._update.T + r

    def update(
        self, mean: np.ndarray, cov: np.ndarray, measurement: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray]:
        proj_mean, proj_cov = self.project(mean, cov)
        # K = P H^T S^-1, solved without an explicit inverse.
        gain = np.linalg.solve(proj_cov, (cov @ self._update.T).T).T
        innovation = measurement - proj_mean
        mean = mean + gain @ innovation
        cov = cov - gain @ proj_cov @ gain.T
        return mean, cov
