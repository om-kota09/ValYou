"""Chronological split definition, kept free of heavy imports so the API can load it quickly."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Splits:
    train: list[str]
    val: str
    calib: str
    test: str

    def to_dict(self) -> dict:
        return {"train": self.train, "validation": self.val, "calibration": self.calib, "test": self.test}
