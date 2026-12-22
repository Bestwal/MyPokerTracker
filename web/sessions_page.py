from contextlib import closing
import html
from analytics.sessions import build_sessions
from config import PERIODS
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
        room = q.get("room", [rooms[0]])[0]
        hero = q.get("hero", [heroes[0]])[0]
        rows = query_rows(conn, period=period, room=room, hero=hero, desc=False, date_from=date_from, date_to=date_to)
        controls = top_controls(
            conn, period, room, hero, "/sessions", "$",
            date_from=date_from, date_to=date_to, extra_hidden={"gap": gap}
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
        return render_page("<h2>Сессии (0)</h2>%s%s<p>За выбранный период сессий не найдено.</p>" % (controls, gap_bar), room=room, hero=hero)

    thead = (
        "<tr><th>#</th><th>Начало сессии</th><th>Длительность</th><th>Лимиты</th><th>Раздач</th>"
        "<th>Рук/час</th><th>Профит $</th><th>bb/100</th><th>EV $</th><th>EV bb/100</th>"
        "<th>Рейк $</th><th>VPIP</th><th>PFR</th><th>3-бет</th><th>WTSD</th><th>W$SD</th></tr>"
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
            "<td>%d</td>"
            "<td class='%s'>$%+.2f</td>"
            "<td class='%s'>%+.1f</td>"
            "<td class='%s'>$%+.2f</td>"
            "<td class='%s'>%+.1f</td>"
            "<td>$%.2f</td>"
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
                s["hands_per_hour"],
                cls(st["net"]), st["net"],
                cls(st["bb100"]), st["bb100"],
                cls(st["profit_ev"]), st["profit_ev"],
                cls(st["ev_bb100"]), st["ev_bb100"],
                st["rake"],
                st["vpip"],
                st["pfr"],
                st["tb"],
                st["wtsd"],
                st["wsd"],
            )
        )

    return render_page(
        "<h2>Сессии (%d)</h2>%s%s<div class=wrap><table>%s%s</table></div>"
        % (len(sessions), controls, gap_bar, thead, "".join(trs)),
        room=room,
        hero=hero,
    )
