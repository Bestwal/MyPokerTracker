from collections import defaultdict
from contextlib import closing
import html
from config import ORDER
from analytics.stats import calculate_stats
from core.poker_math import is_rush_hand, stake_label
from database.db import DERIVED_VERSION, connect_db, get_profiles, query_rows
from web.components import graph_html, hand_matrix_html, stat_row
from web.layout import build_url, cls, render_page, top_controls

def dashboard_view(msg, unit="$", period="24h", room="", hero="", stake="", matrix="", date_from="", date_to=""):
    with closing(connect_db()) as conn:
        rooms, heroes = get_profiles(conn)
        if not room:
            room = rooms[0]
        if not hero:
            hero = heroes[0]

        all_rows = query_rows(conn, period=period, room=room, hero=hero, desc=False, date_from=date_from, date_to=date_to)
        controls = top_controls(conn, period, room, hero, "/", unit, stake, matrix, date_from=date_from, date_to=date_to)

    out = [
        "<div class=msg>%s</div>" % html.escape(msg) if msg else "",
        controls,
        "<form method=post action=/import>"
        "<input type=hidden name=room value='%s'>"
        "<input type=hidden name=hero value='%s'>"
        "<input type=hidden name=period value='%s'>"
        "<input type=hidden name=date_from value='%s'>"
        "<input type=hidden name=date_to value='%s'>"
        "<input type=hidden name=unit value='%s'>"
        "<input type=hidden name=stake value='%s'>"
        "<input type=hidden name=matrix value='%s'>"
        "<input type=text name=path placeholder='Папка или файл с историями раздач' value='hands'>"
        "<button name=action value=import>Импортировать новые</button>"
        "<button class=sec name=action value=recalc_ev>Обновить расчёты архива</button>"
        "</form>" % (
            html.escape(room, quote=True),
            html.escape(hero, quote=True),
            html.escape(period, quote=True),
            html.escape(date_from, quote=True),
            html.escape(date_to, quote=True),
            html.escape(unit, quote=True), html.escape(stake, quote=True), html.escape(matrix, quote=True),
        ),
    ]

    total = calculate_stats(all_rows)
    if not total:
        out.append("<p>За выбранный период и профиль раздач нет. Выберите другой период/профиль или импортируйте историю.</p>")
        return render_page("".join(out), room=room, hero=hero)

    by_stake = defaultdict(list)
    for r in all_rows:
        by_stake[(r["bb"] or 0.0, r["sb"] or 0.0, is_rush_hand(r["tbl"], r["id"]))].append(r)

    stake_rows_html = []
    filtered_rows = all_rows
    for bb_val, sb_val, rush in sorted(by_stake.keys(), key=lambda x: (x[0], x[1], x[2]), reverse=True):
        s_rows = by_stake[(bb_val, sb_val, rush)]
        st_stat = calculate_stats(s_rows)
        lbl = stake_label(sb_val, bb_val, "RushAndCash" if rush else "")
        is_sel = stake == lbl
        if is_sel:
            filtered_rows = s_rows
        toggle_stake = "" if is_sel else lbl
        href = build_url(
            "/", room=room, hero=hero, period=period, unit=unit, stake=toggle_stake,
            matrix=matrix, date_from=date_from, date_to=date_to
        )
        link_html = "<a href='%s' title='Кликните, чтобы отфильтровать график и матрицу по этому лимиту'>%s</a>" % (
            html.escape(href, quote=True),
            html.escape(lbl),
        )
        stake_rows_html.append(stat_row(link_html, st_stat, "active-stake" if is_sel else ""))

    if stake and filtered_rows is all_rows:
        stake = ""

    head = (
        "<tr><th>Лимит</th><th>Раздач</th><th>Профит $</th><th>bb/100</th><th>EV $</th><th>EV bb/100</th>"
        "<th>Рейк $</th><th>Рейк bb/100</th><th>VPIP</th><th>PFR</th><th>3-бет</th><th>Фолд к 3-бету</th>"
        "<th>C-bet флоп IP</th><th>C-bet флоп OOP</th><th>C-bet тёрн IP</th><th>C-bet тёрн OOP</th>"
        "<th>WTSD</th><th>W$WSF</th><th>W$SD</th></tr>"
    )
    all_href = build_url(
        "/", room=room, hero=hero, period=period, unit=unit, stake="",
        matrix=matrix, date_from=date_from, date_to=date_to
    )
    total_label = "Всего" + (
        " (<a href='%s'>сбросить фильтр лимита</a>)" % html.escape(all_href, quote=True) if stake else ""
    )
    stake_rows_html.append(stat_row(total_label, total, "total-row"))

    out.append("<h2>Статистика по лимитам</h2><div class=wrap><table>%s%s</table></div>" % (head, "".join(stake_rows_html)))

    by_position = defaultdict(list)
    for row in filtered_rows:
        by_position[row["pos"] or "—"].append(row)
    positions = [pos for pos in ORDER if pos in by_position]
    positions.extend(sorted(set(by_position) - set(positions)))
    position_rows = "".join(stat_row(html.escape(pos), calculate_stats(by_position[pos])) for pos in positions)
    position_head = head.replace("<th>Лимит</th>", "<th>Позиция</th>", 1)
    out.append(
        "<details><summary>Статистика по позициям</summary><div class=wrap><table>%s%s</table></div></details>"
        % (position_head, position_rows)
    )
    pending = sum(r["derived_version"] < DERIVED_VERSION for r in filtered_rows)
    current = [r for r in filtered_rows if r["derived_version"] >= DERIVED_VERSION]
    marked = sum(r["allin_marked"] for r in current)
    calculated = sum(r["ev_net"] is not None for r in current)
    coverage = (
        f"All-in EV рассчитан для {calculated:,} из {marked:,} обработанных раздач с отметкой all-in. "
        "При отсутствии расчёта график использует фактический результат. "
        "Причины включают фолд Hero, неизвестные карты и отсутствие спорного банка с выставлением."
    )
    if pending:
        coverage += f" Раздач со старой версией расчёта: {pending:,}. Обновите расчёты архива."
    out.append("<p class='mut'>%s</p>" % html.escape(coverage))

    p_href = build_url(
        "/", room=room, hero=hero, period=period, unit=unit, stake=stake,
        matrix="" if matrix == "profit" else "profit", date_from=date_from, date_to=date_to
    )
    ev_href = build_url(
        "/", room=room, hero=hero, period=period, unit=unit, stake=stake,
        matrix="" if matrix == "ev" else "ev", date_from=date_from, date_to=date_to
    )
    out.append(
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
    )
    if matrix in ("profit", "ev"):
        out.append(
            hand_matrix_html(
                filtered_rows, mode=matrix, room=room, hero=hero, period=period,
                stake=stake, date_from=date_from, date_to=date_to
            )
        )

    out.append(
        graph_html(
            filtered_rows, unit, period, room=room, hero=hero, stake=stake,
            matrix=matrix, date_from=date_from, date_to=date_to
        )
    )

    f_stat = calculate_stats(filtered_rows) or total
    out.append(
        "<section class='summary'><h2>Итоги%s</h2><div class='summary-grid'>"
        "<div><span>Фактический профит</span><strong class='%s'>%+.2f $</strong></div>"
        "<div><span>Профит EV</span><strong class='%s'>%+.2f $</strong></div>"
        "<div><span>Выигрыши на ШД</span><strong class='blue'>%+.2f bb/1000</strong></div>"
        "<div><span>Выигрыши без ШД</span><strong class='neg'>%+.2f bb/1000</strong></div>"
        "</div></section>"
        % (
            " (" + html.escape(stake) + ")" if stake else "",
            cls(f_stat["net"]),
            f_stat["net"],
            cls(f_stat["profit_ev"]),
            f_stat["profit_ev"],
            f_stat["sd_bb1000"],
            f_stat["nsd_bb1000"],
        )
    )
    return render_page("".join(out), room=room, hero=hero)
