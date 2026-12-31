from collections import defaultdict
import html
import math
from config import HAND_RANKS
from core.poker_math import normalize_combo
from web.layout import build_url, cls


def stat_row(label_html, s, row_cls=""):
    tr_attr = (" class='%s'" % row_cls) if row_cls else ""

    def frequency(key):
        _, opportunities = s["frequency_counts"][key]
        return "%.1f%%" % s[key] if opportunities else "—"

    cells = [
        label_html,
        str(s["n"]),
        "<span class='%s'>%+.2f</span>" % (cls(s["net"]), s["net"]),
        "<span class='%s'>%+.1f</span>" % (cls(s["bb100"]), s["bb100"]),
        "<span class='%s'>%+.2f</span>" % (cls(s["profit_ev"]), s["profit_ev"]),
        "<span class='%s'>%+.1f</span>" % (cls(s["ev_bb100"]), s["ev_bb100"]),
        "<span class='pos'>%.2f</span>" % s["rake"],
        "<span class='pos'>%.2f</span>" % s["rake_bb100"],
        *(frequency(key) for key in (
            "vpip", "pfr", "tb", "f3", "cbf_ip", "cbf_oop", "cbt_ip", "cbt_oop", "wtsd", "wwsf", "wsd"
        )),
        "<span class='pos'>%.2f</span>" % s.get("jp_fee", 0.0),
        "<span class='pos'>%.2f</span>" % s.get("jp_bb100", 0.0),
        "<span class='pos'>%.2f</span>" % s.get("cd_fee", 0.0),
        "<span class='pos'>%.2f</span>" % s.get("cd_bb100", 0.0),
    ]
    return "<tr%s>" % tr_attr + "".join("<td>%s</td>" % x for x in cells) + "</tr>"


def _combo_of(r):
    """Возвращает combo из строки (Row/dict/tuple) — с денормализованной колонкой combo, если есть."""
    if isinstance(r, tuple):
        return normalize_combo(r[3])
    try:
        c = r["combo"]
        if c:
            return c
    except (KeyError, IndexError):
        pass
    return normalize_combo(r["cards"])


def matrix_agg_from_rows(rows):
    """Агрегирует список строк в dict combo -> {n, net, ev, bb}. Для дашборда и для страницы раздач."""
    agg = defaultdict(lambda: {"n": 0, "net": 0.0, "ev": 0.0, "bb": 0.0})
    is_tuple = bool(rows) and isinstance(rows[0], tuple)
    for r in rows:
        combo = _combo_of(r)
        if not combo:
            continue
        if is_tuple:
            net = r[4] or 0.0
            ev_raw = r[23]
            bb = r[1] or 0.0
        else:
            net = r["net"] or 0.0
            ev_raw = r["ev_net"]
            bb = r["bb"] or 0.0
        d = agg[combo]
        d["n"] += 1
        d["net"] += net
        ev_v = ev_raw if ev_raw is not None else net
        d["ev"] += ev_v
        if bb:
            d["bb"] += ev_v / bb
    return agg


def _matrix_html_from_agg(agg, mode="profit", room="", hero="", period="24h",
                          stake="", date_from="", date_to=""):
    if mode not in ("profit", "ev"):
        return ""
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

            d = agg.get(combo, {"n": 0, "net": 0.0, "ev": 0.0, "bb": 0.0})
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
                c1=c1, c2=c2, suit=st, date_from=date_from, date_to=date_to,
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


def hand_matrix_html(rows, mode="profit", room="", hero="", period="24h", stake="", date_from="", date_to=""):
    """Совместимость: принимает список строк, агрегирует и рендерит."""
    agg = matrix_agg_from_rows(rows)
    return _matrix_html_from_agg(agg, mode=mode, room=room, hero=hero, period=period,
                                 stake=stake, date_from=date_from, date_to=date_to)


def hand_matrix_from_agg(agg, mode="profit", room="", hero="", period="24h", stake="", date_from="", date_to=""):
    """Новый путь: agg — dict combo -> {n, net, ev, bb} из SQL (matrix_agg)."""
    return _matrix_html_from_agg(agg, mode=mode, room=room, hero=hero, period=period,
                                 stake=stake, date_from=date_from, date_to=date_to)


def graph_html(rows, unit="$", period="24h", room="", hero="", stake="", matrix="", date_from="", date_to=""):
    unit = "usd" if unit in ("$", "usd") else "bb"
    n_rows = len(rows)
    if not n_rows:
        return ""

    step = max(1, n_rows // 700)
    sample_idx = []
    tot_s, sdw_s, nsd_s, ev_s = [], [], [], []
    t = a = b = ev_total = 0.0
    max_t = min_t = 0.0
    ev_seen = False
    is_tuple = isinstance(rows[0], tuple)

    if is_tuple:
        for idx, r in enumerate(rows):
            bb = r[1] or 1.0
            net = r[4] or 0.0
            v = net if unit == "usd" else net / bb
            t += v
            if t > max_t:
                max_t = t
            if t < min_t:
                min_t = t
            if r[12]:
                a += v
            else:
                b += v
            ev_raw = r[23]
            if ev_raw is not None:
                ev_total += ev_raw if unit == "usd" else ev_raw / bb
                ev_seen = True
            else:
                ev_total += v
            if idx % step == 0 or idx == n_rows - 1:
                sample_idx.append(idx)
                tot_s.append(t)
                sdw_s.append(a)
                nsd_s.append(b)
                ev_s.append(ev_total)
    else:
        for idx, r in enumerate(rows):
            bb = r["bb"] or 1.0
            net = r["net"] or 0.0
            v = net if unit == "usd" else net / bb
            t += v
            if t > max_t:
                max_t = t
            if t < min_t:
                min_t = t
            if r["sd"]:
                a += v
            else:
                b += v
            ev_raw = r["ev_net"]
            if ev_raw is not None:
                ev_total += ev_raw if unit == "usd" else ev_raw / bb
                ev_seen = True
            else:
                ev_total += v
            if idx % step == 0 or idx == n_rows - 1:
                sample_idx.append(idx)
                tot_s.append(t)
                sdw_s.append(a)
                nsd_s.append(b)
                ev_s.append(ev_total)

    series = [(tot_s, "--felt", "Итог"), (sdw_s, "--blue", "Шоудаун"), (nsd_s, "--neg", "Без шоудауна")]
    if ev_seen:
        series.append((ev_s, "--ev", "All-in EV"))

    allv = [v for sr, _, _ in series for v in sr]
    raw_lo, raw_hi = min(0.0, min(allv)), max(0.0, max(allv))
    raw_span = (raw_hi - raw_lo) or 1.0

    rough_step = raw_span / 4.0
    mag = 10 ** int(math.floor(math.log10(rough_step))) if rough_step > 0 else 1
    norm = rough_step / mag
    if norm <= 1.0:
        nice_step = 1 * mag
    elif norm <= 2.0:
        nice_step = 2 * mag
    elif norm <= 2.5:
        nice_step = 2.5 * mag
    elif norm <= 5.0:
        nice_step = 5 * mag
    else:
        nice_step = 10 * mag

    lo = math.floor(raw_lo / nice_step) * nice_step
    hi = math.ceil(raw_hi / nice_step) * nice_step
    if lo == hi:
        hi = lo + nice_step
    span = hi - lo

    left, right, top, bottom = 24, 730, 20, 192
    plot_w, plot_h = right - left, bottom - top
    y = lambda v: bottom - plot_h * (v - lo) / span
    x = lambda i: left + plot_w * i / max(1, n_rows - 1)

    def fmt_axis_val(val):
        if abs(val) < 1e-9:
            val = 0.0
        num_str = ("%g" % round(val, 2)) if abs(val) < 10 and val % 1 != 0 else ("%d" % round(val))
        return ("%s $" % num_str) if unit == "usd" else num_str

    def fmt_badge_val(val):
        s = ("%+.2f" % val) if abs(val) < 100 else ("%+.0f" % val)
        return (s + " $") if unit == "usd" else s

    badge_specs = []
    if max_t > 0 and abs(max_t - t) > 1e-6:
        badge_specs.append((max_t, "#eef6f2", "#0c1015", "#2ec28b"))
    if min_t < 0 and abs(min_t - t) > 1e-6:
        badge_specs.append((min_t, "#fff1f1", "#b42324", "#f05a5b"))
    if t >= 0:
        badge_specs.append((t, "#d9f7ea", "#083b27", "#2ec28b"))
    else:
        badge_specs.append((t, "#fde2e2", "#7a1215", "#f05a5b"))
    badge_specs.sort(key=lambda item: item[0], reverse=True)

    placed_ys = []
    badges = []
    for val, bg_c, fg_c, border_c in badge_specs:
        by = max(top + 9, min(bottom - 9, y(val)))
        for py in placed_ys:
            if abs(by - py) < 19:
                by = min(bottom - 9, py + 19)
        placed_ys.append(by)
        lbl = fmt_badge_val(val)
        badges.append(
            "<rect x='%d' y='%.1f' width='64' height='16' rx='8' fill='%s' stroke='%s' stroke-width='1.5'/>"
            "<text x='%d' y='%.1f' text-anchor='middle' fill='%s' font-size='10' font-weight='700'>%s</text>"
            % (right + 4, by - 8.0, bg_c, border_c, right + 36, by + 3.5, fg_c, html.escape(lbl))
        )

    def overlaps_badge(yy):
        return any(abs(yy - py) < 16 for py in placed_ys)

    zero_y = y(0)
    ticks = []
    cur_t = lo
    while cur_t <= hi + nice_step * 0.01:
        ticks.append(cur_t)
        cur_t += nice_step

    grid = []
    for value in ticks:
        if abs(value) < 1e-9:
            continue
        yy = y(value)
        grid.append("<line x1='%d' x2='%d' y1='%.1f' y2='%.1f' stroke='var(--line-soft)'/>" % (left, right, yy, yy))
        if abs(yy - zero_y) >= 14 and not overlaps_badge(yy):
            grid.append(
                "<text x='%d' y='%.1f' text-anchor='start' fill='var(--mut)' font-size='10.5'>%s</text>"
                % (right + 8, yy + 3.5, fmt_axis_val(value))
            )

    zero_label = "0 $" if unit == "usd" else "0"
    zero_text = "" if overlaps_badge(zero_y) else (
        "<text x='%d' y='%.1f' text-anchor='start' fill='var(--mut)' font-size='10.5'>%s</text>"
        % (right + 8, zero_y + 3.5, zero_label)
    )
    zero_line = (
        "<line x1='%d' x2='%d' y1='%.1f' y2='%.1f' stroke='var(--mut)' stroke-width='1.1' stroke-dasharray='4 4' opacity='.7'/>"
        "%s"
        % (left, right, zero_y, zero_y, zero_text)
    )

    defs = (
        "<defs>"
        "<linearGradient id='profitAreaGrad' x1='0' y1='0' x2='0' y2='1'>"
        "<stop offset='0%' stop-color='var(--felt)' stop-opacity='0.26'/>"
        "<stop offset='100%' stop-color='var(--felt)' stop-opacity='0.0'/>"
        "</linearGradient>"
        "</defs>"
    )
    tot_pts = ["%.1f,%.1f" % (x(sample_idx[k]), y(tot_s[k])) for k in range(len(sample_idx))]
    area_poly = ""
    if tot_pts:
        area_pts = [f"{left:.1f},{zero_y:.1f}"] + tot_pts + [f"{right:.1f},{zero_y:.1f}"]
        area_poly = "<polygon fill='url(#profitAreaGrad)' points='%s'/>" % " ".join(area_pts)

    lines = []
    for values, col, _ in series:
        pts = ["%.1f,%.1f" % (x(sample_idx[k]), y(values[k])) for k in range(len(sample_idx))]
        w_str = "2.2" if col == "--felt" else "1.6"
        lines.append("<polyline fill='none' stroke='var(%s)' stroke-width='%s' points='%s'/>" % (col, w_str, " ".join(pts)))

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
        x_ticks.append("<text x='%.1f' y='208' text-anchor='middle' fill='var(--mut)' font-size='10'>%d</text>" % (x(idx), idx + 1))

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
        "<svg viewBox='0 0 800 226' role='img' aria-label='%s'>"
        "%s%s%s%s%s%s"
        "<text x='380' y='222' text-anchor='middle' fill='var(--mut)' font-size='11'>Количество раздач</text>"
        "</svg>"
        % (
            " (" + html.escape(stake) + ")" if stake else "",
            toggle,
            legend,
            ylabel,
            defs,
            "".join(grid),
            zero_line,
            area_poly,
            "".join(lines),
            "".join(badges) + "".join(x_ticks),
        )
    )
