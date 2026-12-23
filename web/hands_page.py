from contextlib import closing
import html
from urllib.parse import parse_qs
from config import HAND_RANKS, ORDER, PERIODS, RANKS
from core.poker_math import is_rush_hand, normalize_combo, stake_label
from database.db import connect_db, get_hand_by_id, get_profiles, query_rows
from replay.replayer import render_replayer_html
from web.layout import build_url, cls, render_cards_badges, render_page, top_controls

ALL_COMBOS = set()
for _i, _r1 in enumerate(HAND_RANKS):
    for _j, _r2 in enumerate(HAND_RANKS):
        if _i == _j:
            ALL_COMBOS.add(_r1 + _r2)
        elif _i < _j:
            ALL_COMBOS.add(_r1 + _r2 + "s")
        else:
            ALL_COMBOS.add(_r2 + _r1 + "o")

def _parse_range_str(range_str):
    if not range_str:
        return set()
    res = set()
    for tok in range_str.replace(" ", "").split(","):
        if not tok:
            continue
        if len(tok) == 2 and tok[0] in RANKS and tok[1] in RANKS:
            if tok[0] == tok[1]:
                res.add(tok)
            else:
                res.add(tok + "s")
                res.add(tok + "o")
        elif tok in ALL_COMBOS:
            res.add(tok)
    return res

def _legacy_to_range(c1, c2, suit):
    if not c1 and not c2 and not suit:
        return set()
    res = set()
    for combo in ALL_COMBOS:
        r1, r2 = combo[0], combo[1]
        st = combo[2] if len(combo) == 3 else ""
        if suit == "s" and st != "s":
            continue
        if suit == "o" and st != "o":
            continue
        if c1 and c2:
            if (r1 == c1 and r2 == c2) or (r1 == c2 and r2 == c1):
                res.add(combo)
        elif c1 or c2:
            t = c1 or c2
            if r1 == t or r2 == t:
                res.add(combo)
        else:
            res.add(combo)
    return res

def _range_picker_widget(prefix, label, selected_set, sel_class):
    sel_list = sorted(selected_set)
    val_str = ",".join(sel_list)
    if not sel_list:
        btn_text = "%s: Все ▾" % label
    elif len(sel_list) <= 3:
        btn_text = "%s: %s ▾" % (label, ", ".join(sel_list))
    else:
        btn_text = "%s: %s... (%d) ▾" % (label, ", ".join(sel_list[:2]), len(sel_list))

    cells = []
    for i, r1 in enumerate(HAND_RANKS):
        for j, r2 in enumerate(HAND_RANKS):
            if i == j:
                combo, p_cls = r1 + r2, " pair"
            elif i < j:
                combo, p_cls = r1 + r2 + "s", ""
            else:
                combo, p_cls = r2 + r1 + "o", ""
            s_cls = (" " + sel_class) if combo in selected_set else ""
            cells.append(
                "<div class='rp-cell%s%s' data-c='%s' onclick=\"rpToggle('%s','%s','%s')\">%s</div>"
                % (p_cls, s_cls, combo, prefix, combo, sel_class, combo)
            )

    btn_cls = "rp-btn has-val" if sel_list else "rp-btn"
    return (
        "<div class='rp-wrap' id='rp-wrap-%s'>"
        "<input type='hidden' name='%s' id='rp-inp-%s' value='%s'>"
        "<button type='button' class='%s' id='rp-btn-%s' onclick=\"rpOpen('%s',event)\">%s</button>"
        "<div class='rp-pop' id='rp-pop-%s' onclick='event.stopPropagation()'>"
        "<div class='rp-presets'>"
        "<button type='button' onclick=\"rpPreset('%s','qq+','%s')\">QQ+</button>"
        "<button type='button' onclick=\"rpPreset('%s','tt+','%s')\">TT+</button>"
        "<button type='button' onclick=\"rpPreset('%s','pairs','%s')\">Все пары</button>"
        "<button type='button' onclick=\"rpPreset('%s','bway','%s')\">Broadway</button>"
        "<button type='button' onclick=\"rpPreset('%s','sc','%s')\">Suited Conn.</button>"
        "<button type='button' onclick=\"rpPreset('%s','clear','%s')\">Очистить</button>"
        "</div>"
        "<div class='rp-grid'>%s</div>"
        "<div class='rp-foot'>"
        "<span class='mut' id='rp-cnt-%s'>Выбрано: %d</span>"
        "<button type='submit'>Применить</button>"
        "</div>"
        "</div>"
        "</div>"
        % (
            prefix,
            prefix, prefix, html.escape(val_str, quote=True),
            btn_cls, prefix, prefix, html.escape(btn_text),
            prefix,
            prefix, sel_class,
            prefix, sel_class,
            prefix, sel_class,
            prefix, sel_class,
            prefix, sel_class,
            prefix, sel_class,
            "".join(cells),
            prefix, len(sel_list),
        )
    )

RANGE_PICKER_JS = """<script>
function rpOpen(id, e){
  e.stopPropagation();
  document.querySelectorAll('.rp-pop').forEach(p => { if(p.id !== 'rp-pop-'+id) p.classList.remove('open'); });
  document.getElementById('rp-pop-'+id).classList.toggle('open');
}
document.addEventListener('click', () => {
  document.querySelectorAll('.rp-pop').forEach(p => p.classList.remove('open'));
});
function rpSync(id){
  const pop = document.getElementById('rp-pop-'+id);
  const sel = Array.from(pop.querySelectorAll('.rp-cell.sel-hero, .rp-cell.sel-opp')).map(el => el.dataset.c);
  document.getElementById('rp-inp-'+id).value = sel.join(',');
  document.getElementById('rp-cnt-'+id).textContent = 'Выбрано: ' + sel.length;
  const btn = document.getElementById('rp-btn-'+id);
  const title = id === 'hr' ? 'Карты Hero' : 'Карты Опп';
  if(sel.length === 0){ btn.textContent = title + ': Все ▾'; btn.classList.remove('has-val'); }
  else if(sel.length <= 3){ btn.textContent = title + ': ' + sel.join(', ') + ' ▾'; btn.classList.add('has-val'); }
  else { btn.textContent = title + ': ' + sel.slice(0,2).join(', ') + '... (' + sel.length + ') ▾'; btn.classList.add('has-val'); }
}
function rpToggle(id, combo, cls){
  const el = document.querySelector('#rp-pop-'+id+' .rp-cell[data-c="'+combo+'"]');
  if(el){ el.classList.toggle(cls); rpSync(id); }
}
function rpPreset(id, type, cls){
  const cells = document.querySelectorAll('#rp-pop-'+id+' .rp-cell');
  if (type === 'clear') {
    cells.forEach(el => el.classList.remove(cls));
    rpSync(id);
    return;
  }

  const sets = {
    'qq+': ['AA','KK','QQ'],
    'tt+': ['AA','KK','QQ','JJ','TT'],
    'pairs': ['AA','KK','QQ','JJ','TT','99','88','77','66','55','44','33','22'],
    'bway': ['AA','KK','QQ','JJ','TT','AKs','AQs','AJs','ATs','KQs','KJs','KTs','QJs','QTs','JTs','AKo','AQo','AJo','ATo','KQo','KJo','KTo','QJo','QTo','JTo'],
    'sc': ['JTs','T9s','98s','87s','76s','65s','54s']
  };
  const target = new Set(sets[type] || []);

  const allSelected = target.size > 0 && Array.from(target).every(combo => {
    const cell = document.querySelector('#rp-pop-'+id+' .rp-cell[data-c="'+combo+'"]');
    return cell && cell.classList.contains(cls);
  });

  cells.forEach(el => {
    if (target.has(el.dataset.c)) {
      el.classList.toggle(cls, !allSelected);
    }
  });

  rpSync(id);
}
</script>"""

def hands_view(q, current_id=None):
    page_size = 100
    try:
        page = max(1, int(q.get("page", ["1"])[0]))
    except ValueError:
        page = 1
    pos = q.get("pos", [""])[0]
    res = q.get("res", [""])[0]
    stake = q.get("stake", [""])[0].strip()
    date_from = q.get("date_from", [""])[0].strip()
    date_to = q.get("date_to", [""])[0].strip()
    ts_from = q.get("ts_from", [""])[0].strip()
    ts_to = q.get("ts_to", [""])[0].strip()
    period = q.get("period", ["24h"])[0]
    if period not in dict(PERIODS) and period != "custom":
        period = "24h"

    hr_raw = q.get("hr", [""])[0].strip()
    or_raw = q.get("or", [""])[0].strip()
    hero_range = _parse_range_str(hr_raw)
    opp_range = _parse_range_str(or_raw)

    if not hero_range:
        c1 = q.get("c1", [""])[0].strip().upper()
        c2 = q.get("c2", [""])[0].strip().upper()
        suit = q.get("suit", [""])[0].strip().lower()
        hero_range = _legacy_to_range(c1, c2, suit)

    hr_param = ",".join(sorted(hero_range))
    or_param = ",".join(sorted(opp_range))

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
        rows = query_rows(
            conn, period=period, room=room, hero=hero, desc=sort_dir == "desc",
            date_from=date_from, date_to=date_to, ts_from=ts_from, ts_to=ts_to, sort_by=sort_by
        )
        extra_h = {"pos": pos, "res": res, "hr": hr_param, "or": or_param, "sort": sort_by, "dir": sort_dir}
        controls = top_controls(
            conn, period, room, hero, "/hands", "$", stake,
            date_from=date_from, date_to=date_to, extra_hidden=extra_h
        )

    stake_pairs = {(r["bb"] or 0.0, r["sb"] or 0.0, is_rush_hand(r["tbl"], r["id"])) for r in rows if r["bb"]}
    available_stakes = [
        stake_label(sb_v, bb_v, "RushAndCash" if rush else "")
        for bb_v, sb_v, rush in sorted(stake_pairs, key=lambda x: (x[0], x[1], x[2]), reverse=True)
    ]
    if stake and stake not in available_stakes:
        available_stakes.append(stake)

    if stake:
        rows = [r for r in rows if stake_label(r["sb"] or 0.0, r["bb"] or 0.0, r["tbl"], r["id"]) == stake]
    if hero_range:
        rows = [r for r in rows if normalize_combo(r["cards"]) in hero_range]
    if opp_range:
        rows = [
            r for r in rows
            if r["opp_cards"] and any(normalize_combo(h.strip()) in opp_range for h in r["opp_cards"].split("|"))
        ]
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

    list_params = dict(
        room=room, hero=hero, period=period, date_from=date_from, date_to=date_to,
        ts_from=ts_from, ts_to=ts_to, pos=pos, res=res, hr=hr_param, **{"or": or_param},
        stake=stake, sort=sort_by, dir=sort_dir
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
    hero_picker = _range_picker_widget("hr", "Карты Hero", hero_range, "sel-hero")
    opp_picker = _range_picker_widget("or", "Карты Опп", opp_range, "sel-opp")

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
        "<select name=pos>%s</select>"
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
            ts_from=ts_from, ts_to=ts_to, pos=pos, res=res, hr=hr_param, **{"or": or_param},
            stake=stake, sort=col_key, dir=next_dir
        )
        cls_s = "sort-link active" if is_act else "sort-link"
        return "<th><a class='%s' href='%s'>%s%s</a></th>" % (
            cls_s, html.escape(href, quote=True), html.escape(title), arrow
        )

    thead = (
        "<tr>%s<th>Лимит</th><th>Позиция</th><th>Карты</th><th>Карты опп.</th>%s%s%s</tr>"
        % (
            sort_th("ts", "Время"),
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
    summary_badge = (
        " · Профит: <span class='%s'>$%+.2f</span>" % (cls(total_net), total_net)
        if rows else ""
    )
    return render_page(
        "<h2>Раздачи (%d%s)</h2>%s<div class=wrap><table>%s%s</table></div>%s%s"
        % (len(rows), summary_badge, form, thead, trs, pager, RANGE_PICKER_JS),
        room=room,
        hero=hero,
        active_tab="hands",
    )

def _nav_link(url, label):
    return "<a class='btn-link' href='%s'>%s</a>" % (html.escape(url, quote=True), label)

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
    )
