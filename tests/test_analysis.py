import pytest

from analytics.sessions import hands_per_hour
from analytics.stats import calculate_stats
from core.allin_ev import calculate_allin_ev
from rooms.ggpoker import parse_ggpoker_hand
from rooms.pokerking import parse_pokerking_hand
from tests.conftest import (
    GG_FOLD_TO_3BET,
    GG_HEADER,
    GG_REG_PROMO,
    GG_RIVER_ALLIN,
    GG_RUSH_PROMO,
    PK_BLITZ_WIN_NOSD,
    PK_REG_SHOWDOWN_JP,
)


def test_fold_to_3bet():
    parsed = parse_ggpoker_hand(GG_FOLD_TO_3BET)
    assert (parsed["f3o"], parsed["f3"]) == (1, 1)


def test_heads_up_button_cbet_is_in_position():
    hand = GG_HEADER + """Hero: raises $2 to $3
Villain: calls $2
*** FLOP *** [2s 3d 4c]
Villain: checks
Hero: bets $3
Villain: folds
"""
    parsed = parse_ggpoker_hand(hand)
    assert (parsed["cbf_ip"], parsed["cbf_oop"]) == (1, 0)


def test_river_allin():
    parsed = parse_ggpoker_hand(GG_RIVER_ALLIN)
    assert parsed["ev_net"] == 100


def test_short_stack_main_pot_keeps_flop_when_side_pot_built_on_turn(monkeypatch):
    raw = """*** FLOP *** [2s 3d 4c]
Short: bets $10 and is all-in
Hero: calls $10
Deep: calls $10
*** TURN *** [2s 3d 4c] [9h]
Deep: bets $10 and is all-in
Hero: calls $10
*** RIVER *** [2s 3d 4c 9h] [Ts]
Short: shows [Qs Qh]
Deep: shows [Ks Kh]
*** SUMMARY ***
Total pot $50 | Rake $0
"""
    boards = []

    def fake_equity(hero_cards, opp_cards, board, header_line=""):
        boards.append(board)
        return 0.5

    monkeypatch.setattr("core.allin_ev.equity_vs_opponents", fake_equity)
    assert calculate_allin_ev(raw, "As Ah", 20, 0) == 5
    assert boards == [("2s", "3d", "4c"), ("2s", "3d", "4c", "9h")]


def test_short_session_rate():
    assert hands_per_hour(2, 240) == 30
    assert hands_per_hour(1, 0) is None


def test_pokerking_blitz_win_without_showdown():
    parsed = parse_pokerking_hand(PK_BLITZ_WIN_NOSD, calculate_ev=False)
    assert parsed is not None
    assert parsed["id"] == "PK_972929070"
    assert parsed["room"] == "PokerKing"
    assert parsed["hero"] == "Bestwall"
    assert parsed["stake_key"] == "$0.25/$0.50 Blitz"
    assert parsed["net"] == pytest.approx(0.75)
    assert (parsed["won"], parsed["sd"]) == (1, 0)


def test_pokerking_jp_fee_and_showdown():
    parsed = parse_pokerking_hand(PK_REG_SHOWDOWN_JP, calculate_ev=False)
    assert parsed is not None
    assert parsed["stake_key"] == "$0.25/$0.50 NL Holdem"
    assert parsed["net"] == pytest.approx(18.00)
    assert parsed["jp_fee"] == pytest.approx(0.12, abs=1e-4)
    assert parsed["cd_fee"] == 0.0


def test_ggpoker_rush_vs_regular_jackpot_and_cashdrop_split():
    rush = parse_ggpoker_hand(GG_RUSH_PROMO, calculate_ev=False)
    reg = parse_ggpoker_hand(GG_REG_PROMO, calculate_ev=False)

    assert rush["jp_fee"] == pytest.approx(0.25, abs=1e-4)
    assert rush["cd_fee"] == pytest.approx(0.125, abs=1e-4)
    assert reg["jp_fee"] == pytest.approx(0.375, abs=1e-4)
    assert reg["cd_fee"] == 0.0

    st = calculate_stats([rush, reg])
    assert st["jp_fee"] == pytest.approx(0.625, abs=1e-4)
    assert st["cd_fee"] == pytest.approx(0.125, abs=1e-4)
    assert st["jp_bb100"] == pytest.approx(62.5, abs=0.01)
    assert st["cd_bb100"] == pytest.approx(12.5, abs=0.01)
