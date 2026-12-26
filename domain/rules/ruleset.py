"""Ruleset definitions for the Taiwan 16-tile Mahjong environment.

Use this dataclass to configure environment behavior, including action toggles,
dead-wall reservation mode, scoring profile injection, and rule profile presets.
"""

from __future__ import annotations
import json
from dataclasses import asdict, dataclass, fields
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

import mahjong16_engine


# The engine owns the settings; only the file of a table's own scoring values is read here.
_RULE_PROFILE_KEYS = {*mahjong16_engine.PROFILE_SETTINGS, "scoring_overrides_path"}
_FILE_NAMES = ("scoring_profile", "rule_profile", "scoring_overrides_path")


@dataclass
class Ruleset:
    """Game rules configuration used by `Mahjong16Env`.

    A setting left as None comes from the rule profile, else from the engine's default. The
    engine refuses unusable values and settings that cannot go together.

    Attributes:
      include_flowers: Whether to include flowers in the wall and auto-replace.
      n_players: Number of players; only 4 is supported.
      initial_hand: Initial concealed tiles per player; only 16 is supported.
      allow_chi/pong/gang/hu/ting: Action toggles. `allow_hu` covers both ron and self-draw.
      allow_upstream_gang: Allow an exposed kong on the upstream player's discard.
      allow_immediate_kakan_after_pong: Allow an added kong right after claiming its pong.
      allow_same_tile_discard_after_chi: Allow discarding the just-claimed tile kind.
      allow_other_end_discard_after_chi: Allow discarding the other end of the chow just claimed,
        such as 6 after claiming 3 with 4 and 5.
      allow_same_tile_discard_after_pong: Allow discarding the last copy right after its pong.
      pass_blocks_pong: 過碰. After letting a pong go, a seat may not pong that tile kind until it
        discards.
      allow_open_kong_draw_win: Allow winning with the tile that replaces a kong claimed from
        another seat.
      pass_blocks_wins: 過水. After letting a win go, a seat may not win until it draws a tile
        that does not win and discards.
      dead_wall_mode: 'fixed' or 'gang_plus_one' (one extra reserved per gang).
      dead_wall_base: Base reserved tiles for the dead wall (commonly 16).
      scoring_profile: Key used to load a scoring table from JSON.
      rule_profile: Key used to load a preset from JSON: 'common' or 'no_flowers'.
      base_points: Flat amount in every payment before multiplying tai.
      tai_points: Monetary value per tai point.
      tai_cap: Most tai one payment may count, dealer tai included. None means no limit.
      award_tai: Tai by award name that replace the scoring table's.
      scoring_overrides_path: Optional explicit scoring JSON path.
      randomize_seating_and_dealer: Randomize seat winds and dealer.
      enable_wind_flower_scoring: Enable wind and flower awards.
      enable_flower_wins: Enable flower auto-win detection. Needs `include_flowers`, and is off
        when the caller leaves flowers out.
    """
    include_flowers: bool | None = None
    n_players: int = 4
    initial_hand: int = 16

    # 動作開關
    allow_chi: bool = True
    allow_pong: bool = True
    allow_gang: bool = True
    allow_hu: bool = True
    allow_ting: bool = True
    allow_upstream_gang: bool | None = None
    allow_immediate_kakan_after_pong: bool | None = None
    allow_same_tile_discard_after_chi: bool | None = None
    allow_other_end_discard_after_chi: bool | None = None
    allow_same_tile_discard_after_pong: bool | None = None
    pass_blocks_pong: bool | None = None
    allow_open_kong_draw_win: bool | None = None
    pass_blocks_wins: bool | None = None

    # 殘牌設定
    # - fixed: 固定留 N 張（預設 16）
    # - gang_plus_one: 以 base 為底，每有 1 次槓增加 1 張留置（俗稱「一槓一」）
    dead_wall_mode: str | None = None   # "fixed" | "gang_plus_one"
    dead_wall_base: int | None = None

    # 台數與收付
    scoring_profile: str = "taiwan_base"
    rule_profile: str = "common"
    base_points: int | None = None
    tai_points: int | None = None
    tai_cap: int | None = None
    award_tai: dict[str, int] | None = None
    scoring_overrides_path: str | None = None
    randomize_seating_and_dealer: bool | None = None
    enable_wind_flower_scoring: bool | None = None
    enable_flower_wins: bool | None = None

    def __post_init__(self) -> None:
        profile_name = (self.rule_profile or "common").strip() or "common"
        self._apply_profile(load_rule_profile(profile_name))

    @classmethod
    def from_resolved(cls, values: Mapping[str, Any]) -> Ruleset:
        """Rebuild recorded rules exactly as resolved, without reading any profile file.

        Raises:
          ValueError: When settings are missing, unknown or not fully resolved.
        """
        if values.keys() != {field.name for field in fields(cls)}:
            raise ValueError("Resolved rules must contain every setting and nothing else.")
        rules = cls.__new__(cls)
        for name, value in values.items():
            setattr(rules, name, value)
        rules._apply_profile({})
        if asdict(rules) != dict(values):
            raise ValueError("Resolved rules contain an unusable value.")
        return rules

    def _apply_profile(self, profile: Mapping[str, Any]) -> None:
        """Fill settings left out by the caller, then check every value.

        Raises:
          ValueError: When a value is not usable for its setting.
        """
        profile = dict(profile)
        path = profile.pop("scoring_overrides_path", None)
        if self.scoring_overrides_path is not None:
            path = self.scoring_overrides_path
        self.scoring_overrides_path = _clean_optional_str(path)
        given = {field.name: getattr(self, field.name) for field in fields(self)
                 if field.name not in _FILE_NAMES}
        for name, value in mahjong16_engine.resolve_rules(given, profile).items():
            setattr(self, name, value)


def _clean_optional_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


@lru_cache(maxsize=16)
def load_rule_profile(profile_name: str) -> dict[str, Any]:
    """Load a rule profile, refusing one that would not apply as written.

    Args:
      profile_name: File name without `.json`; an empty name means `common`.

    Raises:
      FileNotFoundError: When no file has that name.
      ValueError: When the file is not valid JSON or has an unknown setting.
    """
    profile_key = (profile_name or "common").strip() or "common"
    path = next((p for p in _candidate_rule_paths(profile_key) if p.is_file()), None)
    if path is None:
        raise FileNotFoundError(
            f"Rule profile '{profile_key}' not found under configs/rules/profiles.")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as error:
        raise ValueError(f"Rule profile {path} is not valid JSON: {error}") from error
    profile = _extract_rule_profile(data, profile_key)
    if not isinstance(profile, Mapping):
        raise ValueError(f"Rule profile {path} must be a JSON object.")
    settings = {key: value for key, value in profile.items() if key != "_comment"}
    unknown = sorted(settings.keys() - _RULE_PROFILE_KEYS)
    if unknown:
        raise ValueError(f"Rule profile {path} has unknown settings: {', '.join(unknown)}")
    return settings


def _candidate_rule_paths(profile_name: str) -> list[Path]:
    configs_dir = _project_root() / "configs"
    return [
        configs_dir / "rules" / "profiles" / f"{profile_name}.json",
        configs_dir / "rules" / f"{profile_name}.json",
        # Legacy flat layout (configs/<profile>.json) for early exports.
        configs_dir / f"{profile_name}.json",
    ]


def _extract_rule_profile(data: Any, profile_name: str) -> Any:
    """Return the named entry of a multi-profile file, or the whole file."""
    if isinstance(data, Mapping):
        profiles = data.get("profiles")
        if isinstance(profiles, Mapping) and profile_name in profiles:
            return profiles[profile_name]
        if profile_name in data:
            return data[profile_name]
    return data


def _project_root() -> Path:
    try:
        return Path(__file__).resolve().parent.parent.parent
    except Exception:
        return Path.cwd()
