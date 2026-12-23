import html
import json
import re
from core.allin_ev import ALLIN_RE, equity_vs_opponents
from core.poker_math import money, positions, stake_label

SEAT_RE = re.compile(r"^Seat (\d+): (.+?) \(\$([\d.,]+) in chips\)")
BTN_RE = re.compile(r"Seat #(\d+) is the button")
ACT_RE = re.compile(
    r"^(.+?): (posts small blind|posts big blind|posts missed blind|posts ante|posts straddle|"
    r"folds|checks|calls|bets|raises|shows|mucks)\b(?:\s+\$([\d.,]+))?(?:\s+to\s+\$([\d.,]+))?(.*)$",
    re.I,
)
UNCALLED_RE = re.compile(r"^Uncalled bet \(\$([\d.,]+)\) returned to (.+)$")
COLLECTED_RE = re.compile(r"^(.+?) collected \$([\d.,]+) from")
SUMMARY_SHOW_RE = re.compile(
    r"^Seat\s+\d+:\s*(.+?)\s+(?:\([^)]*\)\s*)?(?:showed|mucked)\s*\[([2-9TJQKA][shdc])\s+([2-9TJQKA][shdc])\]"
)
BOARD_RE = re.compile(r"^\*\*\*\s+(?:(FIRST|SECOND|THIRD)\s+)?(FLOP|TURN|RIVER)\s+\*\*\*\s*(.*)$")

def build_replay_data(hand_row):
    raw = hand_row["raw"] or ""
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    bb = hand_row["bb"] or 1.0
    sb = hand_row["sb"] or round(bb / 2, 4)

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

    hero_idx = next((i for i, s in enumerate(seats_info) if s[1] == "Hero"), 0)
    rotated = seats_info[hero_idx:] + seats_info[:hero_idx]

    shown_cards = {}
    hero_cards = (hand_row["cards"] or "").split()
    if len(hero_cards) == 2:
        shown_cards["Hero"] = hero_cards

    for ln in lines:
        m1 = re.match(r"^(.+?):\s*(?:shows|mucks)\s*\[([2-9TJQKA][shdc])\s+([2-9TJQKA][shdc])\]", ln)
        if m1:
            shown_cards[m1.group(1).strip()] = [m1.group(2), m1.group(3)]
        m2 = SUMMARY_SHOW_RE.match(ln)
        if m2:
            shown_cards[m2.group(1).strip()] = [m2.group(2), m2.group(3)]

    tp_m = re.search(r"Total pot \$([\d.,]+)\s*\|\s*Rake \$([\d.,]+)(.*)", raw)
    rake_total = 0.0
    if tp_m:
        rake_total = money(tp_m.group(2)) + sum(
            money(v) for v in re.findall(r"(?:Jackpot|Bingo|Fortune|Tax) \$([\d.,]+)", tp_m.group(3))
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
            "revealed": name == "Hero",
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
        if len(active_with_cards) < 2 or "Hero" not in active_with_cards:
            return {}
        opps = [players[p]["cards"] for p in active_with_cards if p != "Hero"]
        eq_hero = equity_vs_opponents(players["Hero"]["cards"], opps, cur_board, hand_row["id"])
        if eq_hero is None:
            return {}
        res = {"Hero": round(eq_hero * 100, 1)}
        if len(active_with_cards) == 2:
            opp_name = next(p for p in active_with_cards if p != "Hero")
            res[opp_name] = round((1.0 - eq_hero) * 100, 1)
        else:
            for p in active_with_cards:
                if p == "Hero":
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
        if ln.startswith("*** HOLE CARDS"):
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

        if ln.startswith("*** SHOW DOWN") or ln.startswith("*** FIRST SHOW DOWN") or ln.startswith("*** SECOND SHOW DOWN"):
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
                part_lbl = " (часть банка)" if split_count > 1 else ""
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
        if act_l == "posts small blind":
            paid = min(p["stack"], amt)
            p["stack"] = round(p["stack"] - paid, 2)
            p["bet"] = round(p["bet"] + paid, 2)
            pot = round(pot + paid, 2)
            p["last_action"] = "SB $%.2f" % paid
            snapshot("%s ставит SB $%.2f" % (who, paid), who)
        elif act_l == "posts big blind":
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
        "ts": hand_row["ts"],
        "stake": stake_label(sb, bb),
        "bb": bb,
        "steps": steps,
        "streets": street_indices,
        "raw": raw,
    }

def render_replayer_html(hand_row, back_url="/hands"):
    data = build_replay_data(hand_row)
    if not data:
        return "<p>Не удалось построить реплеер для этой раздачи.</p><pre>%s</pre>" % html.escape(hand_row["raw"] or "")

    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    raw_escaped = html.escape(hand_row["raw"] or "")

    tpl = """
<style>
.rp-top{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:10px;margin:8px 0 12px}
.rp-table-wrap{position:relative;width:100%;max-width:860px;height:480px;margin:10px auto;background:radial-gradient(ellipse at center,#246b47 0%,#184930 70%,#103321 100%);border:10px solid #3a2b1d;border-radius:210px;box-shadow:inset 0 0 35px rgba(0,0,0,.55),0 8px 20px rgba(0,0,0,.25);user-select:none}
.rp-center{position:absolute;top:50%;left:50%;transform:translate(-50%,-50%);text-align:center;display:flex;flex-direction:column;align-items:center;gap:7px;z-index:2}
.rp-pot{background:rgba(0,0,0,.65);color:#f7d560;padding:4px 14px;border-radius:14px;font-weight:700;font-size:14px;border:1px solid rgba(255,255,255,.18);white-space:nowrap}
.rp-pot-sub{display:block;font-size:12px;color:#ffe89e;font-weight:600;margin-top:1px}
.rp-boards{display:flex;flex-direction:column;gap:5px;align-items:center;justify-content:center}
.rp-board-row{display:flex;gap:5px;align-items:center;justify-content:center}
.rp-board-tag{font-size:10px;font-weight:700;color:#d8f3e5;background:rgba(0,0,0,.45);padding:2px 5px;border-radius:4px;margin-right:2px}

.rp-card{position:relative;width:44px;height:60px;border-radius:6px;color:#ffffff;font-weight:800;box-shadow:0 3px 7px rgba(0,0,0,.55);border:1.5px solid rgba(255,255,255,.65);overflow:hidden}
.rp-card.suit-d{background:linear-gradient(160deg,#1c68c4 0%,#12468a 100%)}
.rp-card.suit-s{background:linear-gradient(160deg,#2c3237 0%,#16191c 100%)}
.rp-card.suit-h{background:linear-gradient(160deg,#b82525 0%,#7a1414 100%)}
.rp-card.suit-c{background:linear-gradient(160deg,#209149 0%,#125c2d 100%)}
.rp-card-tl{position:absolute;top:3px;left:4px;display:flex;flex-direction:column;align-items:center;line-height:1;font-size:11px;font-weight:800}
.rp-card-tl .s{font-size:11px;margin-top:1px}
.rp-card-big{position:absolute;bottom:4px;right:6px;font-size:24px;font-weight:800;line-height:1;letter-spacing:-0.8px}
.rp-card-big.ten{font-size:20px;right:4px;letter-spacing:-1.2px}

.rp-boards.rit .rp-card{width:38px;height:52px}
.rp-boards.rit .rp-card-tl{font-size:10px}
.rp-boards.rit .rp-card-big{font-size:20px}
.rp-boards.rit .rp-card-big.ten{font-size:17px}

.rp-card.shared{opacity:.62}
.rp-card.back{background:repeating-linear-gradient(45deg,#244b8a,#244b8a 5px,#1a3869 5px,#1a3869 10px);border:2px solid rgba(255,255,255,.85)}

.rp-seat{position:absolute;width:154px;transform:translate(-50%,-50%);text-align:center;z-index:3;transition:opacity .2s}
.rp-seat.folded{opacity:.45}

.rp-cards{display:flex;justify-content:center;gap:4px;margin-bottom:3px;position:relative;z-index:1}
.rp-cards .rp-card{width:40px;height:54px}
.rp-cards .rp-card-big{font-size:21px}
.rp-cards .rp-card-big.ten{font-size:18px;right:3px}

.rp-box{background:rgba(18,24,21,.93);color:#f1f3f2;border:1.5px solid #495750;border-radius:8px;padding:5px 7px;position:relative;z-index:2;box-shadow:0 3px 8px rgba(0,0,0,.45)}
.rp-seat.actor .rp-box{border-color:#f2c94c;box-shadow:0 0 12px rgba(242,201,76,.65)}
.rp-seat.hero .rp-box{border-color:#5fbf8c}

.rp-name{font-size:12px;font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.rp-pos-tag{color:#9ca8a1;font-weight:600;margin-right:3px}
.rp-nick{color:#7dd3fc}
.rp-seat.hero .rp-nick{color:#6ee7b7}

.rp-stack{font-size:13px;font-weight:700;color:#e2e8f0;margin-top:1px}
.rp-act{font-size:11px;color:#ffd43b;min-height:15px;margin-top:1px}

.rp-btn{position:absolute;width:24px;height:24px;border-radius:50%;background:radial-gradient(circle at 35% 35%,#ef4444,#b91c1c);color:#ffffff;font-weight:900;font-size:11.5px;display:flex;align-items:center;justify-content:center;border:2px solid #ffffff;box-shadow:0 0 0 1.5px #7f1d1d,0 3px 6px rgba(0,0,0,.6);z-index:4;transform:translate(-50%,-50%)}

/* Приятный золотисто-янтарный цвет цифр ставок */
.rp-bet{position:absolute;background:rgba(14,22,18,.82);color:#fde047;font-size:12px;font-weight:700;padding:2px 9px;border-radius:10px;white-space:nowrap;transform:translate(-50%,-50%);z-index:3;border:1px solid rgba(253,224,71,.38);box-shadow:0 2px 5px rgba(0,0,0,.45)}

.rp-eq{position:absolute;top:-10px;right:-8px;background:#e0ad18;color:#111;font-weight:800;font-size:11px;padding:1px 5px;border-radius:6px;z-index:5;box-shadow:0 1px 4px rgba(0,0,0,.5)}
.rp-controls{display:flex;flex-wrap:wrap;justify-content:center;align-items:center;gap:8px;margin:14px 0}
.rp-controls button{padding:7px 13px;font-size:14px}
.rp-streets{display:flex;flex-wrap:wrap;justify-content:center;gap:6px;margin:8px 0}
.rp-streets button.active{background:var(--felt);border-color:var(--felt);color:#fff}
[data-theme="dark"] .rp-streets button.active{color:#0e1713}
.rp-status{text-align:center;font-size:15px;font-weight:600;margin:8px 0;min-height:24px}
.rp-log{max-width:860px;margin:12px auto;background:var(--card);border:1px solid var(--line);border-radius:6px;max-height:170px;overflow-y:auto;padding:6px 10px;font-size:13px}
.rp-log div{padding:3px 6px;border-radius:4px;cursor:pointer}
.rp-log div:hover{background:var(--felt-soft)}
.rp-log div.cur{background:var(--felt-soft);color:var(--felt);font-weight:700}
@media(max-width:650px){.rp-table-wrap{height:400px;border-radius:120px}.rp-seat{width:116px}}
</style>

<div class="rp-top">
  <div><a class="btn-link" href="__BACK_URL__">← Назад к раздачам</a></div>
  <div style="display:flex;gap:8px;flex-wrap:wrap">
    <button type="button" class="sec" id="rp-alias-btn" onclick="toggleAliases()">Имена: Братва</button>
    <button type="button" class="sec" id="rp-unit-btn" onclick="toggleUnit()">Валюта: $</button>
    <button type="button" class="sec" onclick="copyRawHand(this)">Скопировать раздачу</button>
  </div>
</div>

<div class="rp-streets" id="rp-streets"></div>
<div class="rp-table-wrap" id="rp-table">
  <div class="rp-center">
    <div class="rp-pot" id="rp-pot">Банк: $0.00</div>
    <div class="rp-boards" id="rp-board"></div>
  </div>
</div>

<div class="rp-status" id="rp-status"></div>
<div class="rp-controls">
  <button type="button" class="sec" onclick="goStep(0)" title="В начало">|◀</button>
  <button type="button" onclick="goStep(curStep - 1)" title="Назад (стрелка влево)">◀ Шаг</button>
  <span id="rp-counter" class="mut" style="min-width:75px;text-align:center">1 / 1</span>
  <button type="button" onclick="goStep(curStep + 1)" title="Вперёд (стрелка вправо)">Шаг ▶</button>
  <button type="button" class="sec" onclick="goStep(DATA.steps.length - 1)" title="В конец">▶|</button>
</div>

<div class="rp-log" id="rp-log"></div>
<details style="max-width:860px;margin:14px auto"><summary style="cursor:pointer;color:var(--mut)">Показать исходный текст раздачи</summary><pre id="rp-raw">__RAW_HAND__</pre></details>

<script>
const DATA = __PAYLOAD__;
let curStep = 0;
let unitMode = 'usd';
let useAliases = (localStorage.getItem('mpt-rp-aliases') || '1') === '1';

const GOBLIN_NAMES = [
  'Баралгин', 'Пендальф', 'Фёдор Сумкин', 'Агроном', 'Логоваз',
  'Гиви', 'Голый', 'Сеня Ганджубас', 'Мерин', 'Пипин'
];

function buildAliasMap() {
  const pool = [...GOBLIN_NAMES];
  let seed = 0;
  const idStr = String(DATA.id || '0');
  for (let i = 0; i < idStr.length; i++) {
    seed = ((seed * 31) + idStr.charCodeAt(i)) >>> 0;
  }
  for (let i = pool.length - 1; i > 0; i--) {
    seed = ((seed * 1664525) + 1013904223) >>> 0;
    const j = seed % (i + 1);
    [pool[i], pool[j]] = [pool[j], pool[i]];
  }
  const map = {};
  let idx = 0;
  if (DATA.steps && DATA.steps.length > 0) {
    DATA.steps[0].players.forEach(p => {
      if (p.name !== 'Hero') {
        map[p.name] = pool[idx % pool.length];
        idx++;
      }
    });
  }
  return map;
}

const ALIAS_MAP = buildAliasMap();

function dispName(rawName) {
  if (!useAliases || rawName === 'Hero') return rawName;
  return ALIAS_MAP[rawName] || rawName;
}

function formatTextWithAliases(text) {
  if (!useAliases || !text) return text;
  let out = text;
  Object.entries(ALIAS_MAP).forEach(([orig, alias]) => {
    out = out.split(orig).join(alias);
  });
  return out;
}

const LAYOUTS = {
  2: [[50,84],[50,16]],
  3: [[50,84],[16,28],[84,28]],
  4: [[50,84],[13,50],[50,16],[87,50]],
  5: [[50,84],[13,60],[22,18],[78,18],[87,60]],
  6: [[50,84],[13,66],[13,28],[50,15],[87,28],[87,66]],
  7: [[50,84],[14,70],[11,36],[32,15],[68,15],[89,36],[86,70]],
  8: [[50,84],[16,74],[10,44],[24,16],[50,14],[76,16],[90,44],[84,74]],
  9: [[50,84],[18,76],[10,50],[18,22],[39,14],[61,14],[82,22],[90,50],[82,76]]
};

function fmtVal(v) {
  if (unitMode === 'bb') return (v / DATA.bb).toFixed(1) + ' bb';
  return '$' + v.toFixed(2);
}

function toggleAliases() {
  useAliases = !useAliases;
  localStorage.setItem('mpt-rp-aliases', useAliases ? '1' : '0');
  updateAliasBtn();
  rebuildLog();
  render();
}

function updateAliasBtn() {
  const btn = document.getElementById('rp-alias-btn');
  if (btn) btn.textContent = 'Имена: ' + (useAliases ? 'Братва' : 'ID');
}

function toggleUnit() {
  unitMode = unitMode === 'usd' ? 'bb' : 'usd';
  document.getElementById('rp-unit-btn').textContent = 'Валюта: ' + (unitMode === 'usd' ? '$' : 'bb');
  render();
}

function copyRawHand(btn) {
  navigator.clipboard.writeText(DATA.raw).then(() => {
    const old = btn.textContent;
    btn.textContent = 'Скопировано!';
    setTimeout(() => btn.textContent = old, 1500);
  });
}

function cardHtml(code, hidden, extraCls) {
  if (hidden || !code || code.length < 2) return '<div class="rp-card back"></div>';
  const r = code[0] === 'T' ? '10' : code[0];
  const s = code[1].toLowerCase();
  const map = {s:'♠', h:'♥', d:'♦', c:'♣'};
  const suitCls = 'suit-' + (map[s] ? s : 's');
  const tenCls = r === '10' ? ' ten' : '';
  return (
    '<div class="rp-card ' + suitCls + (extraCls ? ' ' + extraCls : '') + '">' +
      '<div class="rp-card-tl"><span>' + r + '</span><span class="s">' + (map[s] || s) + '</span></div>' +
      '<div class="rp-card-big' + tenCls + '">' + r + '</div>' +
    '</div>'
  );
}

function goStep(idx) {
  curStep = Math.max(0, Math.min(DATA.steps.length - 1, idx));
  render();
}

function rebuildLog() {
  const logEl = document.getElementById('rp-log');
  logEl.innerHTML = '';
  DATA.steps.forEach((st, i) => {
    const d = document.createElement('div');
    d.textContent = (i + 1) + '. [' + st.street + '] ' + formatTextWithAliases(st.desc);
    d.onclick = () => goStep(i);
    logEl.appendChild(d);
  });
}

function initUI() {
  updateAliasBtn();
  const stBar = document.getElementById('rp-streets');
  Object.entries(DATA.streets).forEach(([name, idx]) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'sec';
    b.textContent = name;
    b.dataset.street = name;
    b.onclick = () => goStep(idx);
    stBar.appendChild(b);
  });
  rebuildLog();
}

function render() {
  const st = DATA.steps[curStep];
  const potEl = document.getElementById('rp-pot');
  if (st.splits > 1 && st.pot > 0) {
    const part = st.pot / st.splits;
    potEl.innerHTML = 'Банк: ' + fmtVal(st.pot) + '<span class="rp-pot-sub">' + st.splits + ' × ' + fmtVal(part) + '</span>';
  } else {
    potEl.textContent = 'Банк: ' + fmtVal(st.pot);
  }

  document.getElementById('rp-status').textContent = formatTextWithAliases(st.desc);
  document.getElementById('rp-counter').textContent = (curStep + 1) + ' / ' + DATA.steps.length;

  const boardEl = document.getElementById('rp-board');
  const isMulti = st.boards.length > 1;
  boardEl.classList.toggle('rit', isMulti);
  boardEl.innerHTML = st.boards.map((b, bIdx) => {
    if (!b.length) return '';
    const tag = isMulti ? '<span class="rp-board-tag">#' + (bIdx + 1) + '</span>' : '';
    const cards = b.map((c, cIdx) => cardHtml(c, false, (bIdx > 0 && cIdx < st.shared_prefix) ? 'shared' : '')).join('');
    return '<div class="rp-board-row">' + tag + cards + '</div>';
  }).join('');

  document.querySelectorAll('#rp-streets button').forEach(b => {
    b.classList.toggle('active', b.dataset.street === st.street);
  });

  const logItems = document.querySelectorAll('#rp-log div');
  logItems.forEach((el, i) => {
    el.classList.toggle('cur', i === curStep);
    if (i === curStep) el.scrollIntoView({block: 'nearest'});
  });

  const tbl = document.getElementById('rp-table');
  tbl.querySelectorAll('.rp-seat,.rp-bet,.rp-btn').forEach(el => el.remove());

  const n = st.players.length;
  const coords = LAYOUTS[n] || LAYOUTS[6];

  st.players.forEach((p, idx) => {
    const [x, y] = coords[idx % coords.length];
    const seat = document.createElement('div');
    seat.className = 'rp-seat' + (p.folded ? ' folded' : '') + (p.name === st.actor ? ' actor' : '') + (p.name === 'Hero' ? ' hero' : '');
    seat.style.left = x + '%';
    seat.style.top = y + '%';

    let cardsStr = '';
    if (!p.folded || p.name === 'Hero') {
      const show = p.revealed && p.cards.length === 2;
      cardsStr = '<div class="rp-cards">' + cardHtml(p.cards[0], !show) + cardHtml(p.cards[1], !show) + '</div>';
    }
    const eqBadge = (p.equity !== null && p.equity !== undefined) ? '<div class="rp-eq">' + p.equity + '%</div>' : '';
    const posHtml = p.pos ? '<span class="rp-pos-tag">[' + p.pos + ']</span>' : '';

    seat.innerHTML = cardsStr +
      '<div class="rp-box">' + eqBadge +
      '<div class="rp-name">' + posHtml + '<span class="rp-nick">' + dispName(p.name) + '</span></div>' +
      '<div class="rp-stack">' + fmtVal(p.stack) + '</div>' +
      '<div class="rp-act">' + (p.last_action || '') + '</div>' +
      '</div>';
    tbl.appendChild(seat);

    const betYOffset = y > 65 ? -4 : (y < 35 ? 3 : 0);
    const bx = x + (50 - x) * 0.48;
    const by = y + (50 - y) * 0.48 + betYOffset;

    if (p.bet > 0) {
      const betEl = document.createElement('div');
      betEl.className = 'rp-bet';
      betEl.style.left = bx + '%';
      betEl.style.top = by + '%';
      betEl.textContent = fmtVal(p.bet);
      tbl.appendChild(betEl);
    }

    if (p.is_btn) {
      let btnX, btnY;
      if (x < 35) {
        btnX = x + 10.5;
        btnY = y + 3.5;
      } else if (x > 65) {
        btnX = x - 10.5;
        btnY = y + 3.5;
      } else if (y > 50) {
        btnX = x + 11.2;
        btnY = y + 2.5;
      } else {
        btnX = x - 11.2;
        btnY = y + 2.5;
      }
      const btnEl = document.createElement('div');
      btnEl.className = 'rp-btn';
      btnEl.style.left = btnX + '%';
      btnEl.style.top = btnY + '%';
      btnEl.textContent = 'D';
      tbl.appendChild(btnEl);
    }
  });
}

document.addEventListener('keydown', e => {
  if (e.key === 'ArrowRight') goStep(curStep + 1);
  if (e.key === 'ArrowLeft') goStep(curStep - 1);
});

initUI();
render();
</script>
"""
    return (
        tpl.replace("__BACK_URL__", html.escape(back_url, quote=True))
        .replace("__RAW_HAND__", raw_escaped)
        .replace("__PAYLOAD__", payload)
    )
