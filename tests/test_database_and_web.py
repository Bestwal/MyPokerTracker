from contextlib import closing
import sqlite3
import zipfile
import pytest

from database import db
from web.dashboard import dashboard_view
from web.hands_page import hands_view
from tests.conftest import (
    GG_FOLD_TO_3BET,
    GG_REG_PROMO,
    GG_RUSH_PROMO,
    PK_BLITZ_WIN_NOSD,
    PK_REG_SHOWDOWN_JP,
)


def test_import_migration_and_recalculation(isolated_db, tmp_path):
    source = tmp_path / "hands.txt"
    source.write_text(GG_FOLD_TO_3BET * 2, encoding="utf-8-sig")

    assert db.import_path(str(source)) == (1, 2, 1, 1, 0, 0)

    with closing(db.connect_db()) as connection:
        connection.execute("UPDATE hands SET hero='', f3=0, derived_version=0")
        connection.execute("PRAGMA user_version=0")
        connection.commit()

    with closing(db.connect_db()):
        pass

    with closing(sqlite3.connect(isolated_db)) as raw_conn:
        assert raw_conn.execute("SELECT hero FROM hands").fetchone()[0] == "Hero"

    assert db.recalculate_derived() == (1, 0)
    assert db.get_hand_by_id("TEST1")["f3"] == 1
    assert db.recalculate_derived() == (0, 0)


def test_last_page_and_navigation(isolated_db, tmp_path):
    source = tmp_path / "hands.txt"
    source.write_text(
        "".join(GG_FOLD_TO_3BET.replace("TEST1", f"TEST{i:03d}") for i in range(101)),
        encoding="utf-8",
    )
    db.import_path(str(source))

    filters = {"period": ["all"], "page": ["2"]}
    page = hands_view(filters)
    assert "TEST000" in page
    assert "TEST100" not in page
    assert "TEST001" in hands_view(filters, current_id="TEST000")


def test_zip_import_migration_and_multistake_dashboard(isolated_db, tmp_path):
    archive = tmp_path / "mixed_hands.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("gg.txt", GG_RUSH_PROMO + "\n\n" + GG_REG_PROMO)
        zf.writestr("pk.txt", PK_BLITZ_WIN_NOSD + "\n\n" + PK_REG_SHOWDOWN_JP)

    assert db.import_path(str(archive)) == (2, 4, 4, 0, 0, 0)

    with closing(db.connect_db()) as conn:
        conn.execute("UPDATE hands SET jp_fee=0, cd_fee=0")
        conn.execute("PRAGMA user_version=2")
        conn.commit()

    with closing(db.connect_db()):
        pass

    with closing(sqlite3.connect(isolated_db)) as raw_conn:
        jp_sum = raw_conn.execute("SELECT SUM(jp_fee) FROM hands WHERE id='RC1001'").fetchone()[0]
        assert jp_sum == pytest.approx(0.25, abs=1e-4)

    html_gg = dashboard_view("", period="all", room="GGPoker", hero="Hero", stake="$0.25/$0.50 Rush & Cash")
    assert "Джекпот $" in html_gg
    assert "Кэш-дроп $" in html_gg
    assert "Лимиты: выбрано 1" in html_gg

    html_pk = dashboard_view("", period="all", room="PokerKing", hero="Bestwall")
    assert "$0.25/$0.50 Blitz" in html_pk
    assert "$0.25/$0.50 NL Holdem" in html_pk
