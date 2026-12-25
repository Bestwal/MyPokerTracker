import html
from config import HAND_RANKS, ORDER, RANKS

ALL_COMBOS = set()
for _i, _r1 in enumerate(HAND_RANKS):
    for _j, _r2 in enumerate(HAND_RANKS):
        if _i == _j:
            ALL_COMBOS.add(_r1 + _r2)
        elif _i < _j:
            ALL_COMBOS.add(_r1 + _r2 + "s")
        else:
            ALL_COMBOS.add(_r2 + _r1 + "o")

def parse_range_str(range_str):
    if not range_str:
        return set()
    res = set()
    for tok in range_str.replace(" ", "").split(","):
        if not tok:
            continue
        if len(tok) == 2 and tok[0] in RANKS and tok[1] in RANKS:
            if tok[0] == tok[1]:
                res.add(tok)
            else:
                res.add(tok + "s")
                res.add(tok + "o")
        elif tok in ALL_COMBOS:
            res.add(tok)
    return res

def parse_positions_str(pos_str):
    if not pos_str:
        return []
    valid = set(ORDER)
    res = []
    for tok in pos_str.split(","):
        t = tok.strip()
        if t in valid and t not in res:
            res.append(t)
    return [p for p in ORDER if p in res]

def legacy_to_range(c1, c2, suit):
    if not c1 and not c2 and not suit:
        return set()
    res = set()
    for combo in ALL_COMBOS:
        r1, r2 = combo[0], combo[1]
        st = combo[2] if len(combo) == 3 else ""
        if suit == "s" and st != "s":
            continue
        if suit == "o" and st != "o":
            continue
        if c1 and c2:
            if (r1 == c1 and r2 == c2) or (r1 == c2 and r2 == c1):
                res.add(combo)
        elif c1 or c2:
            t = c1 or c2
            if r1 == t or r2 == t:
                res.add(combo)
        else:
            res.add(combo)
    return res

def pos_picker_widget(selected_positions):
    val_str = ",".join(selected_positions)
    if not selected_positions:
        btn_text = "Позиции: Все ▾"
    elif len(selected_positions) <= 3:
        btn_text = "Позиции: %s ▾" % ", ".join(selected_positions)
    else:
        btn_text = "Позиции: %s... (%d) ▾" % (", ".join(selected_positions[:2]), len(selected_positions))

    chips = []
    for p in ORDER:
        act_cls = " sel-hero" if p in selected_positions else ""
        chips.append(
            "<div class='rp-cell%s' data-p='%s' style='padding:6px 10px;min-width:58px' "
            "onclick=\"posToggle('%s')\">%s</div>"
            % (act_cls, html.escape(p, quote=True), html.escape(p, quote=True), html.escape(p))
        )

    btn_cls = "rp-btn has-val" if selected_positions else "rp-btn"
    return (
        "<div class='rp-wrap' id='rp-wrap-pos'>"
        "<input type='hidden' name='pos' id='rp-inp-pos' value='%s'>"
        "<button type='button' class='%s' id='rp-btn-pos' onclick=\"rpOpen('pos',event)\">%s</button>"
        "<div class='rp-pop' id='rp-pop-pos' style='width:276px' onclick='event.stopPropagation()'>"
        "<div style='display:flex;flex-wrap:wrap;gap:5px' id='pos-grid'>%s</div>"
        "<div class='rp-foot' style='margin-top:10px'>"
        "<span class='mut' id='rp-cnt-pos'>Выбрано: %d</span>"
        "<div style='display:flex;gap:6px'>"
        "<button type='button' class='sec' style='height:28px;padding:0 10px;font-size:12px' onclick='posClear()'>Очистить</button>"
        "<button type='submit' style='height:28px;padding:0 12px;font-size:12px'>Применить</button>"
        "</div>"
        "</div>"
        "</div>"
        "</div>"
        % (
            html.escape(val_str, quote=True),
            btn_cls,
            html.escape(btn_text),
            "".join(chips),
            len(selected_positions),
        )
    )

def range_picker_widget(prefix, label, selected_set, sel_class):
    sel_list = sorted(selected_set)
    val_str = ",".join(sel_list)
    if not sel_list:
        btn_text = "%s: Все ▾" % label
    elif len(sel_list) <= 3:
        btn_text = "%s: %s ▾" % (label, ", ".join(sel_list))
    else:
        btn_text = "%s: %s... (%d) ▾" % (label, ", ".join(sel_list[:2]), len(sel_list))

    cells = []
    for i, r1 in enumerate(HAND_RANKS):
        for j, r2 in enumerate(HAND_RANKS):
            if i == j:
                combo, p_cls = r1 + r2, " pair"
            elif i < j:
                combo, p_cls = r1 + r2 + "s", ""
            else:
                combo, p_cls = r2 + r1 + "o", ""
            s_cls = (" " + sel_class) if combo in selected_set else ""
            cells.append(
                "<div class='rp-cell%s%s' data-c='%s' onclick=\"rpToggle('%s','%s','%s')\">%s</div>"
                % (p_cls, s_cls, combo, prefix, combo, sel_class, combo)
            )

    btn_cls = "rp-btn has-val" if sel_list else "rp-btn"
    return (
        "<div class='rp-wrap' id='rp-wrap-%s'>"
        "<input type='hidden' name='%s' id='rp-inp-%s' value='%s'>"
        "<button type='button' class='%s' id='rp-btn-%s' onclick=\"rpOpen('%s',event)\">%s</button>"
        "<div class='rp-pop' id='rp-pop-%s' onclick='event.stopPropagation()'>"
        "<div class='rp-presets'>"
        "<button type='button' onclick=\"rpPreset('%s','qq+','%s')\">QQ+</button>"
        "<button type='button' onclick=\"rpPreset('%s','tt+','%s')\">TT+</button>"
        "<button type='button' onclick=\"rpPreset('%s','pairs','%s')\">Все пары</button>"
        "<button type='button' onclick=\"rpPreset('%s','bway','%s')\">Broadway</button>"
        "<button type='button' onclick=\"rpPreset('%s','sc','%s')\">Suited Conn.</button>"
        "<button type='button' onclick=\"rpPreset('%s','clear','%s')\">Очистить</button>"
        "</div>"
        "<div class='rp-grid'>%s</div>"
        "<div class='rp-foot'>"
        "<span class='mut' id='rp-cnt-%s'>Выбрано: %d</span>"
        "<button type='submit'>Применить</button>"
        "</div>"
        "</div>"
        "</div>"
        % (
            prefix,
            prefix, prefix, html.escape(val_str, quote=True),
            btn_cls, prefix, prefix, html.escape(btn_text),
            prefix,
            prefix, sel_class,
            prefix, sel_class,
            prefix, sel_class,
            prefix, sel_class,
            prefix, sel_class,
            prefix, sel_class,
            "".join(cells),
            prefix, len(sel_list),
        )
    )

RANGE_PICKER_JS = """<script>
function rpOpen(id, e){
  e.stopPropagation();
  document.querySelectorAll('.rp-pop').forEach(p => { if(p.id !== 'rp-pop-'+id) p.classList.remove('open'); });
  document.getElementById('rp-pop-'+id).classList.toggle('open');
}
document.addEventListener('click', () => {
  document.querySelectorAll('.rp-pop').forEach(p => p.classList.remove('open'));
});
function posSync(){
  const pop = document.getElementById('rp-pop-pos');
  const sel = Array.from(pop.querySelectorAll('.rp-cell.sel-hero')).map(el => el.dataset.p);
  document.getElementById('rp-inp-pos').value = sel.join(',');
  document.getElementById('rp-cnt-pos').textContent = 'Выбрано: ' + sel.length;
  const btn = document.getElementById('rp-btn-pos');
  if(sel.length === 0){ btn.textContent = 'Позиции: Все ▾'; btn.classList.remove('has-val'); }
  else if(sel.length <= 3){ btn.textContent = 'Позиции: ' + sel.join(', ') + ' ▾'; btn.classList.add('has-val'); }
  else { btn.textContent = 'Позиции: ' + sel.slice(0,2).join(', ') + '... (' + sel.length + ') ▾'; btn.classList.add('has-val'); }
}
function posToggle(p){
  const el = document.querySelector('#rp-pop-pos .rp-cell[data-p="'+p+'"]');
  if(el){ el.classList.toggle('sel-hero'); posSync(); }
}
function posClear(){
  document.querySelectorAll('#rp-pop-pos .rp-cell').forEach(el => el.classList.remove('sel-hero'));
  posSync();
}
function rpSync(id){
  const pop = document.getElementById('rp-pop-'+id);
  const sel = Array.from(pop.querySelectorAll('.rp-cell.sel-hero, .rp-cell.sel-opp')).map(el => el.dataset.c);
  document.getElementById('rp-inp-'+id).value = sel.join(',');
  document.getElementById('rp-cnt-'+id).textContent = 'Выбрано: ' + sel.length;
  const btn = document.getElementById('rp-btn-'+id);
  const title = id === 'hr' ? 'Карты Hero' : 'Карты Опп';
  if(sel.length === 0){ btn.textContent = title + ': Все ▾'; btn.classList.remove('has-val'); }
  else if(sel.length <= 3){ btn.textContent = title + ': ' + sel.join(', ') + ' ▾'; btn.classList.add('has-val'); }
  else { btn.textContent = title + ': ' + sel.slice(0,2).join(', ') + '... (' + sel.length + ') ▾'; btn.classList.add('has-val'); }
}
function rpToggle(id, combo, cls){
  const el = document.querySelector('#rp-pop-'+id+' .rp-cell[data-c="'+combo+'"]');
  if(el){ el.classList.toggle(cls); rpSync(id); }
}
function rpPreset(id, type, cls){
  const cells = document.querySelectorAll('#rp-pop-'+id+' .rp-cell');
  if (type === 'clear') {
    cells.forEach(el => el.classList.remove(cls));
    rpSync(id);
    return;
  }

  const sets = {
    'qq+': ['AA','KK','QQ'],
    'tt+': ['AA','KK','QQ','JJ','TT'],
    'pairs': ['AA','KK','QQ','JJ','TT','99','88','77','66','55','44','33','22'],
    'bway': ['AA','KK','QQ','JJ','TT','AKs','AQs','AJs','ATs','KQs','KJs','KTs','QJs','QTs','JTs','AKo','AQo','AJo','ATo','KQo','KJo','KTo','QJo','QTo','JTo'],
    'sc': ['JTs','T9s','98s','87s','76s','65s','54s']
  };
  const target = new Set(sets[type] || []);

  const allSelected = target.size > 0 && Array.from(target).every(combo => {
    const cell = document.querySelector('#rp-pop-'+id+' .rp-cell[data-c="'+combo+'"]');
    return cell && cell.classList.contains(cls);
  });

  cells.forEach(el => {
    if (target.has(el.dataset.c)) {
      el.classList.toggle(cls, !allSelected);
    }
  });

  rpSync(id);
}
</script>"""
