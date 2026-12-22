#!/usr/bin/env python3
"""Офлайн-трекер раздач GGPoker — Mytracker v1.1 (Этап 1).
Запуск: python Mytracker.py  ->  откроется http://127.0.0.1:8766"""
from collections import defaultdict
from contextlib import closing
import glob, html, itertools, os, random, re, sqlite3, time, webbrowser
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, quote, urlencode, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "tracker.db")
PORT = 8766
ORDER = ["BTN", "CO", "HJ", "UTG", "SB", "BB", "BTN/SB"]
HAND_RANKS = ["A", "K", "Q", "J", "T", "9", "8", "7", "6", "5", "4", "3", "2"]

H_RE = re.compile(r"Poker Hand #(\w+): Hold'em No Limit \(\$([\d.,]+)/\$([\d.,]+)\) - (\S+ \S+)")
T_RE = re.compile(r"Table '([^']+)' \d+-max Seat #(\d+) is the button")
S_RE = re.compile(r"^Seat (\d+): (\S+) \(\$")
A_RE = re.compile(r"^(\S+): (posts small blind|posts big blind|posts missed blind|folds|checks|calls|bets|raises|shows)\b(?: \$([\d.,]+))?(?: to \$([\d.,]+))?")
ALLIN_RE = re.compile(r"(?:all[ -]?in|олл[ -]?ин)", re.I)

KEYS = [
    "id", "room", "hero", "ts", "tbl", "sb", "bb", "pos", "cards", "net",
    "vpip", "pfr", "tb", "tbo", "f3", "f3o", "flop", "sd", "won", "rake",
    "cbf_ip", "cbf_ip_o", "cbf_oop", "cbf_oop_o",
    "cbt_ip", "cbt_ip_o", "cbt_oop", "cbt_oop_o", "ev_net", "raw"
]

RANKS = {r: i for i, r in enumerate("23456789TJQKA", 0)}
SUITS = {"s": 0, "h": 1, "d": 2, "c": 3}
FULL_DECK = [(r, s) for r in range(13) for s in range(4)]
EQUITY_CACHE = {}
MAX_CACHE_SIZE = 50000

STRAIGHT_TABLE = [0] * 8192
for mask in range(8192):
    best_s = 0
    for top in range(12, 3, -1):
        if ((mask >> (top - 4)) & 0x1F) == 0x1F:
            best_s = top + 2
            break
    if not best_s and (mask & 0x100F) == 0x100F:
        best_s = 5
    STRAIGHT_TABLE[mask] = best_s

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

def equity_vs_opponents(hero, opponents, board, seed_text):
    cache_key = (tuple(sorted(hero)), tuple(sorted(tuple(sorted(o)) for o in opponents)), tuple(board))
    if cache_key in EQUITY_CACHE:
        return EQUITY_CACHE[cache_key]

    try:
        board_ids = [card_id(x) for x in board]
        hero_ids = [card_id(x) for x in hero]
        opp_ids = [[card_id(x) for x in h] for h in opponents]
    except ValueError:
        return None

    known = hero_ids + [c for h in opp_ids for c in h] + board_ids
    known_set = set(known)
    if len(known_set) != len(known) or len(hero_ids) != 2 or any(len(h) != 2 for h in opp_ids) or len(board_ids) not in (0, 3, 4):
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

def calculate_allin_ev(raw, hero_cards, hero_invested, uncalled):
    if not raw or not hero_cards or not ALLIN_RE.search(raw):
        return None
    lines = raw.splitlines()
    if not lines:
        return None

    shown = {}
    card_pair = r"([2-9TJQKA][shdc])\s+([2-9TJQKA][shdc])"
    for line in lines:
        m = re.match(r"^(.+?):\s*(?:shows|mucks)\s*\[" + card_pair + r"\]", line)
        if m and m.group(1).strip() != "Hero":
            shown[m.group(1).strip()] = [m.group(2), m.group(3)]
            continue
        m = re.match(r"^Seat\s+\d+:\s*(.*?)\s+(?:\([^)]*\)\s*)?(?:showed|mucked)\s*\[" + card_pair + r"\]", line)
        if m and m.group(1).strip() != "Hero":
            shown[m.group(1).strip()] = [m.group(2), m.group(3)]

    contributions = {}
    street_commit = {}
    folded = set()
    allin_players = set()
    hero_involved = False
    board_at_event = []
    board = []
    hero_cards_list = hero_cards.split()
    action_re = re.compile(r"^(.+?):\s+(posts (?:small blind|big blind|missed blind|ante|straddle|button blind)|folds|checks|calls|bets|raises)\b(?:\s+\$([\d.,]+))?(?:\s+to\s+\$([\d.,]+))?(.*)$", re.I)

    for line in lines:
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
        player, action, amount_s, to_s, _ = am.groups()
        player = player.strip()
        action = action.lower()
        amount = money(amount_s) if amount_s else 0.0
        to_amount = money(to_s) if to_s else 0.0
        contributions.setdefault(player, 0.0)
        street_commit.setdefault(player, 0.0)

        if action.startswith("posts ") or action in ("calls", "bets"):
            contributions[player] += amount
            street_commit[player] += amount
        elif action == "raises":
            paid = max(0.0, to_amount - street_commit[player]) if to_s else amount
            contributions[player] += paid
            street_commit[player] += paid
        elif action == "folds":
            folded.add(player)

        is_allin = bool(ALLIN_RE.search(line))
        if is_allin:
            allin_players.add(player)

        if player == "Hero" and is_allin:
            hero_involved = True
            board_at_event = list(board)
        elif player == "Hero" and action == "calls" and allin_players - {"Hero"}:
            hero_involved = True
            board_at_event = list(board)

    if not hero_involved or "Hero" in folded:
        return None

    for m in re.finditer(r"Uncalled bet \(\$([\d.,]+)\) returned to (.+)", raw):
        amount, player = money(m.group(1)), m.group(2).strip()
        contributions[player] = max(0.0, contributions.get(player, 0.0) - amount)

    contributions["Hero"] = max(0.0, hero_invested - uncalled)
    if len(board_at_event) not in (0, 3, 4):
        return None

    tp = re.search(r"Total pot \$([\d.,]+)\s*\|\s*Rake \$([\d.,]+)(.*)", raw)
    if not tp:
        return None
    total_pot, rake = money(tp.group(1)), money(tp.group(2))
    extras = sum(money(v) for v in re.findall(r"(?:Jackpot|Bingo|Fortune|Tax) \$([\d.,]+)", tp.group(3)))
    if total_pot <= 0 or contributions.get("Hero", 0.0) <= 0:
        return None

    levels = sorted({v for v in contributions.values() if v > 0})
    prev = 0.0
    layers = []
    for level in levels:
        contributors = [p for p, v in contributions.items() if v >= level - 1e-8]
        amount = (level - prev) * len(contributors)
        if amount > 0:
            layers.append((amount, contributors))
        prev = level

    raw_layers_total = sum(x[0] for x in layers)
    if raw_layers_total <= 0:
        return None
    scale = total_pot / raw_layers_total
    net_pot = max(0.0, total_pot - rake - extras)
    expected_return = 0.0
    hero_total_eligible = 0.0

    for layer_amount, contributors in layers:
        if "Hero" not in contributors:
            continue
        eligible = [p for p in contributors if p not in folded]
        if "Hero" not in eligible:
            continue
        opponents = [p for p in eligible if p != "Hero"]
        if any(p not in shown for p in opponents):
            return None
        opp_cards = [shown[p] for p in opponents]
        equity = equity_vs_opponents(hero_cards_list, opp_cards, board_at_event, lines[0]) if opp_cards else 1.0
        if equity is None:
            return None
        scaled_layer = layer_amount * scale
        layer_net = scaled_layer * (net_pot / total_pot)
        expected_return += equity * layer_net
        hero_total_eligible += scaled_layer

    if hero_total_eligible <= 0:
        return None
    return round(expected_return - contributions["Hero"], 4)

def parse_hand(t, calculate_ev=True):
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
    cbet = {"cbf_ip": 0, "cbf_ip_o": 0, "cbf_oop": 0, "cbf_oop_o": 0,
            "cbt_ip": 0, "cbt_ip_o": 0, "cbt_oop": 0, "cbt_oop_o": 0}
    active = set(seats)
    ordered = sorted(seats)
    if button in ordered:
        bi = ordered.index(button)
        post_order = ordered[bi+1:] + ordered[:bi+1]
    else:
        post_order = ordered

    def hero_is_ip():
        if hero_seat not in post_order:
            return False
        hi = post_order.index(hero_seat)
        return any(seat in active and seat != hero_seat for seat in post_order[hi+1:])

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
                hero_cbet_flop = (act == "bets")
            elif street == "turn" and preflop_aggressor == "Hero" and hero_cbet_flop and not street_bet_seen and act in ("bets", "checks"):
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

    tp = re.search(r"Total pot \$([\d.,]+) \| Rake \$([\d.,]+)", t)
    rake = money(tp.group(2)) * (inv - unc) / money(tp.group(1)) if tp and money(tp.group(1)) else 0.0
    raw = t.strip()
    net = round(coll - inv + unc, 2)
    ev_net = calculate_allin_ev(raw, cards, inv, unc) if calculate_ev else None
    result = dict(
        id=m.group(1), room="GGPoker", hero="Hero", ts=m.group(4), tbl=tm.group(1),
        sb=money(m.group(2)), bb=money(m.group(3)), pos=pos,
        cards=cards, net=net, vpip=vpip, pfr=pfr, tb=tb, tbo=tbo,
        f3=f3, f3o=f3o, flop=flop, sd=int(not folded and shows > 0), won=int(coll > 0),
        rake=round(rake, 3), ev_net=ev_net, raw=raw
    )
    result.update(cbet)
    return result

def db():
    c = sqlite3.connect(DB, timeout=30.0)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA synchronous=NORMAL")
    c.execute("CREATE TABLE IF NOT EXISTS hands(id TEXT PRIMARY KEY, room TEXT DEFAULT 'GGPoker', hero TEXT DEFAULT 'Hero',"
              " ts TEXT, tbl TEXT, sb REAL, bb REAL, pos TEXT,"
              " cards TEXT, net REAL, vpip INT, pfr INT, tb INT, tbo INT, f3 INT, f3o INT, flop INT, sd INT,"
              " won INT, rake REAL, cbf_ip INT DEFAULT 0, cbf_ip_o INT DEFAULT 0, cbf_oop INT DEFAULT 0,"
              " cbf_oop_o INT DEFAULT 0, cbt_ip INT DEFAULT 0, cbt_ip_o INT DEFAULT 0, cbt_oop INT DEFAULT 0,"
              " cbt_oop_o INT DEFAULT 0, ev_net REAL, raw TEXT)")
    existing = {r[1] for r in c.execute("PRAGMA table_info(hands)")}
    additions = {
        "room": "TEXT DEFAULT 'GGPoker'",
        "hero": "TEXT DEFAULT 'Hero'",
        "sb": "REAL",
        "cbf_ip": "INT DEFAULT 0", "cbf_ip_o": "INT DEFAULT 0",
        "cbf_oop": "INT DEFAULT 0", "cbf_oop_o": "INT DEFAULT 0",
        "cbt_ip": "INT DEFAULT 0", "cbt_ip_o": "INT DEFAULT 0",
        "cbt_oop": "INT DEFAULT 0", "cbt_oop_o": "INT DEFAULT 0",
        "ev_net": "REAL"
    }
    for name, decl in additions.items():
        if name not in existing:
            c.execute("ALTER TABLE hands ADD COLUMN %s %s" % (name, decl))
    c.execute("UPDATE hands SET room='GGPoker' WHERE room IS NULL OR room=''")
    c.execute("UPDATE hands SET hero='Hero' WHERE hero IS NULL OR hero=''")
    c.execute("UPDATE hands SET sb=ROUND(bb/2.0, 4) WHERE sb IS NULL AND bb IS NOT NULL")
    c.execute("CREATE INDEX IF NOT EXISTS idx_hands_ts ON hands(ts)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_hands_profile ON hands(room, hero, ts)")
    return c

def recalculate_ev_only():
    with closing(db()) as c:
        c.execute("UPDATE hands SET ev_net=NULL")
        candidates = c.execute("SELECT id, raw FROM hands WHERE raw IS NOT NULL").fetchall()
        updates = []
        allin_count = 0
        for row in candidates:
            raw = row["raw"] or ""
            if not ALLIN_RE.search(raw):
                continue
            allin_count += 1
            parsed = parse_hand(raw, calculate_ev=True)
            value = parsed["ev_net"] if parsed else None
            updates.append((value, row["id"]))
        if updates:
            c.executemany("UPDATE hands SET ev_net=? WHERE id=?", updates)
        c.commit()
        return allin_count, sum(1 for value, _ in updates if value is not None)

def import_path(path):
    path = os.path.abspath(os.path.expanduser(path.strip().strip('"')))
    files = [path] if os.path.isfile(path) else glob.glob(os.path.join(path, "**", "*.txt"), recursive=True)
    with closing(db()) as c:
        existing_ids = {r[0] for r in c.execute("SELECT id FROM hands").fetchall()}
        seen, new = 0, 0
        batch = []
        sql = "INSERT OR IGNORE INTO hands (" + ",".join(KEYS) + ") VALUES (%s)" % ",".join("?" * len(KEYS))

        for f in files:
            with open(f, encoding="utf-8", errors="ignore") as fp:
                txt = fp.read()
            for part in re.split(r"(?m)^(?=Poker Hand #)", txt):
                if not part.strip().startswith("Poker Hand #"):
                    continue
                seen += 1
                m = H_RE.match(part.lstrip())
                if m and m.group(1) in existing_ids:
                    continue
                h = parse_hand(part, calculate_ev=True)
                if h:
                    existing_ids.add(h["id"])
                    batch.append([h[k] for k in KEYS])
                    if len(batch) >= 500:
                        c.executemany(sql, batch)
                        new += len(batch)
                        batch.clear()
        if batch:
            c.executemany(sql, batch)
            new += len(batch)
        c.commit()
        return len(files), seen, new
def stats(rows):
    n = len(rows)
    if not n:
        return None
    s = lambda k: sum((r[k] or 0) for r in rows)
    pc = lambda a, b: 100 * a / b if b else 0.0
    flop, sd = s("flop"), s("sd")
    won_flop = sum(r["won"] for r in rows if r["flop"])
    won_sd = sum(r["won"] for r in rows if r["sd"])
    ev_rows = [r for r in rows if r["ev_net"] is not None]
    net_sum = s("net")
    profit_ev = net_sum + sum(r["ev_net"] - r["net"] for r in ev_rows)
    ev_bb100 = sum(((r["ev_net"] if r["ev_net"] is not None else r["net"]) / r["bb"]) for r in rows if r["bb"]) / n * 100
    return dict(
        n=n, net=net_sum, profit_ev=profit_ev, rake=s("rake"),
        rake_bb100=(sum((r["rake"] or 0) / r["bb"] for r in rows if r["bb"]) / n * 100),
        bb100=sum(r["net"] / r["bb"] for r in rows if r["bb"]) / n * 100,
        ev_bb100=ev_bb100,
        vpip=pc(s("vpip"), n), pfr=pc(s("pfr"), n), tb=pc(s("tb"), s("tbo")), f3=pc(s("f3"), s("f3o")),
        cbf_ip=pc(s("cbf_ip"), s("cbf_ip_o")), cbf_oop=pc(s("cbf_oop"), s("cbf_oop_o")),
        cbt_ip=pc(s("cbt_ip"), s("cbt_ip_o")), cbt_oop=pc(s("cbt_oop"), s("cbt_oop_o")),
        wtsd=pc(sd, flop), wwsf=pc(won_flop, flop), wsd=pc(won_sd, sd),
        sd_bb1000=sum((r["net"] / r["bb"]) for r in rows if r["sd"] and r["bb"]) / n * 1000,
        nsd_bb1000=sum((r["net"] / r["bb"]) for r in rows if not r["sd"] and r["bb"]) / n * 1000
    )

CSS = """:root{--bg:#f3f2ee;--fg:#1d2420;--mut:#68716b;--line:#d5d7d0;--felt:#1f5c3f;--neg:#a8372c;--blue:#2a63b5;--ev:#e0ad18;--card:#fff}
@media(prefers-color-scheme:dark){:root{--bg:#141a17;--fg:#e4e8e3;--mut:#8f9a93;--line:#2c3631;--felt:#5fbf8c;--neg:#e0766a;--blue:#6aa5f0;--ev:#f2c94c;--card:#1b231f}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,Segoe UI,sans-serif}
main{max-width:1160px;margin:0 auto;padding:20px 16px 60px}h1{font-size:22px;margin:0 0 4px}h2{font-size:16px;margin:26px 0 8px}
a{color:var(--felt)}nav{display:flex;flex-wrap:wrap;gap:14px;align-items:center;margin-bottom:8px}
.mut{color:var(--mut)}.neg{color:var(--neg)}.pos{color:var(--felt)}.blue{color:var(--blue)}
table{border-collapse:collapse;width:100%;background:var(--card);border:1px solid var(--line);font-size:13px}
th,td{padding:7px 8px;text-align:right;border-bottom:1px solid var(--line);white-space:nowrap}th:first-child,td:first-child{text-align:left}
th{font-weight:600;color:var(--mut);font-size:12px;white-space:normal}.wrap{overflow-x:auto}
tr.total-row td{font-weight:700;border-top:2px solid var(--line);background:rgba(127,127,127,.06)}
tr.active-stake td:first-child a{font-weight:700;text-decoration:underline}
form{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin:10px 0}
input,select,button{font:inherit;padding:6px 10px;border:1px solid var(--line);background:var(--card);color:var(--fg);border-radius:4px}
input[type=text]{flex:1;min-width:220px}button{background:var(--felt);color:var(--bg);border-color:var(--felt);cursor:pointer;font-weight:600}
button.sec{background:var(--card);color:var(--fg);border-color:var(--line)}
pre{background:var(--card);border:1px solid var(--line);padding:12px;overflow-x:auto;font-size:13px}
.msg{background:var(--card);border-left:3px solid var(--felt);padding:8px 12px;margin:10px 0}
svg{width:100%;height:auto;background:var(--card);border:1px solid var(--line)}
.summary{margin-top:16px}.summary-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px}
.summary-grid>div{background:var(--card);border:1px solid var(--line);padding:12px;border-radius:6px;min-width:0}
.summary-grid span{display:block;color:var(--mut);font-size:13px}.summary-grid strong{display:block;font-size:19px;margin-top:5px}
@media(max-width:650px){.summary-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
.chart-switch{margin:4px 0}.chart-switch a,.btn-link{display:inline-block;padding:5px 10px;border:1px solid var(--line);border-radius:5px;text-decoration:none;background:var(--card);color:var(--fg);font-size:13px}
.chart-switch a.selected,.btn-link.selected{background:var(--felt);color:#fff;border-color:var(--felt);font-weight:600}
.chart-legend{font-size:13px}
.toolbar{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px;margin:10px 0 14px;padding:10px 12px;background:var(--card);border:1px solid var(--line);border-radius:6px}
.period-switch{display:flex;flex-wrap:wrap;align-items:center;gap:6px}
.period-switch a{display:inline-block;padding:5px 9px;border:1px solid var(--line);border-radius:5px;text-decoration:none;font-size:13px}
.period-switch a.selected{background:var(--felt);color:#fff;border-color:var(--felt)}
.matrix-bar{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin:14px 0 10px}
.matrix-grid{display:grid;grid-template-columns:repeat(13,minmax(56px,1fr));gap:3px;background:#111;padding:6px;border-radius:6px;overflow-x:auto}
.m-cell{display:flex;flex-direction:column;align-items:center;justify-content:center;padding:5px 2px;border-radius:3px;text-decoration:none;color:#f5f5f5;min-height:46px;border:1px solid rgba(255,255,255,.08)}
.m-cell.pair{border:1.5px solid rgba(255,255,255,.78)}
.m-cell:hover{outline:2px solid #fff;z-index:2}
.m-combo{font-weight:700;font-size:12px;line-height:1.15}
.m-val{font-size:11px;line-height:1.15;margin-top:2px;opacity:.95}
.m-cnt{font-size:9px;opacity:.7}"""

def build_url(path, **params):
    clean = {k: v for k, v in params.items() if v not in ("", None)}
    return path + ("?" + urlencode(clean) if clean else "")

def page(body, room="", hero=""):
    stat_href = build_url("/", room=room, hero=hero)
    hands_href = build_url("/hands", room=room, hero=hero)
    return ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            "<title>MyPokerTracker</title><style>%s</style><main><h1>MyPokerTracker</h1>"
            "<nav><a href='%s'>Статистика</a><a href='%s'>Раздачи</a></nav>%s</main>"
            % (CSS, html.escape(stat_href, quote=True), html.escape(hands_href, quote=True), body))

def cls(x):
    return "neg" if x < 0 else "pos"

def fmt_cards(c):
    return c.replace("s", "♠").replace("h", "♥").replace("d", "♦").replace("c", "♣")

def stat_row(label_html, s, row_cls=""):
    tr_attr = (" class='%s'" % row_cls) if row_cls else ""
    cells = [
        label_html,
        str(s["n"]),
        "<span class='%s'>%+.2f</span>" % (cls(s["net"]), s["net"]),
        "<span class='%s'>%+.1f</span>" % (cls(s["bb100"]), s["bb100"]),
        "<span class='%s'>%+.2f</span>" % (cls(s["profit_ev"]), s["profit_ev"]),
        "<span class='%s'>%+.1f</span>" % (cls(s["ev_bb100"]), s["ev_bb100"]),
        "%.2f" % s["rake"],
        "%.2f" % s["rake_bb100"],
        "%.1f%%" % s["vpip"],
        "%.1f%%" % s["pfr"],
        "%.1f%%" % s["tb"],
        "%.1f%%" % s["f3"],
        "%.1f%%" % s["cbf_ip"],
        "%.1f%%" % s["cbf_oop"],
        "%.1f%%" % s["cbt_ip"],
        "%.1f%%" % s["cbt_oop"],
        "%.1f%%" % s["wtsd"],
        "%.1f%%" % s["wwsf"],
        "%.1f%%" % s["wsd"],
    ]
    return "<tr%s>" % tr_attr + "".join("<td>%s</td>" % x for x in cells) + "</tr>"

def hand_matrix_html(rows, mode="profit", room="", hero="", period="24h", stake=""):
    if mode not in ("profit", "ev"):
        return ""
    agg = defaultdict(lambda: {"n": 0, "net": 0.0, "ev": 0.0, "bb": 0.0})
    for r in rows:
        combo = normalize_combo(r["cards"])
        if not combo:
            continue
        d = agg[combo]
        d["n"] += 1
        d["net"] += r["net"] or 0.0
        ev_v = r["ev_net"] if r["ev_net"] is not None else (r["net"] or 0.0)
        d["ev"] += ev_v
        if r["bb"]:
            d["bb"] += (ev_v if mode == "ev" else (r["net"] or 0.0)) / r["bb"]

    vals = [abs(d["ev"] if mode == "ev" else d["net"]) for d in agg.values() if d["n"] > 0]
    max_abs = max(vals) if vals else 1.0
    if max_abs <= 0:
        max_abs = 1.0

    cells = []
    for i, r1 in enumerate(HAND_RANKS):
        for j, r2 in enumerate(HAND_RANKS):
            if i == j:
                combo, is_pair = r1 + r2, True
            elif i < j:
                combo, is_pair = r1 + r2 + "s", False
            else:
                combo, is_pair = r2 + r1 + "o", False

            d = agg[combo]
            cnt = d["n"]
            val = (d["ev"] if mode == "ev" else d["net"]) if cnt else 0.0
            bb100 = (d["bb"] / cnt * 100) if cnt else 0.0

            if cnt == 0:
                bg = "#262928"
            elif val > 0:
                ratio = min(1.0, (val / max_abs) ** 0.55)
                bg = "rgb(%d,%d,%d)" % (int(42 - 14 * ratio), int(75 + 78 * ratio), int(45 - 12 * ratio))
            elif val < 0:
                ratio = min(1.0, (abs(val) / max_abs) ** 0.55)
                bg = "rgb(%d,%d,%d)" % (int(82 + 88 * ratio), int(46 - 14 * ratio), int(46 - 14 * ratio))
            else:
                bg = "#3b3f3d"

            val_str = ("$%+.2f" % val) if cnt else "—"
            tip = "%s | Рук: %d | Профит: $%+.2f | EV: $%+.2f | %+.1f bb/100" % (
                combo, cnt, d["net"], d["ev"], bb100
            )
            href = build_url("/hands", room=room, hero=hero, period=period, stake=stake, combo=combo)
            pair_cls = " pair" if is_pair else ""
            cells.append(
                "<a class='m-cell%s' href='%s' style='background:%s' title='%s'>"
                "<span class='m-combo'>%s</span>"
                "<span class='m-val'>%s</span>"
                "<span class='m-cnt'>%d</span>"
                "</a>"
                % (pair_cls, html.escape(href, quote=True), bg, html.escape(tip, quote=True),
                   combo, val_str, cnt)
            )
    title = "Матрица стартовых рук — %s" % ("All-in EV ($)" if mode == "ev" else "Фактический профит ($)")
    return "<h2>%s</h2><div class='matrix-grid'>%s</div>" % (title, "".join(cells))

def graph(rows, unit="$", period="24h", room="", hero="", stake="", matrix=""):
    unit = "usd" if unit in ("$", "usd") else "bb"
    if not rows:
        return ""
    tot, sdw, nsd, ev_values = [], [], [], []
    t = a = b = ev_total = 0.0
    ev_seen = False

    for r in rows:
        bb = r["bb"] or 1.0
        v = r["net"] if unit == "usd" else r["net"] / bb
        t += v
        if r["sd"]:
            a += v
        else:
            b += v
        if r["ev_net"] is not None:
            ev_total += r["ev_net"] if unit == "usd" else r["ev_net"] / bb
            ev_seen = True
        else:
            ev_total += v
        tot.append(t)
        sdw.append(a)
        nsd.append(b)
        ev_values.append(ev_total)

    step = max(1, len(rows) // 700)
    series = [(tot, "--felt", "Итог"), (sdw, "--blue", "Шоудаун"), (nsd, "--neg", "Без шоудауна")]
    if ev_seen:
        series.append((ev_values, "--ev", "All-in EV"))

    allv = [v for sr, _, _ in series for v in sr[::step]]
    lo, hi = min(0.0, min(allv)), max(0.0, max(allv))
    span = (hi - lo) or 1.0

    left, right, top, bottom = 58, 750, 18, 188
    plot_w, plot_h = right - left, bottom - top
    y = lambda v: bottom - plot_h * (v - lo) / span
    x = lambda i: left + plot_w * i / max(1, len(rows) - 1)

    ticks = [lo + span * i / 4 for i in range(5)]
    grid = []
    for value in ticks:
        yy = y(value)
        label = ("$" if unit == "usd" else "") + ("%.2f" % value if unit == "usd" else "%.0f" % value)
        grid.append(
            "<line x1='%d' x2='%d' y1='%.1f' y2='%.1f' stroke='var(--line)'/>"
            "<text x='%d' y='%.1f' text-anchor='end' fill='var(--mut)' font-size='11'>%s</text>"
            % (left, right, yy, yy, right + 43, yy + 4, label)
        )

    zero_y = y(0)
    zero_line = (
        "<line x1='%d' x2='%d' y1='%.1f' y2='%.1f' stroke='var(--fg)' stroke-width='1.5' stroke-dasharray='5 4' opacity='.8'/>"
        "<text x='%d' y='%.1f' text-anchor='end' fill='var(--fg)' font-size='11' font-weight='700' style='paint-order:stroke;stroke:var(--card);stroke-width:4px;stroke-linejoin:round'>0</text>"
        % (left, right, zero_y, zero_y, right - 5, max(top + 11, min(bottom - 3, zero_y - 5)))
    )
    lines = []
    n_rows = len(rows)
    for values, col, _ in series:
        pts = []
        for idx in range(0, n_rows, step):
            pts.append("%.1f,%.1f" % (x(idx), y(values[idx])))
        if (n_rows - 1) % step != 0:
            pts.append("%.1f,%.1f" % (x(n_rows - 1), y(values[-1])))
        lines.append("<polyline fill='none' stroke='var(%s)' stroke-width='2' points='%s'/>" % (col, " ".join(pts)))

    x_ticks = []
    interval = max(1000, int(round((n_rows / 5) / 1000)) * 1000)
    indices = list(range(0, n_rows, interval))
    if not indices or indices[-1] != n_rows - 1:
        indices.append(n_rows - 1)
    for idx in indices:
        x_ticks.append("<text x='%.1f' y='205' text-anchor='middle' fill='var(--mut)' font-size='10'>%d</text>" % (x(idx), idx + 1))

    legend_items = ["<span style='color:var(%s)'>■</span> %s" % (c, name) for _, c, name in series]
    if not ev_seen:
        legend_items.append("<span style='color:var(--mut)'>■</span> All-in EV: нажмите «Пересчитать EV»")
    legend = " &nbsp; ".join(legend_items)

    usd_url = build_url("/", room=room, hero=hero, period=period, unit="$", stake=stake, matrix=matrix)
    bb_url = build_url("/", room=room, hero=hero, period=period, unit="bb", stake=stake, matrix=matrix)
    toggle = (
        "<p class='chart-switch'>Единицы: "
        "<a class='%s' href='%s'>$</a> · "
        "<a class='%s' href='%s'>bb</a></p>"
        % ("selected" if unit == "usd" else "", html.escape(usd_url, quote=True),
           "selected" if unit == "bb" else "", html.escape(bb_url, quote=True))
    )
    ylabel = "Выигрыш, bb" if unit == "bb" else "Выигрыш, $"
    return (
        "<h2>График выигрыша%s</h2>%s"
        "<p class='mut chart-legend'>%s</p>"
        "<svg viewBox='0 0 800 222' role='img' aria-label='%s'>"
        "%s%s%s%s"
        "<text x='404' y='220' text-anchor='middle' fill='var(--mut)' font-size='11'>Номер раздачи</text>"
        "<text x='8' y='12' fill='var(--mut)' font-size='11'>%s</text>"
        "</svg>"
        % (" (" + html.escape(stake) + ")" if stake else "", toggle, legend, ylabel,
           "".join(grid), zero_line, "".join(lines), "".join(x_ticks), ylabel)
    )

PERIODS = [
    ("24h", "Последние 24 часа"),
    ("week", "Эта неделя"),
    ("month", "Этот месяц"),
    ("all", "Всё время"),
]

def get_profiles(conn):
    rooms = [r[0] for r in conn.execute("SELECT DISTINCT room FROM hands WHERE room IS NOT NULL AND room != '' ORDER BY room").fetchall()]
    heroes = [r[0] for r in conn.execute("SELECT DISTINCT hero FROM hands WHERE hero IS NOT NULL AND hero != '' ORDER BY hero").fetchall()]
    if not rooms:
        rooms = ["GGPoker"]
    if not heroes:
        heroes = ["Hero"]
    return rooms, heroes

def query_rows(conn, period="24h", room="", hero="", desc=False):
    if period not in dict(PERIODS):
        period = "24h"
    order = "DESC" if desc else "ASC"
    cols = ("id, room, hero, ts, sb, bb, pos, cards, net, vpip, pfr, tb, tbo, f3, f3o, flop, sd, won, rake, "
            "cbf_ip, cbf_ip_o, cbf_oop, cbf_oop_o, cbt_ip, cbt_ip_o, cbt_oop, cbt_oop_o, ev_net")
    where, params = [], []
    if room and room != "ALL":
        where.append("room = ?")
        params.append(room)
    if hero and hero != "ALL":
        where.append("hero = ?")
        params.append(hero)
    if period != "all":
        now = datetime.now()
        if period == "24h":
            start = now - timedelta(hours=24)
        elif period == "week":
            start = now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=now.weekday())
        else:
            start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        where.append("ts >= ?")
        params.append(start.strftime("%Y/%m/%d %H:%M:%S"))
    sql = f"SELECT {cols} FROM hands" + (" WHERE " + " AND ".join(where) if where else "") + f" ORDER BY ts {order}"
    return conn.execute(sql, params).fetchall()

def top_controls(conn, period, room, hero, target="/", unit="$", stake="", matrix=""):
    rooms, heroes = get_profiles(conn)
    opt = lambda v, t, cur: "<option value='%s'%s>%s</option>" % (html.escape(v, quote=True), " selected" if v == cur else "", html.escape(t))
    room_opts = "".join(opt(r, r, room) for r in rooms) + opt("ALL", "Все румы", room)
    hero_opts = "".join(opt(h, h, hero) for h in heroes) + opt("ALL", "Все ники", hero)

    profile_form = (
        "<form method='get' action='%s' style='margin:0'>"
        "<input type='hidden' name='period' value='%s'>"
        "<input type='hidden' name='unit' value='%s'>"
        "%s%s"
        "<label>Рум: <select name='room' onchange='this.form.submit()'>%s</select></label>"
        "<label>Ник: <select name='hero' onchange='this.form.submit()'>%s</select></label>"
        "</form>"
        % (
            html.escape(target, quote=True),
            html.escape(period, quote=True),
            html.escape(unit, quote=True),
            ("<input type='hidden' name='stake' value='%s'>" % html.escape(stake, quote=True)) if stake else "",
            ("<input type='hidden' name='matrix' value='%s'>" % html.escape(matrix, quote=True)) if matrix else "",
            room_opts, hero_opts
        )
    )

    links = []
    for value, label in PERIODS:
        selected = " selected" if value == period else ""
        href = build_url(target, room=room, hero=hero, period=value, unit=unit, stake=stake, matrix=matrix)
        links.append("<a class='%s' href='%s'>%s</a>" %
                     (selected, html.escape(href, quote=True), html.escape(label)))
    period_html = "<div class='period-switch'><span>Период:</span> %s</div>" % " ".join(links)
    return "<div class='toolbar'>%s%s</div>" % (profile_form, period_html)

def dashboard(msg, unit="$", period="24h", room="", hero="", stake="", matrix=""):
    with closing(db()) as conn:
        rooms, heroes = get_profiles(conn)
        if not room:
            room = rooms[0]
        if not hero:
            hero = heroes[0]

        all_rows = query_rows(conn, period=period, room=room, hero=hero, desc=False)
        controls = top_controls(conn, period, room, hero, "/", unit, stake, matrix)

    out = [
        "<div class=msg>%s</div>" % html.escape(msg) if msg else "",
        controls,
        "<form method=post action=/import>"
        "<input type=hidden name=room value='%s'>"
        "<input type=hidden name=hero value='%s'>"
        "<input type=hidden name=period value='%s'>"
        "<input type=text name=path placeholder='Папка или файл с историями раздач' value='hands'>"
        "<button name=action value=import>Импортировать новые</button>"
        "<button class=sec name=action value=recalc_ev>Пересчитать EV</button>"
        "</form>" % (html.escape(room, quote=True), html.escape(hero, quote=True), html.escape(period, quote=True))
    ]

    total = stats(all_rows)
    if not total:
        out.append("<p>За выбранный период и профиль раздач нет. Выберите другой период/профиль или импортируйте историю.</p>")
        return page("".join(out), room=room, hero=hero)

    by_stake = defaultdict(list)
    for r in all_rows:
        by_stake[(r["bb"] or 0.0, r["sb"] or 0.0)].append(r)

    stake_rows_html = []
    filtered_rows = all_rows
    for (bb_val, sb_val) in sorted(by_stake.keys(), key=lambda x: (x[0], x[1]), reverse=True):
        s_rows = by_stake[(bb_val, sb_val)]
        st_stat = stats(s_rows)
        lbl = stake_label(sb_val, bb_val)
        is_sel = (stake == lbl)
        if is_sel:
            filtered_rows = s_rows
        toggle_stake = "" if is_sel else lbl
        href = build_url("/", room=room, hero=hero, period=period, unit=unit, stake=toggle_stake, matrix=matrix)
        link_html = "<a href='%s' title='Кликните, чтобы отфильтровать график и матрицу по этому лимиту'>%s</a>" % (
            html.escape(href, quote=True), html.escape(lbl)
        )
        stake_rows_html.append(stat_row(link_html, st_stat, "active-stake" if is_sel else ""))

    if stake and filtered_rows is all_rows:
        stake = ""

    head = (
        "<tr><th>Лимит</th><th>Раздач</th><th>Профит $</th><th>bb/100</th><th>EV $</th><th>EV bb/100</th>"
        "<th>Рейк $</th><th>Рейк bb/100</th><th>VPIP</th><th>PFR</th><th>3-бет</th><th>Фолд к 3-бету</th>"
        "<th>C-bet флоп IP</th><th>C-bet флоп OOP</th><th>C-bet тёрн IP</th><th>C-bet тёрн OOP</th>"
        "<th>WTSD</th><th>W$WSF</th><th>W$SD</th></tr>"
    )
    all_href = build_url("/", room=room, hero=hero, period=period, unit=unit, stake="", matrix=matrix)
    total_label = "Всего" + (" (<a href='%s'>сбросить фильтр лимита</a>)" % html.escape(all_href, quote=True) if stake else "")
    stake_rows_html.append(stat_row(total_label, total, "total-row"))

    out.append("<h2>Статистика по лимитам</h2><div class=wrap><table>%s%s</table></div>" % (head, "".join(stake_rows_html)))

    p_href = build_url("/", room=room, hero=hero, period=period, unit=unit, stake=stake, matrix="" if matrix == "profit" else "profit")
    ev_href = build_url("/", room=room, hero=hero, period=period, unit=unit, stake=stake, matrix="" if matrix == "ev" else "ev")
    out.append(
        "<div class='matrix-bar'>"
        "<strong>Матрица 13×13:</strong>"
        "<a class='btn-link%s' href='%s'>PROFIT ($)</a>"
        "<a class='btn-link%s' href='%s'>All-in EV ($)</a>"
        "</div>"
        % (" selected" if matrix == "profit" else "", html.escape(p_href, quote=True),
           " selected" if matrix == "ev" else "", html.escape(ev_href, quote=True))
    )
    if matrix in ("profit", "ev"):
        out.append(hand_matrix_html(filtered_rows, mode=matrix, room=room, hero=hero, period=period, stake=stake))

    out.append(graph(filtered_rows, unit, period, room=room, hero=hero, stake=stake, matrix=matrix))

    f_stat = stats(filtered_rows) or total
    out.append(
        "<section class='summary'><h2>Итоги%s</h2><div class='summary-grid'>"
        "<div><span>Фактический профит</span><strong class='%s'>%+.2f $</strong></div>"
        "<div><span>Профит EV</span><strong class='%s'>%+.2f $</strong></div>"
        "<div><span>Выигрыши на ШД</span><strong class='blue'>%+.2f bb/1000</strong></div>"
        "<div><span>Выигрыши без ШД</span><strong class='neg'>%+.2f bb/1000</strong></div>"
        "</div></section>" % (
            " (" + html.escape(stake) + ")" if stake else "",
            cls(f_stat["net"]), f_stat["net"],
            cls(f_stat["profit_ev"]), f_stat["profit_ev"],
            f_stat["sd_bb1000"], f_stat["nsd_bb1000"]
        )
    )
    return page("".join(out), room=room, hero=hero)

def hands_page(q):
    pos = q.get("pos", [""])[0]
    res = q.get("res", [""])[0]
    combo = q.get("combo", [""])[0].strip()
    stake = q.get("stake", [""])[0].strip()
    period = q.get("period", ["24h"])[0]
    if period not in dict(PERIODS):
        period = "24h"

    with closing(db()) as conn:
        rooms, heroes = get_profiles(conn)
        room = q.get("room", [rooms[0]])[0]
        hero = q.get("hero", [heroes[0]])[0]
        rows = query_rows(conn, period=period, room=room, hero=hero, desc=True)
        controls = top_controls(conn, period, room, hero, "/hands", "$", stake)

    if stake:
        rows = [r for r in rows if stake_label(r["sb"] or 0.0, r["bb"] or 0.0) == stake]
    if combo:
        rows = [r for r in rows if normalize_combo(r["cards"]) == combo]
    if pos:
        rows = [r for r in rows if r["pos"] == pos]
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

    opt = lambda v, t, cur: "<option value='%s'%s>%s</option>" % (html.escape(v, quote=True), " selected" if v == cur else "", html.escape(t))
    form = (
        controls +
        "<form>"
        "<input type=hidden name=room value='%s'>"
        "<input type=hidden name=hero value='%s'>"
        "<input type=hidden name=period value='%s'>"
        "<select name=pos>%s</select>"
        "<select name=res>%s</select>"
        "<input type=text name=combo value='%s' placeholder='Рука (напр. AKs)' style='max-width:140px;flex:0'>"
        "<input type=text name=stake value='%s' placeholder='Лимит' style='max-width:170px;flex:0'>"
        "<button>Показать</button>"
        "</form>" % (
            html.escape(room, quote=True),
            html.escape(hero, quote=True),
            html.escape(period, quote=True),
            opt("", "Все позиции", pos) + "".join(opt(p, p, pos) for p in ORDER),
            "".join(opt(v, t, res) for v, t in [
                ("", "Любой результат"), ("won", "Выигрыш"), ("lost", "Проигрыш"),
                ("big", "Крупные (от 20 bb)"), ("sd", "С шоудауном"), ("ev", "Только All-in EV")
            ]),
            html.escape(combo, quote=True),
            html.escape(stake, quote=True)
        )
    )
    trs = "".join(
        "<tr><td><a href='/hand?id=%s'>%s</a></td><td>%s</td><td>%s</td><td>%s</td><td class=%s>%+.1f bb</td><td>%s</td></tr>" % (
            html.escape(r["id"], quote=True),
            html.escape(r["ts"]),
            html.escape(stake_label(r["sb"] or 0.0, r["bb"] or 0.0)),
            html.escape(r["pos"]),
            fmt_cards(r["cards"]),
            cls(r["net"]),
            (r["net"] / r["bb"]) if r["bb"] else 0.0,
            ("%+.1f bb" % (r["ev_net"] / r["bb"])) if (r["ev_net"] is not None and r["bb"]) else "—"
        ) for r in rows[:300]
    )
    return page(
        "<h2>Раздачи (%d)</h2>%s<div class=wrap><table><tr><th>Время</th><th>Лимит</th><th>Позиция</th><th>Карты</th>"
        "<th>Результат</th><th>All-in EV</th></tr>%s</table></div>" % (len(rows), form, trs),
        room=room, hero=hero
    )

def hand_page(hid):
    with closing(db()) as conn:
        r = conn.execute("SELECT * FROM hands WHERE id=?", (hid,)).fetchone()
    if not r:
        return page("<p>Раздача не найдена.</p>")
    return page(
        "<h2>%s · %s · %s · %s <span class=%s>%+.1f bb</span></h2><pre>%s</pre>" % (
            html.escape(r["ts"]),
            html.escape(stake_label(r["sb"] or 0.0, r["bb"] or 0.0)),
            html.escape(r["pos"]),
            fmt_cards(r["cards"]),
            cls(r["net"]),
            (r["net"] / r["bb"]) if r["bb"] else 0.0,
            html.escape(r["raw"])
        ),
        room=r["room"] or "", hero=r["hero"] or ""
    )

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, body, code=200, loc=None):
        self.send_response(code)
        if loc:
            self.send_header("Location", loc)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body.encode("utf-8"))

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path == "/hands":
            self.reply(hands_page(q))
        elif u.path == "/hand":
            self.reply(hand_page(q.get("id", [""])[0]))
        else:
            unit = q.get("unit", ["$"])[0]
            if unit not in ("$", "bb"):
                unit = "$"
            period = q.get("period", ["24h"])[0]
            room = q.get("room", [""])[0]
            hero = q.get("hero", [""])[0]
            stake = q.get("stake", [""])[0]
            matrix = q.get("matrix", [""])[0]
            self.reply(dashboard(q.get("msg", [""])[0], unit, period, room, hero, stake, matrix))

    def do_POST(self):
        t0 = time.time()
        data = parse_qs(self.rfile.read(int(self.headers.get("Content-Length", 0))).decode("utf-8"))
        action = data.get("action", ["import"])[0]
        room = data.get("room", [""])[0]
        hero = data.get("hero", [""])[0]
        period = data.get("period", ["24h"])[0]
        if action == "recalc_ev":
            cand, upd = recalculate_ev_only()
            msg = "Пересчёт EV завершён (%d/%d all-in) за %.2f сек" % (upd, cand, time.time() - t0)
        else:
            path = data.get("path", ["hands"])[0]
            if not os.path.isabs(os.path.expanduser(path)):
                path = os.path.join(HERE, path)
            files, seen, new = import_path(path)
            msg = ("Файлов: %d, раздач проверено: %d, новых: %d (за %.2f сек)" % (files, seen, new, time.time() - t0)) if files else \
                  "Файлы .txt по этому пути не найдены"
        self.reply("", 303, build_url("/", msg=msg, room=room, hero=hero, period=period))

if __name__ == "__main__":
    os.makedirs(os.path.join(HERE, "hands"), exist_ok=True)
    with closing(db()):
        pass
    print("MyPokerTracker запущен: http://127.0.0.1:%d  (остановить: Ctrl+C)" % PORT)
    webbrowser.open("http://127.0.0.1:%d" % PORT)
    HTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
