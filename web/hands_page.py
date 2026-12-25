from contextlib import closing
import html
from urllib.parse import parse_qs
from config import PERIODS
from core.poker_math import stake_label
from database.db import connect_db, get_hand_by_id, get_profiles, query_rows
from replay.replayer import render_replayer_html
from web.components import hand_matrix_html
from web.hands_filter import ACTION_OPTIONS, RESULT_OPTIONS, filter_hands, get_available_stakes
from web.layout import build_url, cls, render_cards_badges, render_page, top_controls
from web.pickers import (
    RANGE_PICKER_JS,
    legacy_to_range,
    parse_positions_str,
    parse_range_str,
    pos_picker_widget,
    range_picker_widget,
)

def _nav_link(url, label):
    return "<a class='btn-link' href='%s'>%s</a>" % (html.escape(url, quote=True), label)

def hands_view(q, current_id=None):
    page_size = 100
    try:
        page = max(1, int(q.get("page", ["1"])[0]))
    except ValueError:
        page = 1

    selected_positions = parse_positions_str(q.get("pos", [""])[0])
    pos_param = ",".join(selected_positions)
    act = q.get("act", [""])[0]
    res = q.get("res", [""])[0]
    stake = q.get("stake", [""])[0].strip()
    matrix = q.get("matrix", [""])[0].strip()
    if matrix not in ("profit", "ev"):
        matrix = ""

    date_from = q.get("date_from", [""])[0].strip()
    date_to = q.get("date_to", [""])[0].strip()
    ts_from = q.get("ts_from", [""])[0].strip()
    ts_to = q.get("ts_to", [""])[0].strip()
    period = q.get("period", ["24h"])[0]
    if period not in dict(PERIODS) and period != "custom":
        period = "24h"

    hero_range = parse_range_str(q.get("hr", [""])[0].strip())
    opp_range = parse_range_str(q.get("or", [""])[0].strip())
    if not hero_range:
        hero_range = legacy_to_range(
            q.get("c1", [""])[0].strip().upper(),
            q.get("c2", [""])[0].strip().upper(),
            q.get("suit", [""])[0].strip().lower(),
        )
    hr_param = ",".join(sorted(hero_range))
    or_param = ",".join(sorted(opp_range))

    sort_by = q.get("sort", ["ts"])[0]
    if sort_by not in ("ts", "stake", "pos", "pot", "net", "ev"):
        sort_by = "ts"
    sort_dir = q.get("dir", ["desc"])[0]
    if sort_dir not in ("asc", "desc"):
        sort_dir = "desc"

    with closing(connect_db()) as conn:
        rooms, heroes = get_profiles(conn)
        room = q.get("room", [rooms[0]])[0]
        hero = q.get("hero", [heroes[0]])[0]
        rows = query_rows(
            conn, period=period, room=room, hero=hero, desc=sort_dir == "desc",
            date_from=date_from, date_to=date_to, ts_from=ts_from, ts_to=ts_to, sort_by=sort_by
        )
        extra_h = {
            "pos": pos_param, "act": act, "res": res, "hr": hr_param, "or": or_param,
            "sort": sort_by, "dir": sort_dir, "matrix": matrix
        }
        controls = top_controls(
            conn, period, room, hero, "/hands", "$", stake, matrix,
            date_from=date_from, date_to=date_to, extra_hidden=extra_h
        )

    available_stakes = get_available_stakes(rows, stake)
    rows = filter_hands(
        rows, stake=stake, hero_range=hero_range, opp_range=opp_range,
        positions=selected_positions, act=act, res=res
    )

    list_params = dict(
        room=room, hero=hero, period=period, date_from=date_from, date_to=date_to,
        ts_from=ts_from, ts_to=ts_to, pos=pos_param, act=act, res=res, hr=hr_param, **{"or": or_param},
        stake=stake, sort=sort_by, dir=sort_dir, matrix=matrix
    )
    page_count = max(1, (len(rows) + page_size - 1) // page_size)
    page = min(page, page_count)
    start = (page - 1) * page_size
    stop = min(start + page_size, len(rows))

    def hand_href(index):
        return build_url(
            "/hand", id=rows[index]["id"],
            back=build_url("/hands", **list_params, page=index // page_size + 1),
        )

    if current_id is not None:
        for index, row in enumerate(rows):
            if row["id"] == current_id:
                prev = _nav_link(hand_href(index - 1), "← Предыдущая раздача") if index else ""
                next_link = _nav_link(hand_href(index + 1), "Следующая раздача →") if index + 1 < len(rows) else ""
                return "<nav aria-label='Раздачи'>%s %s</nav>" % (prev, next_link)
        return ""

    opt = lambda v, t, cur: "<option value='%s'%s>%s</option>" % (
        html.escape(v, quote=True),
        " selected" if v == cur else "",
        html.escape(t),
    )
    stake_opts = opt("", "Все лимиты", stake) + "".join(opt(st, st, stake) for st in available_stakes)
    pos_picker = pos_picker_widget(selected_positions)
    hero_picker = range_picker_widget("hr", "Карты Hero", hero_range, "sel-hero")
    opp_picker = range_picker_widget("or", "Карты Опп", opp_range, "sel-opp")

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
        "<input type=hidden name=matrix value='%s'>"
        "%s"
        "<select name=act title='Действие Hero'>%s</select>"
        "<select name=res>%s</select>"
        "<select name=stake title='Лимит'>%s</select>"
        "%s%s"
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
            html.escape(matrix, quote=True),
            pos_picker,
            "".join(opt(v, t, act) for v, t in ACTION_OPTIONS),
            "".join(opt(v, t, res) for v, t in RESULT_OPTIONS),
            stake_opts,
            hero_picker,
            opp_picker,
        )
    )

    def sort_th(col_key, title):
        is_act = sort_by == col_key
        next_dir = ("asc" if sort_dir == "desc" else "desc") if is_act else "desc"
        arrow = (" ▼" if sort_dir == "desc" else " ▲") if is_act else " ↕"
        href = build_url(
            "/hands", room=room, hero=hero, period=period, date_from=date_from, date_to=date_to,
            ts_from=ts_from, ts_to=ts_to, pos=pos_param, act=act, res=res, hr=hr_param, **{"or": or_param},
            stake=stake, sort=col_key, dir=next_dir, matrix=matrix
        )
        cls_s = "sort-link active" if is_act else "sort-link"
        return "<th><a class='%s' href='%s'>%s%s</a></th>" % (
            cls_s, html.escape(href, quote=True), html.escape(title), arrow
        )

    thead = (
        "<thead><tr>%s%s%s<th>Карты</th><th>Карты опп.</th>%s%s%s</tr></thead>"
        % (
            sort_th("ts", "Время"),
            sort_th("stake", "Лимит"),
            sort_th("pos", "Позиция"),
            sort_th("pot", "Банк"),
            sort_th("net", "Результат"),
            sort_th("ev", "All-in EV"),
        )
    )

    pager = "<nav aria-label='Страницы раздач'>"
    if page > 1:
        pager += _nav_link(build_url("/hands", **list_params, page=page - 1), "← Назад")
    pager += " <span>Страница %d из %d</span> " % (page, page_count)
    if page < page_count:
        pager += _nav_link(build_url("/hands", **list_params, page=page + 1), "Далее →")
    pager += "</nav>"

    trs = "".join(
        "<tr class='hand-row' onclick=\"window.location='%s'\">"
        "<td><a href='%s'>%s</a></td><td>%s</td><td>%s</td><td>%s</td><td>%s</td>"
        "<td>$%.2f <span class='mut'>(%.1f bb)</span></td>"
        "<td class=%s>$%+.2f</td><td class=%s>%s</td></tr>"
        % (
            html.escape(hand_href(index), quote=True),
            html.escape(hand_href(index), quote=True),
            html.escape(r["ts"]),
            html.escape(stake_label(r["sb"] or 0.0, r["bb"] or 0.0, r["tbl"], r["id"])),
            html.escape(r["pos"]),
            render_cards_badges(r["cards"]),
            render_cards_badges(r["opp_cards"]),
            r["pot"] or 0.0,
            ((r["pot"] or 0.0) / r["bb"]) if r["bb"] else 0.0,
            cls(r["net"]),
            r["net"] or 0.0,
            cls(r["ev_net"]) if r["ev_net"] is not None else "mut",
            ("$%+.2f" % r["ev_net"]) if r["ev_net"] is not None else "—",
        )
        for index, r in enumerate(rows[start:stop], start)
    )

    total_net = sum((r["net"] or 0.0) for r in rows)
    total_ev = sum((r["ev_net"] if r["ev_net"] is not None else (r["net"] or 0.0)) for r in rows)
    n_rows = len(rows)

    tfoot = (
        "<tfoot><tr class='total-row'>"
        "<td>Всего (%d)</td>"
        "<td>—</td><td>—</td><td>—</td><td>—</td><td>—</td>"
        "<td class='%s'>$%+.2f</td>"
        "<td class='%s'>$%+.2f</td>"
        "</tr></tfoot>"
        % (
            n_rows,
            cls(total_net), total_net,
            cls(total_ev), total_ev,
        )
    ) if rows else ""

    p_href = build_url("/hands", **dict(list_params, page=page, matrix="" if matrix == "profit" else "profit"))
    ev_href = build_url("/hands", **dict(list_params, page=page, matrix="" if matrix == "ev" else "ev"))

    matrix_controls = (
        "<div class='matrix-bar'>"
        "<a class='btn-link%s' href='%s'>PROFIT ($)</a>"
        "<a class='btn-link%s' href='%s'>All-in EV ($)</a>"
        "</div>"
        % (
            " selected" if matrix == "profit" else "",
            html.escape(p_href, quote=True),
            " selected" if matrix == "ev" else "",
            html.escape(ev_href, quote=True),
        )
    ) if rows else ""

    matrix_block = ""
    if rows and matrix in ("profit", "ev"):
        matrix_block = hand_matrix_html(
            rows, mode=matrix, room=room, hero=hero, period=period,
            stake=stake, date_from=date_from, date_to=date_to
        )

    summary_badge = (
        " · Профит: <span class='%s'>$%+.2f</span> · EV: <span class='%s'>$%+.2f</span>"
        % (cls(total_net), total_net, cls(total_ev), total_ev)
        if rows else ""
    )
    return render_page(
        "<h2>Раздачи (%d%s)</h2>%s"
        "<div class='sessions-scroll' style='max-height:498px'><table>%s<tbody>%s</tbody>%s</table></div>"
        "%s%s%s%s"
        % (
            len(rows), summary_badge, form,
            thead, trs, tfoot,
            pager, matrix_controls, matrix_block, RANGE_PICKER_JS
        ),
        room=room,
        hero=hero,
        active_tab="hands",
        period=period,
        date_from=date_from,
        date_to=date_to,
    )

def hand_view(hid, back_url="/hands"):
    back_filters = parse_qs(back_url.partition("?")[2]) if back_url.startswith("/hands?") else {}
    back_url = build_url("/hands", **{key: values[0] for key, values in back_filters.items()})
    r = get_hand_by_id(hid)
    if not r:
        return render_page("<p>Раздача не найдена.</p>", active_tab="hands")
    header = "<h2>%s · %s · %s · %s <span class=%s>$%+.2f</span></h2>" % (
        html.escape(r["ts"]),
        html.escape(stake_label(r["sb"] or 0.0, r["bb"] or 0.0, r["tbl"], r["id"])),
        html.escape(r["pos"]),
        render_cards_badges(r["cards"]),
        cls(r["net"]),
        r["net"] or 0.0,
    )
    nav = hands_view(back_filters, current_id=hid) if back_filters else ""
    return render_page(
        header + nav + render_replayer_html(r, back_url=back_url or "/hands"),
        room=r["room"] or "",
        hero=r["hero"] or "",
        active_tab="hands",
        period=back_filters.get("period", [""])[0],
        date_from=back_filters.get("date_from", [""])[0],
        date_to=back_filters.get("date_to", [""])[0],
    )
