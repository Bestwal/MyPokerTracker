import re
from core.allin_ev import ALLIN_RE, calculate_allin_ev
from core.poker_math import money, normalize_combo, positions, stake_label

PK_HEAD_RE = re.compile(
    r"^Hand #(\w+)\s*-\s*Holdem\s*\(No Limit\)\s*-\s*\$([\d.,]+)/\$([\d.,]+)\s*-\s*(\d{4}/\d{2}/\d{2}\s+\d{2}:\d{2}:\d{2})",
    re.I,
)
PK_TBL_RE = re.compile(r"^(.+?)\s+\d+-max\s+Seat\s+#(\d+)\s+is\s+the\s+button", re.I)
PK_SEAT_RE = re.compile(r"^Seat (\d+): (.+?) \(\$([\d.,]+)\)")
PK_DEALT_RE = re.compile(r"^Dealt to (.+?) \[([2-9TJQKA][shdc]\s+[2-9TJQKA][shdc])\]", re.M)
PK_SUMMARY_RE = re.compile(r"Total pot \$([\d.,]+)\s*\|\s*Rake \$([\d.,]+)(.*)", re.I)
PK_SUMMARY_POT_ONLY_RE = re.compile(r"Total pot \$([\d.,]+)", re.I)
PK_EXTRA_FEE_RE = re.compile(r"(?:JP\s*Fee|Jackpot|Bingo|Fortune|Tax)\s*\$([\d.,]+)", re.I)
PK_JP_ONLY_RE = re.compile(r"(?:JP\s*Fee|Jackpot|Bingo|Fortune)\s*\$([\d.,]+)", re.I)
PK_SHOW_RE = re.compile(r"^(.+?)\s+(?:shows|mucks)\s*\[([2-9TJQKA][shdc]\s+[2-9TJQKA][shdc])\]", re.M)
PK_SUM_SHOW_RE = re.compile(
    r"^Seat\s+\d+:\s*(.+?)\s+(?:\([^)]*\)\s*)?(?:showed|mucked)\s*\[([2-9TJQKA][shdc]\s+[2-9TJQKA][shdc])\]",
    re.M,
)

ACT_SUFFIX_RE = re.compile(
    r"\s+(posts (?:the )?small blind|posts (?:the )?big blind|posts missed blind|posts ante|posts straddle|"
    r"folds|checks|calls|bets|raises|shows|mucks)\b(?:\s+\$([\d.,]+))?(?:\s+to\s+\$([\d.,]+))?(.*)$",
    re.I,
)


def _opp_combos(opp_cards_str):
    out = []
    for part in (opp_cards_str or "").split("|"):
        c = normalize_combo(part.strip())
        if c:
            out.append(c)
    return ",".join(out)


def extract_pk_hand_id(chunk):
    m = PK_HEAD_RE.match((chunk or "").lstrip())
    return ("PK_" + m.group(1)) if m else None


def extract_pk_opp_cards(raw_text, hero_name):
    seen = {}
    for who, cards in PK_SHOW_RE.findall(raw_text or ""):
        w = who.strip()
        if w != hero_name and w not in seen:
            seen[w] = cards.strip()
    for who, cards in PK_SUM_SHOW_RE.findall(raw_text or ""):
        w = who.strip()
        if w != hero_name and w not in seen:
            seen[w] = cards.strip()
    return " | ".join(seen.values())


def parse_pokerking_hand(t, calculate_ev=True):
    lines = [ln.strip() for ln in (t or "").strip().splitlines() if ln.strip()]
    if len(lines) < 5:
        return None
    m = PK_HEAD_RE.match(lines[0])
    tm = PK_TBL_RE.match(lines[1])
    dm = PK_DEALT_RE.search(t)
    if not m or not tm or not dm:
        return None

    hero_name = dm.group(1).strip()
    cards = dm.group(2).strip()

    seats = {}
    for line in lines[2:]:
        if line.startswith("*** HOLE CARDS"):
            break
        sm = PK_SEAT_RE.match(line)
        if sm:
            seats[int(sm.group(1))] = sm.group(2).strip()

    hero_seat = next((k for k, v in seats.items() if v == hero_name), None)
    button = int(tm.group(2))
    if hero_seat is None or len(seats) < 2 or button not in seats:
        return None

    pos = positions(list(seats), button)[hero_seat]
    tbl_name = tm.group(1).strip()
    if "blitz" in tbl_name.lower() and "rush" not in tbl_name.lower():
        tbl_name = tbl_name + " (Blitz)"

    inv = commit = coll_body = unc = 0.0
    pre, raises, folded = True, 0, False
    vpip = pfr = tb = tbo = f3 = f3o = flop = 0
    my_raise, shows = None, 0
    preflop_aggressor = None
    street = "pre"
    street_bet_seen = False
    hero_cbet_flop = False
    cbet = {
        "cbf_ip": 0, "cbf_ip_o": 0, "cbf_oop": 0, "cbf_oop_o": 0,
        "cbt_ip": 0, "cbt_ip_o": 0, "cbt_oop": 0, "cbt_oop_o": 0,
    }
    active = set(seats)
    ordered = sorted(seats)
    bi = ordered.index(button)
    post_order = ordered[bi + 1:] + ordered[:bi + 1]

    def hero_is_ip():
        if hero_seat not in post_order:
            return False
        hi = post_order.index(hero_seat)
        return not any(seat in active for seat in post_order[hi + 1:])

    known_names = sorted(seats.values(), key=len, reverse=True)

    def match_player_action(line):
        for pname in known_names:
            if line.startswith(pname + " "):
                rest = line[len(pname):]
                am = ACT_SUFFIX_RE.match(rest)
                if am:
                    return pname, am.group(1).lower(), am.group(2), am.group(3)
        return None

    unc_prefix = "Uncalled bet ($"
    coll_prefix = f"{hero_name} collected $"

    for line in lines:
        if line.startswith("*** SUMMARY"):
            break
        if line.startswith("*** FLOP"):
            pre, commit, flop, street = False, 0.0, 0 if folded else 1, "flop"
            street_bet_seen = False
            continue
        if line.startswith("*** TURN"):
            commit, street, street_bet_seen = 0.0, "turn", False
            continue
        if line.startswith("*** RIVER"):
            commit, street, street_bet_seen = 0.0, "river", False
            continue
        if line.startswith(unc_prefix) and line.endswith(f") returned to {hero_name}"):
            u = re.match(r"Uncalled bet \(\$([\d.,]+)\)", line)
            if u:
                unc += money(u.group(1))
            continue
        if line.startswith(coll_prefix):
            c = re.match(r"collected \$([\d.,]+)", line[len(hero_name) + 1:])
            if c:
                coll_body += money(c.group(1))
            continue

        parsed_act = match_player_action(line)
        if not parsed_act:
            continue
        who, act, amt_s, to_s = parsed_act
        amt = money(amt_s) if amt_s else 0.0
        to_amt = money(to_s) if to_s else 0.0

        if act == "folds":
            if who == hero_name:
                folded = True
            else:
                seat = next((k for k, v in seats.items() if v == who), None)
                if seat is not None:
                    active.discard(seat)

        if who == hero_name:
            if "small blind" in act or "big blind" in act:
                inv += amt
                commit = amt
            elif act in ("posts missed blind", "posts ante", "posts straddle"):
                inv += amt
                if act == "posts straddle":
                    commit = amt
            elif act == "calls":
                inv += amt
                commit += amt
            elif act == "bets":
                inv += amt
                commit = amt
            elif act == "raises":
                paid = max(0.0, to_amt - commit) if to_s else amt
                inv += paid
                commit = to_amt if to_s else (commit + amt)

            if pre and act in ("folds", "calls", "raises") and my_raise == 1 and raises == 2:
                f3o = 1
                f3 = 1 if act == "folds" else 0
            if pre and act in ("folds", "calls", "raises") and raises == 1 and my_raise is None:
                tbo = 1
            if pre and act in ("calls", "raises"):
                vpip = 1
            if pre and act == "raises":
                pfr = 1
                my_raise = raises + 1
                preflop_aggressor = hero_name
                if raises == 1:
                    tb = tbo = 1

            if street == "flop" and preflop_aggressor == hero_name and not street_bet_seen and act in ("bets", "checks"):
                ip = hero_is_ip()
                key = "cbf_ip" if ip else "cbf_oop"
                cbet[key + "_o"] = 1
                cbet[key] = 1 if act == "bets" else 0
                hero_cbet_flop = act == "bets"
            elif (
                street == "turn"
                and preflop_aggressor == hero_name
                and hero_cbet_flop
                and not street_bet_seen
                and act in ("bets", "checks")
            ):
                ip = hero_is_ip()
                key = "cbt_ip" if ip else "cbt_oop"
                cbet[key + "_o"] = 1
                cbet[key] = 1 if act == "bets" else 0

        if pre and act == "raises":
            raises += 1
            preflop_aggressor = who
        if street in ("flop", "turn", "river") and act in ("bets", "raises"):
            street_bet_seen = True
        if act == "shows":
            shows += 1

    raw = t.strip()
    sum_won = 0.0
    in_sum = False
    hero_seat_prefix = f"Seat {hero_seat}: {hero_name}"
    for line in lines:
        if line.startswith("*** SUMMARY"):
            in_sum = True
            continue
        if in_sum and line.startswith(hero_seat_prefix):
            wm = re.search(r"\bwon \$([\d.,]+)", line)
            if wm:
                sum_won += money(wm.group(1))

    coll = sum_won if sum_won > 0 else coll_body

    tp = PK_SUMMARY_RE.search(raw)
    if tp:
        net_pot = money(tp.group(1))
        total_rake = money(tp.group(2)) + sum(money(v) for v in PK_EXTRA_FEE_RE.findall(tp.group(3)))
        total_jp = sum(money(v) for v in PK_JP_ONLY_RE.findall(tp.group(3)))
        gross_pot = net_pot + total_rake
    else:
        tp_only = PK_SUMMARY_POT_ONLY_RE.search(raw)
        gross_pot = money(tp_only.group(1)) if tp_only else 0.0
        total_rake = 0.0
        total_jp = 0.0

    share = max(0.0, inv - unc) / gross_pot if gross_pot else 0.0
    rake = total_rake * share
    jp_fee = total_jp * share
    net = round(coll - inv + unc, 2)
    ev_net = calculate_allin_ev(raw, cards, inv, unc, hero_name=hero_name) if calculate_ev else None

    hid = "PK_" + m.group(1)
    sb_v = money(m.group(2))
    bb_v = money(m.group(3))
    opp_cards = extract_pk_opp_cards(raw, hero_name)

    result = dict(
        id=hid,
        room="PokerKing",
        hero=hero_name,
        ts=m.group(4),
        tbl=tbl_name,
        sb=sb_v,
        bb=bb_v,
        pos=pos,
        cards=cards,
        combo=normalize_combo(cards) or "",
        opp_cards=opp_cards,
        opp_combos=_opp_combos(opp_cards),
        stake_key=stake_label(sb_v, bb_v, tbl_name, hid),
        net=net,
        pot=round(gross_pot, 2),
        vpip=vpip,
        pfr=pfr,
        tb=tb,
        tbo=tbo,
        f3=f3,
        f3o=f3o,
        flop=flop,
        sd=int(not folded and shows > 0),
        won=int(coll > 0),
        rake=round(rake, 3),
        jp_fee=round(jp_fee, 4),
        cd_fee=0.0,
        ev_net=ev_net,
        allin_marked=1 if ALLIN_RE.search(raw) else 0,
        raw=raw,
    )
    result.update(cbet)
    return result
