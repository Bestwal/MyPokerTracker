from config import FULL_DECK, RANKS, SUITS

STRAIGHT_TABLE = [0] * 8192
for _mask in range(8192):
    _best = 0
    for _top in range(12, 3, -1):
        if ((_mask >> (_top - 4)) & 0x1F) == 0x1F:
            _best = _top + 2
            break
    if not _best and (_mask & 0x100F) == 0x100F:
        _best = 5
    STRAIGHT_TABLE[_mask] = _best


def money(s):
    return float(s.replace(",", ""))


def normalize_combo(cards_str):
    parts = (cards_str or "").strip().split()
    if len(parts) != 2 or len(parts[0]) != 2 or len(parts[1]) != 2:
        return None
    r1, s1 = parts[0][0].upper(), parts[0][1].lower()
    r2, s2 = parts[1][0].upper(), parts[1][1].lower()
    if r1 not in RANKS or r2 not in RANKS:
        return None
    if RANKS[r1] < RANKS[r2]:
        r1, r2 = r2, r1
        s1, s2 = s2, s1
    if r1 == r2:
        return r1 + r2
    return r1 + r2 + ("s" if s1 == s2 else "o")


def stake_label(sb, bb):
    if not bb:
        return "Unknown"
    if not sb:
        sb = round(bb / 2, 4)
    fmt = lambda v: ("%.2f" % v).rstrip("0").rstrip(".") if v >= 1 else ("%.2f" % v)
    return "$%s/$%s NL Holdem" % (fmt(sb), fmt(bb))


def positions(seats, button):
    seats = sorted(seats)
    cand = [s for s in seats if s <= button]
    i = seats.index(cand[-1] if cand else seats[-1])
    order = seats[i:] + seats[:i]
    n = len(order)
    names = ["BTN/SB", "BB"] if n == 2 else ["BTN", "SB", "BB"] + ["UTG", "HJ", "CO"][max(0, 6 - n):]
    return dict(zip(order, names))


def card_id(card):
    card = card.strip()
    if len(card) != 2 or card[0] not in RANKS or card[1] not in SUITS:
        raise ValueError("bad card")
    return RANKS[card[0]], SUITS[card[1]]


def fast_hand_rank(seven):
    suit_masks = [0, 0, 0, 0]
    rank_counts = [0] * 13
    all_mask = 0
    for r, suit in seven:
        bit = 1 << r
        suit_masks[suit] |= bit
        all_mask |= bit
        rank_counts[r] += 1

    def pack(category, *ranks):
        value = category << 24
        for i, rank in enumerate(ranks[:5]):
            value |= (rank + 2) << (16 - 4 * i)
        return value

    for suit in range(4):
        if suit_masks[suit].bit_count() >= 5:
            sf = STRAIGHT_TABLE[suit_masks[suit]]
            if sf:
                return (8 << 24) | (sf << 16)

    quads = [r for r in range(12, -1, -1) if rank_counts[r] == 4]
    if quads:
        q = quads[0]
        kicker = max(r for r in range(12, -1, -1) if r != q and rank_counts[r])
        return pack(7, q, kicker)

    trips = [r for r in range(12, -1, -1) if rank_counts[r] >= 3]
    pairs_or_better = [r for r in range(12, -1, -1) if rank_counts[r] >= 2]
    if trips:
        t = trips[0]
        other_pair = next((r for r in pairs_or_better if r != t), None)
        if other_pair is not None:
            return pack(6, t, other_pair)

    flushes = []
    for suit in range(4):
        if suit_masks[suit].bit_count() >= 5:
            ranks = [r for r in range(12, -1, -1) if (suit_masks[suit] >> r) & 1][:5]
            flushes.append(ranks)
    if flushes:
        return pack(5, *max(flushes))

    straight = STRAIGHT_TABLE[all_mask]
    if straight:
        return (4 << 24) | (straight << 16)

    if trips:
        t = trips[0]
        kickers = [r for r in range(12, -1, -1) if r != t and rank_counts[r]][:2]
        return pack(3, t, *kickers)

    pairs = [r for r in range(12, -1, -1) if rank_counts[r] >= 2]
    if len(pairs) >= 2:
        p1, p2 = pairs[:2]
        kicker = next(r for r in range(12, -1, -1) if r not in (p1, p2) and rank_counts[r])
        return pack(2, p1, p2, kicker)
    if pairs:
        p = pairs[0]
        kickers = [r for r in range(12, -1, -1) if r != p and rank_counts[r]][:3]
        return pack(1, p, *kickers)

    high = [r for r in range(12, -1, -1) if rank_counts[r]][:5]
    return pack(0, *high)
