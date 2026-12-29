from contextlib import ExitStack, closing
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from analytics.stats import calculate_stats
from database import db
from rooms.ggpoker import parse_ggpoker_hand
from rooms.pokerking import parse_pokerking_hand
from web.dashboard import dashboard_view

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
*** RIVER *** [Qd 8c 3s 4h] [2d]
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


class PokerKingAndFeesTests(unittest.TestCase):
    def test_pokerking_blitz_win_without_showdown(self):
        parsed = parse_pokerking_hand(PK_BLITZ_WIN_NOSD, calculate_ev=False)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["id"], "PK_972929070")
        self.assertEqual(parsed["room"], "PokerKing")
        self.assertEqual(parsed["hero"], "Bestwall")
        self.assertEqual(parsed["stake_key"], "$0.25/$0.50 Blitz")
        # Вложил 1.25, вернулось 0.75 анколлед, выиграл банк 1.25 -> чистый профит +0.75
        self.assertAlmostEqual(parsed["net"], 0.75, places=2)
        self.assertEqual(parsed["won"], 1)
        self.assertEqual(parsed["sd"], 0)

    def test_pokerking_jp_fee_and_showdown(self):
        parsed = parse_pokerking_hand(PK_REG_SHOWDOWN_JP, calculate_ev=False)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["stake_key"], "$0.25/$0.50 NL Holdem")
        # Вложил 20.00, забрал 38.00 -> профит +18.00; доля в банке 50% -> JP Fee = 0.24 * 0.5 = 0.12
        self.assertAlmostEqual(parsed["net"], 18.00, places=2)
        self.assertAlmostEqual(parsed["jp_fee"], 0.12, places=4)
        self.assertEqual(parsed["cd_fee"], 0.0)

    def test_ggpoker_rush_vs_regular_jackpot_and_cashdrop_split(self):
        rush = parse_ggpoker_hand(GG_RUSH_PROMO, calculate_ev=False)
        reg = parse_ggpoker_hand(GG_REG_PROMO, calculate_ev=False)

        # Hero вложил 16.75 из 33.50 (ровно 50%), общий Jackpot = $0.75 -> доля Hero = $0.375
        # На Rush & Cash: 2/3 ($0.25) в Джекпот, 1/3 ($0.125) в Кэш-дроп
        self.assertAlmostEqual(rush["jp_fee"], 0.25, places=4)
        self.assertAlmostEqual(rush["cd_fee"], 0.125, places=4)

        # За обычным столом: 100% ($0.375) в Джекпот, 0 в Кэш-дроп
        self.assertAlmostEqual(reg["jp_fee"], 0.375, places=4)
        self.assertAlmostEqual(reg["cd_fee"], 0.0, places=4)

        st = calculate_stats([rush, reg])
        self.assertAlmostEqual(st["jp_fee"], 0.625, places=4)
        self.assertAlmostEqual(st["cd_fee"], 0.125, places=4)
        self.assertAlmostEqual(st["jp_bb100"], 62.5, places=2)
        self.assertAlmostEqual(st["cd_bb100"], 12.5, places=2)


class MultiRoomImportAndDashboardTests(unittest.TestCase):
    def setUp(self):
        resources = ExitStack()
        self.addCleanup(resources.close)
        directory = resources.enter_context(tempfile.TemporaryDirectory())
        self.path = Path(directory)
        self.db_path = self.path / "multi.db"
        resources.enter_context(patch.object(db, "DB_PATH", str(self.db_path)))

    def test_zip_import_migration_and_multistake_dashboard(self):
        archive = self.path / "mixed_hands.zip"
        with zipfile.ZipFile(archive, "w") as zf:
            zf.writestr("gg.txt", GG_RUSH_PROMO + "\n\n" + GG_REG_PROMO)
            zf.writestr("pk.txt", PK_BLITZ_WIN_NOSD + "\n\n" + PK_REG_SHOWDOWN_JP)

        res = db.import_path(str(archive))
        self.assertEqual(res, (2, 4, 4, 0, 0, 0))

        # Проверка миграции jp_fee/cd_fee со старой версии схемы
        with closing(db.connect_db()) as conn:
            conn.execute("UPDATE hands SET jp_fee=0, cd_fee=0")
            conn.execute("PRAGMA user_version=2")
            conn.commit()
        with closing(db.connect_db()):
            pass
        with closing(sqlite3.connect(self.db_path)) as raw_conn:
            jp_sum = raw_conn.execute("SELECT SUM(jp_fee) FROM hands WHERE id='RC1001'").fetchone()[0]
            self.assertAlmostEqual(jp_sum, 0.25, places=4)

        # Проверка главной страницы и мульти-фильтра лимитов
        html_gg = dashboard_view("", period="all", room="GGPoker", hero="Hero", stake="$0.25/$0.50 Rush & Cash")
        self.assertIn("Джекпот $", html_gg)
        self.assertIn("Кэш-дроп $", html_gg)
        self.assertIn("Лимиты: выбрано 1", html_gg)

        html_pk = dashboard_view("", period="all", room="PokerKing", hero="Bestwall")
        self.assertIn("$0.25/$0.50 Blitz", html_pk)
        self.assertIn("$0.25/$0.50 NL Holdem", html_pk)
