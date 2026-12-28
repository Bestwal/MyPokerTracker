from contextlib import closing
import html
from analytics.sessions import _format_duration, build_sessions, hands_per_hour
from analytics.stats import calculate_stats
from config import PERIODS
from core.poker_math import stake_label
from database.db import connect_db, get_profiles, query_rows
from web.layout import build_url, cls, render_page, top_controls

def sessions_view(q):
    period = q.get("period", ["all"])[0]
    if period not in dict(PERIODS) and period != "custom":
        period = "all"
    date_from = q.get("date_from", [""])[0].strip()
    date_to = q.get("date_to", [""])[0].strip()
    try:
        gap = int(q.get("gap", ["15"])[0])
    except ValueError:
        gap = 15
    if gap not in (15, 30, 45, 60):
        gap = 15

    with closing(connect_db()) as conn:
        rooms, heroes = get_profiles(conn)
        default_room = "GGPoker" if "GGPoker" in rooms else rooms[0]
        default_hero = "Hero" if "Hero" in heroes else heroes[0]
        room = q.get("room", [""])[0] or default_room
        hero = q.get("hero", [""])[0] or default_hero
        rows = query_rows(conn, period=period, room=room, hero=hero, desc=False, date_from=date_from, date_to=date_to)
        controls = top_controls(
            conn, period, room, hero, "/sessions", "$",
            date_from=date_from, date_to=date_to, extra_hidden={"gap": gap},
            rooms=rooms, heroes=heroes
        )

    sessions = build_sessions(rows, gap_minutes=gap)

    gap_links = []
    for g in (15, 30, 45, 60):
        href = build_url("/sessions", room=room, hero=hero, period=period, date_from=date_from, date_to=date_to, gap=g)
        gap_links.append(
            "<a class='btn-link%s' href='%s'>%d мин</a>"
            % (" selected" if g == gap else "", html.escape(href, quote=True), g)
        )
    gap_bar = "<div class='matrix-bar'><span class='mut'>Пауза между сессиями:</span>%s</div>" % "".join(gap_links)

    if not sessions:
        return render_page(
            "<h2>Сессии (0)</h2>%s%s<p>За выбранный период сессий не найдено.</p>" % (controls, gap_bar),
            room=room,
            hero=hero,
            active_tab="sessions",
            period=period,
            date_from=date_from,
            date_to=date_to,
        )

    thead = (
        "<thead><tr><th>#</th><th>Начало сессии</th><th>Длительность</th><th>Лимиты</th><th>Раздач</th>"
        "<th>Рук/час</th><th>Профит $</th><th>bb/100</th><th>EV $</th><th>EV bb/100</th>"
        "<th>Рейк $</th><th>VPIP</th><th>PFR</th><th>3-бет</th><th>WTSD</th><th>W$WSF</th><th>W$SD</th></tr></thead>"
    )

    trs = []
    for s in sessions:
        st = s["stats"]
        hands_href = build_url(
            "/hands", room=room, hero=hero, period="custom",
            ts_from=s["start_ts"], ts_to=s["end_ts"]
        )
        trs.append(
            "<tr class='hand-row' onclick=\"window.location='%s'\" title='Кликните, чтобы открыть раздачи этой сессии'>"
            "<td>%d</td>"
            "<td><a href='%s'>%s</a></td>"
            "<td>%s</td>"
            "<td>%s</td>"
            "<td>%d</td>"
            "<td>%s</td>"
            "<td class='%s'>$%+.2f</td>"
            "<td class='%s'>%+.1f</td>"
            "<td class='%s'>$%+.2f</td>"
            "<td class='%s'>%+.1f</td>"
            "<td class='pos'>$%.2f</td>"
            "<td>%.1f%%</td>"
            "<td>%.1f%%</td>"
            "<td>%.1f%%</td>"
            "<td>%.1f%%</td>"
            "<td>%.1f%%</td>"
            "<td>%.1f%%</td>"
            "</tr>"
            % (
                html.escape(hands_href, quote=True),
                s["num"],
                html.escape(hands_href, quote=True),
                html.escape(s["start_ts"]),
                html.escape(s["duration_str"]),
                html.escape(s["stakes"]),
                st["n"],
                s["hands_per_hour"] if s["hands_per_hour"] is not None else "?",
                cls(st["net"]), st["net"],
                cls(st["bb100"]), st["bb100"],
                cls(st["profit_ev"]), st["profit_ev"],
                cls(st["ev_bb100"]), st["ev_bb100"],
                st["rake"],
                st["vpip"],
                st["pfr"],
                st["tb"],
                st["wtsd"],
                st["wwsf"],
                st["wsd"],
            )
        )

    tot_st = calculate_stats(rows)
    tot_seconds = sum(s["duration_seconds"] for s in sessions)
    tot_dur = round(tot_seconds / 60)
    timed_hands = sum(s["stats"]["n"] for s in sessions if s["duration_seconds"] > 0)
    tot_hph = hands_per_hour(timed_hands, tot_seconds)
    stake_pairs = {(r["bb"] or 0.0, r["sb"] or 0.0) for r in rows if r["bb"]}
    tot_stakes = ", ".join(
        stake_label(sb_v, bb_v).replace(" NL Holdem", "")
        for bb_v, sb_v in sorted(stake_pairs, key=lambda x: (x[0], x[1]), reverse=True)
    ) or "—"

    tfoot = (
        "<tfoot><tr class='total-row'>"
        "<td>—</td>"
        "<td>Всего (%d)</td>"
        "<td>%s</td>"
        "<td>%s</td>"
        "<td>%d</td>"
        "<td>%s</td>"
        "<td class='%s'>$%+.2f</td>"
        "<td class='%s'>%+.1f</td>"
        "<td class='%s'>$%+.2f</td>"
        "<td class='%s'>%+.1f</td>"
        "<td class='pos'>$%.2f</td>"
        "<td>%.1f%%</td>"
        "<td>%.1f%%</td>"
        "<td>%.1f%%</td>"
        "<td>%.1f%%</td>"
        "<td>%.1f%%</td>"
        "<td>%.1f%%</td>"
        "</tr></tfoot>"
        % (
            len(sessions),
            html.escape(_format_duration(tot_dur)),
            html.escape(tot_stakes),
            tot_st["n"],
            tot_hph if tot_hph is not None else "?",
            cls(tot_st["net"]), tot_st["net"],
            cls(tot_st["bb100"]), tot_st["bb100"],
            cls(tot_st["profit_ev"]), tot_st["profit_ev"],
            cls(tot_st["ev_bb100"]), tot_st["ev_bb100"],
            st["rake"],
            tot_st["vpip"],
            tot_st["pfr"],
            tot_st["tb"],
            tot_st["wtsd"],
            tot_st["wwsf"],
            tot_st["wsd"],
        )
    )

    return render_page(
        "<h2>Сессии (%d)</h2>%s%s<div class='sessions-scroll'><table>%s<tbody>%s</tbody>%s</table></div>"
        % (len(sessions), controls, gap_bar, thead, "".join(trs), tfoot),
        room=room,
        hero=hero,
        active_tab="sessions",
        period=period,
        date_from=date_from,
        date_to=date_to,
    )
