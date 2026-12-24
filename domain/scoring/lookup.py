from __future__ import annotations
import json
import os
from functools import lru_cache
from pathlib import Path

from mahjong16_engine import AWARDS

from .score_types import ScoringTable


_SCORING_DIR = Path(__file__).resolve().parents[2] / "configs" / "scoring"


@lru_cache(maxsize=16)
def load_scoring_assets(profile_name: str, override_path: str | None = None) -> ScoringTable:
    """Load the tai for each award and their labels from JSON.

    Reads ``override_path``, else the ``MAHJONG16_SCORING_JSON`` environment variable, else
    ``configs/scoring/profiles/<profile_name>.json``.

    JSON shapes supported:
      - { "profiles": { "<profile>": {...} }, "labels": {...} }
      - { "<profile>": {...}, "labels": {...} }
      - { "<profile key>": <int>, ... }  # per-profile export

    Raises:
      FileNotFoundError: When the file does not exist. No other table is used in its place.
      ValueError: When the profile is missing or names an award the engine does not have.
    """
    override = override_path or os.environ.get("MAHJONG16_SCORING_JSON")
    path = Path(override) if override else _SCORING_DIR / "profiles" / f"{profile_name}.json"
    if not path.is_file():
        raise FileNotFoundError(f"Scoring table not found: {path}")
    table, labels = _extract_table_and_labels(
        json.loads(path.read_text(encoding="utf-8")), profile_name)
    if not isinstance(table, dict):
        raise ValueError(f"Scoring profile '{profile_name}' missing in {path}")
    unknown = sorted(set(table) - set(AWARDS))
    if unknown:
        raise ValueError(f"Unknown awards in {path}: {', '.join(unknown)}")
    return ScoringTable(values=table, labels=_resolve_labels(profile_name, table, labels))


def _extract_table_and_labels(data: object, profile_name: str):
    table = None
    labels = None
    if isinstance(data, dict):
        profiles = data.get("profiles")
        if isinstance(profiles, dict):
            candidate = profiles.get(profile_name)
            if isinstance(candidate, dict):
                table = candidate
        if table is None:
            direct = data.get(profile_name)
            if isinstance(direct, dict):
                table = direct
        if table is None and data and all(isinstance(v, (int, float)) for v in data.values()):
            table = data
        labels_candidate = data.get("labels")
        if isinstance(labels_candidate, dict):
            labels = labels_candidate
    return table, labels


def _resolve_labels(profile_name: str, table: dict[str, object], explicit_labels: dict[str, object] | None) -> dict[str, str]:
    resolved: dict[str, str]
    if explicit_labels:
        resolved = {str(k): str(v) for k, v in explicit_labels.items()}
    else:
        resolved = _load_default_labels()

    if not resolved:
        raise ValueError(
            f"Scoring labels missing for profile '{profile_name}'. "
            "Provide labels in the same JSON or update configs/scoring/labels.json."
        )

    missing = [key for key in table.keys() if not str(resolved.get(key, "")).strip()]
    if missing:
        missing_str = ", ".join(sorted(missing))
        raise ValueError(
            f"Scoring labels missing entries for profile '{profile_name}': {missing_str}. "
            "Update configs/scoring/labels.json or include labels alongside the profile."
        )

    return resolved


@lru_cache(maxsize=1)
def _load_default_labels() -> dict[str, str]:
    return json.loads((_SCORING_DIR / "labels.json").read_text(encoding="utf-8"))
