import html
from urllib.parse import urlencode
from config import PERIODS
from database.db import get_profiles
from web.styles import CSS, THEME_SCRIPT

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

def render_page(body, room="", hero="", active_tab="", period="", date_from="", date_to=""):
    nav_params = {
        "room": room,
        "hero": hero,
        "period": period,
        "date_from": date_from,
        "date_to": date_to,
    }
    stat_href = build_url("/", **nav_params)
    sess_href = build_url("/sessions", **nav_params)
    hands_href = build_url("/hands", **nav_params)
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

def top_controls(
    conn, period, room, hero, target="/", unit="$", stake="", matrix="",
    date_from="", date_to="", extra_hidden=None, rooms=None, heroes=None
):
    if rooms is None or heroes is None:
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
        "matrix": matrix,
        "date_from": date_from,
        "date_to": date_to,
    }
    if extra_hidden:
        for k, v in extra_hidden.items():
            if k not in ("room", "hero", "stake"):
                hidden_dict[k] = v

    hidden_inputs = "".join(
        "<input type='hidden' name='%s' value='%s'>" % (html.escape(k, quote=True), html.escape(str(v), quote=True))
        for k, v in hidden_dict.items()
        if v not in ("", None)
    )

    profile_form = (
        "<form method='get' action='%s' class='profile-group'>"
        "%s"
        "<label>Рум: <select name='room' onchange=\"this.form.hero.value='ALL';this.form.submit()\">%s</select></label>"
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
