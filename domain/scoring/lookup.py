from __future__ import annotations
import json
import os
from functools import lru_cache
from pathlib import Path

from mahjong16_engine import AWARDS

from .score_types import ScoringTable


@lru_cache(maxsize=16)
def load_scoring_assets(profile_name: str, override_path: str | None = None) -> ScoringTable:
    """Load a scoring profile and labels from JSON, never substituting another table.

    ``override_path`` (or env var ``MAHJONG16_SCORING_JSON``) names the only file to read.
    Without either, the profile's own file under ``configs/scoring/profiles/`` is used.

    JSON shapes supported:
      - { "profiles": { "<profile>": {...} }, "labels": {...} }
      - { "<profile>": {...}, "labels": {...} }
      - { "<profile key>": <int>, ... }  # per-profile export

    Args:
      profile_name: Profile key to load (e.g., 'taiwan_base').
      override_path: Optional explicit JSON file path.

    Returns:
      ScoringTable with values and labels for the profile.

    Raises:
      FileNotFoundError: When the requested file or profile does not exist.
      ValueError: When the file is not valid JSON, has no table for the profile, or
        has a scoring key without a label or an award the engine does not have.
    """
    path_str = override_path or os.environ.get("MAHJONG16_SCORING_JSON")
    if path_str:
        candidates = [Path(path_str)]
    else:
        configs_dir = _project_root() / "configs"
        candidates = [
            configs_dir / "scoring" / "profiles" / f"{profile_name}.json",
            # Older layouts of the same profile.
            configs_dir / "profiles" / f"{profile_name}.json",
            configs_dir / f"{profile_name}.json",
        ]
    path = next((p for p in candidates if p.is_file()), None)
    if path is None:
        raise FileNotFoundError(
            f"Scoring table for profile '{profile_name}' not found at {candidates[0]}.")
    table, labels = _extract_table_and_labels(_read_json(path), profile_name)
    if not isinstance(table, dict):
        raise ValueError(f"{path} has no scoring table for profile '{profile_name}'.")
    resolved = _resolve_labels(profile_name, table, labels)
    unknown = sorted(set(table) - set(AWARDS))
    if unknown:
        raise ValueError(f"{path} has unknown awards: {', '.join(unknown)}")
    return ScoringTable(values=table, labels=resolved)


def _read_json(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError as error:
        raise ValueError(f"{path} is not valid JSON: {error}") from error


def _project_root() -> Path:
    try:
        return Path(__file__).resolve().parent.parent.parent
    except Exception:
        return Path.cwd()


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
            "Provide labels in the same JSON or update configs/labels.json."
        )

    missing = [key for key in table.keys() if not str(resolved.get(key, "")).strip()]
    if missing:
        missing_str = ", ".join(sorted(missing))
        raise ValueError(
            f"Scoring labels missing entries for profile '{profile_name}': {missing_str}. "
            "Update configs/labels.json or include labels alongside the profile."
        )

    return resolved


@lru_cache(maxsize=1)
def _load_default_labels() -> dict[str, str]:
    configs_dir = _project_root() / "configs"
    scoring_dir = configs_dir / "scoring"
    path = scoring_dir / "labels.json"
    if not path.is_file():
        legacy = configs_dir / "labels.json"
        if not legacy.is_file():
            return {}
        path = legacy
    data = _read_json(path)
    return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}
