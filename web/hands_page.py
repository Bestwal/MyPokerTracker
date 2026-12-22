from contextlib import closing
import html
from config import HAND_RANKS, ORDER, PERIODS, RANKS
from core.poker_math import is_rush_hand, stake_label
from database.db import connect_db, get_hand_by_id, get_profiles, query_rows
from replay.replayer import render_replayer_html
from web.layout import build_url, cls, fmt_cards, render_page, top_controls

def parse_combo_parts(combo_str):
    s = (combo_str or "").strip()
    if len(s) >= 2 and s[0].upper() in RANKS and s[1].upper() in RANKS:
        c1, c2 = s[0].upper(), s[1].upper()
        suit = s[2].lower() if len(s) >= 3 and s[2].lower() in ("s", "o") else ""
        return c1, c2, suit
    return "", "", ""

def match_hand_filter(cards_str, c1, c2, suit_type):
    if not c1 and not c2 and not suit_type:
        return True
    parts = (cards_str or "").strip().split()
    if len(parts) != 2 or len(parts[0]) != 2 or len(parts[1]) != 2:
        return False
    r1, s1 = parts[0][0].upper(), parts[0][1].lower()
    r2, s2 = parts[1][0].upper(), parts[1][1].lower()
    is_suited = s1 == s2

    if suit_type == "s" and not is_suited:
        return False
    if suit_type == "o" and is_suited:
        return False

    if c1 and c2:
        return (r1 == c1 and r2 == c2) or (r1 == c2 and r2 == c1)
    target = c1 or c2
    if target:
        return r1 == target or r2 == target
    return True

def match_opp_filter(opp_cards_str, oc1, oc2, osuit):
    if not oc1 and not oc2 and not osuit:
        return True
    if not opp_cards_str:
        return False
    for hand in opp_cards_str.split("|"):
        if match_hand_filter(hand.strip(), oc1, oc2, osuit):
            return True
    return False

def hands_view(q):
    pos = q.get("pos", [""])[0]
    res = q.get("res", [""])[0]
    stake = q.get("stake", [""])[0].strip()
    date_from = q.get("date_from", [""])[0].strip()
    date_to = q.get("date_to", [""])[0].strip()
    ts_from = q.get("ts_from", [""])[0].strip()
    ts_to = q.get("ts_to", [""])[0].strip()
    period = q.get("period", ["24h"])[0]
    if period not in dict(PERIODS) and period != "custom":
        period = "24h"

    c1 = q.get("c1", [""])[0].strip().upper()
    c2 = q.get("c2", [""])[0].strip().upper()
    suit = q.get("suit", [""])[0].strip().lower()
    if c1 not in RANKS:
        c1 = ""
    if c2 not in RANKS:
        c2 = ""
    if suit not in ("s", "o"):
        suit = ""

    oc1 = q.get("oc1", [""])[0].strip().upper()
    oc2 = q.get("oc2", [""])[0].strip().upper()
    osuit = q.get("osuit", [""])[0].strip().lower()
    if oc1 not in RANKS:
        oc1 = ""
    if oc2 not in RANKS:
        oc2 = ""
    if osuit not in ("s", "o"):
        osuit = ""

    legacy_combo = q.get("combo", [""])[0].strip()
    if legacy_combo and not c1 and not c2:
        c1, c2, suit = parse_combo_parts(legacy_combo)

    sort_by = q.get("sort", ["ts"])[0]
    if sort_by not in ("ts", "pot", "net", "ev"):
        sort_by = "ts"
    sort_dir = q.get("dir", ["desc"])[0]
    if sort_dir not in ("asc", "desc"):
        sort_dir = "desc"

    with closing(connect_db()) as conn:
        rooms, heroes = get_profiles(conn)
        room = q.get("room", [rooms[0]])[0]
        hero = q.get("hero", [heroes[0]])[0]
        rows = query_rows(
            conn, period=period, room=room, hero=hero, desc=True,
            date_from=date_from, date_to=date_to, ts_from=ts_from, ts_to=ts_to
        )
        extra_h = {
            "pos": pos, "res": res, "c1": c1, "c2": c2, "suit": suit,
            "oc1": oc1, "oc2": oc2, "osuit": osuit, "sort": sort_by, "dir": sort_dir
        }
        controls = top_controls(
            conn, period, room, hero, "/hands", "$", stake,
            date_from=date_from, date_to=date_to, extra_hidden=extra_h
        )

    stake_pairs = {(r["bb"] or 0.0, r["sb"] or 0.0, is_rush_hand(r["tbl"], r["id"])) for r in rows if r["bb"]}
    available_stakes = [
        stake_label(sb_v, bb_v, "RushAndCash" if rush else "")
        for bb_v, sb_v, rush in sorted(stake_pairs, key=lambda x: (x[0], x[1], x[2]), reverse=True)
    ]
    if stake and stake not in available_stakes:
        available_stakes.append(stake)

    if stake:
        rows = [r for r in rows if stake_label(r["sb"] or 0.0, r["bb"] or 0.0, r["tbl"], r["id"]) == stake]
    if c1 or c2 or suit:
        rows = [r for r in rows if match_hand_filter(r["cards"], c1, c2, suit)]
    if oc1 or oc2 or osuit:
        rows = [r for r in rows if match_opp_filter(r["opp_cards"], oc1, oc2, osuit)]
    if pos:
        rows = [r for r in rows if r["pos"] == pos]
    if res == "won":
        rows = [r for r in rows if r["net"] > 0]
    elif res == "lost":
        rows = [r for r in rows if r["net"] < 0]
    elif res == "big":
        rows = [r for r in rows if r["bb"] and abs(r["net"]) >= 20 * r["bb"]]
    elif res == "sd":
        rows = [r for r in rows if r["sd"]]
    elif res == "ev":
        rows = [r for r in rows if r["ev_net"] is not None]

    reverse = sort_dir == "desc"
    if sort_by == "ts":
        rows.sort(key=lambda r: r["ts"] or "", reverse=reverse)
    elif sort_by == "pot":
        rows.sort(key=lambda r: r["pot"] or 0.0, reverse=reverse)
    elif sort_by == "net":
        rows.sort(key=lambda r: r["net"] or 0.0, reverse=reverse)
    elif sort_by == "ev":
        rows.sort(
            key=lambda r: (r["ev_net"] is not None, r["ev_net"] if r["ev_net"] is not None else -1e18),
            reverse=reverse,
        )

    opt = lambda v, t, cur: "<option value='%s'%s>%s</option>" % (
        html.escape(v, quote=True),
        " selected" if v == cur else "",
        html.escape(t),
    )
    rank_opts_1 = opt("", "Карта 1", c1) + "".join(opt(rk, rk, c1) for rk in HAND_RANKS)
    rank_opts_2 = opt("", "Карта 2", c2) + "".join(opt(rk, rk, c2) for rk in HAND_RANKS)
    suit_opts = "".join(
        opt(v, t, suit)
        for v, t in [("", "Suited + Offsuit"), ("s", "Suited (s)"), ("o", "Offsuit (o)")]
    )
    opp_opts_1 = opt("", "Опп 1", oc1) + "".join(opt(rk, rk, oc1) for rk in HAND_RANKS)
    opp_opts_2 = opt("", "Опп 2", oc2) + "".join(opt(rk, rk, oc2) for rk in HAND_RANKS)
    opp_suit_opts = "".join(
        opt(v, t, osuit)
        for v, t in [("", "Масть опп."), ("s", "Опп Suited (s)"), ("o", "Опп Offsuit (o)")]
    )
    stake_opts = opt("", "Все лимиты", stake) + "".join(opt(st, st, stake) for st in available_stakes)

    form = (
        controls
        + "<form>"
        "<input type=hidden name=room value='%s'>"
        "<input type=hidden name=hero value='%s'>"
        "<input type=hidden name=period value='%s'>"
        "<input type=hidden name=date_from value='%s'>"
        "<input type=hidden name=date_to value='%s'>"
        "<input type=hidden name=ts_from value='%s'>"
        "<input type=hidden name=ts_to value='%s'>"
        "<input type=hidden name=sort value='%s'>"
        "<input type=hidden name=dir value='%s'>"
        "<select name=pos>%s</select>"
        "<select name=res>%s</select>"
        "<select name=stake title='Лимит'>%s</select>"
        "<span class='mut' style='font-size:13px'>Hero:</span>"
        "<select name=c1 title='Первая карта Hero'>%s</select>"
        "<select name=c2 title='Вторая карта Hero'>%s</select>"
        "<select name=suit title='Тип масти Hero'>%s</select>"
        "<span class='mut' style='font-size:13px'>Опп:</span>"
        "<select name=oc1 title='Первая карта оппонента'>%s</select>"
        "<select name=oc2 title='Вторая карта оппонента'>%s</select>"
        "<select name=osuit title='Тип масти оппонента'>%s</select>"
        "<button>Показать</button>"
        "</form>"
        % (
            html.escape(room, quote=True),
            html.escape(hero, quote=True),
            html.escape(period, quote=True),
            html.escape(date_from, quote=True),
            html.escape(date_to, quote=True),
            html.escape(ts_from, quote=True),
            html.escape(ts_to, quote=True),
            html.escape(sort_by, quote=True),
            html.escape(sort_dir, quote=True),
            opt("", "Все позиции", pos) + "".join(opt(p, p, pos) for p in ORDER),
            "".join(
                opt(v, t, res)
                for v, t in [
                    ("", "Любой результат"),
                    ("won", "Выигрыш"),
                    ("lost", "Проигрыш"),
                    ("big", "Крупные (от 20 bb)"),
                    ("sd", "С шоудауном"),
                    ("ev", "Только All-in EV"),
                ]
            ),
            stake_opts,
            rank_opts_1,
            rank_opts_2,
            suit_opts,
            opp_opts_1,
            opp_opts_2,
            opp_suit_opts,
        )
    )

    def sort_th(col_key, title):
        is_act = sort_by == col_key
        next_dir = ("asc" if sort_dir == "desc" else "desc") if is_act else "desc"
        arrow = (" ▼" if sort_dir == "desc" else " ▲") if is_act else " ↕"
        href = build_url(
            "/hands", room=room, hero=hero, period=period, date_from=date_from, date_to=date_to,
            ts_from=ts_from, ts_to=ts_to, pos=pos, res=res, c1=c1, c2=c2, suit=suit,
            oc1=oc1, oc2=oc2, osuit=osuit, stake=stake, sort=col_key, dir=next_dir
        )
        cls_s = "sort-link active" if is_act else "sort-link"
        return "<th><a class='%s' href='%s'>%s%s</a></th>" % (
            cls_s, html.escape(href, quote=True), html.escape(title), arrow
        )

    thead = (
        "<tr>%s<th>Лимит</th><th>Позиция</th><th>Карты</th><th>Карты опп.</th>%s%s%s</tr>"
        % (
            sort_th("ts", "Время"),
            sort_th("pot", "Банк"),
            sort_th("net", "Результат"),
            sort_th("ev", "All-in EV"),
        )
    )

    back_href = build_url(
        "/hands", room=room, hero=hero, period=period, date_from=date_from, date_to=date_to,
        ts_from=ts_from, ts_to=ts_to, pos=pos, res=res, c1=c1, c2=c2, suit=suit,
        oc1=oc1, oc2=oc2, osuit=osuit, stake=stake, sort=sort_by, dir=sort_dir
    )

    trs = "".join(
        "<tr class='hand-row' onclick=\"window.location='%s'\">"
        "<td><a href='%s'>%s</a></td><td>%s</td><td>%s</td><td>%s</td><td>%s</td>"
        "<td>$%.2f <span class='mut'>(%.1f bb)</span></td>"
        "<td class=%s>$%+.2f</td><td>%s</td></tr>"
        % (
            html.escape(build_url("/hand", id=r["id"], back=back_href), quote=True),
            html.escape(build_url("/hand", id=r["id"], back=back_href), quote=True),
            html.escape(r["ts"]),
            html.escape(stake_label(r["sb"] or 0.0, r["bb"] or 0.0, r["tbl"], r["id"])),
            html.escape(r["pos"]),
            fmt_cards(r["cards"]),
            fmt_cards(r["opp_cards"]) if r["opp_cards"] else "<span class='mut'>—</span>",
            r["pot"] or 0.0,
            ((r["pot"] or 0.0) / r["bb"]) if r["bb"] else 0.0,
            cls(r["net"]),
            r["net"] or 0.0,
            ("$%+.2f" % r["ev_net"]) if r["ev_net"] is not None else "—",
        )
        for r in rows[:300]
    )

    total_net = sum((r["net"] or 0.0) for r in rows)
    summary_badge = (
        " · Профит: <span class='%s'>$%+.2f</span>" % (cls(total_net), total_net)
        if rows else ""
    )
    return render_page(
        "<h2>Раздачи (%d%s)</h2>%s<div class=wrap><table>%s%s</table></div>" % (len(rows), summary_badge, form, thead, trs),
        room=room,
        hero=hero,
    )

def hand_view(hid, back_url="/hands"):
    r = get_hand_by_id(hid)
    if not r:
        return render_page("<p>Раздача не найдена.</p>")
    header = "<h2>%s · %s · %s · %s <span class=%s>$%+.2f</span></h2>" % (
        html.escape(r["ts"]),
        html.escape(stake_label(r["sb"] or 0.0, r["bb"] or 0.0, r["tbl"], r["id"])),
        html.escape(r["pos"]),
        fmt_cards(r["cards"]),
        cls(r["net"]),
        r["net"] or 0.0,
    )
    return render_page(
        header + render_replayer_html(r, back_url=back_url or "/hands"),
        room=r["room"] or "",
        hero=r["hero"] or "",
    )
