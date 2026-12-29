import re
from core.allin_ev import ALLIN_RE, calculate_allin_ev
from core.poker_math import is_rush_hand, money, normalize_combo, positions, stake_label

H_RE = re.compile(r"Poker(?:Stars)? Hand #(\w+): Hold'em No Limit \(\$([\d.,]+)/\$([\d.,]+)\) - (\S+ \S+)")
TBL_RE = re.compile(r"Table '([^']+)' \d+-max Seat #(\d+) is the button")
SEAT_RE = re.compile(r"Seat (\d+): (.+?) \(\$([\d.,]+)(?: in chips)?\)")
ACT_RE = re.compile(
    r"^([^:\n]+): (posts small blind|posts big blind|posts missed blind|posts straddle|posts ante|folds|checks|calls|bets|raises|shows)"
    r"(?: \$([\d.,]+))?(?: to \$([\d.,]+))?",
    re.M,
)
CARDS_RE = re.compile(r"Dealt to Hero \[([^\]]+)\]")
RAKE_RE = re.compile(r"Total pot \$([\d.,]+) \| Rake \$([\d.,]+)(.*)")
EXTRA_FEE_RE = re.compile(r"(?:Jackpot|Bingo|Fortune|Tax) \$([\d.,]+)")
PROMO_FEE_RE = re.compile(r"(?:Jackpot|Bingo|Fortune) \$([\d.,]+)")
SHOW_RE = re.compile(r"^([^:\n]+): (?:shows|mucks) \[([2-9TJQKA][shdc] [2-9TJQKA][shdc])\]", re.M)
SUMMARY_SHOW_RE = re.compile(
    r"^Seat \d+: (.*?) (?:\([^)]*\) )?(?:showed|mucked) \[([2-9TJQKA][shdc] [2-9TJQKA][shdc])\]",
    re.M,
)


def _opp_combos(opp_cards_str):
    out = []
    for part in (opp_cards_str or "").split("|"):
        c = normalize_combo(part.strip())
        if c:
            out.append(c)
    return ",".join(out)


def extract_hand_id(chunk):
    m = H_RE.match((chunk or "").lstrip())
    return m.group(1) if m else None


def extract_opp_cards(raw_text):
    seen = {}
    for who, cards in SHOW_RE.findall(raw_text or ""):
        if who != "Hero" and who not in seen:
            seen[who] = cards
    for who, cards in SUMMARY_SHOW_RE.findall(raw_text or ""):
        if who != "Hero" and who not in seen:
            seen[who] = cards
    return " | ".join(seen.values())


def extract_total_rake(raw_text):
    tp = RAKE_RE.search(raw_text or "")
    if not tp:
        return 0.0, 0.0
    total_pot = money(tp.group(1))
    total_rake = money(tp.group(2)) + sum(money(v) for v in EXTRA_FEE_RE.findall(tp.group(3)))
    return total_pot, total_rake


def extract_promo_fee(raw_text):
    tp = RAKE_RE.search(raw_text or "")
    if not tp:
        return 0.0
    return sum(money(v) for v in PROMO_FEE_RE.findall(tp.group(3)))


def parse_ggpoker_hand(t, calculate_ev=True):
    lines = [ln.strip() for ln in (t or "").strip().splitlines() if ln.strip()]
    if len(lines) < 5:
        return None
    m = H_RE.match(lines[0])
    tm = TBL_RE.match(lines[1])
    cm = CARDS_RE.search(t)
    if not m or not tm or not cm:
        return None
    seats = {int(s): p for s, p, _ in SEAT_RE.findall(t.split("*** HOLE CARDS")[0])}
    hero = next((k for k, v in seats.items() if v == "Hero"), None)
    button = int(tm.group(2))
    if hero is None or len(seats) < 2 or button not in seats:
        return None

    pos = positions(list(seats), button)[hero]
    inv = commit = coll = unc = 0.0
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

    sb_vals, bb_vals = [], []

    def hero_is_ip():
        if hero not in post_order:
            return False
        hi = post_order.index(hero)
        return not any(seat in active for seat in post_order[hi + 1:])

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
        if line.startswith("Uncalled bet ($") and line.endswith(") returned to Hero"):
            unc += money(line.split("$")[1].split(")")[0])
            continue
        if line.startswith("Hero collected $"):
            coll += money(line.split("$")[1].split()[0])
            continue
        am = ACT_RE.match(line)
        if not am:
            continue
        who, act, amt_s, to_s = am.groups()
        amt = money(amt_s) if amt_s else 0.0
        to_amt = money(to_s) if to_s else 0.0

        if act == "posts small blind" and amt > 0:
            sb_vals.append(amt)
        elif act == "posts big blind" and amt > 0:
            bb_vals.append(amt)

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
                inv += to_amt - commit
                commit = to_amt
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

    sb_hdr, bb_hdr = money(m.group(2)), money(m.group(3))
    is_valid_blind = (
        sb_hdr > 0
        and bb_hdr > 0
        and (abs(bb_hdr - sb_hdr * 2.0) < 0.001 or (abs(sb_hdr - 0.02) < 0.001 and abs(bb_hdr - 0.05) < 0.001))
    )
    if not is_valid_blind:
        if bb_vals:
            bb_hdr = min(bb_vals)
            sb_hdr = min(sb_vals) if sb_vals else round(bb_hdr / 2.0, 4)
        else:
            return None

    cards = cm.group(1)
    raw = t.strip()
    tbl_name = tm.group(1)
    total_pot, total_rake = extract_total_rake(raw)
    total_promo = extract_promo_fee(raw)
    share = max(0.0, inv - unc) / total_pot if total_pot else 0.0
    rake = total_rake * share
    promo_hero = total_promo * share

    # На Rush & Cash общий промо-сбор = 1.5 bb (1 bb Джекпот + 0.5 bb Кэш-дроп -> 2/3 и 1/3)
    if is_rush_hand(tbl_name, m.group(1)):
        jp_fee = promo_hero * (2.0 / 3.0)
        cd_fee = promo_hero * (1.0 / 3.0)
    else:
        jp_fee = promo_hero
        cd_fee = 0.0

    net = round(coll - inv + unc, 2)
    ev_net = calculate_allin_ev(raw, cards, inv, unc) if calculate_ev else None

    combo = normalize_combo(cards) or ""
    opp_cards = extract_opp_cards(raw)
    opp_combos = _opp_combos(opp_cards)
    stake_key = stake_label(sb_hdr, bb_hdr, tbl_name, m.group(1))
    allin_flag = 1 if ALLIN_RE.search(raw) else 0

    result = dict(
        id=m.group(1),
        room="GGPoker",
        hero="Hero",
        ts=m.group(4),
        tbl=tbl_name,
        sb=sb_hdr,
        bb=bb_hdr,
        pos=pos,
        cards=cards,
        combo=combo,
        opp_cards=opp_cards,
        opp_combos=opp_combos,
        stake_key=stake_key,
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
        jp_fee=round(jp_fee, 4),
        cd_fee=round(cd_fee, 4),
        ev_net=ev_net,
        allin_marked=allin_flag,
        raw=raw,
    )
    result.update(cbet)
    return result
