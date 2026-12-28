from collections import defaultdict
from contextlib import closing
import html
from config import ORDER
from analytics.stats import calculate_stats
from core.poker_math import stake_label
from database.db import DERIVED_VERSION, connect_db, get_profiles, query_dashboard_tuples
from web.components import graph_html, hand_matrix_html, stat_row
from web.layout import build_url, cls, render_page, top_controls

def dashboard_view(
    msg, unit="$", period="24h", room="", hero="", stake="", matrix="",
    date_from="", date_to="", sort_by="stake", sort_dir="desc"
):
    valid_sorts = {
        "stake", "n", "net", "bb100", "profit_ev", "ev_bb100",
        "rake", "rake_bb100", "vpip", "pfr", "tb", "f3",
        "cbf_ip", "cbf_oop", "cbt_ip", "cbt_oop", "wtsd", "wwsf", "wsd"
    }
    if sort_by not in valid_sorts:
        sort_by = "stake"
    if sort_dir not in ("asc", "desc"):
        sort_dir = "desc"

    with closing(connect_db()) as conn:
        rooms, heroes = get_profiles(conn)
        if not room:
            room = rooms[0]
        if not hero:
            hero = heroes[0]

        all_rows = query_dashboard_tuples(
            conn, period=period, room=room, hero=hero, date_from=date_from, date_to=date_to
        )
        controls = top_controls(
            conn, period, room, hero, "/", unit, stake, matrix,
            date_from=date_from, date_to=date_to,
            extra_hidden={"sort": sort_by, "dir": sort_dir},
            rooms=rooms, heroes=heroes
        )

    pick_script = """<script>
async function pickArchiveTarget(btn, mode) {
  const old = btn.textContent;
  btn.disabled = true;
  btn.textContent = 'Выбор…';
  try {
    const resp = await fetch('/pick?mode=' + encodeURIComponent(mode));
    const data = await resp.json();
    if (data.path) {
      const inp = document.getElementById('import-path-inp');
      inp.value = data.path;
      const form = inp.closest('form');
      const hiddenAct = document.createElement('input');
      hiddenAct.type = 'hidden';
      hiddenAct.name = 'action';
      hiddenAct.value = 'import';
      form.appendChild(hiddenAct);
      form.submit();
      return;
    }
  } catch (e) {
    console.error(e);
  } finally {
    btn.disabled = false;
    btn.textContent = old;
  }
}
</script>"""

    out = [
        "<div class=msg>%s</div>" % html.escape(msg) if msg else "",
        controls,
        "<form class='import-bar' method=post action=/import>"
        "<input type=hidden name=room value='%s'>"
        "<input type=hidden name=hero value='%s'>"
        "<input type=hidden name=period value='%s'>"
        "<input type=hidden name=date_from value='%s'>"
        "<input type=hidden name=date_to value='%s'>"
        "<input type=hidden name=unit value='%s'>"
        "<input type=hidden name=stake value='%s'>"
        "<input type=hidden name=matrix value='%s'>"
        "<input type=hidden name=sort value='%s'>"
        "<input type=hidden name=dir value='%s'>"
        "<input type=text id='import-path-inp' name=path placeholder='Папка, .zip архив или .txt файл с раздачами' value='hands'>"
        "<button type='button' class='sec' onclick=\"pickArchiveTarget(this, 'file')\">Выбрать файл…</button>"
        "<button type='button' class='sec' onclick=\"pickArchiveTarget(this, 'dir')\">Выбрать папку…</button>"
        "<button name=action value=import>Импортировать новые</button>"
        "<button class=sec name=action value=recalc_ev>Обновить расчёты архива</button>"
        "</form>"
        % (
            html.escape(room, quote=True),
            html.escape(hero, quote=True),
            html.escape(period, quote=True),
            html.escape(date_from, quote=True),
            html.escape(date_to, quote=True),
            html.escape(unit, quote=True),
            html.escape(stake, quote=True),
            html.escape(matrix, quote=True),
            html.escape(sort_by, quote=True),
            html.escape(sort_dir, quote=True),
        ),
        pick_script,
    ]

    total = calculate_stats(all_rows)
    if not total:
        out.append("<p>За выбранный период и профиль раздач нет. Выберите другой период/профиль или импортируйте историю.</p>")
        return render_page(
            "".join(out), room=room, hero=hero, active_tab="stats",
            period=period, date_from=date_from, date_to=date_to
        )

    by_stake = defaultdict(list)
    for r in all_rows:
        by_stake[(r[1] or 0.0, r[0] or 0.0, bool(r[25]), bool(r[26]))].append(r)

    stake_items = []
    filtered_rows = all_rows
    for bb_val, sb_val, rush, is_pk in by_stake.keys():
        s_rows = by_stake[(bb_val, sb_val, rush, is_pk)]
        st_stat = calculate_stats(s_rows)
        sample_id = "PK_1" if is_pk else ""
        lbl = stake_label(sb_val, bb_val, "RushAndCash" if rush else "", sample_id)
        is_sel = stake == lbl
        if is_sel:
            filtered_rows = s_rows
        stake_items.append({
            "key": (bb_val, sb_val, rush, is_pk),
            "lbl": lbl,
            "stat": st_stat,
            "is_sel": is_sel,
        })

    if sort_by == "stake":
        stake_items.sort(key=lambda it: it["key"], reverse=(sort_dir == "desc"))
    else:
        stake_items.sort(key=lambda it: (it["stat"].get(sort_by) or 0.0, it["key"]), reverse=(sort_dir == "desc"))

    stake_rows_html = []
    for it in stake_items:
        lbl = it["lbl"]
        is_sel = it["is_sel"]
        toggle_stake = "" if is_sel else lbl
        href = build_url(
            "/", room=room, hero=hero, period=period, unit=unit, stake=toggle_stake,
            matrix=matrix, date_from=date_from, date_to=date_to, sort=sort_by, dir=sort_dir
        )
        link_html = "<a href='%s' title='Кликните, чтобы отфильтровать график и матрицу по этому лимиту'>%s</a>" % (
            html.escape(href, quote=True),
            html.escape(lbl),
        )
        stake_rows_html.append(stat_row(link_html, it["stat"], "active-stake" if is_sel else ""))

    if stake and filtered_rows is all_rows:
        stake = ""

    def sort_th(col_key, title):
        is_act = sort_by == col_key
        next_dir = ("asc" if sort_dir == "desc" else "desc") if is_act else "desc"
        arrow = (" ▼" if sort_dir == "desc" else " ▲") if is_act else " ↕"
        href = build_url(
            "/", room=room, hero=hero, period=period, unit=unit, stake=stake,
            matrix=matrix, date_from=date_from, date_to=date_to, sort=col_key, dir=next_dir
        )
        cls_s = "sort-link active" if is_act else "sort-link"
        return "<th><a class='%s' href='%s'>%s%s</a></th>" % (
            cls_s, html.escape(href, quote=True), html.escape(title), arrow
        )

    head = (
        "<tr>"
        + sort_th("stake", "Лимит")
        + sort_th("n", "Раздач")
        + sort_th("net", "Профит $")
        + sort_th("bb100", "bb/100")
        + sort_th("profit_ev", "EV $")
        + sort_th("ev_bb100", "EV bb/100")
        + sort_th("rake", "Рейк $")
        + sort_th("rake_bb100", "Рейк bb/100")
        + sort_th("vpip", "VPIP")
        + sort_th("pfr", "PFR")
        + sort_th("tb", "3-бет")
        + sort_th("f3", "Фолд к 3-бету")
        + sort_th("cbf_ip", "C-bet флоп IP")
        + sort_th("cbf_oop", "C-bet флоп OOP")
        + sort_th("cbt_ip", "C-bet тёрн IP")
        + sort_th("cbt_oop", "C-bet тёрн OOP")
        + sort_th("wtsd", "WTSD")
        + sort_th("wwsf", "W$WSF")
        + sort_th("wsd", "W$SD")
        + "</tr>"
    )

    all_href = build_url(
        "/", room=room, hero=hero, period=period, unit=unit, stake="",
        matrix=matrix, date_from=date_from, date_to=date_to, sort=sort_by, dir=sort_dir
    )
    total_label = "Всего" + (
        " (<a href='%s'>сбросить фильтр лимита</a>)" % html.escape(all_href, quote=True) if stake else ""
    )
    stake_rows_html.append(stat_row(total_label, total, "total-row"))

    out.append("<h2>Статистика по лимитам</h2><div class=wrap><table>%s%s</table></div>" % (head, "".join(stake_rows_html)))

    by_position = defaultdict(list)
    for row in filtered_rows:
        by_position[row[2] or "—"].append(row)
    positions = [pos for pos in ORDER if pos in by_position]
    positions.extend(sorted(set(by_position) - set(positions)))
    position_rows = "".join(stat_row(html.escape(pos), calculate_stats(by_position[pos])) for pos in positions)
    position_head = (
        "<tr><th>Позиция</th><th>Раздач</th><th>Профит $</th><th>bb/100</th><th>EV $</th><th>EV bb/100</th>"
        "<th>Рейк $</th><th>Рейк bb/100</th><th>VPIP</th><th>PFR</th><th>3-бет</th><th>Фолд к 3-бету</th>"
        "<th>C-bet флоп IP</th><th>C-bet флоп OOP</th><th>C-bet тёрн IP</th><th>C-bet тёрн OOP</th>"
        "<th>WTSD</th><th>W$WSF</th><th>W$SD</th></tr>"
    )
    out.append(
        "<details><summary>Статистика по позициям</summary><div class=wrap><table>%s%s</table></div></details>"
        % (position_head, position_rows)
    )
    pending = sum(r[24] < DERIVED_VERSION for r in filtered_rows)
    if pending:
        out.append(f"<p class='mut'>Раздач со старой версией расчёта: {pending:,}. Обновите расчёты архива.</p>")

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
    return render_page(
        "".join(out), room=room, hero=hero, active_tab="stats",
        period=period, date_from=date_from, date_to=date_to
    )
