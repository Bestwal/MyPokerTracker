from core.poker_math import is_rush_hand, normalize_combo, stake_label

ACTION_OPTIONS = [
    ("", "Любое действие"),
    ("pfr", "Опен-рейз / PFR"),
    ("call_open", "Колл опен-рейза"),
    ("3bet", "3-бет (3-Bet)"),
    ("call_3bet", "Колл 3-бета"),
    ("fold_3bet", "Фолд на 3-бет"),
    ("4bet", "4-бет (4-Bet)"),
]

RESULT_OPTIONS = [
    ("", "Любой результат"),
    ("won", "Выигрыш"),
    ("lost", "Проигрыш"),
    ("big", "Крупные (от 20 bb)"),
    ("sd", "С шоудауном"),
    ("ev", "Только All-in EV"),
]

def get_available_stakes(rows, current_stake=""):
    stake_pairs = {(r["bb"] or 0.0, r["sb"] or 0.0, is_rush_hand(r["tbl"], r["id"])) for r in rows if r["bb"]}
    stakes = [
        stake_label(sb_v, bb_v, "RushAndCash" if rush else "")
        for bb_v, sb_v, rush in sorted(stake_pairs, key=lambda x: (x[0], x[1], x[2]), reverse=True)
    ]
    if current_stake and current_stake not in stakes:
        stakes.append(current_stake)
    return stakes

def filter_hands(rows, stake="", hero_range=None, opp_range=None, positions=None, act="", res=""):
    if stake:
        rows = [r for r in rows if stake_label(r["sb"] or 0.0, r["bb"] or 0.0, r["tbl"], r["id"]) == stake]
    if hero_range:
        rows = [r for r in rows if normalize_combo(r["cards"]) in hero_range]
    if opp_range:
        rows = [
            r for r in rows
            if r["opp_cards"] and any(normalize_combo(h.strip()) in opp_range for h in r["opp_cards"].split("|"))
        ]
    if positions:
        pos_set = set(positions)
        rows = [r for r in rows if r["pos"] in pos_set]

    if act == "pfr":
        rows = [r for r in rows if r["pfr"]]
    elif act == "call_open":
        rows = [r for r in rows if r["vpip"] and not r["pfr"] and not r["tb"]]
    elif act == "3bet":
        rows = [r for r in rows if r["tb"]]
    elif act == "call_3bet":
        rows = [r for r in rows if r["pfr"] and r["f3o"] and not r["f3"] and not r["tb"]]
    elif act == "fold_3bet":
        rows = [r for r in rows if r["f3"]]
    elif act == "4bet":
        rows = [r for r in rows if r["pfr"] and r["tb"] and r["f3o"]]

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

    return rows
