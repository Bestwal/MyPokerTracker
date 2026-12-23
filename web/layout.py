import html
from urllib.parse import urlencode
from config import PERIODS
from database.db import get_profiles

CSS = """:root, [data-theme="light"] {
  --bg: #f4f7f5;
  --fg: #16211b;
  --mut: #5c6e64;
  --line: #d6e0da;
  --line-soft: #e6ede9;
  --felt: #1b6b45;
  --felt-hover: #145436;
  --felt-soft: rgba(27, 107, 69, 0.10);
  --neg: #c93b2b;
  --blue: #2364aa;
  --ev: #d99b08;
  --card: #ffffff;
  --card-alt: #f8fbf9;
  --shadow: 0 1px 3px rgba(16, 36, 26, 0.05), 0 1px 2px rgba(16, 36, 26, 0.03);
}

[data-theme="dark"] {
  --bg: #111614;
  --fg: #e6ece8;
  --mut: #8b9b92;
  --line: #27322d;
  --line-soft: #1e2723;
  --felt: #3ecf8e;
  --felt-hover: #34b87d;
  --felt-soft: rgba(62, 207, 142, 0.14);
  --neg: #f06a5d;
  --blue: #58a6ff;
  --ev: #f2c94c;
  --card: #18201d;
  --card-alt: #1d2622;
  --shadow: 0 2px 6px rgba(0, 0, 0, 0.25);
}

* { box-sizing: border-box; }

body {
  margin: 0;
  background: var(--bg);
  color: var(--fg);
  font: 14px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  font-variant-numeric: tabular-nums;
  -webkit-font-smoothing: antialiased;
}

main {
  max-width: 1200px;
  margin: 0 auto;
  padding: 20px 20px 64px;
}

/* Шапка */
.topbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 14px;
  margin-bottom: 16px;
  border-bottom: 1px solid var(--line);
}

.topbar-left {
  display: flex;
  align-items: center;
  gap: 20px;
  flex-wrap: wrap;
}

h1 {
  font-size: 20px;
  font-weight: 700;
  letter-spacing: -0.3px;
  margin: 0;
  display: flex;
  align-items: center;
  gap: 8px;
}

.brand-dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: var(--felt);
  display: inline-block;
}

nav {
  display: flex;
  gap: 8px;
  align-items: center;
}

nav a {
  display: inline-flex;
  align-items: center;
  height: 32px;
  padding: 0 14px;
  background: var(--card);
  color: var(--fg);
  border: 1px solid var(--line);
  border-radius: 6px;
  text-decoration: none;
  font-size: 13px;
  font-weight: 600;
  box-shadow: var(--shadow);
  transition: all 0.15s ease;
}

nav a:hover {
  border-color: var(--felt);
  background: var(--felt-soft);
}

nav a.active {
  background: var(--felt);
  color: #ffffff;
  border-color: var(--felt);
}

[data-theme="dark"] nav a.active {
  color: #0e1713;
}

button.theme-btn,
[data-theme="dark"] button.theme-btn {
  background: var(--card);
  color: var(--fg);
  border: 1px solid var(--line);
  border-radius: 6px;
  height: 32px;
  padding: 0 12px;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  box-shadow: var(--shadow);
}

button.theme-btn:hover,
[data-theme="dark"] button.theme-btn:hover {
  border-color: var(--felt);
  background: var(--felt-soft);
}

h2 {
  font-size: 15px;
  font-weight: 700;
  margin: 24px 0 10px;
  letter-spacing: -0.1px;
}

a { color: var(--felt); }
.mut { color: var(--mut); }
.neg { color: var(--neg); font-weight: 600; }
.pos { color: var(--felt); font-weight: 600; }
.blue { color: var(--blue); font-weight: 600; }

/* Панель фильтров */
.toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin: 0 0 12px;
  padding: 12px 14px;
  background: var(--card);
  border: 1px solid var(--line);
  border-radius: 8px;
  box-shadow: var(--shadow);
}

.profile-group {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  margin: 0;
}

.profile-group label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  color: var(--mut);
  font-weight: 500;
}

.period-switch {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  font-size: 13px;
}

.period-switch > span {
  color: var(--mut);
  font-weight: 500;
  margin-right: 2px;
}

.period-switch a {
  display: inline-flex;
  align-items: center;
  height: 32px;
  padding: 0 11px;
  border: 1px solid var(--line);
  border-radius: 6px;
  text-decoration: none;
  font-size: 13px;
  font-weight: 500;
  color: var(--fg);
  background: var(--card-alt);
  transition: all 0.15s ease;
}

.period-switch a:hover {
  border-color: var(--felt);
}

.period-switch a.selected {
  background: var(--felt);
  color: #ffffff;
  border-color: var(--felt);
  font-weight: 600;
}

[data-theme="dark"] .period-switch a.selected {
  color: #0e1713;
}

.date-range {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin: 0;
  padding-left: 6px;
}

/* Форма импорта */
.import-bar {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  align-items: center;
  margin: 0 0 16px;
  padding: 10px 14px;
  background: var(--card);
  border: 1px solid var(--line);
  border-radius: 8px;
  box-shadow: var(--shadow);
}

form {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  align-items: center;
  margin: 10px 0;
}

input, select, button {
  font: inherit;
  height: 32px;
  padding: 0 10px;
  border: 1px solid var(--line);
  background: var(--card-alt);
  color: var(--fg);
  border-radius: 6px;
  font-size: 13px;
}

input:focus, select:focus {
  outline: none;
  border-color: var(--felt);
}

input[type=date] {
  padding: 0 8px;
}

input[type=text] {
  flex: 1;
  min-width: 220px;
}

button {
  background: var(--felt);
  color: #ffffff;
  border-color: var(--felt);
  cursor: pointer;
  font-weight: 600;
  padding: 0 14px;
  transition: background 0.15s ease;
}

[data-theme="dark"] button {
  color: #0e1713;
}

button:hover {
  background: var(--felt-hover);
  border-color: var(--felt-hover);
}

button.sec {
  background: var(--card);
  color: var(--fg);
  border-color: var(--line);
}

button.sec:hover {
  border-color: var(--felt);
  background: var(--felt-soft);
}

/* Таблицы */
.wrap {
  overflow-x: auto;
  background: var(--card);
  border: 1px solid var(--line);
  border-radius: 8px;
  box-shadow: var(--shadow);
}

table {
  border-collapse: collapse;
  width: 100%;
  background: var(--card);
  font-size: 13px;
}

th, td {
  padding: 8px 10px;
  text-align: right;
  border-bottom: 1px solid var(--line-soft);
  white-space: nowrap;
}

th:first-child, td:first-child {
  text-align: left;
  padding-left: 14px;
}

th:last-child, td:last-child {
  padding-right: 14px;
}

th {
  font-weight: 600;
  color: var(--mut);
  font-size: 11.5px;
  text-transform: uppercase;
  letter-spacing: 0.3px;
  background: var(--card-alt);
  border-bottom: 1px solid var(--line);
  white-space: normal;
  vertical-align: bottom;
}

tbody tr:hover td {
  background: var(--felt-soft);
}

tr.total-row td {
  font-weight: 700;
  border-top: 2px solid var(--line);
  border-bottom: none;
  background: var(--card-alt);
}

tr.active-stake td {
  background: var(--felt-soft);
}

tr.active-stake td:first-child a {
  font-weight: 700;
  text-decoration: underline;
}

/* Спойлер статистики по позициям */
details {
  margin-top: 16px;
}

details > summary {
  cursor: pointer;
  font-weight: 700;
  font-size: 14px;
  color: var(--fg);
  padding: 8px 12px;
  background: var(--card);
  border: 1px solid var(--line);
  border-radius: 8px;
  box-shadow: var(--shadow);
  user-select: none;
  list-style-position: inside;
}

details[open] > summary {
  border-bottom-left-radius: 0;
  border-bottom-right-radius: 0;
  border-bottom: none;
}

details[open] > .wrap {
  border-top-left-radius: 0;
  border-top-right-radius: 0;
}

/* Кнопки матрицы и графика */
.matrix-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin: 16px 0 10px;
}

.chart-switch {
  margin: 6px 0;
  font-size: 13px;
  color: var(--mut);
}

.chart-switch a, .btn-link {
  display: inline-flex;
  align-items: center;
  height: 30px;
  padding: 0 12px;
  border: 1px solid var(--line);
  border-radius: 6px;
  text-decoration: none;
  background: var(--card);
  color: var(--fg);
  font-size: 13px;
  font-weight: 500;
  box-shadow: var(--shadow);
}

.chart-switch a:hover, .btn-link:hover {
  border-color: var(--felt);
}

.chart-switch a.selected, .btn-link.selected {
  background: var(--felt);
  color: #ffffff;
  border-color: var(--felt);
  font-weight: 600;
}

[data-theme="dark"] .chart-switch a.selected,
[data-theme="dark"] .btn-link.selected {
  color: #0e1713;
}

.chart-legend {
  font-size: 13px;
  margin: 8px 0;
}

svg {
  width: 100%;
  height: auto;
  background: var(--card);
  border: 1px solid var(--line);
  border-radius: 8px;
  box-shadow: var(--shadow);
  display: block;
}

/* Блок Итоги */
.summary {
  margin-top: 22px;
}

.summary-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}

.summary-grid > div {
  background: var(--card);
  border: 1px solid var(--line);
  border-top: 3px solid var(--felt);
  padding: 14px 16px;
  border-radius: 8px;
  min-width: 0;
  box-shadow: var(--shadow);
}

.summary-grid > div:nth-child(3) {
  border-top-color: var(--blue);
}

.summary-grid > div:nth-child(4) {
  border-top-color: var(--neg);
}

.summary-grid span {
  display: block;
  color: var(--mut);
  font-size: 12.5px;
  font-weight: 500;
}

.summary-grid strong {
  display: block;
  font-size: 20px;
  font-weight: 700;
  margin-top: 6px;
  letter-spacing: -0.3px;
}

@media (max-width: 720px) {
  .summary-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}

/* Остальные компоненты (сессии, матрица, пикер карт) */
.sessions-scroll { max-height: 360px; overflow: auto; border: 1px solid var(--line); border-radius: 8px; background: var(--card); box-shadow: var(--shadow); }
.sessions-scroll table { border: 0; }
.sessions-scroll thead th { position: sticky; top: 0; background: var(--card-alt); z-index: 2; box-shadow: 0 1px 0 var(--line); }
.sessions-scroll tfoot tr.total-row td { position: sticky; bottom: 0; background: var(--card-alt); z-index: 3; font-weight: 700; box-shadow: 0 -2px 0 var(--line); }
th a.sort-link { color: var(--mut); text-decoration: none; display: inline-flex; align-items: center; gap: 3px; }
th a.sort-link:hover, th a.sort-link.active { color: var(--felt); font-weight: 700; }
tr.hand-row { cursor: pointer; }
pre { background: var(--card); border: 1px solid var(--line); border-radius: 8px; padding: 12px; overflow-x: auto; font-size: 13px; }
.msg { background: var(--card); border: 1px solid var(--line); border-left: 4px solid var(--felt); border-radius: 6px; padding: 10px 14px; margin: 12px 0; box-shadow: var(--shadow); }

.matrix-grid { display: grid; grid-template-columns: repeat(13, minmax(56px, 1fr)); gap: 3px; background: #111; padding: 6px; border-radius: 8px; overflow-x: auto; }
.m-cell { display: flex; flex-direction: column; align-items: center; justify-content: center; padding: 5px 2px; border-radius: 4px; text-decoration: none; color: #f5f5f5; min-height: 46px; border: 1px solid rgba(255,255,255,.08); }
.m-cell.pair { border: 1.5px solid rgba(255,255,255,.78); }
.m-cell:hover { outline: 2px solid #fff; z-index: 2; }
.m-combo { font-weight: 700; font-size: 12px; line-height: 1.15; }
.m-val { font-size: 11px; line-height: 1.15; margin-top: 2px; opacity: .95; }
.m-cnt { font-size: 9px; opacity: .7; }

.c-badge { display: inline-flex; align-items: center; justify-content: center; min-width: 26px; padding: 1px 5px; margin-right: 3px; border-radius: 4px; font-weight: 700; font-size: 12px; border: 1px solid rgba(127,127,127,.28); letter-spacing: -.2px; }
.c-s { color: #1d2420; background: rgba(100,110,105,.12); border-color: rgba(100,110,105,.35); }
.c-h { color: #c92a2a; background: rgba(201,42,42,.10); border-color: rgba(201,42,42,.35); }
.c-d { color: #1971c2; background: rgba(25,113,194,.10); border-color: rgba(25,113,194,.35); }
.c-c { color: #2b8a3e; background: rgba(43,138,62,.10); border-color: rgba(43,138,62,.35); }
[data-theme="dark"] .c-s { color: #e9ecef; background: rgba(255,255,255,.08); border-color: rgba(255,255,255,.24); }
[data-theme="dark"] .c-h { color: #ff8787; background: rgba(255,107,107,.14); border-color: rgba(255,107,107,.35); }
[data-theme="dark"] .c-d { color: #74c0fc; background: rgba(77,171,247,.14); border-color: rgba(77,171,247,.35); }
[data-theme="dark"] .c-c { color: #69db7c; background: rgba(81,207,102,.14); border-color: rgba(81,207,102,.35); }
.c-sep { margin: 0 4px; color: var(--mut); font-weight: 600; }

.rp-wrap { position: relative; display: inline-block; }
button.rp-btn,
[data-theme="dark"] button.rp-btn {
  background: var(--card);
  color: var(--fg);
  border: 1px solid var(--line);
  font-weight: 500;
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
button.rp-btn:hover,
[data-theme="dark"] button.rp-btn:hover {
  border-color: var(--felt);
  background: var(--felt-soft);
}
button.rp-btn.has-val,
[data-theme="dark"] button.rp-btn.has-val {
  border-color: var(--felt);
  background: var(--felt-soft);
  color: var(--fg);
  font-weight: 600;
}
.rp-pop { display: none; position: absolute; top: calc(100% + 6px); left: 0; z-index: 50; background: var(--card); border: 1px solid var(--line); border-radius: 8px; padding: 10px; box-shadow: 0 12px 32px rgba(0,0,0,.28); width: 430px; max-width: 94vw; }
.rp-pop.open { display: block; }
.rp-presets { display: flex; flex-wrap: wrap; gap: 4px; margin-bottom: 8px; }
.rp-presets button,
[data-theme="dark"] .rp-presets button {
  padding: 0 8px;
  height: 26px;
  font-size: 11px;
  background: var(--bg);
  color: var(--fg);
  border: 1px solid var(--line);
  font-weight: 500;
}
.rp-presets button:hover,
[data-theme="dark"] .rp-presets button:hover {
  border-color: var(--felt);
}
.rp-grid { display: grid; grid-template-columns: repeat(13, 1fr); gap: 2px; user-select: none; }
.rp-cell { text-align: center; font-size: 11px; font-weight: 600; padding: 5px 0; border-radius: 3px; cursor: pointer; background: var(--bg); color: var(--fg); border: 1px solid transparent; }
.rp-cell.pair { border-color: rgba(127,127,127,.4); }
.rp-cell:hover { border-color: var(--fg); }
.rp-cell.sel-hero { background: #2b8a3e; color: #fff; border-color: #2b8a3e; }
.rp-cell.sel-opp { background: #c92a2a; color: #fff; border-color: #c92a2a; }
.rp-foot { display: flex; justify-content: space-between; align-items: center; margin-top: 8px; font-size: 12px; }
"""

SUIT_MAP = {"s": ("♠", "c-s"), "h": ("♥", "c-h"), "d": ("♦", "c-d"), "c": ("♣", "c-c")}

THEME_SCRIPT = """<script>
(function() {
  const saved = localStorage.getItem('mpt-theme') || 'light';
  document.documentElement.setAttribute('data-theme', saved);
})();
function toggleTheme() {
  const cur = document.documentElement.getAttribute('data-theme') || 'light';
  const next = cur === 'light' ? 'dark' : 'light';
  document.documentElement.setAttribute('data-theme', next);
  localStorage.setItem('mpt-theme', next);
  updateThemeBtn();
}
function updateThemeBtn() {
  const btn = document.getElementById('theme-toggle');
  if (!btn) return;
  const cur = document.documentElement.getAttribute('data-theme') || 'light';
  btn.textContent = cur === 'light' ? '🌙 Тёмная тема' : '☀️ Светлая тема';
}
document.addEventListener('DOMContentLoaded', updateThemeBtn);
</script>"""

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

def render_page(body, room="", hero="", active_tab=""):
    stat_href = build_url("/", room=room, hero=hero)
    sess_href = build_url("/sessions", room=room, hero=hero)
    hands_href = build_url("/hands", room=room, hero=hero)
    return (
        "<!doctype html><html data-theme='light'><head><meta charset=utf-8>"
        "<meta name=viewport content='width=device-width,initial-scale=1'>"
        "<title>MyPokerTracker</title><style>%s</style>%s</head><body><main>"
        "<header class='topbar'>"
        "<div class='topbar-left'>"
        "<h1><span class='brand-dot'></span>MyPokerTracker</h1>"
        "<nav>"
        "<a class='%s' href='%s'>Статистика</a>"
        "<a class='%s' href='%s'>Сессии</a>"
        "<a class='%s' href='%s'>Раздачи</a>"
        "</nav>"
        "</div>"
        "<button type='button' id='theme-toggle' class='theme-btn' onclick='toggleTheme()'>🌙 Тёмная тема</button>"
        "</header>"
        "%s</main></body></html>"
        % (
            CSS,
            THEME_SCRIPT,
            "active" if active_tab == "stats" else "",
            html.escape(stat_href, quote=True),
            "active" if active_tab == "sessions" else "",
            html.escape(sess_href, quote=True),
            "active" if active_tab == "hands" else "",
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
        "<form method='get' action='%s' class='profile-group'>"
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
        "<span class='mut'>По дням:</span>"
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
