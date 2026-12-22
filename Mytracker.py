#!/usr/bin/env python3
"""Офлайн-трекер раздач GGPoker — v15.
Запуск: python tracker_v15.py  ->  откроется http://127.0.0.1:8766"""
import glob, html, itertools, os, random, re, sqlite3, time, webbrowser
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, quote, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "tracker.db")
PORT = 8766
ORDER = ["BTN", "CO", "HJ", "UTG", "SB", "BB", "BTN/SB"]

H_RE = re.compile(r"Poker Hand #(\w+): Hold'em No Limit \(\$([\d.,]+)/\$([\d.,]+)\) - (\S+ \S+)")
T_RE = re.compile(r"Table '([^']+)' \d+-max Seat #(\d+) is the button")
S_RE = re.compile(r"^Seat (\d+): (\S+) \(\$")
A_RE = re.compile(r"^(\S+): (posts small blind|posts big blind|posts missed blind|folds|checks|calls|bets|raises|shows)\b(?: \$([\d.,]+))?(?: to \$([\d.,]+))?")
ALLIN_RE = re.compile(r"(?:all[ -]?in|олл[ -]?ин)", re.I)

KEYS = ["id", "ts", "tbl", "bb", "pos", "cards", "net", "vpip", "pfr", "tb", "tbo", "f3", "f3o", "flop", "sd", "won", "rake", "cbf_ip", "cbf_ip_o", "cbf_oop", "cbf_oop_o", "cbt_ip", "cbt_ip_o", "cbt_oop", "cbt_oop_o", "ev_net", "raw"]

RANKS = {r: i for i, r in enumerate("23456789TJQKA", 0)}
SUITS = {"s": 0, "h": 1, "d": 2, "c": 3}
FULL_DECK = [(r, s) for r in range(13) for s in range(4)]
EQUITY_CACHE = {}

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
        best_flush = max(flushes)
        return pack(5, *best_flush)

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

    for i, line in enumerate(lines):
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
        player, action, amount_s, to_s, tail = am.groups()
        player = player.strip()
        action = action.lower()
        amount = money(amount_s) if amount_s else 0.0
        to_amount = money(to_s) if to_s else 0.0
        contributions.setdefault(player, 0.0)
        street_commit.setdefault(player, 0.0)

        if action.startswith("posts "):
            paid = amount
            contributions[player] += paid
            street_commit[player] += paid
        elif action == "calls" or action == "bets":
            paid = amount
            contributions[player] += paid
            street_commit[player] += paid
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
    contribution = contributions["Hero"]
    return round(expected_return - contribution, 4)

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
            if pre and act in ("folds", "calls", "raises") and my_raise is not None and raises > my_raise and not f3o:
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
    result = dict(id=m.group(1), ts=m.group(4), tbl=tm.group(1), bb=money(m.group(3)), pos=pos,
                  cards=cards, net=net, vpip=vpip, pfr=pfr, tb=tb, tbo=tbo,
                  f3=f3, f3o=f3o, flop=flop, sd=int(not folded and shows > 0), won=int(coll > 0),
                  rake=round(rake, 3), ev_net=ev_net, raw=raw)
    result.update(cbet)
    return result

def db():
    c = sqlite3.connect(DB, timeout=30.0)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA synchronous=NORMAL")
    c.execute("CREATE TABLE IF NOT EXISTS hands(id TEXT PRIMARY KEY, ts TEXT, tbl TEXT, bb REAL, pos TEXT,"
              " cards TEXT, net REAL, vpip INT, pfr INT, tb INT, tbo INT, f3 INT, f3o INT, flop INT, sd INT,"
              " won INT, rake REAL, cbf_ip INT DEFAULT 0, cbf_ip_o INT DEFAULT 0, cbf_oop INT DEFAULT 0,"
              " cbf_oop_o INT DEFAULT 0, cbt_ip INT DEFAULT 0, cbt_ip_o INT DEFAULT 0, cbt_oop INT DEFAULT 0,"
              " cbt_oop_o INT DEFAULT 0, ev_net REAL, raw TEXT)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_hands_ts ON hands(ts)")
    existing = {r[1] for r in c.execute("PRAGMA table_info(hands)")}
    additions = {"cbf_ip": "INT DEFAULT 0", "cbf_ip_o": "INT DEFAULT 0", "cbf_oop": "INT DEFAULT 0",
                 "cbf_oop_o": "INT DEFAULT 0", "cbt_ip": "INT DEFAULT 0", "cbt_ip_o": "INT DEFAULT 0",
                 "cbt_oop": "INT DEFAULT 0", "cbt_oop_o": "INT DEFAULT 0", "ev_net": "REAL"}
    for name, decl in additions.items():
        if name not in existing:
            c.execute("ALTER TABLE hands ADD COLUMN %s %s" % (name, decl))
    return c

def recalculate_ev_only(c):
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
    c = db()
    existing_ids = {r[0] for r in c.execute("SELECT id FROM hands").fetchall()}
    seen, new = 0, 0
    batch = []
    sql = "INSERT OR IGNORE INTO hands (" + ",".join(KEYS) + ") VALUES (%s)" % ",".join("?" * len(KEYS))

    for f in files:
        txt = open(f, encoding="utf-8", errors="ignore").read()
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
    return dict(n=n, net=net_sum, profit_ev=profit_ev, rake=s("rake"),
                rake_bb100=(sum((r["rake"] or 0) / r["bb"] for r in rows if r["bb"]) / n * 100),
                bb100=sum(r["net"] / r["bb"] for r in rows if r["bb"]) / n * 100,
                ev_bb100=ev_bb100,
                vpip=pc(s("vpip"), n), pfr=pc(s("pfr"), n), tb=pc(s("tb"), s("tbo")), f3=pc(s("f3"), s("f3o")),
                cbf_ip=pc(s("cbf_ip"), s("cbf_ip_o")), cbf_oop=pc(s("cbf_oop"), s("cbf_oop_o")),
                cbt_ip=pc(s("cbt_ip"), s("cbt_ip_o")), cbt_oop=pc(s("cbt_oop"), s("cbt_oop_o")),
                wtsd=pc(sd, flop), wwsf=pc(won_flop, flop), wsd=pc(won_sd, sd),
                sd_bb1000=sum((r["net"] / r["bb"]) for r in rows if r["sd"] and r["bb"]) / n * 1000,
                nsd_bb1000=sum((r["net"] / r["bb"]) for r in rows if not r["sd"] and r["bb"]) / n * 1000)

CSS = """:root{--bg:#f3f2ee;--fg:#1d2420;--mut:#68716b;--line:#d5d7d0;--felt:#1f5c3f;--neg:#a8372c;--blue:#2a63b5;--ev:#e0ad18;--card:#fff}
@media(prefers-color-scheme:dark){:root{--bg:#141a17;--fg:#e4e8e3;--mut:#8f9a93;--line:#2c3631;--felt:#5fbf8c;--neg:#e0766a;--blue:#6aa5f0;--ev:#f2c94c;--card:#1b231f}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,Segoe UI,sans-serif}
main{max-width:980px;margin:0 auto;padding:20px 16px 60px}h1{font-size:22px;margin:0 0 4px}h2{font-size:16px;margin:28px 0 8px}
a{color:var(--felt)}nav a{margin-right:16px}.mut{color:var(--mut)}.neg{color:var(--neg)}.pos{color:var(--felt)}.blue{color:var(--blue)}
table{border-collapse:collapse;width:100%;background:var(--card);border:1px solid var(--line)}
th,td{padding:7px 10px;text-align:right;border-bottom:1px solid var(--line);white-space:nowrap}th:first-child,td:first-child{text-align:left}
th{font-weight:600;color:var(--mut);font-size:13px;white-space:normal}.wrap{overflow-x:auto}
form{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin:10px 0}
input,select,button{font:inherit;padding:7px 10px;border:1px solid var(--line);background:var(--card);color:var(--fg);border-radius:4px}
input[type=text]{flex:1;min-width:220px}button{background:var(--felt);color:var(--bg);border-color:var(--felt);cursor:pointer;font-weight:600}
button.sec{background:var(--card);color:var(--fg);border-color:var(--line)}
pre{background:var(--card);border:1px solid var(--line);padding:12px;overflow-x:auto;font-size:13px}
.msg{background:var(--card);border-left:3px solid var(--felt);padding:8px 12px;margin:10px 0}
svg{width:100%;height:auto;background:var(--card);border:1px solid var(--line)}
.summary{margin-top:16px}.summary-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px}
.summary-grid>div{background:var(--card);border:1px solid var(--line);padding:12px;border-radius:6px;min-width:0}
.summary-grid span{display:block;color:var(--mut);font-size:13px}.summary-grid strong{display:block;font-size:19px;margin-top:5px}
@media(max-width:650px){.summary-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
.chart-switch{margin:4px 0}.chart-switch a{display:inline-block;padding:3px 9px;border:1px solid var(--line);border-radius:4px;text-decoration:none}
.chart-switch a.selected{background:var(--felt);color:white}.chart-legend{font-size:13px}
.period-switch{display:flex;flex-wrap:wrap;align-items:center;gap:7px;margin:12px 0 16px}
.period-switch a{display:inline-block;padding:7px 11px;border:1px solid var(--line);border-radius:7px;text-decoration:none}
.period-switch a.selected{background:var(--felt);color:white;border-color:var(--felt)}"""

def page(body):
    return ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            "<title>Трекер раздач</title><style>%s</style><main><h1>Трекер раздач GGPoker — v15</h1>"
            "<nav><a href='/'>Статистика</a><a href='/hands'>Раздачи</a></nav>%s</main>" % (CSS, body))

def cls(x):
    return "neg" if x < 0 else "pos"

def fmt_cards(c):
    return c.replace("s", "♠").replace("h", "♥").replace("d", "♦").replace("c", "♣")

def stat_row(label, s):
    cells = [label, str(s["n"]), "%+.2f" % s["net"], "%+.2f" % s["profit_ev"],
             "%.2f" % s["rake"], "%.2f" % s["rake_bb100"],
             "%+.1f" % s["bb100"], "%+.1f" % s["ev_bb100"],
             "%.1f%%" % s["vpip"], "%.1f%%" % s["pfr"], "%.1f%%" % s["tb"],
             "%.1f%%" % s["f3"], "%.1f%%" % s["cbf_ip"], "%.1f%%" % s["cbf_oop"],
             "%.1f%%" % s["cbt_ip"], "%.1f%%" % s["cbt_oop"], "%.1f%%" % s["wtsd"],
             "%.1f%%" % s["wwsf"], "%.1f%%" % s["wsd"]]
    return "<tr>" + "".join("<td>%s</td>" % html.escape(x) for x in cells) + "</tr>"

def graph(rows, unit="$", period="24h"):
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

    usd_url = "/?unit=%24&period=" + quote(period)
    bb_url = "/?unit=bb&period=" + quote(period)
    toggle = (
        "<p class='chart-switch'>Единицы: "
        "<a class='%s' href='%s'>$</a> · "
        "<a class='%s' href='%s'>bb</a></p>"
        % ("selected" if unit == "usd" else "", usd_url,
           "selected" if unit == "bb" else "", bb_url)
    )
    ylabel = "Выигрыш, bb" if unit == "bb" else "Выигрыш, $"
    return (
        "<h2>График выигрыша</h2>%s"
        "<p class='mut chart-legend'>%s</p>"
        "<svg viewBox='0 0 800 222' role='img' aria-label='%s'>"
        "%s%s%s%s"
        "<text x='404' y='220' text-anchor='middle' fill='var(--mut)' font-size='11'>Номер раздачи</text>"
        "<text x='8' y='12' fill='var(--mut)' font-size='11'>%s</text>"
        "</svg>"
        % (toggle, legend, ylabel, "".join(grid), zero_line, "".join(lines), "".join(x_ticks), ylabel)
    )

PERIODS = [
    ("24h", "Последние 24 часа"),
    ("week", "Эта неделя"),
    ("month", "Этот месяц"),
    ("all", "Всё время"),
]

def query_rows_for_period(conn, period, desc=False):
    if period not in dict(PERIODS):
        period = "24h"
    order = "DESC" if desc else "ASC"
    cols = "id, ts, bb, pos, cards, net, vpip, pfr, tb, tbo, f3, f3o, flop, sd, won, rake, cbf_ip, cbf_ip_o, cbf_oop, cbf_oop_o, cbt_ip, cbt_ip_o, cbt_oop, cbt_oop_o, ev_net"
    if period == "all":
        return conn.execute(f"SELECT {cols} FROM hands ORDER BY ts {order}").fetchall()

    now = datetime.now()
    if period == "24h":
        start = now - timedelta(hours=24)
    elif period == "week":
        start = now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=now.weekday())
    else:
        start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    start_str = start.strftime("%Y/%m/%d %H:%M:%S")
    return conn.execute(f"SELECT {cols} FROM hands WHERE ts >= ? ORDER BY ts {order}", (start_str,)).fetchall()

def period_control(period, target="/", unit="$"):
    links = []
    for value, label in PERIODS:
        selected = " selected" if value == period else ""
        href = "%s?period=%s&unit=%s" % (target, value, unit)
        links.append("<a class='%s' href='%s'>%s</a>" %
                     (selected, html.escape(href, quote=True), html.escape(label)))
    return "<div class='period-switch'><span>Период:</span> %s</div>" % " ".join(links)

def dashboard(msg, unit="$", period="24h"):
    conn = db()
    rows = query_rows_for_period(conn, period, desc=False)
    out = ["<div class=msg>%s</div>" % html.escape(msg) if msg else "",
           period_control(period, "/", unit),
           "<form method=post action=/import>"
           "<input type=text name=path placeholder='Папка или файл с историями раздач' value='hands'>"
           "<button name=action value=import>Импортировать новые</button>"
           "<button class=sec name=action value=recalc_ev>Пересчитать EV</button>"
           "</form>"]
    total = stats(rows)
    if not total:
        out.append("<p>За выбранный период раздач нет. Выберите другой период или импортируйте историю.</p>")
        return page("".join(out))
    head = ("<tr><th></th><th>Раздач</th><th>Профит $</th><th>EV $</th><th>Рейк $</th><th>Рейк bb/100</th>"
            "<th>bb/100</th><th>EV bb/100</th><th>VPIP</th><th>PFR</th><th>3-бет</th><th>Фолд к 3-бету</th>"
            "<th>C-bet флоп IP</th><th>C-bet флоп OOP</th><th>C-bet тёрн IP</th><th>C-bet тёрн OOP</th>"
            "<th>WTSD</th><th>W$WSF</th><th>W$SD</th></tr>")
    out.append("<h2>Ваши показатели</h2><div class=wrap><table>%s%s</table></div>" % (head, stat_row("Все", total)))
    out.append(graph(rows, unit, period))
    out.append("<section class='summary'><h2>Итоги</h2><div class='summary-grid'>"
               "<div><span>Фактический профит</span><strong class='%s'>%+.2f $</strong></div>"
               "<div><span>Профит EV</span><strong class='%s'>%+.2f $</strong></div>"
               "<div><span>Выигрыши на ШД</span><strong class='blue'>%+.2f bb/1000</strong></div>"
               "<div><span>Выигрыши без ШД</span><strong class='neg'>%+.2f bb/1000</strong></div>"
               "</div></section>" % (
                 cls(total["net"]), total["net"],
                 cls(total["profit_ev"]), total["profit_ev"],
                 total["sd_bb1000"], total["nsd_bb1000"]))
    return page("".join(out))

def hands_page(q):
    pos, res = q.get("pos", [""])[0], q.get("res", [""])[0]
    period = q.get("period", ["24h"])[0]
    if period not in dict(PERIODS):
        period = "24h"
    rows = query_rows_for_period(db(), period, desc=True)
    if pos:
        rows = [r for r in rows if r["pos"] == pos]
    if res == "won":
        rows = [r for r in rows if r["net"] > 0]
    elif res == "lost":
        rows = [r for r in rows if r["net"] < 0]
    elif res == "big":
        rows = [r for r in rows if abs(r["net"]) >= 20 * r["bb"]]
    elif res == "sd":
        rows = [r for r in rows if r["sd"]]
    elif res == "ev":
        rows = [r for r in rows if r["ev_net"] is not None]
    opt = lambda v, t, cur: "<option value='%s'%s>%s</option>" % (v, " selected" if v == cur else "", t)
    form = (period_control(period, "/hands") +
            "<form><input type=hidden name=period value='%s'><select name=pos>%s</select><select name=res>%s</select><button>Показать</button></form>" % (
        html.escape(period, quote=True),
        opt("", "Все позиции", pos) + "".join(opt(p, p, pos) for p in ORDER),
        "".join(opt(v, t, res) for v, t in [("", "Любой результат"), ("won", "Выигрыш"), ("lost", "Проигрыш"),
                                             ("big", "Крупные (от 20 bb)"), ("sd", "С шоудауном"), ("ev", "Только All-in EV")])))
    trs = "".join("<tr><td><a href='/hand?id=%s'>%s</a></td><td>%s</td><td>%s</td><td class=%s>%+.1f bb</td><td>%s</td></tr>" % (
        r["id"], r["ts"], r["pos"], fmt_cards(r["cards"]), cls(r["net"]), r["net"] / r["bb"],
        ("%+.1f bb" % (r["ev_net"] / r["bb"])) if r["ev_net"] is not None else "—") for r in rows[:300])
    return page("<h2>Раздачи (%d)</h2>%s<div class=wrap><table><tr><th>Время</th><th>Позиция</th><th>Карты</th>"
                "<th>Результат</th><th>All-in EV</th></tr>%s</table></div>" % (len(rows), form, trs))

def hand_page(hid):
    r = db().execute("SELECT * FROM hands WHERE id=?", (hid,)).fetchone()
    if not r:
        return page("<p>Раздача не найдена.</p>")
    return page("<h2>%s, %s, %s <span class=%s>%+.1f bb</span></h2><pre>%s</pre>" % (
        r["ts"], r["pos"], fmt_cards(r["cards"]), cls(r["net"]), r["net"] / r["bb"], html.escape(r["raw"])))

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
            self.reply(dashboard(q.get("msg", [""])[0], unit, period))

    def do_POST(self):
        t0 = time.time()
        data = parse_qs(self.rfile.read(int(self.headers.get("Content-Length", 0))).decode("utf-8"))
        action = data.get("action", ["import"])[0]
        if action == "recalc_ev":
            cand, upd = recalculate_ev_only(db())
            msg = "Пересчёт EV завершён за %.2f сек" % (time.time() - t0)
        else:
            path = data.get("path", ["hands"])[0]
            if not os.path.isabs(os.path.expanduser(path)):
                path = os.path.join(HERE, path)
            files, seen, new = import_path(path)
            msg = ("Файлов: %d, раздач проверено: %d, новых: %d (за %.2f сек)" % (files, seen, new, time.time() - t0)) if files else \
                  "Файлы .txt по этому пути не найдены"
        self.reply("", 303, "/?msg=" + quote(msg))

if __name__ == "__main__":
    os.makedirs(os.path.join(HERE, "hands"), exist_ok=True)
    db().close()
    print("Трекер запущен: http://127.0.0.1:%d  (остановить: Ctrl+C)" % PORT)
    webbrowser.open("http://127.0.0.1:%d" % PORT)
    HTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
