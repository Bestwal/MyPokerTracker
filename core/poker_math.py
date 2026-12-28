from config import RANKS, SUITS

def money(s):
    return float(s.replace(",", ""))

def is_blitz_hand(tbl=""):
    return "blitz" in (tbl or "").lower()

def is_rush_hand(tbl="", hand_id=""):
    t = (tbl or "").lower()
    h = (hand_id or "").upper()
    return "rush" in t or "blitz" in t or h.startswith("RC")

def stake_label(sb, bb, tbl="", hand_id=""):
    sb = sb if sb else round((bb or 0.0) / 2.0, 4)
    bb = bb or 0.0
    fmt = lambda v: ("$%.2f" % v).rstrip("0").rstrip(".") if v < 0.05 else "$%.2f" % v
    t = (tbl or "").lower()
    h = (hand_id or "").upper()
    if "blitz" in t or (h.startswith("PK_") and is_rush_hand(tbl, hand_id)):
        game = "Blitz"
    elif is_rush_hand(tbl, hand_id):
        game = "Rush & Cash"
    else:
        game = "NL Holdem"
    return "%s/%s %s" % (fmt(sb), fmt(bb), game)

def positions(seats, btn):
    s = sorted(seats)
    n = len(s)
    i = s.index(btn)
    if n == 2:
        names = ["BTN/SB", "BB"]
    elif n == 3:
        names = ["BTN", "SB", "BB"]
    elif n == 4:
        names = ["BTN", "SB", "BB", "CO"]
    elif n == 5:
        names = ["BTN", "SB", "BB", "HJ", "CO"]
    else:
        names = ["BTN", "SB", "BB", "UTG"] + [f"UTG+{k}" for k in range(1, n - 5)] + ["HJ", "CO"]
    return {s[(i + k) % n]: names[k] for k in range(n)}

def card_id(code):
    return (RANKS[code[0]], SUITS[code[1]])


def normalize_combo(cards_str):
    parts = (cards_str or "").strip().split()
    if len(parts) != 2 or len(parts[0]) != 2 or len(parts[1]) != 2:
        return None
    r1, s1 = parts[0][0].upper(), parts[0][1].lower()
    r2, s2 = parts[1][0].upper(), parts[1][1].lower()
    if r1 not in RANKS or r2 not in RANKS:
        return None
    if RANKS[r1] < RANKS[r2]:
        r1, s1, r2, s2 = r2, s2, r1, s1
    if r1 == r2:
        return r1 + r2
    return r1 + r2 + ("s" if s1 == s2 else "o")

def _straight_top(mask):
    m = mask & (mask >> 1) & (mask >> 2) & (mask >> 3) & (mask >> 4)
    if m:
        return m.bit_length() + 3
    if (mask & 0x100F) == 0x100F:
        return 3
    return -1

def fast_hand_rank(cards):
    sc = [0, 0, 0, 0]
    sm = [0, 0, 0, 0]
    rc = [0] * 13
    rm = 0
    for c in cards:
        r, s = c
        bit = 1 << r
        sc[s] += 1
        sm[s] |= bit
        rc[r] += 1
        rm |= bit

    for s in range(4):
        if sc[s] >= 5:
            fm = sm[s]
            sf = _straight_top(fm)
            if sf >= 0:
                return (8, sf)
            top5 = []
            for r in range(12, -1, -1):
                if fm & (1 << r):
                    top5.append(r)
                    if len(top5) == 5:
                        break
            return (5, *top5)

    quads, trips, pairs, singles = [], [], [], []
    for r in range(12, -1, -1):
        cnt = rc[r]
        if cnt == 4:
            quads.append(r)
        elif cnt == 3:
            trips.append(r)
        elif cnt == 2:
            pairs.append(r)
        elif cnt == 1:
            singles.append(r)

    if quads:
        q = quads[0]
        k = max(r for r in range(12, -1, -1) if rc[r] > 0 and r != q)
        return (7, q, k)
    if len(trips) >= 2:
        return (6, trips[0], trips[1])
    if trips and pairs:
        return (6, trips[0], pairs[0])

    st = _straight_top(rm)
    if st >= 0:
        return (4, st)

    if trips:
        return (3, trips[0], singles[0], singles[1])
    if len(pairs) >= 2:
        k = max(pairs[2:] + singles)
        return (2, pairs[0], pairs[1], k)
    if pairs:
        return (1, pairs[0], singles[0], singles[1], singles[2])
    return (0, singles[0], singles[1], singles[2], singles[3], singles[4])
