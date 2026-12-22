from collections import defaultdict
from contextlib import closing
import html
from urllib.parse import urlencode
from analytics.stats import calculate_stats
from config import HAND_RANKS, ORDER, PERIODS
from core.poker_math import normalize_combo, stake_label
from database.db import connect_db, get_hand_by_id, get_profiles, query_rows

CSS = """:root{--bg:#f3f2ee;--fg:#1d2420;--mut:#68716b;--line:#d5d7d0;--felt:#1f5c3f;--neg:#a8372c;--blue:#2a63b5;--ev:#e0ad18;--card:#fff}
@media(prefers-color-scheme:dark){:root{--bg:#141a17;--fg:#e4e8e3;--mut:#8f9a93;--line:#2c3631;--felt:#5fbf8c;--neg:#e0766a;--blue:#6aa5f0;--ev:#f2c94c;--card:#1b231f}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,Segoe UI,sans-serif}
main{max-width:1160px;margin:0 auto;padding:20px 16px 60px}h1{font-size:22px;margin:0 0 4px}h2{font-size:16px;margin:26px 0 8px}
a{color:var(--felt)}nav{display:flex;flex-wrap:wrap;gap:14px;align-items:center;margin-bottom:8px}
.mut{color:var(--mut)}.neg{color:var(--neg)}.pos{color:var(--felt)}.blue{color:var(--blue)}
table{border-collapse:collapse;width:100%;background:var(--card);border:1px solid var(--line);font-size:13px}
th,td{padding:7px 8px;text-align:right;border-bottom:1px solid var(--line);white-space:nowrap}th:first-child,td:first-child{text-align:left}
th{font-weight:600;color:var(--mut);font-size:12px;white-space:normal}.wrap{overflow-x:auto}
tr.total-row td{font-weight:700;border-top:2px solid var(--line);background:rgba(127,127,127,.06)}
tr.active-stake td:first-child a{font-weight:700;text-decoration:underline}
form{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin:10px 0}
input,select,button{font:inherit;padding:6px 10px;border:1px solid var(--line);background:var(--card);color:var(--fg);border-radius:4px}
input[type=text]{flex:1;min-width:220px}button{background:var(--felt);color:var(--bg);border-color:var(--felt);cursor:pointer;font-weight:600}
button.sec{background:var(--card);color:var(--fg);border-color:var(--line)}
pre{background:var(--card);border:1px solid var(--line);padding:12px;overflow-x:auto;font-size:13px}
.msg{background:var(--card);border-left:3px solid var(--felt);padding:8px 12px;margin:10px 0}
svg{width:100%;height:auto;background:var(--card);border:1px solid var(--line)}
.summary{margin-top:16px}.summary-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px}
.summary-grid>div{background:var(--card);border:1px solid var(--line);padding:12px;border-radius:6px;min-width:0}
.summary-grid span{display:block;color:var(--mut);font-size:13px}.summary-grid strong{display:block;font-size:19px;margin-top:5px}
@media(max-width:650px){.summary-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
.chart-switch{margin:4px 0}.chart-switch a,.btn-link{display:inline-block;padding:5px 10px;border:1px solid var(--line);border-radius:5px;text-decoration:none;background:var(--card);color:var(--fg);font-size:13px}
.chart-switch a.selected,.btn-link.selected{background:var(--felt);color:#fff;border-color:var(--felt);font-weight:600}
.chart-legend{font-size:13px}
.toolbar{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px;margin:10px 0 14px;padding:10px 12px;background:var(--card);border:1px solid var(--line);border-radius:6px}
.period-switch{display:flex;flex-wrap:wrap;align-items:center;gap:6px}
.period-switch a{display:inline-block;padding:5px 9px;border:1px solid var(--line);border-radius:5px;text-decoration:none;font-size:13px}
.period-switch a.selected{background:var(--felt);color:#fff;border-color:var(--felt)}
.matrix-bar{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin:14px 0 10px}
.matrix-grid{display:grid;grid-template-columns:repeat(13,minmax(56px,1fr));gap:3px;background:#111;padding:6px;border-radius:6px;overflow-x:auto}
.m-cell{display:flex;flex-direction:column;align-items:center;justify-content:center;padding:5px 2px;border-radius:3px;text-decoration:none;color:#f5f5f5;min-height:46px;border:1px solid rgba(255,255,255,.08)}
.m-cell.pair{border:1.5px solid rgba(255,255,255,.78)}
.m-cell:hover{outline:2px solid #fff;z-index:2}
.m-combo{font-weight:700;font-size:12px;line-height:1.15}
.m-val{font-size:11px;line-height:1.15;margin-top:2px;opacity:.95}
.m-cnt{font-size:9px;opacity:.7}"""

def build_url(path, **params):
    clean = {k: v for k, v in params.items() if v not in ("", None)}
    return path + ("?" + urlencode(clean) if clean else "")

def render_page(body, room="", hero=""):
    stat_href = build_url("/", room=room, hero=hero)
    hands_href = build_url("/hands", room=room, hero=hero)
    return (
        "<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
        "<title>MyPokerTracker</title><style>%s</style><main><h1>MyPokerTracker</h1>"
        "<nav><a href='%s'>Статистика</a><a href='%s'>Раздачи</a></nav>%s</main>"
        % (CSS, html.escape(stat_href, quote=True), html.escape(hands_href, quote=True), body)
    )

def cls(x):
    return "neg" if x < 0 else "pos"

def fmt_cards(c):
    return c.replace("s", "♠").replace("h", "♥").replace("d", "♦").replace("c", "♣")

def stat_row(label_html, s, row_cls=""):
    tr_attr = (" class='%s'" % row_cls) if row_cls else ""
    cells = [
        label_html,
        str(s["n"]),
        "<span class='%s'>%+.2f</span>" % (cls(s["net"]), s["net"]),
        "<span class='%s'>%+.1f</span>" % (cls(s["bb100"]), s["bb100"]),
        "<span class='%s'>%+.2f</span>" % (cls(s["profit_ev"]), s["profit_ev"]),
        "<span class='%s'>%+.1f</span>" % (cls(s["ev_bb100"]), s["ev_bb100"]),
        "%.2f" % s["rake"],
        "%.2f" % s["rake_bb100"],
        "%.1f%%" % s["vpip"],
        "%.1f%%" % s["pfr"],
        "%.1f%%" % s["tb"],
        "%.1f%%" % s["f3"],
        "%.1f%%" % s["cbf_ip"],
        "%.1f%%" % s["cbf_oop"],
        "%.1f%%" % s["cbt_ip"],
        "%.1f%%" % s["cbt_oop"],
        "%.1f%%" % s["wtsd"],
        "%.1f%%" % s["wwsf"],
        "%.1f%%" % s["wsd"],
    ]
    return "<tr%s>" % tr_attr + "".join("<td>%s</td>" % x for x in cells) + "</tr>"

def hand_matrix_html(rows, mode="profit", room="", hero="", period="24h", stake=""):
    if mode not in ("profit", "ev"):
        return ""
    agg = defaultdict(lambda: {"n": 0, "net": 0.0, "ev": 0.0, "bb": 0.0})
    for r in rows:
        combo = normalize_combo(r["cards"])
        if not combo:
            continue
        d = agg[combo]
        d["n"] += 1
        d["net"] += r["net"] or 0.0
        ev_v = r["ev_net"] if r["ev_net"] is not None else (r["net"] or 0.0)
        d["ev"] += ev_v
        if r["bb"]:
            d["bb"] += (ev_v if mode == "ev" else (r["net"] or 0.0)) / r["bb"]

    vals = [abs(d["ev"] if mode == "ev" else d["net"]) for d in agg.values() if d["n"] > 0]
    max_abs = max(vals) if vals else 1.0
    if max_abs <= 0:
        max_abs = 1.0

    cells = []
    for i, r1 in enumerate(HAND_RANKS):
        for j, r2 in enumerate(HAND_RANKS):
            if i == j:
                combo, is_pair = r1 + r2, True
            elif i < j:
                combo, is_pair = r1 + r2 + "s", False
            else:
                combo, is_pair = r2 + r1 + "o", False

            d = agg[combo]
            cnt = d["n"]
            val = (d["ev"] if mode == "ev" else d["net"]) if cnt else 0.0
            bb100 = (d["bb"] / cnt * 100) if cnt else 0.0

            if cnt == 0:
                bg = "#262928"
            elif val > 0:
                ratio = min(1.0, (val / max_abs) ** 0.55)
                bg = "rgb(%d,%d,%d)" % (int(42 - 14 * ratio), int(75 + 78 * ratio), int(45 - 12 * ratio))
            elif val < 0:
                ratio = min(1.0, (abs(val) / max_abs) ** 0.55)
                bg = "rgb(%d,%d,%d)" % (int(82 + 88 * ratio), int(46 - 14 * ratio), int(46 - 14 * ratio))
            else:
                bg = "#3b3f3d"

            val_str = ("$%+.2f" % val) if cnt else "—"
            tip = "%s | Рук: %d | Профит: $%+.2f | EV: $%+.2f | %+.1f bb/100" % (
                combo, cnt, d["net"], d["ev"], bb100
            )
            href = build_url("/hands", room=room, hero=hero, period=period, stake=stake, combo=combo)
            pair_cls = " pair" if is_pair else ""
            cells.append(
                "<a class='m-cell%s' href='%s' style='background:%s' title='%s'>"
                "<span class='m-combo'>%s</span>"
                "<span class='m-val'>%s</span>"
                "<span class='m-cnt'>%d</span>"
                "</a>"
                % (pair_cls, html.escape(href, quote=True), bg, html.escape(tip, quote=True), combo, val_str, cnt)
            )
    title = "Матрица стартовых рук — %s" % ("All-in EV ($)" if mode == "ev" else "Фактический профит ($)")
    return "<h2>%s</h2><div class='matrix-grid'>%s</div>" % (title, "".join(cells))

def graph_html(rows, unit="$", period="24h", room="", hero="", stake="", matrix=""):
    unit = "usd" if unit in ("$", "usd") else "bb"
    if not rows:
        return ""
    tot, sdw, nsd, ev_values = [], [], [], []
    t = a = b = ev_total = 0.0
    ev_seen = False

    for r in rows:
        bb = r["bb"] or 1.0
        v = r["net"] if unit == "usd" else r["net"] / bb
        t += v
        if r["sd"]:
            a += v
        else:
            b += v
        if r["ev_net"] is not None:
            ev_total += r["ev_net"] if unit == "usd" else r["ev_net"] / bb
            ev_seen = True
        else:
            ev_total += v
        tot.append(t)
        sdw.append(a)
        nsd.append(b)
        ev_values.append(ev_total)

    step = max(1, len(rows) // 700)
    series = [(tot, "--felt", "Итог"), (sdw, "--blue", "Шоудаун"), (nsd, "--neg", "Без шоудауна")]
    if ev_seen:
        series.append((ev_values, "--ev", "All-in EV"))

    allv = [v for sr, _, _ in series for v in sr[::step]]
    lo, hi = min(0.0, min(allv)), max(0.0, max(allv))
    span = (hi - lo) or 1.0

    left, right, top, bottom = 58, 750, 18, 188
    plot_w, plot_h = right - left, bottom - top
    y = lambda v: bottom - plot_h * (v - lo) / span
    x = lambda i: left + plot_w * i / max(1, len(rows) - 1)

    ticks = [lo + span * i / 4 for i in range(5)]
    grid = []
    for value in ticks:
        yy = y(value)
        label = ("$" if unit == "usd" else "") + ("%.2f" % value if unit == "usd" else "%.0f" % value)
        grid.append(
            "<line x1='%d' x2='%d' y1='%.1f' y2='%.1f' stroke='var(--line)'/>"
            "<text x='%d' y='%.1f' text-anchor='end' fill='var(--mut)' font-size='11'>%s</text>"
            % (left, right, yy, yy, right + 43, yy + 4, label)
        )

    zero_y = y(0)
    zero_line = (
        "<line x1='%d' x2='%d' y1='%.1f' y2='%.1f' stroke='var(--fg)' stroke-width='1.5' stroke-dasharray='5 4' opacity='.8'/>"
        "<text x='%d' y='%.1f' text-anchor='end' fill='var(--fg)' font-size='11' font-weight='700' style='paint-order:stroke;stroke:var(--card);stroke-width:4px;stroke-linejoin:round'>0</text>"
        % (left, right, zero_y, zero_y, right - 5, max(top + 11, min(bottom - 3, zero_y - 5)))
    )
    lines = []
    n_rows = len(rows)
    for values, col, _ in series:
        pts = []
        for idx in range(0, n_rows, step):
            pts.append("%.1f,%.1f" % (x(idx), y(values[idx])))
        if (n_rows - 1) % step != 0:
            pts.append("%.1f,%.1f" % (x(n_rows - 1), y(values[-1])))
        lines.append("<polyline fill='none' stroke='var(%s)' stroke-width='2' points='%s'/>" % (col, " ".join(pts)))

    x_ticks = []
    interval = max(1000, int(round((n_rows / 5) / 1000)) * 1000)
    indices = list(range(0, n_rows, interval))
    if not indices or indices[-1] != n_rows - 1:
        indices.append(n_rows - 1)
    for idx in indices:
        x_ticks.append("<text x='%.1f' y='205' text-anchor='middle' fill='var(--mut)' font-size='10'>%d</text>" % (x(idx), idx + 1))

    legend_items = ["<span style='color:var(%s)'>■</span> %s" % (c, name) for _, c, name in series]
    if not ev_seen:
        legend_items.append("<span style='color:var(--mut)'>■</span> All-in EV: нажмите «Пересчитать EV»")
    legend = " &nbsp; ".join(legend_items)

    usd_url = build_url("/", room=room, hero=hero, period=period, unit="$", stake=stake, matrix=matrix)
    bb_url = build_url("/", room=room, hero=hero, period=period, unit="bb", stake=stake, matrix=matrix)
    toggle = (
        "<p class='chart-switch'>Единицы: "
        "<a class='%s' href='%s'>$</a> · "
        "<a class='%s' href='%s'>bb</a></p>"
        % (
            "selected" if unit == "usd" else "",
            html.escape(usd_url, quote=True),
            "selected" if unit == "bb" else "",
            html.escape(bb_url, quote=True),
        )
    )
    ylabel = "Выигрыш, bb" if unit == "bb" else "Выигрыш, $"
    return (
        "<h2>График выигрыша%s</h2>%s"
        "<p class='mut chart-legend'>%s</p>"
        "<svg viewBox='0 0 800 222' role='img' aria-label='%s'>"
        "%s%s%s%s"
        "<text x='404' y='220' text-anchor='middle' fill='var(--mut)' font-size='11'>Номер раздачи</text>"
        "<text x='8' y='12' fill='var(--mut)' font-size='11'>%s</text>"
        "</svg>"
        % (
            " (" + html.escape(stake) + ")" if stake else "",
            toggle,
            legend,
            ylabel,
            "".join(grid),
            zero_line,
            "".join(lines),
            "".join(x_ticks),
            ylabel,
        )
    )

def top_controls(conn, period, room, hero, target="/", unit="$", stake="", matrix=""):
    rooms, heroes = get_profiles(conn)
    opt = lambda v, t, cur: "<option value='%s'%s>%s</option>" % (
        html.escape(v, quote=True),
        " selected" if v == cur else "",
        html.escape(t),
    )
    room_opts = "".join(opt(r, r, room) for r in rooms) + opt("ALL", "Все румы", room)
    hero_opts = "".join(opt(h, h, hero) for h in heroes) + opt("ALL", "Все ники", hero)

    profile_form = (
        "<form method='get' action='%s' style='margin:0'>"
        "<input type='hidden' name='period' value='%s'>"
        "<input type='hidden' name='unit' value='%s'>"
        "%s%s"
        "<label>Рум: <select name='room' onchange='this.form.submit()'>%s</select></label>"
        "<label>Ник: <select name='hero' onchange='this.form.submit()'>%s</select></label>"
        "</form>"
        % (
            html.escape(target, quote=True),
            html.escape(period, quote=True),
            html.escape(unit, quote=True),
            ("<input type='hidden' name='stake' value='%s'>" % html.escape(stake, quote=True)) if stake else "",
            ("<input type='hidden' name='matrix' value='%s'>" % html.escape(matrix, quote=True)) if matrix else "",
            room_opts,
            hero_opts,
        )
    )

    links = []
    for value, label in PERIODS:
        selected = " selected" if value == period else ""
        href = build_url(target, room=room, hero=hero, period=value, unit=unit, stake=stake, matrix=matrix)
        links.append(
            "<a class='%s' href='%s'>%s</a>"
            % (selected, html.escape(href, quote=True), html.escape(label))
        )
    period_html = "<div class='period-switch'><span>Период:</span> %s</div>" % " ".join(links)
    return "<div class='toolbar'>%s%s</div>" % (profile_form, period_html)

def dashboard_view(msg, unit="$", period="24h", room="", hero="", stake="", matrix=""):
    with closing(connect_db()) as conn:
        rooms, heroes = get_profiles(conn)
        if not room:
            room = rooms[0]
        if not hero:
            hero = heroes[0]

        all_rows = query_rows(conn, period=period, room=room, hero=hero, desc=False)
        controls = top_controls(conn, period, room, hero, "/", unit, stake, matrix)

    out = [
        "<div class=msg>%s</div>" % html.escape(msg) if msg else "",
        controls,
        "<form method=post action=/import>"
        "<input type=hidden name=room value='%s'>"
        "<input type=hidden name=hero value='%s'>"
        "<input type=hidden name=period value='%s'>"
        "<input type=text name=path placeholder='Папка или файл с историями раздач' value='hands'>"
        "<button name=action value=import>Импортировать новые</button>"
        "<button class=sec name=action value=recalc_ev>Пересчитать EV</button>"
        "</form>" % (html.escape(room, quote=True), html.escape(hero, quote=True), html.escape(period, quote=True)),
    ]

    total = calculate_stats(all_rows)
    if not total:
        out.append("<p>За выбранный период и профиль раздач нет. Выберите другой период/профиль или импортируйте историю.</p>")
        return render_page("".join(out), room=room, hero=hero)

    by_stake = defaultdict(list)
    for r in all_rows:
        by_stake[(r["bb"] or 0.0, r["sb"] or 0.0)].append(r)

    stake_rows_html = []
    filtered_rows = all_rows
    for bb_val, sb_val in sorted(by_stake.keys(), key=lambda x: (x[0], x[1]), reverse=True):
        s_rows = by_stake[(bb_val, sb_val)]
        st_stat = calculate_stats(s_rows)
        lbl = stake_label(sb_val, bb_val)
        is_sel = stake == lbl
        if is_sel:
            filtered_rows = s_rows
        toggle_stake = "" if is_sel else lbl
        href = build_url("/", room=room, hero=hero, period=period, unit=unit, stake=toggle_stake, matrix=matrix)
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
    all_href = build_url("/", room=room, hero=hero, period=period, unit=unit, stake="", matrix=matrix)
    total_label = "Всего" + (
        " (<a href='%s'>сбросить фильтр лимита</a>)" % html.escape(all_href, quote=True) if stake else ""
    )
    stake_rows_html.append(stat_row(total_label, total, "total-row"))

    out.append("<h2>Статистика по лимитам</h2><div class=wrap><table>%s%s</table></div>" % (head, "".join(stake_rows_html)))

    p_href = build_url("/", room=room, hero=hero, period=period, unit=unit, stake=stake, matrix="" if matrix == "profit" else "profit")
    ev_href = build_url("/", room=room, hero=hero, period=period, unit=unit, stake=stake, matrix="" if matrix == "ev" else "ev")
    out.append(
        "<div class='matrix-bar'>"
        "<strong>Матрица 13×13:</strong>"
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
        out.append(hand_matrix_html(filtered_rows, mode=matrix, room=room, hero=hero, period=period, stake=stake))

    out.append(graph_html(filtered_rows, unit, period, room=room, hero=hero, stake=stake, matrix=matrix))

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

def hands_view(q):
    pos = q.get("pos", [""])[0]
    res = q.get("res", [""])[0]
    combo = q.get("combo", [""])[0].strip()
    stake = q.get("stake", [""])[0].strip()
    period = q.get("period", ["24h"])[0]
    if period not in dict(PERIODS):
        period = "24h"

    with closing(connect_db()) as conn:
        rooms, heroes = get_profiles(conn)
        room = q.get("room", [rooms[0]])[0]
        hero = q.get("hero", [heroes[0]])[0]
        rows = query_rows(conn, period=period, room=room, hero=hero, desc=True)
        controls = top_controls(conn, period, room, hero, "/hands", "$", stake)

    if stake:
        rows = [r for r in rows if stake_label(r["sb"] or 0.0, r["bb"] or 0.0) == stake]
    if combo:
        rows = [r for r in rows if normalize_combo(r["cards"]) == combo]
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

    opt = lambda v, t, cur: "<option value='%s'%s>%s</option>" % (
        html.escape(v, quote=True),
        " selected" if v == cur else "",
        html.escape(t),
    )
    form = (
        controls
        + "<form>"
        "<input type=hidden name=room value='%s'>"
        "<input type=hidden name=hero value='%s'>"
        "<input type=hidden name=period value='%s'>"
        "<select name=pos>%s</select>"
        "<select name=res>%s</select>"
        "<input type=text name=combo value='%s' placeholder='Рука (напр. AKs)' style='max-width:140px;flex:0'>"
        "<input type=text name=stake value='%s' placeholder='Лимит' style='max-width:170px;flex:0'>"
        "<button>Показать</button>"
        "</form>"
        % (
            html.escape(room, quote=True),
            html.escape(hero, quote=True),
            html.escape(period, quote=True),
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
            html.escape(combo, quote=True),
            html.escape(stake, quote=True),
        )
    )
    trs = "".join(
        "<tr><td><a href='/hand?id=%s'>%s</a></td><td>%s</td><td>%s</td><td>%s</td><td class=%s>%+.1f bb</td><td>%s</td></tr>"
        % (
            html.escape(r["id"], quote=True),
            html.escape(r["ts"]),
            html.escape(stake_label(r["sb"] or 0.0, r["bb"] or 0.0)),
            html.escape(r["pos"]),
            fmt_cards(r["cards"]),
            cls(r["net"]),
            (r["net"] / r["bb"]) if r["bb"] else 0.0,
            ("%+.1f bb" % (r["ev_net"] / r["bb"])) if (r["ev_net"] is not None and r["bb"]) else "—",
        )
        for r in rows[:300]
    )
    return render_page(
        "<h2>Раздачи (%d)</h2>%s<div class=wrap><table><tr><th>Время</th><th>Лимит</th><th>Позиция</th><th>Карты</th>"
        "<th>Результат</th><th>All-in EV</th></tr>%s</table></div>" % (len(rows), form, trs),
        room=room,
        hero=hero,
    )

def hand_view(hid):
    r = get_hand_by_id(hid)
    if not r:
        return render_page("<p>Раздача не найдена.</p>")
    return render_page(
        "<h2>%s · %s · %s · %s <span class=%s>%+.1f bb</span></h2><pre>%s</pre>"
        % (
            html.escape(r["ts"]),
            html.escape(stake_label(r["sb"] or 0.0, r["bb"] or 0.0)),
            html.escape(r["pos"]),
            fmt_cards(r["cards"]),
            cls(r["net"]),
            (r["net"] / r["bb"]) if r["bb"] else 0.0,
            html.escape(r["raw"]),
        ),
        room=r["room"] or "",
        hero=r["hero"] or "",
    )
