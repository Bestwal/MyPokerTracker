import re
import sqlite3
from core.poker_math import is_rush_hand, money, normalize_combo, stake_label
from rooms.ggpoker import extract_opp_cards, extract_promo_fee, extract_total_rake
from rooms.pokerking import PK_JP_ONLY_RE, PK_SUMMARY_RE

SCHEMA_VERSION = 3
DERIVED_VERSION = 3

POT_RE = re.compile(r"Total pot \$([\d.,]+)")
HERO_RET_RE = re.compile(r"Uncalled bet \(\$([\d.,]+)\) returned to Hero")
HERO_ACT_RE = re.compile(
    r"^Hero: (posts small blind|posts big blind|posts missed blind|calls|bets|raises)\b"
    r"(?: \$([\d.,]+))?(?: to \$([\d.,]+))?",
    re.M,
)


def _calc_hero_rake_from_raw(raw):
    total_pot, total_rake = extract_total_rake(raw)
    if not total_pot or not total_rake:
        return 0.0
    inv = commit = unc = 0.0
    for line in (raw or "").splitlines():
        if line.startswith("*** SUMMARY"):
            break
        if line.startswith(("*** FLOP", "*** TURN", "*** RIVER")):
            commit = 0.0
            continue
        u = HERO_RET_RE.match(line)
        if u:
            unc += money(u.group(1))
            continue
        a = HERO_ACT_RE.match(line)
        if a:
            act, amt_s, to_s = a.groups()
            amt = money(amt_s) if amt_s else 0.0
            to_amt = money(to_s) if to_s else 0.0
            if act in ("posts small blind", "posts big blind"):
                inv += amt
                commit = amt
            elif act == "posts missed blind":
                inv += amt
            elif act == "calls":
                inv += amt
                commit += amt
            elif act == "bets":
                inv += amt
                commit = amt
            elif act == "raises":
                inv += to_amt - commit
                commit = to_amt
    return round(total_rake * max(0.0, inv - unc) / total_pot, 3)


def _calc_jp_cd_from_row(hid, tbl, rake_val, raw):
    if not rake_val or not raw:
        return 0.0, 0.0
    if str(hid).startswith("PK_"):
        tp = PK_SUMMARY_RE.search(raw)
        if not tp:
            return 0.0, 0.0
        total_jp = sum(money(v) for v in PK_JP_ONLY_RE.findall(tp.group(3)))
        if total_jp <= 0:
            return 0.0, 0.0
        tot_rk = money(tp.group(2)) + total_jp
        if tot_rk <= 0:
            return 0.0, 0.0
        jp_hero = round(rake_val * (total_jp / tot_rk), 4)
        return jp_hero, 0.0
    else:
        _, tot_rk = extract_total_rake(raw)
        tot_promo = extract_promo_fee(raw)
        if tot_rk <= 0 or tot_promo <= 0:
            return 0.0, 0.0
        promo_hero = rake_val * (tot_promo / tot_rk)
        if is_rush_hand(tbl, hid):
            return round(promo_hero * (2.0 / 3.0), 4), round(promo_hero * (1.0 / 3.0), 4)
        return round(promo_hero, 4), 0.0


def _opp_combos_from_str(opp_cards_str):
    out = []
    for part in (opp_cards_str or "").split("|"):
        c = normalize_combo(part.strip())
        if c:
            out.append(c)
    return ",".join(out)


def _create_base_table(c):
    c.execute(
        "CREATE TABLE IF NOT EXISTS hands(id TEXT PRIMARY KEY, room TEXT DEFAULT 'GGPoker', hero TEXT DEFAULT 'Hero',"
        " ts TEXT, tbl TEXT, sb REAL, bb REAL, pos TEXT,"
        " cards TEXT, combo TEXT, opp_cards TEXT, opp_combos TEXT, stake_key TEXT, net REAL, pot REAL,"
        " vpip INT, pfr INT, tb INT, tbo INT, f3 INT, f3o INT, flop INT, sd INT,"
        " won INT, rake REAL, jp_fee REAL DEFAULT 0, cd_fee REAL DEFAULT 0,"
        " cbf_ip INT DEFAULT 0, cbf_ip_o INT DEFAULT 0, cbf_oop INT DEFAULT 0,"
        " cbf_oop_o INT DEFAULT 0, cbt_ip INT DEFAULT 0, cbt_ip_o INT DEFAULT 0, cbt_oop INT DEFAULT 0,"
        " cbt_oop_o INT DEFAULT 0, ev_net REAL, rake_v2 INT DEFAULT 1, derived_version INT DEFAULT 3,"
        " allin_marked INT DEFAULT 0, raw TEXT)"
    )


def _ensure_schema(c):
    ver = c.execute("PRAGMA user_version").fetchone()[0]
    if ver >= SCHEMA_VERSION:
        return
    print("[schema] миграция: старт", flush=True)
    c.execute("BEGIN IMMEDIATE")
    try:
        existing = {r[1] for r in c.execute("PRAGMA table_info(hands)")}
        additions = {
            "room": "TEXT DEFAULT 'GGPoker'",
            "hero": "TEXT DEFAULT 'Hero'",
            "sb": "REAL",
            "pot": "REAL",
            "opp_cards": "TEXT",
            "opp_combos": "TEXT",
            "stake_key": "TEXT",
            "combo": "TEXT",
            "jp_fee": "REAL DEFAULT 0",
            "cd_fee": "REAL DEFAULT 0",
            "rake_v2": "INT DEFAULT 0",
            "derived_version": "INT NOT NULL DEFAULT 0",
            "allin_marked": "INT NOT NULL DEFAULT 0",
            "cbf_ip": "INT DEFAULT 0",
            "cbf_ip_o": "INT DEFAULT 0",
            "cbf_oop": "INT DEFAULT 0",
            "cbf_oop_o": "INT DEFAULT 0",
            "cbt_ip": "INT DEFAULT 0",
            "cbt_ip_o": "INT DEFAULT 0",
            "cbt_oop": "INT DEFAULT 0",
            "cbt_oop_o": "INT DEFAULT 0",
            "ev_net": "REAL",
        }
        for name, decl in additions.items():
            if name not in existing:
                c.execute("ALTER TABLE hands ADD COLUMN %s %s" % (name, decl))

        c.execute("UPDATE hands SET room='GGPoker' WHERE room IS NULL OR room=''")
        c.execute("UPDATE hands SET hero='Hero' WHERE hero IS NULL OR hero=''")
        c.execute("UPDATE hands SET sb=ROUND(bb/2.0, 4) WHERE sb IS NULL AND bb IS NOT NULL")

        def _batch_by_rowid(select_sql, select_params, process_fn, update_sql):
            has_where = " WHERE " in select_sql
            last = None
            while True:
                if last is None:
                    rows = c.execute(select_sql + " ORDER BY rowid LIMIT 5000", select_params).fetchall()
                else:
                    clause = (" AND " if has_where else " WHERE ") + "rowid > ?"
                    rows = c.execute(
                        select_sql + clause + " ORDER BY rowid LIMIT 5000",
                        list(select_params) + [last],
                    ).fetchall()
                if not rows:
                    break
                upd = [process_fn(r) for r in rows]
                c.executemany(update_sql, upd)
                last = rows[-1]["rowid"]
                print(f"[schema]   ...обработано {last}", flush=True)

        if ver < 2:
            print("[schema] pot...", flush=True)
            _batch_by_rowid(
                "SELECT rowid, id, raw FROM hands WHERE pot IS NULL",
                [],
                lambda r: (round(money(m.group(1)), 2) if (m := POT_RE.search(r["raw"] or "")) else 0.0, r["id"]),
                "UPDATE hands SET pot=? WHERE id=?",
            )

            print("[schema] rake...", flush=True)
            _batch_by_rowid(
                "SELECT rowid, id, raw FROM hands WHERE rake_v2 IS NULL OR rake_v2 = 0",
                [],
                lambda r: (_calc_hero_rake_from_raw(r["raw"] or ""), r["id"]),
                "UPDATE hands SET rake=?, rake_v2=1 WHERE id=?",
            )

            print("[schema] opp_cards...", flush=True)
            _batch_by_rowid(
                "SELECT rowid, id, raw FROM hands WHERE opp_cards IS NULL",
                [],
                lambda r: (extract_opp_cards(r["raw"] or ""), r["id"]),
                "UPDATE hands SET opp_cards=? WHERE id=?",
            )

            print("[schema] combo...", flush=True)
            _batch_by_rowid(
                "SELECT rowid, id, cards FROM hands WHERE combo IS NULL OR combo=''",
                [],
                lambda r: (normalize_combo(r["cards"] or "") or "", r["id"]),
                "UPDATE hands SET combo=? WHERE id=?",
            )

            print("[schema] opp_combos...", flush=True)
            _batch_by_rowid(
                "SELECT rowid, id, opp_cards FROM hands WHERE opp_combos IS NULL",
                [],
                lambda r: (_opp_combos_from_str(r["opp_cards"] or ""), r["id"]),
                "UPDATE hands SET opp_combos=? WHERE id=?",
            )

            print("[schema] stake_key...", flush=True)
            _batch_by_rowid(
                "SELECT rowid, id, sb, bb, tbl FROM hands WHERE stake_key IS NULL OR stake_key=''",
                [],
                lambda r: (stake_label(r["sb"] or 0.0, r["bb"] or 0.0, r["tbl"] or "", r["id"]), r["id"]),
                "UPDATE hands SET stake_key=? WHERE id=?",
            )

        print("[schema] jp_fee / cd_fee...", flush=True)
        _batch_by_rowid(
            "SELECT rowid, id, tbl, rake, raw FROM hands WHERE rake > 0",
            [],
            lambda r: (*_calc_jp_cd_from_row(r["id"], r["tbl"], r["rake"], r["raw"]), r["id"]),
            "UPDATE hands SET jp_fee=?, cd_fee=? WHERE id=?",
        )

        c.execute("UPDATE hands SET derived_version=? WHERE derived_version < ?", (DERIVED_VERSION, DERIVED_VERSION))

        print("[schema] индексы...", flush=True)
        c.execute("CREATE INDEX IF NOT EXISTS idx_hands_ts ON hands(ts)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_hands_profile ON hands(room, hero, ts)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_hands_hero ON hands(hero)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_hands_room_hero ON hands(room, hero)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_hands_combo ON hands(combo)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_hands_opp_combos ON hands(opp_combos)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_hands_stake ON hands(stake_key)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_hands_derived ON hands(derived_version)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_hands_allin ON hands(allin_marked)")

        c.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
        c.commit()
        print("[schema] миграция: готово", flush=True)
    except Exception:
        c.rollback()
        raise


def connect_db():
    from database.db import DB_PATH
    c = sqlite3.connect(DB_PATH, timeout=30.0)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA synchronous=NORMAL")
    c.execute("PRAGMA busy_timeout=30000")
    _create_base_table(c)
    _ensure_schema(c)
    return c


def get_profiles(conn):
    rooms = [
        r[0]
        for r in conn.execute("SELECT DISTINCT room FROM hands WHERE room IS NOT NULL AND room != '' ORDER BY room").fetchall()
    ]
    heroes = [
        r[0]
        for r in conn.execute("SELECT DISTINCT hero FROM hands WHERE hero IS NOT NULL AND hero != '' ORDER BY hero").fetchall()
    ]
    if not rooms:
        rooms = ["GGPoker"]
    if not heroes:
        heroes = ["Hero"]
    return rooms, heroes
