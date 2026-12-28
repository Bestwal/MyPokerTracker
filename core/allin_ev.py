import itertools
import random
import re
from config import FULL_DECK
from core.poker_math import card_id, fast_hand_rank, money

ALLIN_RE = re.compile(r"(?:all[ -]?in|олл[ -]?ин)", re.I)
EQUITY_CACHE = {}
MAX_CACHE_SIZE = 50000


def equity_vs_opponents(hero, opponents, board, seed_text):
    cache_key = (tuple(sorted(hero)), tuple(sorted(tuple(sorted(o)) for o in opponents)), tuple(board))
    if cache_key in EQUITY_CACHE:
        return EQUITY_CACHE[cache_key]

    try:
        board_ids = [card_id(x) for x in board]
        hero_ids = [card_id(x) for x in hero]
        opp_ids = [[card_id(x) for x in h] for h in opponents]
    except (ValueError, KeyError, IndexError):
        return None

    known = hero_ids + [c for h in opp_ids for c in h] + board_ids
    known_set = set(known)
    if (
        len(known_set) != len(known)
        or len(hero_ids) != 2
        or any(len(h) != 2 for h in opp_ids)
        or len(board_ids) not in (0, 3, 4, 5)
    ):
        return None

    deck = [c for c in FULL_DECK if c not in known_set]
    need = 5 - len(board_ids)

    if len(board_ids) >= 3:
        runouts = itertools.combinations(deck, need)
    else:
        rng = random.Random(sum(map(ord, seed_text)))
        runouts = (rng.sample(deck, need) for _ in range(3000))

    score = 0.0
    count = 0
    for extra in runouts:
        final_board = board_ids + list(extra)
        h_rank = fast_hand_rank(hero_ids + final_board)
        best = h_rank
        winners = 1
        hero_is_best = True
        for opp in opp_ids:
            o_rank = fast_hand_rank(opp + final_board)
            if o_rank > best:
                hero_is_best = False
                break
            elif o_rank == best:
                winners += 1
        if hero_is_best:
            score += 1.0 / winners
        count += 1

    res = (score / count) if count else None
    if len(EQUITY_CACHE) >= MAX_CACHE_SIZE:
        EQUITY_CACHE.clear()
    EQUITY_CACHE[cache_key] = res
    return res


def calculate_allin_ev(raw, hero_cards, hero_invested, uncalled, hero_name="Hero"):
    if not raw or not hero_cards or not ALLIN_RE.search(raw):
        return None
    lines = raw.splitlines()
    if not lines:
        return None

    is_pk = lines[0].lstrip().startswith("Hand #")
    shown = {}
    card_pair = r"([2-9TJQKA][shdc])\s+([2-9TJQKA][shdc])"
    for line in lines:
        m = re.match(r"^(.+?):?\s+(?:shows|mucks)\s*\[" + card_pair + r"\]", line)
        if m and m.group(1).strip() != hero_name:
            shown[m.group(1).strip()] = [m.group(2), m.group(3)]
            continue
        m = re.match(r"^Seat\s+\d+:\s*(.*?)\s+(?:\([^)]*\)\s*)?(?:showed|mucked)\s*\[" + card_pair + r"\]", line)
        if m and m.group(1).strip() != hero_name:
            shown[m.group(1).strip()] = [m.group(2), m.group(3)]

    contributions = {}
    street_commit = {}
    folded = set()
    allin_events = {}
    payment_events = {}
    board = []
    hero_cards_list = hero_cards.split()
    action_re = re.compile(
        r"^(.+?):?\s+(posts (?:the )?(?:small blind|big blind|missed blind|ante|straddle|button blind)|folds|checks|calls|bets|raises)\b(?:\s+\$([\d.,]+))?(?:\s+to\s+\$([\d.,]+))?(.*)$",
        re.I,
    )

    for event, line in enumerate(lines):
        if line.startswith("*** SUMMARY"):
            break
        bm = re.match(r"^\*\*\*\s+(?:(?:FIRST|SECOND|THIRD)\s+)?(FLOP|TURN|RIVER)\s+\*\*\*\s*(.*)$", line)
        if bm:
            cards_here = re.findall(r"[2-9TJQKA][shdc]", bm.group(2))
            if bm.group(1) == "FLOP":
                board = cards_here[-3:]
            elif bm.group(1) == "TURN" and len(board) == 3 and cards_here:
                board.append(cards_here[-1])
            elif bm.group(1) == "RIVER" and len(board) == 4 and cards_here:
                board.append(cards_here[-1])
            street_commit = {p: 0.0 for p in contributions}
            continue
        am = action_re.match(line)
        if not am:
            continue
        player, action, amount_s, to_s, suffix = am.groups()
        player = player.strip()
        action = action.lower()
        amount = money(amount_s) if amount_s else 0.0
        to_amount = money(to_s) if to_s else 0.0
        contributions.setdefault(player, 0.0)
        street_commit.setdefault(player, 0.0)

        previous = contributions[player]
        if action.startswith("posts ") or action in ("calls", "bets"):
            contributions[player] += amount
            if "ante" not in action:
                street_commit[player] += amount
        elif action == "raises":
            paid = max(0.0, to_amount - street_commit[player]) if to_s else amount
            contributions[player] += paid
            street_commit[player] += paid
        elif action == "folds":
            folded.add(player)

        if contributions[player] > previous:
            payment_events.setdefault(player, []).append((event, tuple(board), contributions[player]))
        if ALLIN_RE.search(suffix):
            allin_events[player] = (event, tuple(board))

    if not allin_events or hero_name in folded:
        return None

    for m in re.finditer(r"Uncalled bet \(\$([\d.,]+)\) returned to (.+)", raw):
        amount, player = money(m.group(1)), m.group(2).strip()
        contributions[player] = max(0.0, contributions.get(player, 0.0) - amount)

    contributions[hero_name] = max(0.0, hero_invested - uncalled)

    tp = re.search(r"Total pot \$([\d.,]+)\s*\|\s*Rake \$([\d.,]+)(.*)", raw)
    if not tp:
        return None
    pot_val, rake = money(tp.group(1)), money(tp.group(2))
    extras = sum(money(v) for v in re.findall(r"(?:JP\s*Fee|Jackpot|Bingo|Fortune|Tax|Cash\s*Drop)\s*\$([\d.,]+)", tp.group(3), re.I))
    if is_pk:
        net_pot = pot_val
        total_pot = net_pot + rake + extras
    else:
        total_pot = pot_val
        net_pot = max(0.0, total_pot - rake - extras)

    if total_pot <= 0 or contributions.get(hero_name, 0.0) <= 0:
        return None

    levels = sorted({v for v in contributions.values() if v > 0})
    prev = 0.0
    layers = []
    for level in levels:
        contributors = [p for p, v in contributions.items() if v >= level - 1e-8]
        amount = (level - prev) * len(contributors)
        if amount > 0:
            layers.append((level, amount, contributors))
        prev = level

    raw_layers_total = sum(amount for _, amount, _ in layers)
    if raw_layers_total <= 0:
        return None
    scale = total_pot / raw_layers_total
    expected_return = 0.0
    has_contested_allin = False

    for level, layer_amount, contributors in layers:
        if hero_name not in contributors:
            continue
        eligible = [p for p in contributors if p not in folded]
        if hero_name not in eligible:
            continue
        opponents = [p for p in eligible if p != hero_name]
        if any(p not in shown for p in opponents):
            return None
        opp_cards = [shown[p] for p in opponents]
        board_at_event = board
        locks = [allin_events[p] for p in eligible if p in allin_events]
        if opponents and locks:
            has_contested_allin = True
            events = [min(locks)]
            for player in eligible:
                matched = next((e for e in payment_events.get(player, ()) if e[2] >= level - 1e-8), None)
                if matched is None:
                    return None
                events.append(matched[:2])
            _, board_at_event = max(events)
        equity = equity_vs_opponents(hero_cards_list, opp_cards, board_at_event, lines[0]) if opp_cards else 1.0
        if equity is None:
            return None
        scaled_layer = layer_amount * scale
        layer_net = scaled_layer * (net_pot / total_pot)
        expected_return += equity * layer_net

    if not has_contested_allin:
        return None
    return round(expected_return - contributions[hero_name], 4)
