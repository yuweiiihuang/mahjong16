"""Every simulation entry point must hide what a player at the table cannot see."""
import json
from argparse import Namespace

import pytest

from app import replay
from app.session import SessionService
from app.table import TableManager
from bots import AutoStrategy
from bots.greedy import GreedyBotStrategy, HeuristicWeights
from domain import Mahjong16Env, Ruleset
from domain.scoring.lookup import load_scoring_assets
from scripts import bench_sim, eval_league, tune_greedy_weights

HANDS = 30


def run_session(tmp_path, monkeypatch):
    rules = Ruleset()
    SessionService(
        env=Mahjong16Env(rules, seed=2), table_manager=TableManager(rules, seed=2),
        strategies=[GreedyBotStrategy() for _ in range(4)],
        scoring_assets=load_scoring_assets(rules.scoring_profile), hands=HANDS,
    ).run()


def run_league(tmp_path, monkeypatch):
    rules = Ruleset()
    eval_league.play_match(
        [eval_league.parse_agent_spec(f'{seat}=greedy') for seat in 'abcd'],
        hands=HANDS, target_jangs=None, rules=rules,
        scoring_table=load_scoring_assets(rules.scoring_profile), match_seed=2)


def run_benchmark(tmp_path, monkeypatch):
    bench_sim.run_benchmark(Namespace(
        hands=HANDS, seed=2, bot='greedy', scoring_profile='taiwan_base',
        rule_profile='common', skip_scoring=True, no_progress=True))


def run_tuning(tmp_path, monkeypatch):
    tune_greedy_weights.run_trial(
        0, weights=HeuristicWeights(), weight_scale=1, hands=HANDS, base_seed=2,
        args=Namespace(scoring_profile='taiwan_base', rule_profile='common'))


def run_recording(tmp_path, monkeypatch):
    for seed in range(HANDS):
        path = tmp_path / f'{seed}.json'
        monkeypatch.setattr('sys.argv', ['replay', 'record', str(path), '--seed', str(seed)])
        replay.main()
        assert json.loads(path.read_text(encoding='utf-8'))['status'] == 'completed'


@pytest.mark.parametrize(
    'run', [run_session, run_league, run_benchmark, run_tuning, run_recording])
def test_strategies_see_only_the_backs_of_other_concealed_kongs(run, tmp_path, monkeypatch):
    hidden = 0
    problems = []  # Some scripts replace a failing strategy's move, so do not raise inside it.

    def choose(self, obs):
        nonlocal hidden
        if 'live_public' in obs:
            problems.append('live_public')
        for pid, melds in enumerate(obs['melds_all']):
            for meld in melds:
                if meld['type'] == 'ANGANG' and pid != obs['player']:
                    hidden += 1
                    if meld['tiles'] != [None] * 4:
                        problems.append(meld)
        kong = next((a for a in obs['legal_actions'] if a['type'] == 'ANGANG'), None)
        return kong or AutoStrategy().choose(obs)

    monkeypatch.setattr(GreedyBotStrategy, 'choose', choose)
    run(tmp_path, monkeypatch)
    assert hidden, 'no concealed kong was declared, so nothing was checked'
    assert not problems
