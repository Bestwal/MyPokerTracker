from contextlib import closing
from datetime import datetime, timedelta
from config import ORDER, PERIODS
from database.schema import connect_db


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
    cur_ts, cur_id = row["ts"], row["id"]
    where, params = _build_where(room, hero, period, date_from, date_to, ts_from, ts_to)
    base_where = (" AND ".join(where) if where else "1=1")
    if sort_dir == "asc":
        prev_q = f"SELECT id FROM hands WHERE {base_where} AND (ts < ? OR (ts = ? AND id < ?)) ORDER BY ts DESC, id DESC LIMIT 1"
        next_q = f"SELECT id FROM hands WHERE {base_where} AND (ts > ? OR (ts = ? AND id > ?)) ORDER BY ts ASC, id ASC LIMIT 1"
    else:
        prev_q = f"SELECT id FROM hands WHERE {base_where} AND (ts > ? OR (ts = ? AND id > ?)) ORDER BY ts ASC, id ASC LIMIT 1"
        next_q = f"SELECT id FROM hands WHERE {base_where} AND (ts < ? OR (ts = ? AND id < ?)) ORDER BY ts DESC, id DESC LIMIT 1"
    prev_row = conn.execute(prev_q, params + [cur_ts, cur_ts, cur_id]).fetchone()
    next_row = conn.execute(next_q, params + [cur_ts, cur_ts, cur_id]).fetchone()
    return (prev_row["id"] if prev_row else None, next_row["id"] if next_row else None)

