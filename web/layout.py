import html
from urllib.parse import urlencode
from config import PERIODS
from database.db import get_profiles

CSS = """:root{--bg:#f3f2ee;--fg:#1d2420;--mut:#68716b;--line:#d5d7d0;--felt:#1f5c3f;--neg:#a8372c;--blue:#2a63b5;--ev:#e0ad18;--card:#fff}
@media(prefers-color-scheme:dark){:root{--bg:#141a17;--fg:#e4e8e3;--mut:#8f9a93;--line:#2c3631;--felt:#5fbf8c;--neg:#e0766a;--blue:#6aa5f0;--ev:#f2c94c;--card:#1b231f}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,Segoe UI,sans-serif}
main{max-width:1160px;margin:0 auto;padding:20px 16px 60px}h1{font-size:22px;margin:0 0 4px}h2{font-size:16px;margin:26px 0 8px}
a{color:var(--felt)}nav{display:flex;flex-wrap:wrap;gap:14px;align-items:center;margin-bottom:8px}
.mut{color:var(--mut)}.neg{color:var(--neg)}.pos{color:var(--felt)}.blue{color:var(--blue)}
table{border-collapse:collapse;width:100%;background:var(--card);border:1px solid var(--line);font-size:13px}
th,td{padding:7px 8px;text-align:right;border-bottom:1px solid var(--line);white-space:nowrap}th:first-child,td:first-child{text-align:left}
th{font-weight:600;color:var(--mut);font-size:12px;white-space:normal}.wrap{overflow-x:auto}
.sessions-scroll{max-height:336px;overflow:auto;border:1px solid var(--line);background:var(--card)}
.sessions-scroll table{border:0}
.sessions-scroll thead th{position:sticky;top:0;background:var(--card);z-index:2;box-shadow:0 1px 0 var(--line)}
.sessions-scroll tfoot tr.total-row td{position:sticky;bottom:0;background:var(--card);z-index:3;font-weight:700;box-shadow:0 -2px 0 var(--line)}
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
.m-cnt{font-size:9px;opacity:.7}
.c-badge{display:inline-flex;align-items:center;justify-content:center;min-width:26px;padding:1px 5px;margin-right:3px;border-radius:4px;font-weight:700;font-size:12px;border:1px solid rgba(127,127,127,.28);letter-spacing:-.2px}
.c-s{color:#1d2420;background:rgba(100,110,105,.12);border-color:rgba(100,110,105,.35)}
.c-h{color:#c92a2a;background:rgba(201,42,42,.10);border-color:rgba(201,42,42,.35)}
.c-d{color:#1971c2;background:rgba(25,113,194,.10);border-color:rgba(25,113,194,.35)}
.c-c{color:#2b8a3e;background:rgba(43,138,62,.10);border-color:rgba(43,138,62,.35)}
@media(prefers-color-scheme:dark){
  .c-s{color:#e9ecef;background:rgba(255,255,255,.08);border-color:rgba(255,255,255,.24)}
  .c-h{color:#ff8787;background:rgba(255,107,107,.14);border-color:rgba(255,107,107,.35)}
  .c-d{color:#74c0fc;background:rgba(77,171,247,.14);border-color:rgba(77,171,247,.35)}
  .c-c{color:#69db7c;background:rgba(81,207,102,.14);border-color:rgba(81,207,102,.35)}
}
.c-sep{margin:0 4px;color:var(--mut);font-weight:600}
.rp-wrap{position:relative;display:inline-block}
.rp-btn{background:var(--card);color:var(--fg);border:1px solid var(--line);font-weight:500;display:inline-flex;align-items:center;gap:6px}
.rp-btn.has-val{border-color:var(--felt);background:rgba(31,92,63,.12);font-weight:600}
.rp-pop{display:none;position:absolute;top:calc(100% + 6px);left:0;z-index:50;background:var(--card);border:1px solid var(--line);border-radius:8px;padding:10px;box-shadow:0 12px 32px rgba(0,0,0,.28);width:430px;max-width:94vw}
.rp-pop.open{display:block}
.rp-presets{display:flex;flex-wrap:wrap;gap:4px;margin-bottom:8px}
.rp-presets button{padding:3px 7px;font-size:11px;background:var(--bg);color:var(--fg);border:1px solid var(--line);font-weight:500}
.rp-presets button:hover{border-color:var(--felt)}
.rp-grid{display:grid;grid-template-columns:repeat(13,1fr);gap:2px;user-select:none}
.rp-cell{text-align:center;font-size:11px;font-weight:600;padding:5px 0;border-radius:3px;cursor:pointer;background:var(--bg);color:var(--fg);border:1px solid transparent}
.rp-cell.pair{border-color:rgba(127,127,127,.4)}
.rp-cell:hover{border-color:var(--fg)}
.rp-cell.sel-hero{background:#2b8a3e;color:#fff;border-color:#2b8a3e}
.rp-cell.sel-opp{background:#c92a2a;color:#fff;border-color:#c92a2a}
.rp-foot{display:flex;justify-content:space-between;align-items:center;margin-top:8px;font-size:12px}"""

SUIT_MAP = {"s": ("♠", "c-s"), "h": ("♥", "c-h"), "d": ("♦", "c-d"), "c": ("♣", "c-c")}

def build_url(path, **params):
    clean = {k: v for k, v in params.items() if v not in ("", None)}
    return path + ("?" + urlencode(clean) if clean else "")

def cls(x):
    return "neg" if x < 0 else "pos"

def fmt_cards(c):
    return c.replace("s", "♠").replace("h", "♥").replace("d", "♦").replace("c", "♣")

def render_cards_badges(cards_str):
    if not cards_str:
        return "<span class='mut'>—</span>"
    groups = []
    for part in cards_str.split("|"):
        badges = []
        for token in part.strip().split():
            if len(token) == 2 and token[1].lower() in SUIT_MAP:
                rank = html.escape(token[0].upper())
                sym, s_cls = SUIT_MAP[token[1].lower()]
                badges.append("<span class='c-badge %s'>%s%s</span>" % (s_cls, rank, sym))
            else:
                badges.append(html.escape(fmt_cards(token)))
        groups.append("".join(badges))
    return "<span class='c-sep'>|</span>".join(groups)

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
