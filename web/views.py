from analytics.sessions import build_sessions
from collections import defaultdict
from contextlib import closing
import html
from urllib.parse import urlencode
from analytics.stats import calculate_stats
from config import HAND_RANKS, ORDER, PERIODS, RANKS
from core.poker_math import normalize_combo, stake_label
from database.db import connect_db, get_hand_by_id, get_profiles, query_rows
from replay.replayer import render_replayer_html

CSS = """:root{--bg:#f3f2ee;--fg:#1d2420;--mut:#68716b;--line:#d5d7d0;--felt:#1f5c3f;--neg:#a8372c;--blue:#2a63b5;--ev:#e0ad18;--card:#fff}
@media(prefers-color-scheme:dark){:root{--bg:#141a17;--fg:#e4e8e3;--mut:#8f9a93;--line:#2c3631;--felt:#5fbf8c;--neg:#e0766a;--blue:#6aa5f0;--ev:#f2c94c;--card:#1b231f}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,Segoe UI,sans-serif}
main{max-width:1160px;margin:0 auto;padding:20px 16px 60px}h1{font-size:22px;margin:0 0 4px}h2{font-size:16px;margin:26px 0 8px}
a{color:var(--felt)}nav{display:flex;flex-wrap:wrap;gap:14px;align-items:center;margin-bottom:8px}
.mut{color:var(--mut)}.neg{color:var(--neg)}.pos{color:var(--felt)}.blue{color:var(--blue)}
table{border-collapse:collapse;width:100%;background:var(--card);border:1px solid var(--line);font-size:13px}
th,td{padding:7px 8px;text-align:right;border-bottom:1px solid var(--line);white-space:nowrap}th:first-child,td:first-child{text-align:left}
th{font-weight:600;color:var(--mut);font-size:12px;white-space:normal}.wrap{overflow-x:auto}
th a.sort-link{color:var(--mut);text-decoration:none;display:inline-flex;align-items:center;gap:3px}
th a.sort-link:hover,th a.sort-link.active{color:var(--felt);font-weight:700}
tr.total-row td{font-weight:700;border-top:2px solid var(--line);background:rgba(127,127,127,.06)}
tr.active-stake td:first-child a{font-weight:700;text-decoration:underline}
tr.hand-row{cursor:pointer}tr.hand-row:hover td{background:rgba(31,92,63,.12)}
form{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin:10px 0}
input,select,button{font:inherit;padding:6px 10px;border:1px solid var(--line);background:var(--card);color:var(--fg);border-radius:4px}
input[type=date]{padding:4px 7px;font-size:13px}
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
.date-range{display:inline-flex;align-items:center;gap:5px;margin:0;padding-left:4px}
.date-range button{padding:4px 9px;font-size:13px}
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
    sess_href = build_url("/sessions", room=room, hero=hero)
    hands_href = build_url("/hands", room=room, hero=hero)
    return (
        "<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
        "<title>MyPokerTracker</title><style>%s</style><main><h1>MyPokerTracker</h1>"
        "<nav><a href='%s'>Статистика</a><a href='%s'>Сессии</a><a href='%s'>Раздачи</a></nav>%s</main>"
        % (
            CSS,
            html.escape(stat_href, quote=True),
            html.escape(sess_href, quote=True),
            html.escape(hands_href, quote=True),
            body,
        )
    )

def cls(x):
    return "neg" if x < 0 else "pos"

def fmt_cards(c):
    return c.replace("s", "♠").replace("h", "♥").replace("d", "♦").replace("c", "♣")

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

def hand_matrix_html(rows, mode="profit", room="", hero="", period="24h", stake="", date_from="", date_to=""):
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
                combo, c1, c2, st, is_pair = r1 + r2, r1, r2, "", True
            elif i < j:
                combo, c1, c2, st, is_pair = r1 + r2 + "s", r1, r2, "s", False
            else:
                combo, c1, c2, st, is_pair = r2 + r1 + "o", r2, r1, "o", False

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
            href = build_url(
                "/hands", room=room, hero=hero, period=period, stake=stake,
                c1=c1, c2=c2, suit=st, date_from=date_from, date_to=date_to
            )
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

def graph_html(rows, unit="$", period="24h", room="", hero="", stake="", matrix="", date_from="", date_to=""):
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

    left, right, top, bottom = 58, 742, 18, 188
    plot_w, plot_h = right - left, bottom - top
    y = lambda v: bottom - plot_h * (v - lo) / span
    x = lambda i: left + plot_w * i / max(1, len(rows) - 1)

    zero_y = y(0)
    ticks = [lo + span * i / 4 for i in range(5)]
    grid = []
    for value in ticks:
        yy = y(value)
        grid.append("<line x1='%d' x2='%d' y1='%.1f' y2='%.1f' stroke='var(--line)'/>" % (left, right, yy, yy))
        if abs(yy - zero_y) >= 14:
            label = ("$" if unit == "usd" else "") + ("%.2f" % value if unit == "usd" else "%.0f" % value)
            grid.append(
                "<text x='%d' y='%.1f' text-anchor='end' fill='var(--mut)' font-size='11'>%s</text>"
                % (right + 50, yy + 4, label)
            )

    zero_label = "$0.00" if unit == "usd" else "0"
    zero_line = (
        "<line x1='%d' x2='%d' y1='%.1f' y2='%.1f' stroke='var(--fg)' stroke-width='1.5' stroke-dasharray='5 4' opacity='.8'/>"
        "<text x='%d' y='%.1f' text-anchor='end' fill='var(--fg)' font-size='11' font-weight='700'>%s</text>"
        % (left, right, zero_y, zero_y, right + 50, zero_y + 4, zero_label)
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
    if n_rows == 1:
        indices = [0]
    else:
        raw_step = max(1, n_rows // 5)
        if raw_step >= 1000:
            interval = max(1000, int(round(raw_step / 1000)) * 1000)
        elif raw_step >= 100:
            interval = max(100, int(round(raw_step / 100)) * 100)
        else:
            interval = max(1, raw_step)
        indices = list(range(0, n_rows - 1, interval))
        last_x = x(n_rows - 1)
        while indices and (last_x - x(indices[-1])) < 48:
            indices.pop()
        indices.append(n_rows - 1)

    for idx in indices:
        x_ticks.append("<text x='%.1f' y='205' text-anchor='middle' fill='var(--mut)' font-size='10'>%d</text>" % (x(idx), idx + 1))

    legend_items = ["<span style='color:var(%s)'>■</span> %s" % (c, name) for _, c, name in series]
    if not ev_seen:
        legend_items.append("<span style='color:var(--mut)'>■</span> All-in EV: нажмите «Пересчитать EV»")
    legend = " &nbsp; ".join(legend_items)

    usd_url = build_url("/", room=room, hero=hero, period=period, unit="$", stake=stake, matrix=matrix, date_from=date_from, date_to=date_to)
    bb_url = build_url("/", room=room, hero=hero, period=period, unit="bb", stake=stake, matrix=matrix, date_from=date_from, date_to=date_to)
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
        "<text x='400' y='220' text-anchor='middle' fill='var(--mut)' font-size='11'>Номер раздачи</text>"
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

def top_controls(conn, period, room, hero, target="/", unit="$", stake="", matrix="", date_from="", date_to="", extra_hidden=None):
    rooms, heroes = get_profiles(conn)
    opt = lambda v, t, cur: "<option value='%s'%s>%s</option>" % (
        html.escape(v, quote=True),
        " selected" if v == cur else "",
        html.escape(t),
    )
    room_opts = "".join(opt(r, r, room) for r in rooms) + opt("ALL", "Все румы", room)
    hero_opts = "".join(opt(h, h, hero) for h in heroes) + opt("ALL", "Все ники", hero)

    hidden_dict = {
        "period": period,
        "unit": unit,
        "stake": stake,
        "matrix": matrix,
        "date_from": date_from,
        "date_to": date_to,
    }
    if extra_hidden:
        hidden_dict.update(extra_hidden)
    hidden_inputs = "".join(
        "<input type='hidden' name='%s' value='%s'>" % (html.escape(k, quote=True), html.escape(str(v), quote=True))
        for k, v in hidden_dict.items()
        if v not in ("", None)
    )

    profile_form = (
        "<form method='get' action='%s' style='margin:0'>"
        "%s"
        "<label>Рум: <select name='room' onchange='this.form.submit()'>%s</select></label>"
        "<label>Ник: <select name='hero' onchange='this.form.submit()'>%s</select></label>"
        "</form>"
        % (html.escape(target, quote=True), hidden_inputs, room_opts, hero_opts)
    )

    has_custom_date = bool(date_from or date_to)
    links = []
    for value, label in PERIODS:
        selected = " selected" if (value == period and not has_custom_date) else ""
        p_params = {"room": room, "hero": hero, "period": value, "unit": unit, "stake": stake, "matrix": matrix}
        if extra_hidden:
            p_params.update(extra_hidden)
        href = build_url(target, **p_params)
        links.append(
            "<a class='%s' href='%s'>%s</a>"
            % (selected, html.escape(href, quote=True), html.escape(label))
        )

    date_hidden = {"room": room, "hero": hero, "period": "custom", "unit": unit, "stake": stake, "matrix": matrix}
    if extra_hidden:
        date_hidden.update(extra_hidden)
    date_hidden_html = "".join(
        "<input type='hidden' name='%s' value='%s'>" % (html.escape(k, quote=True), html.escape(str(v), quote=True))
        for k, v in date_hidden.items()
        if v not in ("", None)
    )
    date_form = (
        "<form method='get' action='%s' class='date-range'>"
        "%s"
        "<span class='mut' style='font-size:13px'>По дням:</span>"
        "<input type='date' name='date_from' value='%s' title='С даты'>"
        "<span class='mut'>—</span>"
        "<input type='date' name='date_to' value='%s' title='По дату'>"
        "<button type='submit'>ОК</button>"
        "</form>"
        % (
            html.escape(target, quote=True),
            date_hidden_html,
            html.escape(date_from, quote=True),
            html.escape(date_to, quote=True),
        )
    )

    period_html = "<div class='period-switch'><span>Период:</span> %s%s</div>" % (" ".join(links), date_form)
    return "<div class='toolbar'>%s%s</div>" % (profile_form, period_html)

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
        "<input type=text name=path placeholder='Папка или файл с историями раздач' value='hands'>"
        "<button name=action value=import>Импортировать новые</button>"
        "<button class=sec name=action value=recalc_ev>Пересчитать EV</button>"
        "</form>" % (
            html.escape(room, quote=True),
            html.escape(hero, quote=True),
            html.escape(period, quote=True),
            html.escape(date_from, quote=True),
            html.escape(date_to, quote=True),
        ),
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

def hands_view(q):
    ts_from = q.get("ts_from", [""])[0].strip()
    ts_to = q.get("ts_to", [""])[0].strip()
    pos = q.get("pos", [""])[0]
    res = q.get("res", [""])[0]
    stake = q.get("stake", [""])[0].strip()
    date_from = q.get("date_from", [""])[0].strip()
    date_to = q.get("date_to", [""])[0].strip()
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
        rows = query_rows(conn, period=period, room=room, hero=hero, desc=True, date_from=date_from, date_to=date_to, ts_from=ts_from, ts_to=ts_to)
        extra_h = {"pos": pos, "res": res, "c1": c1, "c2": c2, "suit": suit, "sort": sort_by, "dir": sort_dir}
        controls = top_controls(
            conn, period, room, hero, "/hands", "$", stake,
            date_from=date_from, date_to=date_to, extra_hidden=extra_h
        )

    stake_pairs = {(r["bb"] or 0.0, r["sb"] or 0.0) for r in rows if r["bb"]}
    available_stakes = [
        stake_label(sb_v, bb_v)
        for bb_v, sb_v in sorted(stake_pairs, key=lambda x: (x[0], x[1]), reverse=True)
    ]
    if stake and stake not in available_stakes:
        available_stakes.append(stake)

    if stake:
        rows = [r for r in rows if stake_label(r["sb"] or 0.0, r["bb"] or 0.0) == stake]
    if c1 or c2 or suit:
        rows = [r for r in rows if match_hand_filter(r["cards"], c1, c2, suit)]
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
    stake_opts = opt("", "Все лимиты", stake) + "".join(opt(st, st, stake) for st in available_stakes)

    form = (
        controls
        + "<form>"
        "<input type=hidden name=room value='%s'>"
        "<input type=hidden name=hero value='%s'>"
        "<input type=hidden name=period value='%s'>"
        "<input type=hidden name=date_from value='%s'>"
        "<input type=hidden name=date_to value='%s'>"
        "<input type=hidden name=sort value='%s'>"
        "<input type=hidden name=dir value='%s'>"
        "<select name=pos>%s</select>"
        "<select name=res>%s</select>"
        "<select name=c1 title='Первая карта'>%s</select>"
        "<select name=c2 title='Вторая карта'>%s</select>"
        "<select name=suit title='Тип масти'>%s</select>"
        "<select name=stake title='Лимит'>%s</select>"
        "<button>Показать</button>"
        "</form>"
        % (
            html.escape(room, quote=True),
            html.escape(hero, quote=True),
            html.escape(period, quote=True),
            html.escape(date_from, quote=True),
            html.escape(date_to, quote=True),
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
            rank_opts_1,
            rank_opts_2,
            suit_opts,
            stake_opts,
        )
    )

    def sort_th(col_key, title):
        is_act = sort_by == col_key
        next_dir = ("asc" if sort_dir == "desc" else "desc") if is_act else "desc"
        arrow = (" ▼" if sort_dir == "desc" else " ▲") if is_act else " ↕"
        href = build_url(
            "/hands", room=room, hero=hero, period=period, date_from=date_from, date_to=date_to,
            pos=pos, res=res, c1=c1, c2=c2, suit=suit, stake=stake, sort=col_key, dir=next_dir
        )
        cls_s = "sort-link active" if is_act else "sort-link"
        return "<th><a class='%s' href='%s'>%s%s</a></th>" % (
            cls_s, html.escape(href, quote=True), html.escape(title), arrow
        )

    thead = (
        "<tr>%s<th>Лимит</th><th>Позиция</th><th>Карты</th>%s%s%s</tr>"
        % (
            sort_th("ts", "Время"),
            sort_th("pot", "Банк"),
            sort_th("net", "Результат"),
            sort_th("ev", "All-in EV"),
        )
    )

    back_href = build_url(
        "/hands", room=room, hero=hero, period=period, date_from=date_from, date_to=date_to,
        pos=pos, res=res, c1=c1, c2=c2, suit=suit, stake=stake, sort=sort_by, dir=sort_dir
    )

    trs = "".join(
        "<tr class='hand-row' onclick=\"window.location='%s'\">"
        "<td><a href='%s'>%s</a></td><td>%s</td><td>%s</td><td>%s</td>"
        "<td>$%.2f <span class='mut'>(%.1f bb)</span></td>"
        "<td class=%s>$%+.2f</td><td>%s</td></tr>"
        % (
            html.escape(build_url("/hand", id=r["id"], back=back_href), quote=True),
            html.escape(build_url("/hand", id=r["id"], back=back_href), quote=True),
            html.escape(r["ts"]),
            html.escape(stake_label(r["sb"] or 0.0, r["bb"] or 0.0)),
            html.escape(r["pos"]),
            fmt_cards(r["cards"]),
            r["pot"] or 0.0,
            ((r["pot"] or 0.0) / r["bb"]) if r["bb"] else 0.0,
            cls(r["net"]),
            r["net"] or 0.0,
            ("$%+.2f" % r["ev_net"]) if r["ev_net"] is not None else "—",
        )
        for r in rows[:300]
    )
    return render_page(
        "<h2>Раздачи (%d)</h2>%s<div class=wrap><table>%s%s</table></div>" % (len(rows), form, thead, trs),
        room=room,
        hero=hero,
    )

def hand_view(hid, back_url="/hands"):
    r = get_hand_by_id(hid)
    if not r:
        return render_page("<p>Раздача не найдена.</p>")
    header = "<h2>%s · %s · %s · %s <span class=%s>$%+.2f</span></h2>" % (
        html.escape(r["ts"]),
        html.escape(stake_label(r["sb"] or 0.0, r["bb"] or 0.0)),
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
