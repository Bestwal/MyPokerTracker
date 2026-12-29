from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import pytest
from database import db

GG_HEADER = """Poker Hand #TEST1: Hold'em No Limit ($0.50/$1.00) - 2026/01/01 00:00:00
Table 'Demo' 2-max Seat #1 is the button
Seat 1: Hero ($100)
Seat 2: Villain ($100)
Hero: posts small blind $0.50
Villain: posts big blind $1
*** HOLE CARDS ***
Dealt to Hero [As Ah]
"""

GG_FOLD_TO_3BET = GG_HEADER + """Hero: raises $2 to $3
Villain: raises $6 to $9
Hero: folds
*** SUMMARY ***
Total pot $6 | Rake $0
"""

GG_RIVER_ALLIN = GG_HEADER + """Hero: calls $0.50
Villain: checks
*** FLOP *** [2s 3d 4c]
Villain: checks
Hero: checks
*** TURN *** [2s 3d 4c] [9h]
Villain: checks
Hero: checks
*** RIVER *** [2s 3d 4c 9h] [Ts]
Villain: bets $99 and is all-in
Hero: calls $99 and is all-in
Hero: shows [As Ah]
Villain: shows [Ks Kh]
Hero collected $200 from pot
*** SUMMARY ***
Total pot $200 | Rake $0
"""

GG_RUSH_PROMO = """Poker Hand #RC1001: Hold'em No Limit ($0.25/$0.50) - 2026/02/01 12:00:00
Table 'RushAndCash123' 6-max Seat #1 is the button
Seat 1: Hero ($50.00 in chips)
Seat 2: Villain ($50.00 in chips)
Hero: posts small blind $0.25
Villain: posts big blind $0.50
*** HOLE CARDS ***
Dealt to Hero [Kh Kd]
Hero: raises $1.00 to $1.25
Villain: calls $0.75
*** FLOP *** [Qd 8c 3s]
Hero: bets $1.50
Villain: calls $1.50
*** TURN *** [Qd 8c 3s] [4h]
Hero: bets $4.00
Villain: calls $4.00
*** RIVER *** [Qd 8c 3s] [4h] [2d]
Hero: bets $10.00
Villain: calls $10.00
*** SHOW DOWN ***
Hero: shows [Kh Kd] (a pair of Kings)
Villain: mucks hand
Hero collected $31.25 from pot
*** SUMMARY ***
Total pot $33.50 | Rake $1.50 | Jackpot $0.75 | Bingo $0 | Fortune $0 | Tax $0
"""

GG_REG_PROMO = GG_RUSH_PROMO.replace("RC1001", "HD2002").replace("RushAndCash123", "HoldemTable5")

PK_BLITZ_WIN_NOSD = """Hand #972929070 - Holdem(No Limit) - $0.25/$0.50 - 2021/10/07 08:24:15 UTC
Blitz Poker 6-max Seat #1 is the button
Seat 1: Bestwall ($50.00)
Seat 2: SmallBlind ($50.00)
Seat 3: BigBlind ($50.00)
SmallBlind posts the small blind $0.25
BigBlind posts the big blind $0.50
*** HOLE CARDS ***
Dealt to Bestwall [As Kd]
Bestwall raises $1.25 to $1.25
SmallBlind folds
BigBlind folds
Uncalled bet ($0.75) returned to Bestwall
Bestwall does not show
*** SUMMARY ***
Total pot $1.25
Seat 1: Bestwall did not show and won $1.25
Seat 2: SmallBlind (small blind) folded on the Pre-Flop
Seat 3: BigBlind (big blind) folded on the Pre-Flop
"""

PK_REG_SHOWDOWN_JP = """Hand #972932519 - Holdem(No Limit) - $0.25/$0.50 - 2021/10/07 08:37:03 UTC
Badger 6-max Seat #1 is the button
Seat 1: Villain ($50.00)
Seat 2: Bestwall ($50.00)
Bestwall posts the small blind $0.25
Villain posts the big blind $0.50
*** HOLE CARDS ***
Dealt to Bestwall [Ah Ad]
Bestwall raises $1.25 to $1.50
Villain calls $1.00
*** FLOP *** [Ks 7d 2c]
Main pot $2.85 | Rake $0.15
Bestwall bets $2.00
Villain calls $2.00
*** TURN *** [Ks 7d 2c] [9h]
Main pot $6.65 | Rake $0.35
Bestwall bets $6.50
Villain calls $6.50
*** RIVER *** [Ks 7d 2c 9h] [3s]
Main pot $19.00 | Rake $1.00
Bestwall bets $10.00
Villain calls $10.00
*** SHOW DOWN ***
Main pot $38.00 | Rake $2.00
Bestwall shows [Ah Ad] (a pair of Aces)
Villain shows [Kh Qh] (a pair of Kings)
Bestwall collected $38.00 from main pot
*** SUMMARY ***
Total pot $38.00 | Rake $1.76 | JP Fee $0.24
Board [Ks 7d 2c 9h 3s]
Seat 1: Villain (button) (big blind) showed [Kh Qh] and lost
Seat 2: Bestwall (small blind) showed [Ah Ad] and won $38.00
"""


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    db_file = tmp_path / "test.db"
    monkeypatch.setattr(db, "DB_PATH", str(db_file))
    return db_file
