import re
from core.allin_ev import calculate_allin_ev
from core.poker_math import money, positions

H_RE = re.compile(r"Poker Hand #(\w+): Hold'em No Limit \(\$([\d.,]+)/\$([\d.,]+)\) - (\S+ \S+)")
T_RE = re.compile(r"Table '([^']+)' \d+-max Seat #(\d+) is the button")
S_RE = re.compile(r"^Seat (\d+): (\S+) \(\$")
A_RE = re.compile(
    r"^(\S+): (posts small blind|posts big blind|posts missed blind|folds|checks|calls|bets|raises|shows)\b"
    r"(?: \$([\d.,]+))?(?: to \$([\d.,]+))?"
)
SUMMARY_POT_RE = re.compile(r"Total pot \$([\d.,]+)\s*\|\s*Rake \$([\d.,]+)(.*)")
EXTRA_FEE_RE = re.compile(r"(?:Jackpot|Bingo|Fortune|Tax|Cash\s*Drop)\s*\$([\d.,]+)", re.I)
OPP_SHOW_LINE_RE = re.compile(r"^(.+?):\s*(?:shows|mucks)\s*\[([2-9TJQKA][shdc]\s+[2-9TJQKA][shdc])\]", re.M)
OPP_SUMMARY_RE = re.compile(
    r"^Seat\s+\d+:\s*(.+?)\s+(?:\([^)]*\)\s*)?(?:showed|mucked)\s*\[([2-9TJQKA][shdc]\s+[2-9TJQKA][shdc])\]",
    re.M,
)

def extract_opp_cards(raw_text):
    seen = {}
    for who, cards in OPP_SHOW_LINE_RE.findall(raw_text or ""):
        w = who.strip()
        if w != "Hero" and w not in seen:
            seen[w] = cards.strip()
    for who, cards in OPP_SUMMARY_RE.findall(raw_text or ""):
        w = who.strip()
        if w != "Hero" and w not in seen:
            seen[w] = cards.strip()
    return " | ".join(seen.values())

def extract_total_rake(raw_text):
    tp = SUMMARY_POT_RE.search(raw_text or "")
    if not tp:
        return 0.0, 0.0
    total_pot = money(tp.group(1))
    total_rake = money(tp.group(2)) + sum(money(v) for v in EXTRA_FEE_RE.findall(tp.group(3)))
    return total_pot, total_rake

def extract_hand_id(chunk):
    m = H_RE.match(chunk.lstrip())
    return m.group(1) if m else None

def parse_ggpoker_hand(t, calculate_ev=True):
    lines = t.strip().split("\n")
    m = H_RE.match(lines[0])
    tm = T_RE.search(t)
    if not m or not tm or "Dealt to Hero [" not in t:
        return None
    seats = {}
    for line in lines:
        if line.startswith("*** HOLE CARDS"):
            break
        seat_match = S_RE.match(line)
        if seat_match:
            seats[int(seat_match.group(1))] = seat_match.group(2)
    hero_seat = next((k for k, v in seats.items() if v == "Hero"), None)
    if hero_seat is None:
        return None
    button = int(tm.group(2))
    pos = positions(list(seats), button)[hero_seat]
    cards_match = re.search(r"Dealt to Hero \[(.+?)\]", t)
    cards = cards_match.group(1) if cards_match else ""

    inv = commit = coll = unc = 0.0
    pre, raises, folded, decided = True, 0, False, False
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
    if button in ordered:
        bi = ordered.index(button)
        post_order = ordered[bi + 1 :] + ordered[: bi + 1]
    else:
        post_order = ordered

    def hero_is_ip():
        if hero_seat not in post_order:
            return False
        hi = post_order.index(hero_seat)
        return any(seat in active and seat != hero_seat for seat in post_order[hi + 1 :])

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
        u = re.match(r"Uncalled bet \(\$([\d.,]+)\) returned to Hero", line)
        if u:
            unc += money(u.group(1))
            continue
        c = re.match(r"Hero collected \$([\d.,]+)", line)
        if c:
            coll += money(c.group(1))
            continue
        a = A_RE.match(line)
        if not a:
            continue
        who, act, amt, to = a.groups()
        amt, to = (money(amt) if amt else 0.0), (money(to) if to else 0.0)
        if act == "folds":
            if who == "Hero":
                folded = True
            else:
                seat = next((k for k, v in seats.items() if v == who), None)
                if seat is not None:
                    active.discard(seat)
        if who == "Hero":
            if act in ("posts small blind", "posts big blind"):
                inv += amt
                commit = amt
            elif act == "posts missed blind":
                inv += amt
            elif act == "calls":
                inv += amt
                commit += amt
            elif act == "bets":
                inv += amt
                commit = amt
            elif act == "raises":
                inv += to - commit
                commit = to
            if pre and act in ("folds", "calls", "raises") and my_raise == 2 and raises > my_raise and not f3o:
                f3o = 1
                f3 = 1 if act == "folds" else 0
            if pre and act in ("folds", "calls", "raises") and not decided:
                decided = True
                tbo = 1 if raises == 1 else 0
            if pre and act in ("calls", "raises"):
                vpip = 1
            if pre and act == "raises":
                pfr = 1
                my_raise = raises + 1
                preflop_aggressor = "Hero"
                if raises == 1:
                    tb = tbo = 1
            if street == "flop" and preflop_aggressor == "Hero" and not street_bet_seen and act in ("bets", "checks"):
                ip = hero_is_ip()
                key = "cbf_ip" if ip else "cbf_oop"
                cbet[key + "_o"] = 1
                cbet[key] = 1 if act == "bets" else 0
                hero_cbet_flop = act == "bets"
            elif (
                street == "turn"
                and preflop_aggressor == "Hero"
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
    total_pot, total_rake = extract_total_rake(raw)
    rake = total_rake * (inv - unc) / total_pot if total_pot else 0.0
    net = round(coll - inv + unc, 2)
    ev_net = calculate_allin_ev(raw, cards, inv, unc) if calculate_ev else None
    result = dict(
        id=m.group(1),
        room="GGPoker",
        hero="Hero",
        ts=m.group(4),
        tbl=tm.group(1),
        sb=money(m.group(2)),
        bb=money(m.group(3)),
        pos=pos,
        cards=cards,
        opp_cards=extract_opp_cards(raw),
        net=net,
        pot=round(total_pot, 2),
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
        ev_net=ev_net,
        raw=raw,
    )
    result.update(cbet)
    return result
