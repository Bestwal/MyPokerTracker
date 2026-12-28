import re
from core.allin_ev import ALLIN_RE, equity_vs_opponents
from core.poker_math import money, positions, stake_label

SEAT_RE = re.compile(r"^Seat (\d+): (.+?) \(\$([\d.,]+)(?: in chips)?\)")
BTN_RE = re.compile(r"Seat #(\d+) is the button")
ACT_RE = re.compile(
    r"^(.+?):?\s+(posts (?:the )?small blind|posts (?:the )?big blind|posts missed blind|posts ante|posts straddle|"
    r"folds|checks|calls|bets|raises|shows|mucks)\b(?:\s+\$([\d.,]+))?(?:\s+to\s+\$([\d.,]+))?(.*)$",
    re.I,
)
UNCALLED_RE = re.compile(r"^Uncalled bet \(\$([\d.,]+)\) returned to (.+)$")
COLLECTED_RE = re.compile(r"^(.+?)\s+collected \$([\d.,]+) from")
SUMMARY_SHOW_RE = re.compile(
    r"^Seat\s+\d+:\s*(.+?)\s+(?:\([^)]*\)\s*)?(?:showed|mucked)\s*\[([2-9TJQKA][shdc])\s+([2-9TJQKA][shdc])\]"
)
BOARD_RE = re.compile(r"^\*\*\*\s+(?:(FIRST|SECOND|THIRD)\s+)?(FLOP|TURN|RIVER)\s+\*\*\*\s*(.*)$")


def build_replay_data(hand_row):
    raw = hand_row["raw"] or ""
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    bb = hand_row["bb"] or 1.0
    sb = hand_row["sb"] or round(bb / 2, 4)
    hero_name = (hand_row["hero"] or "Hero").strip()
    is_pk = raw.lstrip().startswith("Hand #")

    btn_m = BTN_RE.search(raw)
    button_seat = int(btn_m.group(1)) if btn_m else 1

    seats_info = []
    for ln in lines:
        if ln.startswith("*** HOLE CARDS"):
            break
        sm = SEAT_RE.match(ln)
        if sm:
            seats_info.append((int(sm.group(1)), sm.group(2).strip(), money(sm.group(3))))

    if not seats_info:
        return None

    seat_nums = [s[0] for s in seats_info]
    pos_map = positions(seat_nums, button_seat)

    hero_idx = next((i for i, s in enumerate(seats_info) if s[1] == hero_name), 0)
    rotated = seats_info[hero_idx:] + seats_info[:hero_idx]

    shown_cards = {}
    hero_cards = (hand_row["cards"] or "").split()
    if len(hero_cards) == 2:
        shown_cards[hero_name] = hero_cards

    for ln in lines:
        m1 = re.match(r"^(.+?):?\s+(?:shows|mucks)\s*\[([2-9TJQKA][shdc])\s+([2-9TJQKA][shdc])\]", ln)
        if m1:
            shown_cards[m1.group(1).strip()] = [m1.group(2), m1.group(3)]
        m2 = SUMMARY_SHOW_RE.match(ln)
        if m2:
            shown_cards[m2.group(1).strip()] = [m2.group(2), m2.group(3)]

    tp_m = re.search(r"Total pot \$([\d.,]+)\s*\|\s*Rake \$([\d.,]+)(.*)", raw)
    rake_total = 0.0
    if tp_m:
        rake_total = money(tp_m.group(2)) + sum(
            money(v) for v in re.findall(r"(?:JP\s*Fee|Jackpot|Bingo|Fortune|Tax) \$([\d.,]+)", tp_m.group(3))
        )

    is_rit = bool(re.search(r"\*\*\*\s+SECOND\s+(?:FLOP|TURN|RIVER)", raw))
    split_count = 3 if re.search(r"\*\*\*\s+THIRD\s+(?:FLOP|TURN|RIVER)", raw) else (2 if is_rit else 1)

    players = {}
    for s_num, name, stack in rotated:
        players[name] = {
            "seat": s_num,
            "name": name,
            "pos": pos_map.get(s_num, ""),
            "is_btn": s_num == button_seat,
            "stack": round(stack, 2),
            "bet": 0.0,
            "folded": False,
            "allin": False,
            "cards": shown_cards.get(name, []),
            "revealed": name == hero_name,
            "won": 0.0,
            "last_action": "",
        }

    pot = 0.0
    boards = [[]]
    shared_prefix = 0
    street = "Preflop"
    street_indices = {"Preflop": 0}
    steps = []
    allin_happened = False
    rake_deducted = False

    def calc_equities_now():
        cur_board = boards[0]
        if not allin_happened or len(cur_board) not in (0, 3, 4) or len(boards) > 1:
            return {}
        active_with_cards = [
            p for p, st in players.items()
            if not st["folded"] and len(st["cards"]) == 2
        ]
        if len(active_with_cards) < 2 or hero_name not in active_with_cards:
            return {}
        opps = [players[p]["cards"] for p in active_with_cards if p != hero_name]
        eq_hero = equity_vs_opponents(players[hero_name]["cards"], opps, cur_board, hand_row["id"])
        if eq_hero is None:
            return {}
        res = {hero_name: round(eq_hero * 100, 1)}
        if len(active_with_cards) == 2:
            opp_name = next(p for p in active_with_cards if p != hero_name)
            res[opp_name] = round((1.0 - eq_hero) * 100, 1)
        else:
            for p in active_with_cards:
                if p == hero_name:
                    continue
                other_opps = [players[o]["cards"] for o in active_with_cards if o != p]
                eq_p = equity_vs_opponents(players[p]["cards"], other_opps, cur_board, hand_row["id"])
                if eq_p is not None:
                    res[p] = round(eq_p * 100, 1)
        return res

    def snapshot(desc, actor=""):
        eq_map = calc_equities_now()
        p_list = []
        for _, name, _ in rotated:
            st = dict(players[name])
            st["equity"] = eq_map.get(name)
            p_list.append(st)
        steps.append({
            "street": street,
            "desc": desc,
            "actor": actor,
            "pot": round(pot, 2),
            "splits": split_count if allin_happened else 1,
            "boards": [list(b) for b in boards],
            "shared_prefix": shared_prefix,
            "players": p_list,
        })

    snapshot("Раздача карт", "")

    in_summary = False
    for ln in lines:
        if ln.startswith("*** HOLE CARDS") or ln.startswith("Main pot ") or ln.startswith("Side pot"):
            continue
        if ln.startswith("*** SUMMARY"):
            in_summary = True
            for p in players.values():
                p["bet"] = 0.0
                if not p["folded"] and len(p["cards"]) == 2:
                    p["revealed"] = True
            street = "Showdown"
            street_indices.setdefault("Showdown", len(steps))
            snapshot("Итоги раздачи", "")
            continue
        if in_summary:
            continue

        bm = BOARD_RE.match(ln)
        if bm:
            for p in players.values():
                p["bet"] = 0.0
                p["last_action"] = ""
            run_tag, st_raw, cards_part = bm.groups()
            cards_found = re.findall(r"[2-9TJQKA][shdc]", cards_part)
            st_name = st_raw.capitalize()
            run_idx = {"SECOND": 1, "THIRD": 2}.get(run_tag, 0)

            while len(boards) <= run_idx:
                base = list(boards[0])
                if st_raw == "TURN" and len(base) >= 3:
                    boards.append(base[:3])
                elif st_raw == "RIVER" and len(base) >= 4:
                    boards.append(base[:4])
                else:
                    boards.append([])

            if run_idx > 0 and shared_prefix == 0:
                shared_prefix = 3 if st_raw == "TURN" else (4 if st_raw == "RIVER" else 0)

            if st_raw == "FLOP":
                boards[run_idx] = cards_found[-3:]
            elif cards_found:
                boards[run_idx].append(cards_found[-1])

            street = st_name
            street_indices.setdefault(street, len(steps))
            prefix_label = {1: " (Доска 2)", 2: " (Доска 3)"}.get(run_idx, " (Доска 1)" if is_rit else "")
            snapshot("%s%s: %s" % (street, prefix_label, " ".join(boards[run_idx])), "")
            continue

        if ln.startswith(("*** SHOW DOWN", "*** SHOWDOWN", "*** FIRST SHOW DOWN", "*** SECOND SHOW DOWN")):
            for p in players.values():
                p["bet"] = 0.0
                p["last_action"] = ""
                if not p["folded"] and len(p["cards"]) == 2:
                    p["revealed"] = True
            street = "Showdown"
            street_indices.setdefault("Showdown", len(steps))
            label = "Шоудаун (Доска 2)" if "SECOND" in ln else ("Шоудаун (Доска 1)" if "FIRST" in ln else "Шоудаун")
            snapshot(label, "")
            continue

        um = UNCALLED_RE.match(ln)
        if um:
            amt, who = money(um.group(1)), um.group(2).strip()
            if who in players:
                players[who]["stack"] = round(players[who]["stack"] + amt, 2)
                players[who]["bet"] = round(max(0.0, players[who]["bet"] - amt), 2)
                pot = round(max(0.0, pot - amt), 2)
                players[who]["last_action"] = "Возврат $%.2f" % amt
                snapshot("Возврат ставки $%.2f → %s" % (amt, who), who)
            continue

        cm = COLLECTED_RE.match(ln)
        if cm:
            who, amt = cm.group(1).strip(), money(cm.group(2))
            if who in players:
                if not rake_deducted and rake_total > 0:
                    pot = round(max(0.0, pot - rake_total), 2)
                    rake_deducted = True
                for p in players.values():
                    p["bet"] = 0.0
                players[who]["stack"] = round(players[who]["stack"] + amt, 2)
                players[who]["won"] = round(players[who]["won"] + amt, 2)
                players[who]["last_action"] = "Забрал $%.2f" % players[who]["won"]
                pot = round(max(0.0, pot - amt), 2)
                part_lbl = " (часть банка)" if (split_count > 1 or is_pk) else ""
                snapshot("%s забирает%s $%.2f" % (who, part_lbl, amt), who)
            continue

        am = ACT_RE.match(ln)
        if not am:
            continue
        who, act, amt_s, to_s, _ = am.groups()
        who = who.strip()
        if who not in players:
            continue
        act_l = act.lower()
        amt = money(amt_s) if amt_s else 0.0
        to_amt = money(to_s) if to_s else 0.0
        is_ai = bool(ALLIN_RE.search(ln))
        if is_ai:
            allin_happened = True
            players[who]["allin"] = True

        p = players[who]
        if "small blind" in act_l:
            paid = min(p["stack"], amt)
            p["stack"] = round(p["stack"] - paid, 2)
            p["bet"] = round(p["bet"] + paid, 2)
            pot = round(pot + paid, 2)
            p["last_action"] = "SB $%.2f" % paid
            snapshot("%s ставит SB $%.2f" % (who, paid), who)
        elif "big blind" in act_l:
            paid = min(p["stack"], amt)
            p["stack"] = round(p["stack"] - paid, 2)
            p["bet"] = round(p["bet"] + paid, 2)
            pot = round(pot + paid, 2)
            p["last_action"] = "BB $%.2f" % paid
            snapshot("%s ставит BB $%.2f" % (who, paid), who)
        elif act_l.startswith("posts "):
            paid = min(p["stack"], amt)
            p["stack"] = round(p["stack"] - paid, 2)
            pot = round(pot + paid, 2)
            p["last_action"] = "Анте $%.2f" % paid
            snapshot("%s ставит $%.2f" % (who, paid), who)
        elif act_l == "folds":
            p["folded"] = True
            p["last_action"] = "Фолд"
            snapshot("%s: фолд" % who, who)
        elif act_l == "checks":
            p["last_action"] = "Чек"
            snapshot("%s: чек" % who, who)
        elif act_l == "calls":
            paid = min(p["stack"], amt)
            p["stack"] = round(p["stack"] - paid, 2)
            p["bet"] = round(p["bet"] + paid, 2)
            pot = round(pot + paid, 2)
            p["last_action"] = ("Колл $%.2f" % paid) + (" (All-in)" if is_ai else "")
            snapshot("%s: колл $%.2f%s" % (who, paid, " (All-in)" if is_ai else ""), who)
        elif act_l == "bets":
            paid = min(p["stack"], amt)
            p["stack"] = round(p["stack"] - paid, 2)
            p["bet"] = round(p["bet"] + paid, 2)
            pot = round(pot + paid, 2)
            p["last_action"] = ("Бет $%.2f" % paid) + (" (All-in)" if is_ai else "")
            snapshot("%s: бет $%.2f%s" % (who, paid, " (All-in)" if is_ai else ""), who)
        elif act_l == "raises":
            target = to_amt if to_s else (p["bet"] + amt)
            paid = min(p["stack"], max(0.0, target - p["bet"]))
            p["stack"] = round(p["stack"] - paid, 2)
            p["bet"] = round(p["bet"] + paid, 2)
            pot = round(pot + paid, 2)
            p["last_action"] = ("Рейз до $%.2f" % p["bet"]) + (" (All-in)" if is_ai else "")
            snapshot("%s: рейз до $%.2f%s" % (who, p["bet"], " (All-in)" if is_ai else ""), who)
        elif act_l == "shows":
            p["revealed"] = True
            p["last_action"] = "Показывает %s" % " ".join(p["cards"])
            snapshot("%s показывает [%s]" % (who, " ".join(p["cards"])), who)

    return {
        "id": hand_row["id"],
        "hero": hero_name,
        "ts": hand_row["ts"],
        "stake": stake_label(sb, bb),
        "bb": bb,
        "steps": steps,
        "streets": street_indices,
        "raw": raw,
    }
