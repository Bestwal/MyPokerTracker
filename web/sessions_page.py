from contextlib import closing
import html
from analytics.sessions import build_sessions
from database.db import connect_db, get_profiles, query_rows
from web.layout import build_url, cls, render_page, top_controls

def sessions_view(query):
    period = query.get("period", ["24h"])[0]
    room = query.get("room", [""])[0]
    hero = query.get("hero", [""])[0]
    date_from = query.get("date_from", [""])[0]
    date_to = query.get("date_to", [""])[0]

    with closing(connect_db()) as conn:
        rooms, heroes = get_profiles(conn)
        if not room:
            room = "GGPoker" if "GGPoker" in rooms else rooms[0]
        if not hero:
            hero = "Hero" if "Hero" in heroes else heroes[0]
        rows = query_rows(conn, period=period, room=room, hero=hero, desc=False, date_from=date_from, date_to=date_to)
        controls = top_controls(
            conn, period, room, hero, "/sessions",
            date_from=date_from, date_to=date_to,
            rooms=rooms, heroes=heroes
        )

    sessions = list(reversed(build_sessions(rows)))
    body = [controls]

    if not sessions:
        body.append("<p>За выбранный период и профиль сессий нет.</p>")
        return render_page(
            "".join(body), room=room, hero=hero, active_tab="sessions",
            period=period, date_from=date_from, date_to=date_to
        )

    tot_hands = sum(s["n"] for s in sessions)
    tot_net = sum(s["net"] for s in sessions)
    tot_ev = sum(s["ev"] for s in sessions)
    tot_rake = sum(s["rake"] for s in sessions)
    tot_min = sum(s["duration_min"] for s in sessions)

    body.append(
        "<div class='summary-grid'>"
        "<div><span>Сессий</span><strong>%d</strong></div>"
        "<div><span>Общее время</span><strong>%d ч %02d м</strong></div>"
        "<div><span>Раздач</span><strong>%d</strong></div>"
        "<div><span>Профит</span><strong class='%s'>%+.2f $</strong></div>"
        "<div><span>All-in EV</span><strong class='%s'>%+.2f $</strong></div>"
        "</div>"
        % (
            len(sessions),
            tot_min // 60,
            tot_min % 60,
            tot_hands,
            cls(tot_net),
            tot_net,
            cls(tot_ev),
            tot_ev,
        )
    )

    head = (
        "<tr><th>Начало</th><th>Конец</th><th>Длительность</th><th>Лимиты</th>"
        "<th>Раздач</th><th>Профит $</th><th>EV $</th><th>bb/100</th><th>Рейк $</th><th>Раздачи</th></tr>"
    )
    table_rows = []
    for s in sessions:
        h_url = build_url(
            "/hands",
            room=room,
            hero=hero,
            period="custom",
            ts_from=s["start_ts"],
            ts_to=s["end_ts"],
            date_from=date_from,
            date_to=date_to,
        )
        dur_str = "%d ч %02d м" % (s["duration_min"] // 60, s["duration_min"] % 60)
        table_rows.append(
            "<tr>"
            "<td>%s</td>"
            "<td>%s</td>"
            "<td>%s</td>"
            "<td>%s</td>"
            "<td>%d</td>"
            "<td class='%s'>%+.2f</td>"
            "<td class='%s'>%+.2f</td>"
            "<td class='%s'>%+.1f</td>"
            "<td class='pos'>%.2f</td>"
            "<td><a class='btn-link' href='%s'>Открыть →</a></td>"
            "</tr>"
            % (
                html.escape(s["start_ts"]),
                html.escape(s["end_ts"][11:]),
                dur_str,
                html.escape(s["stakes"]),
                s["n"],
                cls(s["net"]),
                s["net"],
                cls(s["ev"]),
                s["ev"],
                cls(s["bb100"]),
                s["bb100"],
                s["rake"],
                html.escape(h_url, quote=True),
            )
        )

    tot_row = (
        "<tr class='total-row'>"
        "<td colspan='3'>Всего (%d сессий)</td>"
        "<td>—</td>"
        "<td>%d</td>"
        "<td class='%s'>%+.2f</td>"
        "<td class='%s'>%+.2f</td>"
        "<td>—</td>"
        "<td class='pos'>%.2f</td>"
        "<td>—</td>"
        "</tr>"
        % (len(sessions), tot_hands, cls(tot_net), tot_net, cls(tot_ev), tot_ev, tot_rake)
    )
    table_rows.append(tot_row)

    body.append("<h2>История сессий</h2><div class=wrap><table>%s%s</table></div>" % (head, "".join(table_rows)))
    return render_page(
        "".join(body), room=room, hero=hero, active_tab="sessions",
        period=period, date_from=date_from, date_to=date_to
    )
