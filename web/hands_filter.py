from config import ORDER, RANKS
from web.pickers import ALL_COMBOS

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


def parse_range_str(range_str):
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


def parse_positions_str(pos_str):
    if not pos_str:
        return []
    valid = set(ORDER)
    res = []
    for tok in pos_str.split(","):
        t = tok.strip()
        if t in valid and t not in res:
            res.append(t)
    return [p for p in ORDER if p in res]