from contextlib import ExitStack, closing
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from analytics.sessions import hands_per_hour
from core.allin_ev import calculate_allin_ev
from database import db
from rooms.ggpoker import parse_ggpoker_hand
from web.hands_page import hands_view


HEADER = """Poker Hand #TEST1: Hold'em No Limit ($0.50/$1.00) - 2026/01/01 00:00:00
Table 'Demo' 2-max Seat #1 is the button
Seat 1: Hero ($100)
Seat 2: Villain ($100)
Hero: posts small blind $0.50
Villain: posts big blind $1
*** HOLE CARDS ***
Dealt to Hero [As Ah]
"""

FOLD_TO_3BET = HEADER + """Hero: raises $2 to $3
Villain: raises $6 to $9
Hero: folds
*** SUMMARY ***
Total pot $6 | Rake $0
"""

RIVER = HEADER + """Hero: calls $0.50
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


class AnalysisTests(unittest.TestCase):
    def test_fold_to_3bet(self):
        parsed = parse_ggpoker_hand(FOLD_TO_3BET)
        self.assertEqual((parsed["f3o"], parsed["f3"]), (1, 1))

    def test_heads_up_button_cbet_is_in_position(self):
        parsed = parse_ggpoker_hand(HEADER + """Hero: raises $2 to $3
Villain: calls $2
*** FLOP *** [2s 3d 4c]
Villain: checks
Hero: bets $3
Villain: folds
""")
        self.assertEqual((parsed["cbf_ip"], parsed["cbf_oop"]), (1, 0))

    def test_river_allin(self):
        parsed = parse_ggpoker_hand(RIVER)
        self.assertEqual(parsed["ev_net"], 100)

    def test_short_stack_main_pot_keeps_flop_when_side_pot_built_on_turn(self):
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
        with patch("core.allin_ev.equity_vs_opponents", return_value=0.5) as equity:
            self.assertEqual(calculate_allin_ev(raw, "As Ah", 20, 0), 5)
        self.assertEqual([call.args[2] for call in equity.call_args_list], [
            ("2s", "3d", "4c"), ("2s", "3d", "4c", "9h"),
        ])

    def test_short_session_rate(self):
        self.assertEqual(hands_per_hour(2, 240), 30)
        self.assertIsNone(hands_per_hour(1, 0))


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        resources = ExitStack()
        self.addCleanup(resources.close)
        directory = resources.enter_context(tempfile.TemporaryDirectory())
        self.path = Path(directory)
        self.db_path = self.path / "test.db"
        resources.enter_context(patch.object(db, "DB_PATH", str(self.db_path)))

    def test_import_migration_and_recalculation(self):
        source = self.path / "hands.txt"
        source.write_text(FOLD_TO_3BET * 2, encoding="utf-8-sig")
        self.assertEqual(db.import_path(str(source)), (1, 2, 1, 1, 0, 0))
        with closing(db.connect_db()) as connection:
            connection.execute("UPDATE hands SET hero='', f3=0, derived_version=0")
            connection.execute("PRAGMA user_version=0")
            connection.commit()
        with closing(db.connect_db()):
            pass
        with closing(sqlite3.connect(self.db_path)) as connection:
            self.assertEqual(connection.execute("SELECT hero FROM hands").fetchone()[0], "Hero")
        self.assertEqual(db.recalculate_derived(), (1, 0))
        self.assertEqual(db.get_hand_by_id("TEST1")["f3"], 1)
        self.assertEqual(db.recalculate_derived(), (0, 0))

    def test_last_page_and_navigation(self):
        source = self.path / "hands.txt"
        source.write_text("".join(
            FOLD_TO_3BET.replace("TEST1", f"TEST{i:03d}") for i in range(101)
        ), encoding="utf-8")
        db.import_path(str(source))
        filters = {"period": ["all"], "page": ["2"]}
        page = hands_view(filters)
        self.assertIn("TEST000", page)
        self.assertNotIn("TEST100", page)
        self.assertIn("TEST001", hands_view(filters, current_id="TEST000"))
