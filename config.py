import os
import sys

if getattr(sys, "frozen", False):
    HERE = os.path.dirname(os.path.abspath(sys.executable))
else:
    HERE = os.path.dirname(os.path.abspath(__file__))

DB_PATH = os.path.join(HERE, "tracker.db")
HANDS_DIR = os.path.join(HERE, "hands")

PORT = 8766

ORDER = ["BTN", "CO", "HJ", "UTG", "SB", "BB", "BTN/SB"]
HAND_RANKS = ["A", "K", "Q", "J", "T", "9", "8", "7", "6", "5", "4", "3", "2"]

RANKS = {r: i for i, r in enumerate("23456789TJQKA", 0)}
SUITS = {"s": 0, "h": 1, "d": 2, "c": 3}
FULL_DECK = [(r, s) for r in range(13) for s in range(4)]

PERIODS = [
    ("24h", "Последние 24 часа"),
    ("week", "Эта неделя"),
    ("month", "Этот месяц"),
    ("all", "Всё время"),
]

HAND_KEYS = [
    "id", "room", "hero", "ts", "tbl", "sb", "bb", "pos", "cards", "combo",
    "opp_cards", "opp_combos", "stake_key", "net", "pot",
    "vpip", "pfr", "tb", "tbo", "f3", "f3o", "flop", "sd", "won",
    "rake", "jp_fee", "cd_fee",
    "cbf_ip", "cbf_ip_o", "cbf_oop", "cbf_oop_o",
    "cbt_ip", "cbt_ip_o", "cbt_oop", "cbt_oop_o", "ev_net", "allin_marked", "raw",
]
