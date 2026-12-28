from contextlib import closing
from datetime import datetime, timedelta
import glob
import os
import re
import sqlite3
import zipfile
from config import DB_PATH, HAND_KEYS, ORDER, PERIODS
from core.allin_ev import ALLIN_RE
from core.poker_math import money
from rooms.ggpoker import extract_hand_id, extract_opp_cards, extract_total_rake, parse_ggpoker_hand
from rooms.pokerking import extract_pk_hand_id, parse_pokerking_hand

SCHEMA_VERSION = 1
DERIVED_VERSION = 2

POT_RE = re.compile(r"Total pot \$([\d.,]+)")
HERO_RET_RE = re.compile(r"Uncalled bet \(\$([\d.,]+)\) returned to Hero")
HERO_ACT_RE = re.compile(
    r"^Hero: (posts small blind|posts big blind|posts missed blind|calls|bets|raises)\b"
    r"(?: \$([\d.,]+))?(?: to \$([\d.,]+))?",
    re.M,
)
SPLIT_HANDS_RE = re.compile(r"(?m)^(?=(?:Poker|PokerStars) Hand #|Hand #\d+\s*-)")

_DASH_CACHE = {}

def clear_dashboard_cache():
    _DASH_CACHE.clear()

def get_dash_cache(key):
    return _DASH_CACHE.get(key)

def set_dash_cache(key, val):
    if len(_DASH_CACHE) > 24:
        _DASH_CACHE.clear()
    _DASH_CACHE[key] = val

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

def connect_db():
    c = sqlite3.connect(DB_PATH, timeout=30.0)
    c.row_factory = sqlite3.Row
    c.execute("CREATE INDEX IF NOT EXISTS idx_hands_hero ON hands(hero)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_hands_room_hero ON hands(room, hero)")
    if c.execute("PRAGMA user_version").fetchone()[0] >= SCHEMA_VERSION:
        return c
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA synchronous=NORMAL")
    c.execute("BEGIN IMMEDIATE")
    if c.execute("PRAGMA user_version").fetchone()[0] >= SCHEMA_VERSION:
        c.commit()
        return c
    c.execute(
        "CREATE TABLE IF NOT EXISTS hands(id TEXT PRIMARY KEY, room TEXT DEFAULT 'GGPoker', hero TEXT DEFAULT 'Hero',"
        " ts TEXT, tbl TEXT, sb REAL, bb REAL, pos TEXT,"
        " cards TEXT, opp_cards TEXT, net REAL, pot REAL, vpip INT, pfr INT, tb INT, tbo INT, f3 INT, f3o INT, flop INT, sd INT,"
        " won INT, rake REAL, cbf_ip INT DEFAULT 0, cbf_ip_o INT DEFAULT 0, cbf_oop INT DEFAULT 0,"
        " cbf_oop_o INT DEFAULT 0, cbt_ip INT DEFAULT 0, cbt_ip_o INT DEFAULT 0, cbt_oop INT DEFAULT 0,"
        " cbt_oop_o INT DEFAULT 0, ev_net REAL, raw TEXT)"
    )
    existing = {r[1] for r in c.execute("PRAGMA table_info(hands)")}
    additions = {
        "room": "TEXT DEFAULT 'GGPoker'",
        "hero": "TEXT DEFAULT 'Hero'",
        "sb": "REAL",
        "pot": "REAL",
        "opp_cards": "TEXT",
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

    missing_pot = c.execute("SELECT id, raw FROM hands WHERE pot IS NULL").fetchall()
    if missing_pot:
        pot_updates = []
        for row in missing_pot:
            m = POT_RE.search(row["raw"] or "")
            pot_updates.append((round(money(m.group(1)), 2) if m else 0.0, row["id"]))
        c.executemany("UPDATE hands SET pot=? WHERE id=?", pot_updates)

    need_rake = c.execute("SELECT id, raw FROM hands WHERE rake_v2 IS NULL OR rake_v2 = 0").fetchall()
    if need_rake:
        rake_updates = [(_calc_hero_rake_from_raw(row["raw"] or ""), row["id"]) for row in need_rake]
        c.executemany("UPDATE hands SET rake=?, rake_v2=1 WHERE id=?", rake_updates)

    missing_opp = c.execute("SELECT id, raw FROM hands WHERE opp_cards IS NULL").fetchall()
    if missing_opp:
        opp_updates = [(extract_opp_cards(row["raw"] or ""), row["id"]) for row in missing_opp]
        c.executemany("UPDATE hands SET opp_cards=? WHERE id=?", opp_updates)

    c.execute("CREATE INDEX IF NOT EXISTS idx_hands_ts ON hands(ts)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_hands_profile ON hands(room, hero, ts)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_hands_hero ON hands(hero)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_hands_room_hero ON hands(room, hero)")
    c.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
    c.commit()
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

def _build_period_where(period="24h", room="", hero="", date_from="", date_to="", ts_from="", ts_to=""):
    if period not in dict(PERIODS) and period != "custom":
        period = "24h"
    where, params = [], []
    if room and room != "ALL":
        where.append("room = ?")
        params.append(room)
    if hero and hero != "ALL":
        where.append("hero = ?")
        params.append(hero)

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
    return where, params

def query_dashboard_grouped(conn, period="24h", room="", hero="", date_from="", date_to=""):
    where, params = _build_period_where(period, room, hero, date_from, date_to)
    w_sql = (" WHERE " + " AND ".join(where)) if where else ""
    sql = f"""
        SELECT
            COALESCE(bb, 0.0) AS bb_v,
            COALESCE(sb, 0.0) AS sb_v,
            (CASE WHEN LOWER(COALESCE(tbl,'')) LIKE '%rush%' OR LOWER(COALESCE(tbl,'')) LIKE '%blitz%' OR UPPER(id) LIKE 'RC%' THEN 1 ELSE 0 END) AS is_rush,
            (CASE WHEN UPPER(id) LIKE 'PK_%' THEN 1 ELSE 0 END) AS is_pk,
            COALESCE(pos, '—') AS pos_v,
            COUNT(*) AS n,
            SUM(COALESCE(net, 0.0)) AS net_sum,
            SUM(CASE WHEN ev_net IS NOT NULL THEN ev_net - COALESCE(net, 0.0) ELSE 0.0 END) AS ev_diff,
            SUM(COALESCE(rake, 0.0)) AS rake_sum,
            SUM(CASE WHEN bb > 0 THEN COALESCE(net, 0.0) / bb ELSE 0.0 END) AS bb_net,
            SUM(CASE WHEN bb > 0 THEN COALESCE(ev_net, COALESCE(net, 0.0)) / bb ELSE 0.0 END) AS bb_ev,
            SUM(CASE WHEN bb > 0 THEN COALESCE(rake, 0.0) / bb ELSE 0.0 END) AS bb_rake,
            SUM(CASE WHEN bb > 0 AND sd = 1 THEN COALESCE(net, 0.0) / bb ELSE 0.0 END) AS bb_sd,
            SUM(CASE WHEN bb > 0 AND COALESCE(sd, 0) = 0 THEN COALESCE(net, 0.0) / bb ELSE 0.0 END) AS bb_nsd,
            SUM(COALESCE(vpip, 0)),
            SUM(COALESCE(pfr, 0)),
            SUM(COALESCE(tb, 0)),
            SUM(COALESCE(tbo, 0)),
            SUM(COALESCE(f3, 0)),
            SUM(COALESCE(f3o, 0)),
            SUM(COALESCE(flop, 0)),
            SUM(COALESCE(sd, 0)),
            SUM(CASE WHEN flop = 1 THEN COALESCE(won, 0) ELSE 0 END),
            SUM(CASE WHEN sd = 1 THEN COALESCE(won, 0) ELSE 0 END),
            SUM(COALESCE(cbf_ip, 0)),
            SUM(COALESCE(cbf_ip_o, 0)),
            SUM(COALESCE(cbf_oop, 0)),
            SUM(COALESCE(cbf_oop_o, 0)),
            SUM(COALESCE(cbt_ip, 0)),
            SUM(COALESCE(cbt_ip_o, 0)),
            SUM(COALESCE(cbt_oop, 0)),
            SUM(COALESCE(cbt_oop_o, 0)),
            SUM(CASE WHEN derived_version < {DERIVED_VERSION} THEN 1 ELSE 0 END)
        FROM hands
        {w_sql}
        GROUP BY bb_v, sb_v, is_rush, is_pk, pos_v
    """
    old_factory = conn.row_factory
    conn.row_factory = None
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.row_factory = old_factory

def query_dashboard_tuples(conn, period="24h", room="", hero="", date_from="", date_to="", need_cards=False):
    cols = (
        "sb, bb, pos, " + ("cards" if need_cards else "''") + ", net, "
        "0, 0, 0, 0, 0, 0, 0, sd, 0, 0, "
        "0, 0, 0, 0, 0, 0, 0, 0, "
        "ev_net, 0, "
        "(CASE WHEN LOWER(COALESCE(tbl,'')) LIKE '%rush%' OR LOWER(COALESCE(tbl,'')) LIKE '%blitz%' OR UPPER(id) LIKE 'RC%' THEN 1 ELSE 0 END), "
        "(CASE WHEN UPPER(id) LIKE 'PK_%' THEN 1 ELSE 0 END)"
    )
    where, params = _build_period_where(period, room, hero, date_from, date_to)
    sql = f"SELECT {cols} FROM hands" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY ts ASC"
    old_factory = conn.row_factory
    conn.row_factory = None
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.row_factory = old_factory

def query_rows(conn, period="24h", room="", hero="", desc=False, date_from="", date_to="", ts_from="", ts_to="", sort_by="ts"):
    order = "DESC" if desc else "ASC"
    cols = (
        "id, room, hero, ts, tbl, sb, bb, pos, cards, opp_cards, net, pot, vpip, pfr, tb, tbo, f3, f3o, flop, sd, won, rake, "
        "cbf_ip, cbf_ip_o, cbf_oop, cbf_oop_o, cbt_ip, cbt_ip_o, cbt_oop, cbt_oop_o, ev_net, derived_version, allin_marked"
    )
    where, params = _build_period_where(period, room, hero, date_from, date_to, ts_from, ts_to)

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

def recalculate_derived(progress=None):
    columns = ("vpip", "pfr", "tb", "tbo", "f3", "f3o", "flop", "sd", "won", "net", "rake",
               "cbf_ip", "cbf_ip_o", "cbf_oop", "cbf_oop_o",
               "cbt_ip", "cbt_ip_o", "cbt_oop", "cbt_oop_o", "ev_net")
    with closing(connect_db()) as c:
        candidates = c.execute("SELECT id, raw FROM hands WHERE derived_version < ?", (DERIVED_VERSION,)).fetchall()
        updates = []
        unavailable = 0
        for index, row in enumerate(candidates, 1):
            try:
                parsed = _parse_any_hand(row["raw"] or "", calculate_ev=True)
            except ValueError:
                parsed = None
            if parsed:
                updates.append(tuple(parsed[key] for key in columns) + (bool(ALLIN_RE.search(row["raw"])), DERIVED_VERSION, row["id"]))
            else:
                unavailable += 1
            if progress and index % 100 == 0:
                progress(f"Пересчёт раздач: {index:,}/{len(candidates):,}")
        assignments = ", ".join(f"{key}=?" for key in columns)
        c.executemany(f"UPDATE hands SET {assignments}, allin_marked=?, derived_version=? WHERE id=?", updates)
        c.commit()
        clear_dashboard_cache()
        return len(updates), unavailable

def _iter_hand_texts(path):
    """Возвращает (source_name, text) для всех .txt файлов и вложенных .zip архивов."""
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
        existing_ids = {r[0] for r in c.execute("SELECT id FROM hands").fetchall()}
        seen = new = duplicates = rejected = unreadable = 0
        batch = []
        cols = HAND_KEYS + ["opp_cards", "rake_v2", "derived_version", "allin_marked"]
        sql = "INSERT OR IGNORE INTO hands (" + ",".join(cols) + ") VALUES (%s)" % ",".join("?" * len(cols))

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
                batch.append([h[k] for k in HAND_KEYS] + [h.get("opp_cards", ""), 1, DERIVED_VERSION, bool(ALLIN_RE.search(h["raw"]))])
                if len(batch) >= 500:
                    new += c.executemany(sql, batch).rowcount
                    batch.clear()
        if batch:
            new += c.executemany(sql, batch).rowcount
        c.commit()
        clear_dashboard_cache()
        return len(sources), seen, new, duplicates, rejected, unreadable
