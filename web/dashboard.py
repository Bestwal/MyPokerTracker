from collections import defaultdict
from contextlib import closing
import html
from config import ORDER
from analytics.stats import stats_from_grouped_rows
from core.poker_math import stake_label
from database.db import (
    connect_db,
    get_dash_cache,
    get_profiles,
    query_dashboard_grouped,
    query_dashboard_tuples,
    set_dash_cache,
)
from web.components import graph_html, hand_matrix_html, stat_row
from web.layout import build_url, cls, render_page, top_controls

STAKE_SEP = "||"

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
            room = "GGPoker" if "GGPoker" in rooms else rooms[0]
        if not hero:
            hero = "Hero" if "Hero" in heroes else heroes[0]

        g_key = ("grouped", period, room, hero, date_from, date_to)
        grouped_rows = get_dash_cache(g_key)
        if grouped_rows is None:
            grouped_rows = query_dashboard_grouped(
                conn, period=period, room=room, hero=hero, date_from=date_from, date_to=date_to
            )
            set_dash_cache(g_key, grouped_rows)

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

function toggleStakeMenu(e) {
  e.stopPropagation();
  const menu = document.getElementById('stake-dd-menu');
  if (menu) menu.style.display = menu.style.display === 'block' ? 'none' : 'block';
}

function setAllStakeChecks(checked) {
  document.querySelectorAll('#stake-dd-menu input[type=checkbox]').forEach(cb => { cb.checked = checked; });
}

function applyStakeFilter() {
  const form = document.getElementById('stake-filter-form');
  const checked = Array.from(document.querySelectorAll('#stake-dd-menu input[type=checkbox]:checked')).map(cb => cb.value);
  const allBoxes = document.querySelectorAll('#stake-dd-menu input[type=checkbox]');
  const stakeInp = document.getElementById('stake-hidden-val');
  stakeInp.value = (checked.length === 0 || checked.length === allBoxes.length) ? '' : checked.join('||');
  form.submit();
}

document.addEventListener('click', function(e) {
  const wrap = document.getElementById('stake-dd-wrap');
  const menu = document.getElementById('stake-dd-menu');
  if (wrap && menu && !wrap.contains(e.target)) {
    menu.style.display = 'none';
  }
});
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

        if not grouped_rows:
            out.append("<p>За выбранный период и профиль раздач нет. Выберите другой период/профиль или импортируйте историю.</p>")
            return render_page(
                "".join(out), room=room, hero=hero, active_tab="stats",
                period=period, date_from=date_from, date_to=date_to
            )

        by_stake = defaultdict(list)
        for gr in grouped_rows:
            by_stake[(gr[0], gr[1], bool(gr[2]), bool(gr[3]))].append(gr)

        raw_selected = [s for s in (stake or "").split(STAKE_SEP) if s]
        selected_set = set(raw_selected)

        stake_items = []
        for bb_val, sb_val, rush, is_pk in by_stake.keys():
            s_grows = by_stake[(bb_val, sb_val, rush, is_pk)]
            st_stat = stats_from_grouped_rows(s_grows)
            sample_id = "PK_1" if is_pk else ""
            lbl = stake_label(sb_val, bb_val, "RushAndCash" if rush else "", sample_id)
            stake_items.append({
                "key": (bb_val, sb_val, rush, is_pk),
                "lbl": lbl,
                "grows": s_grows,
                "stat": st_stat,
                "is_sel": lbl in selected_set,
            })

        all_stakes_sorted = sorted(stake_items, key=lambda it: it["key"], reverse=True)
        valid_labels = {it["lbl"] for it in stake_items}
        selected_set = selected_set & valid_labels

        if selected_set:
            stake = STAKE_SEP.join(it["lbl"] for it in all_stakes_sorted if it["lbl"] in selected_set)
            visible_items = [it for it in stake_items if it["lbl"] in selected_set]
            filtered_grows = [gr for it in visible_items for gr in it["grows"]]
        else:
            stake = ""
            visible_items = stake_items
            filtered_grows = grouped_rows

        if sort_by == "stake":
            visible_items.sort(key=lambda it: it["key"], reverse=(sort_dir == "desc"))
        else:
            visible_items.sort(key=lambda it: (it["stat"].get(sort_by) or 0.0, it["key"]), reverse=(sort_dir == "desc"))

        total = stats_from_grouped_rows(filtered_grows) or stats_from_grouped_rows(grouped_rows)

        dd_label = f"Лимиты: выбрано {len(selected_set)} ▾" if selected_set else "Лимиты: Все ▾"
        dd_btn_cls = "btn-link selected" if selected_set else "sec"
        dd_checks = []
        for it in all_stakes_sorted:
            chk = " checked" if (not selected_set or it["lbl"] in selected_set) else ""
            dd_checks.append(
                "<label style='display:flex;align-items:center;gap:8px;padding:5px 8px;cursor:pointer;border-radius:4px;white-space:nowrap'>"
                "<input type='checkbox' value='%s'%s>"
                "<span style='flex:1'>%s</span>"
                "<span class='mut' style='font-size:11px'>%d</span>"
                "</label>"
                % (html.escape(it["lbl"], quote=True), chk, html.escape(it["lbl"]), it["stat"]["n"])
            )

        dd_hidden = "".join(
            "<input type='hidden' name='%s' value='%s'>" % (html.escape(k, quote=True), html.escape(str(v), quote=True))
            for k, v in (
                ("room", room), ("hero", hero), ("period", period), ("unit", unit),
                ("matrix", matrix), ("date_from", date_from), ("date_to", date_to),
                ("sort", sort_by), ("dir", sort_dir),
            )
            if v not in ("", None)
        )

        reset_stake_href = build_url(
            "/", room=room, hero=hero, period=period, unit=unit, stake="",
            matrix=matrix, date_from=date_from, date_to=date_to, sort=sort_by, dir=sort_dir
        )

        stake_filter_ui = (
            "<div style='display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:10px;margin:14px 0 8px'>"
            "<h2 style='margin:0'>Статистика по лимитам</h2>"
            "<div id='stake-dd-wrap' style='position:relative;display:inline-flex;align-items:center;gap:8px'>"
            "<button type='button' class='%s' onclick='toggleStakeMenu(event)'>%s</button>"
            "%s"
            "<div id='stake-dd-menu' style='display:none;position:absolute;right:0;top:calc(100%% + 6px);min-width:270px;max-height:360px;overflow-y:auto;"
            "background:var(--card);border:1px solid var(--line);border-radius:8px;padding:8px;z-index:50;box-shadow:0 10px 28px rgba(0,0,0,.35)'>"
            "<form id='stake-filter-form' method='get' action='/'>"
            "%s"
            "<input type='hidden' id='stake-hidden-val' name='stake' value='%s'>"
            "<div style='display:flex;justify-content:space-between;gap:6px;padding-bottom:6px;margin-bottom:6px;border-bottom:1px solid var(--line)'>"
            "<button type='button' class='sec' style='padding:3px 8px;font-size:12px' onclick='setAllStakeChecks(true)'>Выбрать все</button>"
            "<button type='button' class='sec' style='padding:3px 8px;font-size:12px' onclick='setAllStakeChecks(false)'>Снять все</button>"
            "</div>"
            "<div style='display:flex;flex-direction:column;gap:2px;margin-bottom:8px'>%s</div>"
            "<button type='button' style='width:100%%' onclick='applyStakeFilter()'>Применить</button>"
            "</form>"
            "</div>"
            "</div>"
            "</div>"
            % (
                dd_btn_cls,
                html.escape(dd_label),
                ("<a class='mut' style='font-size:12px' href='%s'>Сбросить фильтр</a>" % html.escape(reset_stake_href, quote=True)) if selected_set else "",
                dd_hidden,
                html.escape(stake, quote=True),
                "".join(dd_checks),
            )
        )

        stake_rows_html = []
        for it in visible_items:
            lbl = it["lbl"]
            is_sel = it["is_sel"]
            next_set = set(selected_set)
            if lbl in next_set:
                next_set.remove(lbl)
            else:
                next_set.add(lbl)
            toggle_stake = STAKE_SEP.join(x["lbl"] for x in all_stakes_sorted if x["lbl"] in next_set)
            href = build_url(
                "/", room=room, hero=hero, period=period, unit=unit, stake=toggle_stake,
                matrix=matrix, date_from=date_from, date_to=date_to, sort=sort_by, dir=sort_dir
            )
            link_html = "<a href='%s' title='Кликните, чтобы добавить или убрать этот лимит из выборки'>%s</a>" % (
                html.escape(href, quote=True),
                html.escape(lbl),
            )
            stake_rows_html.append(stat_row(link_html, it["stat"], "active-stake" if is_sel else ""))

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

        total_label = "Всего" + (
            " (<a href='%s'>показать все лимиты</a>)" % html.escape(reset_stake_href, quote=True) if selected_set else ""
        )
        stake_rows_html.append(stat_row(total_label, total, "total-row"))

        out.append(stake_filter_ui)
        out.append("<div class=wrap><table>%s%s</table></div>" % (head, "".join(stake_rows_html)))

        by_position = defaultdict(list)
        for gr in filtered_grows:
            by_position[gr[4] or "—"].append(gr)
        positions = [pos for pos in ORDER if pos in by_position]
        positions.extend(sorted(set(by_position) - set(positions)))
        position_rows = "".join(stat_row(html.escape(pos), stats_from_grouped_rows(by_position[pos])) for pos in positions)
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
        pending = sum(gr[32] for gr in filtered_grows)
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

        need_cards = matrix in ("profit", "ev")
        rows_cache_key = ("tuples", period, room, hero, date_from, date_to, need_cards)
        raw_tuples = get_dash_cache(rows_cache_key)
        if raw_tuples is None:
            raw_tuples = query_dashboard_tuples(
                conn, period=period, room=room, hero=hero,
                date_from=date_from, date_to=date_to, need_cards=need_cards
            )
            set_dash_cache(rows_cache_key, raw_tuples)

        if selected_set:
            sel_keys = {it["key"] for it in visible_items}
            filtered_tuples = [r for r in raw_tuples if (r[1] or 0.0, r[0] or 0.0, bool(r[25]), bool(r[26])) in sel_keys]
        else:
            filtered_tuples = raw_tuples

        if need_cards:
            m_key = ("matrix_html", period, room, hero, date_from, date_to, stake, matrix)
            m_html = get_dash_cache(m_key)
            if m_html is None:
                m_html = hand_matrix_html(
                    filtered_tuples, mode=matrix, room=room, hero=hero, period=period,
                    stake=stake, date_from=date_from, date_to=date_to
                )
                set_dash_cache(m_key, m_html)
            out.append(m_html)

        graph_title_suffix = (", ".join(it["lbl"] for it in visible_items)) if selected_set else ""
        g_svg_key = ("graph_html", period, room, hero, date_from, date_to, stake, unit, matrix)
        g_svg = get_dash_cache(g_svg_key)
        if g_svg is None:
            g_svg = graph_html(
                filtered_tuples, unit, period, room=room, hero=hero, stake=graph_title_suffix,
                matrix=matrix, date_from=date_from, date_to=date_to
            )
            set_dash_cache(g_svg_key, g_svg)
        out.append(g_svg)

    f_stat = total
    out.append(
        "<section class='summary'><h2>Итоги%s</h2><div class='summary-grid'>"
        "<div><span>Фактический профит</span><strong class='%s'>%+.2f $</strong></div>"
        "<div><span>Профит EV</span><strong class='%s'>%+.2f $</strong></div>"
        "<div><span>Выигрыши на ШД</span><strong class='blue'>%+.2f bb/1000</strong></div>"
        "<div><span>Выигрыши без ШД</span><strong class='neg'>%+.2f bb/1000</strong></div>"
        "</div></section>"
        % (
            " (" + html.escape(graph_title_suffix) + ")" if graph_title_suffix else "",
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
