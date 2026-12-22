from contextlib import closing
from datetime import datetime, timedelta
import glob
import os
import re
import sqlite3
from config import DB_PATH, HAND_KEYS, PERIODS
from core.allin_ev import ALLIN_RE
from core.poker_math import money
from rooms.ggpoker import extract_hand_id, extract_opp_cards, extract_total_rake, parse_ggpoker_hand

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

def connect_db():
    c = sqlite3.connect(DB_PATH, timeout=30.0)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA synchronous=NORMAL")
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
        c.commit()

    need_rake = c.execute("SELECT id, raw FROM hands WHERE rake_v2 IS NULL OR rake_v2 = 0").fetchall()
    if need_rake:
        rake_updates = [(_calc_hero_rake_from_raw(row["raw"] or ""), row["id"]) for row in need_rake]
        c.executemany("UPDATE hands SET rake=?, rake_v2=1 WHERE id=?", rake_updates)
        c.commit()

    missing_opp = c.execute("SELECT id, raw FROM hands WHERE opp_cards IS NULL").fetchall()
    if missing_opp:
        opp_updates = [(extract_opp_cards(row["raw"] or ""), row["id"]) for row in missing_opp]
        c.executemany("UPDATE hands SET opp_cards=? WHERE id=?", opp_updates)
        c.commit()

    c.execute("CREATE INDEX IF NOT EXISTS idx_hands_ts ON hands(ts)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_hands_profile ON hands(room, hero, ts)")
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

def query_rows(conn, period="24h", room="", hero="", desc=False, date_from="", date_to="", ts_from="", ts_to=""):
    if period not in dict(PERIODS) and period != "custom":
        period = "24h"
    order = "DESC" if desc else "ASC"
    cols = (
        "id, room, hero, ts, tbl, sb, bb, pos, cards, opp_cards, net, pot, vpip, pfr, tb, tbo, f3, f3o, flop, sd, won, rake, "
        "cbf_ip, cbf_ip_o, cbf_oop, cbf_oop_o, cbt_ip, cbt_ip_o, cbt_oop, cbt_oop_o, ev_net"
    )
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
    elif period != "all":
        now = datetime.now()
        if period == "24h":
            start = now - timedelta(hours=24)
        elif period == "week":
            start = now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=now.weekday())
        else:
            start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        where.append("ts >= ?")
        params.append(start.strftime("%Y/%m/%d %H:%M:%S"))

    sql = f"SELECT {cols} FROM hands" + (" WHERE " + " AND ".join(where) if where else "") + f" ORDER BY ts {order}"
    return conn.execute(sql, params).fetchall()

def get_hand_by_id(hid):
    with closing(connect_db()) as conn:
        return conn.execute("SELECT * FROM hands WHERE id=?", (hid,)).fetchone()

def recalculate_ev_only():
    with closing(connect_db()) as c:
        c.execute("UPDATE hands SET ev_net=NULL")
        candidates = c.execute("SELECT id, raw FROM hands WHERE raw IS NOT NULL").fetchall()
        updates = []
        allin_count = 0
        for row in candidates:
            raw = row["raw"] or ""
            if not ALLIN_RE.search(raw):
                continue
            allin_count += 1
            parsed = parse_ggpoker_hand(raw, calculate_ev=True)
            value = parsed["ev_net"] if parsed else None
            updates.append((value, row["id"]))
        if updates:
            c.executemany("UPDATE hands SET ev_net=? WHERE id=?", updates)
        c.commit()
        return allin_count, sum(1 for value, _ in updates if value is not None)

def import_path(path):
    path = os.path.abspath(os.path.expanduser(path.strip().strip('"')))
    files = [path] if os.path.isfile(path) else glob.glob(os.path.join(path, "**", "*.txt"), recursive=True)
    with closing(connect_db()) as c:
        existing_ids = {r[0] for r in c.execute("SELECT id FROM hands").fetchall()}
        seen, new = 0, 0
        batch = []
        cols = HAND_KEYS + ["opp_cards", "rake_v2"]
        sql = "INSERT OR IGNORE INTO hands (" + ",".join(cols) + ") VALUES (%s)" % ",".join("?" * len(cols))

        for f in files:
            with open(f, encoding="utf-8", errors="ignore") as fp:
                txt = fp.read()
            for part in re.split(r"(?m)^(?=Poker Hand #)", txt):
                if not part.strip().startswith("Poker Hand #"):
                    continue
                seen += 1
                hid = extract_hand_id(part)
                if hid and hid in existing_ids:
                    continue
                h = parse_ggpoker_hand(part, calculate_ev=True)
                if h:
                    existing_ids.add(h["id"])
                    batch.append([h[k] for k in HAND_KEYS] + [h.get("opp_cards", ""), 1])
                    if len(batch) >= 500:
                        c.executemany(sql, batch)
                        new += len(batch)
                        batch.clear()
        if batch:
            c.executemany(sql, batch)
            new += len(batch)
        c.commit()
        return len(files), seen, new
