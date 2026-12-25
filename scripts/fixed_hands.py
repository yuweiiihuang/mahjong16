"""Maintain the fixed hands that catch a rules change made without a new RULES_VERSION.

Every hand in tests/rules_version/hands.json is bot-played or arranged. Never add hands
played by people: the file is public and shows every concealed tile.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.episode import observation  # noqa: E402
from bots.greedy import GreedyBotStrategy  # noqa: E402
from domain import Mahjong16Env, Ruleset  # noqa: E402
from domain.gameplay.recording import (  # noqa: E402
    FORMAT_VERSION, RULES_VERSION, _digest, _json_copy, replay_deal,
)
from domain.scoring.lookup import load_scoring_assets  # noqa: E402
from domain.scoring.score_types import ScoringTable  # noqa: E402

HANDS = ROOT / "tests" / "rules_version" / "hands.json"


def defaults() -> dict:
    """Return the default rules and scoring table, with fixed seats for a stable deal."""
    rules = Ruleset(randomize_seating_and_dealer=False)
    table = load_scoring_assets(rules.scoring_profile, rules.scoring_overrides_path)
    return {"rules": asdict(rules), "scoring": asdict(table)}


def deal(data: dict, hand: dict) -> Mahjong16Env:
    """Deal one fixed hand under its saved rules and scoring table."""
    rules = Ruleset.from_resolved({**data["rules"], **hand["rules"]})
    return replay_deal(rules, hand["setup"], ScoringTable(**data["scoring"]))


def digest(env: Mahjong16Env) -> str:
    """Shorten the table state, the step that led to it and what each seat may do next."""
    record = env.recorder.records[-1]
    seats = [env.turn] if env.phase == "TURN" else env.pending_reactions()
    options = [[pid, sorted(_digest(action) for action in env.legal_actions(pid))]
               for pid in seats]
    return _digest(_json_copy([record["final_hash"], record["steps"][-1:], options]))[:8]


def outcome(env: Mahjong16Env, dealt: str, steps: list) -> dict:
    """Return the part of a fixed hand that the rules decide."""
    return {"dealt": dealt, "steps": steps,
            "settlement": _json_copy(env.recorder.records[-1]["settlement"])}


def replay(data: dict, hand: dict) -> tuple[Mahjong16Env, dict]:
    """Play the saved actions again. Raises ValueError when one is no longer legal."""
    env = deal(data, hand)
    dealt = digest(env)
    steps = []
    for pid, action, _ in hand["steps"]:
        if env.done:
            raise ValueError("the hand now ends early")
        env.step(action, pid=pid)
        steps.append([pid, action, digest(env)])
    return env, outcome(env, dealt, steps)


def replay_with_bots(data: dict, hand: dict) -> dict:
    """Keep the saved actions while they are legal, then let the standard bot finish."""
    env = deal(data, hand)
    dealt = digest(env)
    steps = []
    saved = [(pid, action) for pid, action, _ in hand["steps"]]
    bot = GreedyBotStrategy()
    while not env.done:
        pid, action = saved.pop(0) if saved else (None, None)
        if action is not None:
            try:
                env.step(action, pid=pid)
            except ValueError:
                saved, action = [], None
        if action is None:
            pid = env.turn if env.phase == "TURN" else env.pending_reactions()[0]
            action = _json_copy(bot.choose(observation(env, pid)))
            env.step(action, pid=pid)
        steps.append([pid, action, digest(env)])
    return outcome(env, dealt, steps)


def features(env: Mahjong16Env) -> set[str]:
    """Name what a finished hand exercised: actions, resolved claims, its ending and awards."""
    record = env.recorder.records[-1]
    found = set()
    window: list[str] = []
    for step in record["steps"]:
        kind = step["action"]["type"]
        if step["phase"] == "TURN":
            window = []
            if kind != "HU":
                found.add(kind)
            continue
        if kind != "PASS":
            window.append(kind)
        claim = step["info"].get("resolved_claim")
        if claim:
            if claim["type"] != "HU":
                found.add(claim["type"])
            if len(window) > 1:
                found.add("+".join(sorted(window)))
    if any(player.win_blocked for player in env.players):
        found.add("win blocked")
    if env.winner is None:
        found.add("draw")
        return found
    if env.flower_win_type:
        found.add(env.flower_win_type)
    elif env.win_by_qiang_gang:
        found.add("rob_kong")
    else:
        found.add("tsumo" if env.win_source == "TSUMO" else "ron")
    found.add("dealer wins" if env.winner_is_dealer else "dealer loses")
    found.update("award:" + item["key"]
                 for item in record["settlement"]["breakdown"][str(env.winner)])
    return found


def undeclared_changes(base: dict, current: dict) -> list[str]:
    """List fixed hands whose saved result differs although the rules version does not."""
    if current["rules_version"] > base["rules_version"]:
        return []
    if current["rules_version"] < base["rules_version"]:
        return ["RULES_VERSION went down"]
    changed = [key for key in ("rules", "scoring") if current[key] != base[key]]
    hands = {hand["id"]: hand for hand in current["hands"]}
    return changed + [hand["id"] for hand in base["hands"] if hands.get(hand["id"]) != hand]


def changed_cases(base: dict, current: dict) -> list[str]:
    """List scoring cases that keep their question but not their answer."""
    def split(data: dict) -> dict:
        cases = {}
        for case in data["cases"]:
            case = {**data["defaults"], **case}
            answer = [case.pop(key, None) for key in ("items", "payments", "reject")]
            for note in ("rule", "why"):
                case.pop(note, None)
            cases[case["id"]] = (case, answer)
        return cases

    now = split(current)
    return [name for name, (question, answer) in split(base).items()
            if name in now and now[name][0] == question and now[name][1] != answer]


def load(path: Path = HANDS) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def save(data: dict) -> None:
    """Write one action per line, so a diff shows where a hand starts to differ."""
    def line(value: object) -> str:
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))

    parts = []
    for hand in data["hands"]:
        head = ",\n".join(f'"{key}":{line(hand[key])}'
                          for key in ("id", "why", "rules", "setup", "settlement", "dealt"))
        steps = ",\n".join(map(line, hand["steps"]))
        parts.append(f'{{{head},\n"steps":[\n{steps}\n]}}')
    head = ",\n".join(f'"{key}":{line(data[key])}' for key in ("rules_version", "rules", "scoring"))
    HANDS.write_text(f'{{{head},\n"hands":[\n' + ",\n".join(parts) + "\n]}\n", encoding="utf-8")


def add(data: dict, name: str, why: str, record: dict) -> None:
    """Add a finished hand recorded under the current rules by `app.replay record`."""
    if "metadata" in record:
        raise ValueError("This record comes from a web table; use a bot-played hand.")
    if (record["format_version"], record["rules_version"]) != (FORMAT_VERSION, RULES_VERSION):
        raise ValueError("The record was made under another rules version.")
    if (record["status"] != "completed"
            or record["scoring"]["values"] != data["scoring"]["values"]):
        raise ValueError("The hand must be finished and use the saved scoring table.")
    if any(hand["id"] == name for hand in data["hands"]):
        raise ValueError(f"{name} already exists.")
    rules = {key: value for key, value in record["rules"].items() if value != data["rules"][key]}
    hand = {"id": name, "why": why, "rules": rules, "setup": record["setup"],
            "steps": [[step["pid"], step["action"], ""] for step in record["steps"]]}
    data["hands"].append({**hand, **replay(data, hand)[1]})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("update", help="save new results after raising RULES_VERSION")
    adding = commands.add_parser("add", help="add a finished hand made by app.replay record")
    adding.add_argument("id")
    adding.add_argument("why")
    adding.add_argument("record", type=Path)
    check = commands.add_parser("check", help="compare saved results with an earlier commit")
    check.add_argument("hands", type=Path)
    check.add_argument("cases", type=Path)
    args = parser.parse_args()
    data = load()
    if args.command == "check":
        cases = ROOT / "tests" / "scoring" / "cases.json"
        base = load(args.hands)
        changed = undeclared_changes(base, data)
        if data["rules_version"] <= base["rules_version"]:
            changed += changed_cases(load(args.cases), load(cases))
        if changed:
            parser.exit(1, "Results changed without a higher RULES_VERSION: "
                           f"{', '.join(changed)}\n")
        return
    try:
        if args.command == "add":
            add(data, args.id, args.why, json.loads(args.record.read_text(encoding="utf-8")))
        else:
            if RULES_VERSION <= data["rules_version"]:
                raise ValueError("Raise RULES_VERSION in domain/gameplay/recording.py first.")
            data.update(rules_version=RULES_VERSION, **defaults())
            data["hands"] = [{**hand, **replay_with_bots(data, hand)} for hand in data["hands"]]
    except ValueError as error:
        parser.exit(1, f"{error}\n")
    save(data)


if __name__ == "__main__":
    main()
