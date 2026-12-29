from contextlib import closing
from datetime import datetime, timedelta
import glob
import os
import re
import sqlite3
import zipfile
from config import DB_PATH, HAND_KEYS, ORDER, PERIODS
from core.allin_ev import ALLIN_RE
from core.poker_math import is_rush_hand, money, normalize_combo, stake_label
from rooms.ggpoker import (
    extract_hand_id,
    extract_opp_cards,
    extract_promo_fee,
    extract_total_rake,
    parse_ggpoker_hand,
)
from rooms.pokerking import PK_JP_ONLY_RE, PK_SUMMARY_RE, extract_pk_hand_id, parse_pokerking_hand

SCHEMA_VERSION = 3
DERIVED_VERSION = 3

POT_RE = re.compile(r"Total pot \$([\d.,]+)")
HERO_RET_RE = re.compile(r"Uncalled bet \(\$([\d.,]+)\) returned to Hero")
HERO_ACT_RE = re.compile(
    r"^Hero: (posts small blind|posts big blind|posts missed blind|calls|bets|raises)\b"
    r"(?: \$([\d.,]+))?(?: to \$([\d.,]+))?",
    re.M,
)
SPLIT_HANDS_RE = re.compile(r"(?m)^(?=(?:Poker|PokerStars) Hand #|Hand #\d+\s*-)")


def _parse_any_hand(chunk, calculate_ev=True):
    s = (chunk or "").lstrip()
    if s.startswith("Hand #"):
        return parse_pokerking_hand(s, calculate_ev=calculate_ev)
    if s.startswith(("Poker Hand #", "PokerStars Hand #")):
        return parse_ggpoker_hand(s, calculate_ev=calculate_ev)
    return None


def _extract_any_hand_id(chunk):
    s = (chunk or "").lstrip()
    if s.startswith("Hand #"):
        return extract_pk_hand_id(s)
    return extract_hand_id(s)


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


def _ts_range_clause(where, params, period, date_from, date_to, ts_from="", ts_to=""):
    if ts_from or ts_to:
        if ts_from:
            where.append("ts >= ?")
            params.append(ts_from)
        if ts_to:
            where.append("ts <= ?")
            params.append(ts_to)
    elif date_from or date_to:
        if date_from:
            where.append("ts >= ?")
            params.append(date_from.replace("-", "/") + " 00:00:00")
        if date_to:
            where.append("ts <= ?")
            params.append(date_to.replace("-", "/") + " 23:59:59")
    elif period not in ("all", "custom"):
        now = datetime.now()
        if period == "24h":
            start = now - timedelta(hours=24)
        elif period == "week":
            start = now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=now.weekday())
        else:
            start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        where.append("ts >= ?")
        params.append(start.strftime("%Y/%m/%d %H:%M:%S"))


def _build_where(room, hero, period, date_from, date_to, ts_from="", ts_to="",
                 stake="", positions=None, action="", result="",
                 hero_range=None, opp_range=None):
    where, params = [], []
    if room and room != "ALL":
        where.append("room = ?")
        params.append(room)
    if hero and hero != "ALL":
        where.append("hero = ?")
        params.append(hero)
    _ts_range_clause(where, params, period, date_from, date_to, ts_from, ts_to)

    if stake:
        keys = [k for k in stake.split("||") if k]
        if keys:
            where.append("stake_key IN (" + ",".join("?" * len(keys)) + ")")
            params.extend(keys)

    if positions:
        where.append("pos IN (" + ",".join("?" * len(positions)) + ")")
        params.extend(positions)

    if action == "pfr":
        where.append("pfr = 1")
    elif action == "call_open":
        where.append("vpip = 1 AND pfr = 0 AND tb = 0")
    elif action == "3bet":
        where.append("tb = 1")
    elif action == "call_3bet":
        where.append("pfr = 1 AND f3o = 1 AND f3 = 0 AND tb = 0")
    elif action == "fold_3bet":
        where.append("f3 = 1")
    elif action == "4bet":
        where.append("pfr = 1 AND tb = 1 AND f3o = 1")

    if result == "won":
        where.append("net > 0")
    elif result == "lost":
        where.append("net < 0")
    elif result == "big":
        where.append("bb > 0 AND ABS(net) >= 20 * bb")
    elif result == "sd":
        where.append("sd = 1")
    elif result == "ev":
        where.append("ev_net IS NOT NULL")

    if hero_range:
        combos = sorted(hero_range)
        where.append("combo IN (" + ",".join("?" * len(combos)) + ")")
        params.extend(combos)

    if opp_range:
        combos = sorted(opp_range)
        ors = []
        for cb in combos:
            ors.append("(',' || COALESCE(opp_combos,'') || ',') LIKE ?")
            params.append("%," + cb + ",%")
        where.append("(" + " OR ".join(ors) + ")")

    return where, params


def query_dashboard_tuples(conn, period="24h", room="", hero="", date_from="", date_to=""):
    if period not in dict(PERIODS) and period != "custom":
        period = "24h"
    cols = (
        "sb, bb, pos, cards, net, vpip, pfr, tb, tbo, f3, f3o, flop, sd, won, rake, "
        "cbf_ip, cbf_ip_o, cbf_oop, cbf_oop_o, cbt_ip, cbt_ip_o, cbt_oop, cbt_oop_o, "
        "ev_net, derived_version, "
        "(CASE WHEN LOWER(COALESCE(tbl,'')) LIKE '%rush%' OR LOWER(COALESCE(tbl,'')) LIKE '%blitz%' OR UPPER(id) LIKE 'RC%' THEN 1 ELSE 0 END), "
        "(CASE WHEN UPPER(id) LIKE 'PK_%' THEN 1 ELSE 0 END), "
        "COALESCE(jp_fee, 0.0), COALESCE(cd_fee, 0.0)"
    )
    where, params = [], []
    if room and room != "ALL":
        where.append("room = ?")
        params.append(room)
    if hero and hero != "ALL":
        where.append("hero = ?")
        params.append(hero)
    _ts_range_clause(where, params, period, date_from, date_to)

    sql = f"SELECT {cols} FROM hands" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY ts ASC"
    old_factory = conn.row_factory
    conn.row_factory = None
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.row_factory = old_factory


def query_rows(conn, period="24h", room="", hero="", desc=False, date_from="", date_to="", ts_from="", ts_to="", sort_by="ts"):
    if period not in dict(PERIODS) and period != "custom":
        period = "24h"
    order = "DESC" if desc else "ASC"
    cols = (
        "id, room, hero, ts, tbl, sb, bb, pos, cards, combo, opp_cards, opp_combos, stake_key, "
        "net, pot, vpip, pfr, tb, tbo, f3, f3o, flop, sd, won, rake, jp_fee, cd_fee, "
        "cbf_ip, cbf_ip_o, cbf_oop, cbf_oop_o, cbt_ip, cbt_ip_o, cbt_oop, cbt_oop_o, "
        "ev_net, derived_version, allin_marked"
    )
    where, params = [], []
    if room and room != "ALL":
        where.append("room = ?")
        params.append(room)
    if hero and hero != "ALL":
        where.append("hero = ?")
        params.append(hero)
    _ts_range_clause(where, params, period, date_from, date_to, ts_from, ts_to)

    pos_case = "CASE pos " + " ".join(
        f"WHEN '{p}' THEN {idx}" for idx, p in enumerate(ORDER)
    ) + f" ELSE {len(ORDER)} END"

    sort_column = {
        "pot": "COALESCE(pot, 0)",
        "net": "COALESCE(net, 0)",
        "ev": "ev_net",
        "stake": "COALESCE(bb, 0)",
        "pos": pos_case,
    }.get(sort_by)

    ordering = [f"ts {order}"]
    if sort_column:
        ordering.insert(0, f"{sort_column} {order}")
    if sort_by == "ev":
        ordering.insert(0, "ev_net IS NULL")
    sql = f"SELECT {cols} FROM hands" + (" WHERE " + " AND ".join(where) if where else "")
    sql += " ORDER BY " + ", ".join(ordering)
    return conn.execute(sql, params).fetchall()


def get_hand_by_id(hid):
    with closing(connect_db()) as conn:
        return conn.execute("SELECT * FROM hands WHERE id=?", (hid,)).fetchone()


_HANDS_COLS = (
    "id, room, hero, ts, tbl, sb, bb, pos, cards, combo, opp_cards, opp_combos, stake_key, "
    "net, pot, vpip, pfr, tb, tbo, f3, f3o, flop, sd, won, rake, "
    "cbf_ip, cbf_ip_o, cbf_oop, cbf_oop_o, cbt_ip, cbt_ip_o, cbt_oop, cbt_oop_o, "
    "ev_net, derived_version, allin_marked"
)

_POS_CASE = "CASE pos " + " ".join(f"WHEN '{p}' THEN {i}" for i, p in enumerate(ORDER)) + f" ELSE {len(ORDER)} END"

_SORT_COLS = {
    "pot": "COALESCE(pot, 0)",
    "net": "COALESCE(net, 0)",
    "ev": "ev_net",
    "stake": "COALESCE(bb, 0)",
    "pos": _POS_CASE,
    "ts": "ts",
}


def query_hands_page(conn, room="", hero="", period="24h", date_from="", date_to="",
                     ts_from="", ts_to="", stake="", positions=None, action="", result="",
                     hero_range=None, opp_range=None,
                     sort_by="ts", sort_dir="desc", limit=100, offset=0):
    sort_dir_sql = "ASC" if sort_dir == "asc" else "DESC"
    where, params = _build_where(
        room, hero, period, date_from, date_to, ts_from, ts_to,
        stake=stake, positions=positions, action=action, result=result,
        hero_range=hero_range, opp_range=opp_range,
    )
    sql = f"SELECT {_HANDS_COLS} FROM hands" + (" WHERE " + " AND ".join(where) if where else "")
    if sort_by == "ev":
        sql += f" ORDER BY ev_net IS NULL, ev_net {sort_dir_sql}, ts DESC"
    else:
        col = _SORT_COLS.get(sort_by, "ts")
        sql += f" ORDER BY {col} {sort_dir_sql}, ts DESC"
    sql += " LIMIT ? OFFSET ?"
    params.extend([limit, offset])
    return conn.execute(sql, params).fetchall()


def count_hands(conn, room="", hero="", period="24h", date_from="", date_to="",
                ts_from="", ts_to="", stake="", positions=None, action="", result="",
                hero_range=None, opp_range=None):
    where, params = _build_where(
        room, hero, period, date_from, date_to, ts_from, ts_to,
        stake=stake, positions=positions, action=action, result=result,
        hero_range=hero_range, opp_range=opp_range,
    )
    sql = "SELECT COUNT(*) FROM hands" + (" WHERE " + " AND ".join(where) if where else "")
    return conn.execute(sql, params).fetchone()[0]


def hands_totals(conn, room="", hero="", period="24h", date_from="", date_to="",
                 ts_from="", ts_to="", stake="", positions=None, action="", result="",
                 hero_range=None, opp_range=None):
    where, params = _build_where(
        room, hero, period, date_from, date_to, ts_from, ts_to,
        stake=stake, positions=positions, action=action, result=result,
        hero_range=hero_range, opp_range=opp_range,
    )
    sql = (
        "SELECT COUNT(*) AS n, "
        "COALESCE(SUM(net), 0) AS net, "
        "COALESCE(SUM(COALESCE(ev_net, net)), 0) AS ev "
        "FROM hands" + (" WHERE " + " AND ".join(where) if where else "")
    )
    r = conn.execute(sql, params).fetchone()
    return {"n": r["n"], "net": r["net"], "ev": r["ev"]}


def matrix_agg(conn, room="", hero="", period="24h", date_from="", date_to="",
               ts_from="", ts_to="", stake="", positions=None, action="", result="",
               hero_range=None, opp_range=None):
    where, params = _build_where(
        room, hero, period, date_from, date_to, ts_from, ts_to,
        stake=stake, positions=positions, action=action, result=result,
        hero_range=hero_range, opp_range=opp_range,
    )
    where = list(where)
    where.append("combo IS NOT NULL AND combo != ''")
    sql = (
        "SELECT combo, COUNT(*) AS n, "
        "COALESCE(SUM(net), 0) AS net, "
        "COALESCE(SUM(COALESCE(ev_net, net)), 0) AS ev, "
        "COALESCE(SUM(CASE WHEN bb > 0 THEN COALESCE(ev_net, net) / bb ELSE 0 END), 0) AS bb_sum "
        "FROM hands WHERE " + " AND ".join(where) + " GROUP BY combo"
    )
    out = {}
    for r in conn.execute(sql, params).fetchall():
        out[r["combo"]] = {
            "n": r["n"],
            "net": r["net"],
            "ev": r["ev"],
            "bb": r["bb_sum"],
        }
    return out


def available_stakes(conn, room="", hero="", period="24h", date_from="", date_to="",
                     ts_from="", ts_to=""):
    where, params = _build_where(room, hero, period, date_from, date_to, ts_from, ts_to)
    where = list(where)
    where.append("stake_key IS NOT NULL AND stake_key != ''")
    sql = (
        "SELECT stake_key, COUNT(*) AS n, MAX(bb) AS bb_max, MAX(sb) AS sb_max "
        "FROM hands WHERE " + " AND ".join(where) +
        " GROUP BY stake_key ORDER BY bb_max DESC, sb_max DESC"
    )
    return [(r["stake_key"], r["n"]) for r in conn.execute(sql, params).fetchall()]


def prev_next_hand_ids(conn, current_id, room="", hero="", period="24h",
                       date_from="", date_to="", ts_from="", ts_to="",
                       sort_by="ts", sort_dir="desc"):
    row = conn.execute("SELECT id, ts FROM hands WHERE id=?", (current_id,)).fetchone()
    if not row:
        return None, None
    cur_ts = row["ts"]
    where, params = _build_where(room, hero, period, date_from, date_to, ts_from, ts_to)
    base_where = (" AND ".join(where) if where else "1=1")
    if sort_dir == "asc":
        prev_q = f"SELECT id FROM hands WHERE {base_where} AND ts < ? ORDER BY ts DESC LIMIT 1"
        next_q = f"SELECT id FROM hands WHERE {base_where} AND ts > ? ORDER BY ts ASC LIMIT 1"
    else:
        prev_q = f"SELECT id FROM hands WHERE {base_where} AND ts > ? ORDER BY ts ASC LIMIT 1"
        next_q = f"SELECT id FROM hands WHERE {base_where} AND ts < ? ORDER BY ts DESC LIMIT 1"
    prev_row = conn.execute(prev_q, params + [cur_ts]).fetchone()
    next_row = conn.execute(next_q, params + [cur_ts]).fetchone()
    return (prev_row["id"] if prev_row else None, next_row["id"] if next_row else None)


def recalculate_derived(progress=None):
    columns = ("vpip", "pfr", "tb", "tbo", "f3", "f3o", "flop", "sd", "won", "net", "rake", "jp_fee", "cd_fee",
               "cbf_ip", "cbf_ip_o", "cbf_oop", "cbf_oop_o",
               "cbt_ip", "cbt_ip_o", "cbt_oop", "cbt_oop_o", "ev_net",
               "combo", "opp_combos", "stake_key", "allin_marked")
    with closing(connect_db()) as c:
        candidates = c.execute(
            "SELECT id, raw FROM hands WHERE derived_version < ?", (DERIVED_VERSION,)
        ).fetchall()
        updates = []
        unavailable = 0
        for index, row in enumerate(candidates, 1):
            try:
                parsed = _parse_any_hand(row["raw"] or "", calculate_ev=True)
            except ValueError:
                parsed = None
            if parsed:
                updates.append(
                    tuple(parsed.get(key) for key in columns) + (DERIVED_VERSION, row["id"])
                )
            else:
                unavailable += 1
            if progress and index % 100 == 0:
                progress(f"Пересчёт раздач: {index:,}/{len(candidates):,}")
        assignments = ", ".join(f"{key}=?" for key in columns)
        c.executemany(
            f"UPDATE hands SET {assignments}, derived_version=? WHERE id=?",
            updates,
        )
        c.commit()
        return len(updates), unavailable


def _iter_hand_texts(path):
    if os.path.isfile(path):
        targets = [path]
    else:
        targets = (
            glob.glob(os.path.join(path, "**", "*.txt"), recursive=True)
            + glob.glob(os.path.join(path, "**", "*.zip"), recursive=True)
        )

    for target in targets:
        if target.lower().endswith(".zip"):
            try:
                with zipfile.ZipFile(target, "r") as zf:
                    for inner in zf.namelist():
                        if inner.lower().endswith(".txt") and not inner.endswith("/"):
                            try:
                                raw_bytes = zf.read(inner)
                                txt = raw_bytes.decode("utf-8-sig", errors="replace")
                                yield f"{os.path.basename(target)}:{inner}", txt
                            except Exception:
                                yield f"{os.path.basename(target)}:{inner}", None
            except (OSError, zipfile.BadZipFile):
                yield target, None
        else:
            try:
                with open(target, encoding="utf-8-sig") as fp:
                    yield target, fp.read()
            except (OSError, UnicodeError):
                yield target, None


def import_path(path, progress=None):
    path = os.path.abspath(os.path.expanduser(path.strip().strip('"')))
    sources = list(_iter_hand_texts(path))
    with closing(connect_db()) as c:
        c.execute("PRAGMA synchronous=OFF")
        c.execute("PRAGMA cache_size=-200000")
        c.execute("PRAGMA temp_store=MEMORY")

        existing_ids = {r[0] for r in c.execute("SELECT id FROM hands").fetchall()}
        seen = new = duplicates = rejected = unreadable = 0
        batch = []
        cols = HAND_KEYS + ["rake_v2", "derived_version"]
        sql = "INSERT OR IGNORE INTO hands (" + ",".join(cols) + ") VALUES (" + ",".join("?" * len(cols)) + ")"

        for index, (_, txt) in enumerate(sources, 1):
            if progress:
                progress(f"Импорт файлов: {index:,}/{len(sources):,}")
            if txt is None:
                unreadable += 1
                continue
            for part in SPLIT_HANDS_RE.split(txt):
                s = part.lstrip()
                if not s.startswith(("Poker Hand #", "PokerStars Hand #", "Hand #")):
                    continue
                seen += 1
                hid = _extract_any_hand_id(s)
                if hid and hid in existing_ids:
                    duplicates += 1
                    continue
                try:
                    h = _parse_any_hand(s, calculate_ev=True)
                except ValueError:
                    h = None
                if not h:
                    rejected += 1
                    continue
                existing_ids.add(h["id"])
                batch.append([h.get(k) for k in HAND_KEYS] + [1, DERIVED_VERSION])
                if len(batch) >= 2000:
                    new += c.executemany(sql, batch).rowcount
                    batch.clear()
        if batch:
            new += c.executemany(sql, batch).rowcount
        c.commit()
        c.execute("PRAGMA synchronous=NORMAL")
        return len(sources), seen, new, duplicates, rejected, unreadable
