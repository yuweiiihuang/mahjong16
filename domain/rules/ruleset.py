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


_RULE_PROFILE_KEYS = {
    "include_flowers",
    "dead_wall_mode",
    "dead_wall_base",
    "scoring_overrides_path",
    "randomize_seating_and_dealer",
    "enable_wind_flower_scoring",
    "enable_flower_wins",
}


@dataclass
class Ruleset:
    """Game rules configuration used by `Mahjong16Env`.

    Attributes:
      include_flowers: Whether to include flowers in the wall and auto-replace.
      n_players: Number of players (default 4).
      initial_hand: Initial concealed tiles per player (16 for Taiwan variant).
      allow_chi/pong/gang/hu/ting: Action toggles. `allow_hu` covers both ron and self-draw.
      allow_upstream_gang: Allow an exposed kong on the upstream player's discard.
      allow_immediate_kakan_after_pong: Allow added kongs before the next normal draw.
      allow_same_tile_discard_after_chi: Allow discarding the just-claimed tile kind.
      dead_wall_mode: 'fixed' or 'gang_plus_one' (one extra reserved per gang).
      dead_wall_base: Base reserved tiles for the dead wall (commonly 16).
      scoring_profile: Key used to load a scoring table from JSON.
      rule_profile: Key used to load rule toggles (winds, flowers, overrides) from JSON.
      base_points: Flat amount each opponent pays before multiplying tai.
      tai_points: Monetary value per tai point.
      scoring_overrides_path: Optional explicit scoring JSON path (defaults from rule profile).
      randomize_seating_and_dealer: Randomize seat winds/dealer (defaults from rule profile).
      enable_wind_flower_scoring: Enable wind/flower scoring (defaults from rule profile).
      enable_flower_wins: Enable flower auto-win detection (defaults from rule profile).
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
    allow_upstream_gang: bool = False
    allow_immediate_kakan_after_pong: bool = False
    allow_same_tile_discard_after_chi: bool = False

    # 殘牌設定
    # - fixed: 固定留 N 張（預設 16）
    # - gang_plus_one: 以 base 為底，每有 1 次槓增加 1 張留置（俗稱「一槓一」）
    dead_wall_mode: str | None = None   # "fixed" | "gang_plus_one"
    dead_wall_base: int | None = None   # 預設保留 16 張殘牌

    # ====== 新增：混合式台數計算設定 ======
    scoring_profile: str = "taiwan_base"
    rule_profile: str = "common"
    base_points: int = 100
    tai_points: int = 20
    # 風位/莊家與花牌相關設定（預設由 rule_profile 提供，可個別覆寫）
    # - randomize_seating_and_dealer: True 時，重置時隨機莊家與門風座位
    # - enable_wind_flower_scoring: True 時，開啟圈風/門風/正花/花槓等台數計算
    # - enable_flower_wins: True 時，啟用七搶一／八仙過海的自動結算判斷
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
        def resolve(name: str) -> Any:
            value = getattr(self, name)
            return profile.get(name) if value is None else value

        self.include_flowers = _to_bool("include_flowers", resolve("include_flowers"))
        self.dead_wall_mode = _to_dead_wall_mode(resolve("dead_wall_mode"))
        self.dead_wall_base = _to_dead_wall_base(resolve("dead_wall_base"))
        self.scoring_overrides_path = _clean_optional_str(resolve("scoring_overrides_path"))
        self.randomize_seating_and_dealer = _to_bool(
            "randomize_seating_and_dealer", resolve("randomize_seating_and_dealer"))
        self.enable_wind_flower_scoring = _to_bool(
            "enable_wind_flower_scoring", resolve("enable_wind_flower_scoring"))
        self.enable_flower_wins = _to_bool("enable_flower_wins", resolve("enable_flower_wins"))


def _clean_optional_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _to_bool(name: str, value: Any) -> bool:
    """Read an on/off setting; a missing value means on."""
    if value is None:
        return True
    if isinstance(value, (bool, int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"true", "1", "yes", "on"}:
            return True
        if normalized in {"false", "0", "no", "off"}:
            return False
    raise ValueError(f"Rule setting {name} must be true or false, not {value!r}.")


def _to_dead_wall_mode(value: Any) -> str:
    """Read the dead-wall mode; a missing value means a fixed reserve."""
    if value is None:
        return "fixed"
    mode = value.strip().lower() if isinstance(value, str) else value
    if mode not in ("fixed", "gang_plus_one"):
        raise ValueError(
            f"Rule setting dead_wall_mode must be 'fixed' or 'gang_plus_one', not {value!r}.")
    return mode


def _to_dead_wall_base(value: Any) -> int:
    """Read the number of reserved tiles; a missing value means 16."""
    if value is None:
        return 16
    if isinstance(value, str) and value.strip().isdecimal():
        return int(value)
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    raise ValueError(
        f"Rule setting dead_wall_base must be a whole number of tiles, not {value!r}.")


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
