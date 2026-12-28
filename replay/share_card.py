SHARE_CARD_HTML = """
<div id="pc-modal" style="display:none;position:fixed;inset:0;background:rgba(0,0,0,.78);z-index:100;align-items:center;justify-content:center;padding:16px" onclick="if(event.target===this)this.style.display='none'">
  <div style="background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px;max-width:96vw;max-height:94vh;display:flex;flex-direction:column;gap:10px;box-shadow:0 16px 48px rgba(0,0,0,.5)">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap">
      <strong style="font-size:15px">Карточка раздачи (PokerCraft)</strong>
      <div style="display:flex;gap:8px;flex-wrap:wrap">
        <button type="button" id="pc-copy-btn" onclick="copyShareImage(this)">📋 Копировать картинку</button>
        <button type="button" class="sec" onclick="downloadShareImage()">💾 Скачать PNG</button>
        <button type="button" class="sec" onclick="document.getElementById('pc-modal').style.display='none'">✕</button>
      </div>
    </div>
    <div style="overflow:auto;text-align:center;background:#111;border-radius:6px;padding:6px">
      <img id="pc-preview" alt="Карточка раздачи" style="max-width:100%;max-height:78vh;width:auto;height:auto;border-radius:4px;display:block;margin:0 auto">
    </div>
  </div>
</div>

<script>
let lastShareBlob = null;

function openShareModal() {
  const canvas = renderPokerCraftCanvas();
  const img = document.getElementById('pc-preview');
  img.src = canvas.toDataURL('image/png');
  canvas.toBlob(blob => { lastShareBlob = blob; }, 'image/png');
  document.getElementById('pc-modal').style.display = 'flex';
}

async function copyShareImage(btn) {
  if (!lastShareBlob) return;
  const old = btn.textContent;
  try {
    await navigator.clipboard.write([new ClipboardItem({ 'image/png': lastShareBlob })]);
    btn.textContent = '✅ Скопировано! Жмите Ctrl+V';
  } catch (e) {
    btn.textContent = 'Не удалось (нажмите Скачать PNG)';
  }
  setTimeout(() => btn.textContent = old, 2200);
}

function downloadShareImage() {
  const img = document.getElementById('pc-preview');
  if (!img.src) return;
  const a = document.createElement('a');
  a.href = img.src;
  a.download = 'hand_' + (DATA.id || 'share') + '.png';
  a.click();
}

function _rRect(ctx, x, y, w, h, r) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

function _drawCard(ctx, code, x, y, w, h, alpha = 1) {
  ctx.save();
  ctx.globalAlpha = alpha;
  const rad = Math.max(3, w * 0.12);
  _rRect(ctx, x, y, w, h, rad);

  if (!code || code.length < 2) {
    ctx.fillStyle = '#991b1b';
    ctx.fill();
    ctx.strokeStyle = 'rgba(255,255,255,0.75)';
    ctx.lineWidth = 1.1;
    ctx.stroke();
    ctx.restore();
    return;
  }

  const r = code[0] === 'T' ? '10' : code[0];
  const s = code[1].toLowerCase();
  const suitSym = { s: '♠', h: '♥', d: '♦', c: '♣' }[s] || s;
  const bgMap = {
    d: ['#1b5eb8', '#154a94'],
    s: ['#272a2e', '#17191c'],
    h: ['#a82020', '#7d1515'],
    c: ['#1d823b', '#14612b']
  };
  const [cTop, cBot] = bgMap[s] || bgMap.s;

  const grad = ctx.createLinearGradient(x, y, x, y + h);
  grad.addColorStop(0, cTop);
  grad.addColorStop(1, cBot);
  ctx.fillStyle = grad;
  ctx.fill();

  ctx.strokeStyle = 'rgba(255,255,255,0.58)';
  ctx.lineWidth = 1;
  ctx.stroke();

  ctx.fillStyle = '#ffffff';
  ctx.textBaseline = 'middle';

  // Левый верхний угол: ранг и под ним масть
  const tlX = x + w * 0.23;
  const tlFont = Math.max(8, Math.round(h * 0.24));
  ctx.textAlign = 'center';
  ctx.font = '800 ' + (r === '10' ? Math.round(tlFont * 0.88) : tlFont) + 'px -apple-system, Segoe UI, sans-serif';
  ctx.fillText(r, tlX, y + h * 0.20);

  ctx.font = Math.max(8, Math.round(h * 0.23)) + 'px -apple-system, Segoe UI, sans-serif';
  ctx.fillText(suitSym, tlX, y + h * 0.42);

  // Крупный белый номинал в основной области карты (справа-снизу)
  const bigScale = r === '10' ? 0.42 : 0.48;
  const bigFont = Math.max(10, Math.round(h * bigScale));
  ctx.font = '800 ' + bigFont + 'px -apple-system, Segoe UI, sans-serif';
  ctx.textAlign = 'center';
  ctx.fillText(r, x + w * 0.60, y + h * 0.67);

  ctx.restore();
}

function _posColor(pos) {
  const map = {
    'BTN': '#b91c1c', 'CO': '#b45309', 'HJ': '#047857',
    'UTG': '#1d4ed8', 'SB': '#4338ca', 'BB': '#0f766e', 'BTN/SB': '#b91c1c'
  };
  return map[pos] || '#475569';
}

function _collectStreetCards(boards, startIdx, count) {
  const seen = new Set();
  const out = [];
  (boards || []).forEach(b => {
    const slice = b.slice(startIdx, startIdx + count);
    const key = slice.join(',');
    if (slice.length > 0 && !seen.has(key)) {
      seen.add(key);
      out.push(...slice);
    }
  });
  return out;
}

function renderPokerCraftCanvas() {
  const firstStep = DATA.steps[0];
  const lastStep = DATA.steps[DATA.steps.length - 1];
  const pMap = {};
  firstStep.players.forEach(p => { pMap[p.name] = p; });
  const finalPlayers = {};
  lastStep.players.forEach(p => { finalPlayers[p.name] = p; });

  const cols = [
    { key: 'Blinds', title: 'Блайнды (Анте)', pot: null, cards: [], items: [] },
    { key: 'Preflop', title: 'Префлоп', pot: 0, cards: [], items: [] },
    { key: 'Flop', title: 'Флоп', pot: null, cards: [], items: [] },
    { key: 'Turn', title: 'Тёрн', pot: null, cards: [], items: [] },
    { key: 'River', title: 'Ривер', pot: null, cards: [], items: [] },
  ];
  const colMap = { Blinds: cols[0], Preflop: cols[1], Flop: cols[2], Turn: cols[3], River: cols[4] };
  const winnersMap = {};

  firstStep.players.forEach(p => {
    if (p.last_action && /^(SB|BB|МБ|ББ|Блайнд|Анте|Страддл)/i.test(p.last_action.trim())) {
      colMap.Blinds.items.push({ actor: p.name, text: p.last_action.trim() });
      colMap.Preflop.pot = firstStep.pot;
    }
  });

  let preflopActionStarted = false;
  for (let i = 1; i < DATA.steps.length; i++) {
    const st = DATA.steps[i];
    const prev = DATA.steps[i - 1];
    const pObj = st.actor ? st.players.find(x => x.name === st.actor) : null;
    const actTxt = (pObj ? (pObj.last_action || '') : '').trim();

    if (st.street === 'Flop' && prev.street !== 'Flop') {
      colMap.Flop.pot = prev.pot;
      colMap.Flop.cards = _collectStreetCards(lastStep.boards, 0, 3);
    } else if (st.street === 'Turn' && prev.street !== 'Turn') {
      colMap.Turn.pot = prev.pot;
      colMap.Turn.cards = _collectStreetCards(lastStep.boards, 3, 1);
    } else if (st.street === 'River' && prev.street !== 'River') {
      colMap.River.pot = prev.pot;
      colMap.River.cards = _collectStreetCards(lastStep.boards, 4, 1);
    }

    if (!st.actor) continue;
    if (/забирает|выигрывает/i.test(st.desc)) {
      const m = st.desc.match(/\$([\d.,]+)/);
      const amt = m ? parseFloat(m[1].replace(',', '')) : (finalPlayers[st.actor]?.won || 0);
      winnersMap[st.actor] = (winnersMap[st.actor] || 0) + amt;
      continue;
    }
    if (/показывает|Возврат/i.test(st.desc)) continue;

    if (st.street === 'Preflop') {
      if (/^(Фолд|Колл|Рейз|Чек|Бет|Лимп|All-in)/i.test(actTxt)) {
        preflopActionStarted = true;
      }
      if (!preflopActionStarted && actTxt) {
        colMap.Blinds.items.push({ actor: st.actor, text: actTxt });
        colMap.Preflop.pot = st.pot;
        continue;
      }
    }

    if (colMap[st.street] && actTxt) {
      colMap[st.street].items.push({ actor: st.actor, text: actTxt });
    }
  }

  const winners = Object.entries(winnersMap).map(([name, amount]) => ({ name, amount }));
  const allBoards = (lastStep.boards || []).filter(b => b && b.length > 0);
  const isMulti = allBoards.length > 1;
  const showdownPlayers = lastStep.players.filter(p => !p.folded && p.cards && p.cards.length === 2);

  let lastActiveColIdx = 1;
  for (let c = 4; c >= 1; c--) {
    if (cols[c].items.length > 0 || cols[c].cards.length > 0) {
      lastActiveColIdx = c;
      break;
    }
  }

  const resultCards = [];
  const winNames = new Set(winners.map(w => w.name));
  winners.forEach(w => {
    const fp = finalPlayers[w.name] || pMap[w.name] || {};
    resultCards.push({
      name: w.name,
      pos: fp.pos || '',
      winAmount: w.amount,
      cards: (fp.cards && fp.cards.length === 2) ? fp.cards : [],
    });
  });
  showdownPlayers.forEach(sp => {
    if (!winNames.has(sp.name)) {
      resultCards.push({
        name: sp.name,
        pos: sp.pos || '',
        winAmount: 0,
        cards: sp.cards,
      });
    }
  });

  const rowH = 52;
  const resCardH = 74;
  const resGap = 6;
  const colHeights = cols.map((c, idx) => {
    let h = c.items.length * rowH;
    if (idx === lastActiveColIdx && resultCards.length > 0) {
      h += 10 + resultCards.length * (resCardH + resGap);
    }
    return h;
  });

  const bodyH = Math.max(160, ...colHeights) + 14;
  const headerH = isMulti ? (362 + (allBoards.length - 1) * 28) : 372;
  const colHeadH = 78;
  const W = 900;
  const H = headerH + colHeadH + bodyH;
  const scale = 1.5;

  const canvas = document.createElement('canvas');
  canvas.width = Math.round(W * scale);
  canvas.height = Math.round(H * scale);
  const ctx = canvas.getContext('2d');
  ctx.scale(scale, scale);
  ctx.textBaseline = 'middle';

  // Общий фон
  ctx.fillStyle = '#181a1f';
  ctx.fillRect(0, 0, W, H);

  // Верхняя зона стола
  ctx.fillStyle = '#101417';
  ctx.fillRect(0, 0, W, headerH);

  // Овальный покерный стол
  const tblX = 110, tblY = 36, tblW = W - 220, tblH = headerH - 60;
  _rRect(ctx, tblX - 8, tblY - 8, tblW + 16, tblH + 16, tblH / 2 + 8);
  ctx.fillStyle = '#3a2b1d';
  ctx.fill();

  _rRect(ctx, tblX, tblY, tblW, tblH, tblH / 2);
  const grad = ctx.createRadialGradient(W / 2, tblY + tblH / 2, 20, W / 2, tblY + tblH / 2, 350);
  grad.addColorStop(0, '#246b47');
  grad.addColorStop(1, '#123824');
  ctx.fillStyle = grad;
  ctx.fill();
  ctx.strokeStyle = 'rgba(255,255,255,0.12)';
  ctx.lineWidth = 2;
  ctx.stroke();

  // Лимит и дата
  ctx.fillStyle = '#cbd5e1';
  ctx.font = '700 13px -apple-system, Segoe UI, sans-serif';
  ctx.textAlign = 'left';
  ctx.fillText((DATA.stake || '') + ' · ' + (DATA.ts || ''), 16, 18);

  // Борды по центру
  const bw = isMulti ? 32 : 40;
  const bh = isMulti ? 44 : 55;
  const bgap = isMulti ? 5 : 6;
  const rowGap = 4;
  const totalBW = 5 * bw + 4 * bgap;
  const startBX = (W - totalBW) / 2;
  const boardCount = Math.max(1, allBoards.length);
  const totalBoardsH = boardCount * bh + (boardCount - 1) * rowGap;
  const boardCenterY = tblY + tblH * 0.53;
  const firstBoardY = boardCenterY - totalBoardsH / 2;

  // Общий банк над бордом
  const totalWon = winners.reduce((s, w) => s + w.amount, 0) || lastStep.pot;
  const potBoxW = 142;
  const potY = firstBoardY - 30;
  _rRect(ctx, W / 2 - potBoxW / 2, potY, potBoxW, 23, 11.5);
  ctx.fillStyle = 'rgba(10,16,13,0.85)';
  ctx.fill();
  ctx.strokeStyle = 'rgba(247,213,96,0.5)';
  ctx.lineWidth = 1;
  ctx.stroke();

  ctx.textAlign = 'center';
  ctx.fillStyle = '#fde68a';
  ctx.font = '800 12.5px -apple-system, Segoe UI, sans-serif';
  ctx.fillText('Банк: $' + totalWon.toFixed(2), W / 2, potY + 12);

  if (allBoards.length === 0) {
    for (let i = 0; i < 5; i++) {
      _rRect(ctx, startBX + i * (bw + bgap), firstBoardY, bw, bh, 5);
      ctx.fillStyle = 'rgba(0,0,0,0.24)';
      ctx.fill();
    }
  } else {
    allBoards.forEach((b, bIdx) => {
      const by = firstBoardY + bIdx * (bh + rowGap);
      if (isMulti) {
        _rRect(ctx, startBX - 28, by + bh / 2 - 9, 22, 18, 4);
        ctx.fillStyle = 'rgba(0,0,0,0.48)';
        ctx.fill();
        ctx.fillStyle = '#d8f3e5';
        ctx.font = '800 10px -apple-system, Segoe UI, sans-serif';
        ctx.textAlign = 'center';
        ctx.fillText('#' + (bIdx + 1), startBX - 17, by + bh / 2);
      }
      for (let i = 0; i < 5; i++) {
        if (b[i]) {
          const isShared = bIdx > 0 && i < (lastStep.shared_prefix || 0);
          _drawCard(ctx, b[i], startBX + i * (bw + bgap), by, bw, bh, isShared ? 0.62 : 1.0);
        } else {
          _rRect(ctx, startBX + i * (bw + bgap), by, bw, bh, 5);
          ctx.fillStyle = 'rgba(0,0,0,0.24)';
          ctx.fill();
        }
      }
    });
  }

  // Рассадка игроков
  const nPlayers = firstStep.players.length;
  const coords = LAYOUTS[nPlayers] || LAYOUTS[6];

  firstStep.players.forEach((pInit, idx) => {
    const pEnd = finalPlayers[pInit.name] || pInit;
    const [xp, yp] = coords[idx % coords.length];
    const sx = (xp / 100) * W;
    const sy = (yp / 100) * headerH;
    const isHero = pInit.name === 'Hero';
    const winAmt = winnersMap[pInit.name] || 0;
    const isWin = winAmt > 0;
    const isFolded = Boolean(pEnd.folded) && !isWin;

    ctx.save();
    if (isFolded) ctx.globalAlpha = 0.65;

    const showCards = pEnd.cards && pEnd.cards.length === 2 && (isHero || pEnd.revealed);
    const cw = 30, ch = 40, cgap = 3;
    const cardsX = sx - (2 * cw + cgap) / 2;
    const cardsY = sy - 34;
    if (showCards) {
      _drawCard(ctx, pEnd.cards[0], cardsX, cardsY, cw, ch);
      _drawCard(ctx, pEnd.cards[1], cardsX + cw + cgap, cardsY, cw, ch);
    } else {
      _drawCard(ctx, null, cardsX, cardsY, cw, ch);
      _drawCard(ctx, null, cardsX + cw + cgap, cardsY, cw, ch);
    }

    const boxW = 136, boxH = 40;
    const bx = sx - boxW / 2;
    const by = sy + 2;
    _rRect(ctx, bx, by, boxW, boxH, 7);
    ctx.fillStyle = 'rgba(16, 22, 19, 0.94)';
    ctx.fill();
    ctx.strokeStyle = isWin ? '#facc15' : (isHero ? '#3ecf8e' : '#475569');
    ctx.lineWidth = isWin || isHero ? 2 : 1.2;
    ctx.stroke();

    if (isWin) {
      _rRect(ctx, bx + boxW - 34, by - 9, 34, 15, 4);
      ctx.fillStyle = '#facc15';
      ctx.fill();
      ctx.fillStyle = '#111827';
      ctx.font = '900 9.5px -apple-system, Segoe UI, sans-serif';
      ctx.textAlign = 'center';
      ctx.fillText('WIN', bx + boxW - 17, by - 1);
    }

    const posStr = pInit.pos || '';
    const pBadgeW = posStr.length > 3 ? 42 : 30;
    _rRect(ctx, bx + 5, by + 5, pBadgeW, 15, 3);
    ctx.fillStyle = _posColor(posStr);
    ctx.fill();
    ctx.fillStyle = '#ffffff';
    ctx.font = '800 9.5px -apple-system, Segoe UI, sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText(posStr, bx + 5 + pBadgeW / 2, by + 13);

    const nm = dispName(pInit.name);
    const shortNm = nm.length > 11 ? nm.slice(0, 10) + '…' : nm;
    ctx.fillStyle = isHero ? '#6ee7b7' : '#e2e8f0';
    ctx.font = '700 11px -apple-system, Segoe UI, sans-serif';
    ctx.textAlign = 'left';
    ctx.fillText(shortNm, bx + 9 + pBadgeW, by + 13);

    const endStack = (pEnd.stack !== undefined && pEnd.stack !== null) ? pEnd.stack : pInit.stack;
    ctx.fillStyle = endStack <= 0.001 ? '#94a3b8' : '#ffffff';
    ctx.font = '700 12px -apple-system, Segoe UI, sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText('$' + endStack.toFixed(2), sx, by + 30);

    if (pInit.is_btn) {
      const dx = xp < 50 ? bx + boxW + 12 : bx - 12;
      const dy = by + boxH / 2;
      ctx.beginPath();
      ctx.arc(dx, dy, 10, 0, Math.PI * 2);
      ctx.fillStyle = '#dc2626';
      ctx.fill();
      ctx.strokeStyle = '#ffffff';
      ctx.lineWidth = 1.8;
      ctx.stroke();
      ctx.fillStyle = '#ffffff';
      ctx.font = '900 10px -apple-system, Segoe UI, sans-serif';
      ctx.textAlign = 'center';
      ctx.fillText('D', dx, dy + 0.5);
    }

    ctx.restore();

    if (isWin) {
      const chipX = sx + (W / 2 - sx) * 0.36;
      const chipY = sy + (tblY + tblH / 2 - sy) * 0.44;
      const wLabel = '$' + winAmt.toFixed(2);
      const wBoxW = Math.max(66, wLabel.length * 8 + 18);
      _rRect(ctx, chipX - wBoxW / 2, chipY - 10, wBoxW, 20, 10);
      ctx.fillStyle = 'rgba(10, 16, 13, 0.88)';
      ctx.fill();
      ctx.strokeStyle = '#facc15';
      ctx.lineWidth = 1.3;
      ctx.stroke();
      ctx.fillStyle = '#fef08a';
      ctx.font = '800 11.5px -apple-system, Segoe UI, sans-serif';
      ctx.textAlign = 'center';
      ctx.fillText(wLabel, chipX, chipY + 0.5);
    }
  });

  // 5 колонок улиц
  const colW = W / 5;
  cols.forEach((col, idx) => {
    const cx = idx * colW;
    ctx.fillStyle = idx % 2 === 0 ? '#1e2026' : '#23262e';
    ctx.fillRect(cx, headerH, colW, H - headerH);

    // Шапка колонки
    ctx.fillStyle = '#14161a';
    ctx.fillRect(cx, headerH, colW, colHeadH);
    ctx.strokeStyle = '#2e323b';
    ctx.lineWidth = 1;
    ctx.strokeRect(cx + 0.5, headerH + 0.5, colW - 1, colHeadH - 1);

    ctx.textAlign = 'center';
    ctx.fillStyle = '#f8fafc';
    ctx.font = '700 13px -apple-system, Segoe UI, sans-serif';
    ctx.fillText(col.title, cx + colW / 2, headerH + 15);

    if (col.pot !== null) {
      ctx.fillStyle = '#94a3b8';
      ctx.font = '600 12px -apple-system, Segoe UI, sans-serif';
      ctx.fillText('$' + col.pot.toFixed(2), cx + colW / 2, headerH + 32);
    }

    if (col.cards.length > 0) {
      const mw = col.cards.length > 3 ? 18 : 21;
      const mh = col.cards.length > 3 ? 24 : 27;
      const mgap = 3;
      const totMW = col.cards.length * mw + (col.cards.length - 1) * mgap;
      let mx = cx + (colW - totMW) / 2;
      col.cards.forEach(c => {
        _drawCard(ctx, c, mx, headerH + 45, mw, mh);
        mx += mw + mgap;
      });
    }

    // Действия внутри колонки
    let curY = headerH + colHeadH + 8;
    col.items.forEach(it => {
      const iy = curY;
      const pl = pMap[it.actor] || { pos: '' };
      const isHero = it.actor === 'Hero';
      const label = dispName(it.actor);

      if (!isHero) {
        const pBadgeW = 34;
        _rRect(ctx, cx + 8, iy + 2, pBadgeW, 18, 4);
        ctx.fillStyle = _posColor(pl.pos);
        ctx.fill();
        ctx.fillStyle = '#ffffff';
        ctx.font = '800 10px -apple-system, Segoe UI, sans-serif';
        ctx.textAlign = 'center';
        ctx.fillText(pl.pos || '—', cx + 8 + pBadgeW / 2, iy + 11.5);

        ctx.fillStyle = '#cbd5e1';
        ctx.font = '600 11px -apple-system, Segoe UI, sans-serif';
        ctx.textAlign = 'left';
        const shortName = label.length > 13 ? label.slice(0, 12) + '…' : label;
        ctx.fillText(shortName, cx + 47, iy + 11.5);

        _rRect(ctx, cx + 46, iy + 22, colW - 56, 22, 5);
        ctx.fillStyle = /фолд/i.test(it.text) ? '#334155' : '#e2e8f0';
        ctx.fill();
        ctx.fillStyle = /фолд/i.test(it.text) ? '#cbd5e1' : '#0f172a';
        ctx.font = '700 11.5px -apple-system, Segoe UI, sans-serif';
        ctx.textAlign = 'center';
        ctx.fillText(it.text, cx + 46 + (colW - 56) / 2, iy + 33.5);
      } else {
        ctx.fillStyle = '#fde047';
        ctx.font = '700 10.5px -apple-system, Segoe UI, sans-serif';
        ctx.textAlign = 'right';
        ctx.fillText('Hero [' + (pl.pos || '') + ']', cx + colW - 10, iy + 11.5);

        _rRect(ctx, cx + 18, iy + 21, colW - 26, 23, 5);
        ctx.fillStyle = /фолд/i.test(it.text) ? '#475569' : '#facc15';
        ctx.fill();
        ctx.fillStyle = /фолд/i.test(it.text) ? '#e2e8f0' : '#111827';
        ctx.font = '800 11.5px -apple-system, Segoe UI, sans-serif';
        ctx.textAlign = 'center';
        ctx.fillText(it.text, cx + 18 + (colW - 26) / 2, iy + 33);
      }
      curY += rowH;
    });

    // Блок выигрыша и карт шоудауна прямо в конце последней активной колонки
    if (idx === lastActiveColIdx && resultCards.length > 0) {
      curY += 6;
      resultCards.forEach(rc => {
        const cardX = cx + 8;
        const cardW = colW - 16;
        const isW = rc.winAmount > 0;
        _rRect(ctx, cardX, curY, cardW, resCardH, 7);
        ctx.fillStyle = isW ? '#2c2514' : '#181b21';
        ctx.fill();
        ctx.strokeStyle = isW ? '#d97706' : '#334155';
        ctx.lineWidth = isW ? 1.4 : 1;
        ctx.stroke();

        const pBadgeW = 30;
        _rRect(ctx, cardX + 6, curY + 6, pBadgeW, 15, 3);
        ctx.fillStyle = _posColor(rc.pos);
        ctx.fill();
        ctx.fillStyle = '#ffffff';
        ctx.font = '800 9px -apple-system, Segoe UI, sans-serif';
        ctx.textAlign = 'center';
        ctx.fillText(rc.pos || '—', cardX + 6 + pBadgeW / 2, curY + 14);

        const nm = dispName(rc.name);
        const shortNm = nm.length > 13 ? nm.slice(0, 12) + '…' : nm;
        ctx.fillStyle = rc.name === 'Hero' ? '#fde047' : '#f1f5f9';
        ctx.font = '700 11px -apple-system, Segoe UI, sans-serif';
        ctx.textAlign = 'left';
        ctx.fillText(shortNm, cardX + 10 + pBadgeW, curY + 14);

        _rRect(ctx, cardX + 6, curY + 24, cardW - 12, 18, 4);
        ctx.fillStyle = isW ? '#92400e' : '#334155';
        ctx.fill();
        ctx.fillStyle = isW ? '#fef08a' : '#cbd5e1';
        ctx.font = '800 10.5px -apple-system, Segoe UI, sans-serif';
        ctx.textAlign = 'center';
        ctx.fillText(
          isW ? ('Выигрыш $' + rc.winAmount.toFixed(2)) : 'Шоудаун',
          cardX + cardW / 2,
          curY + 33.5
        );

        if (rc.cards && rc.cards.length === 2) {
          const mw = 21, mh = 26, mgap = 4;
          const sx = cardX + (cardW - (2 * mw + mgap)) / 2;
          _drawCard(ctx, rc.cards[0], sx, curY + 45, mw, mh);
          _drawCard(ctx, rc.cards[1], sx + mw + mgap, curY + 45, mw, mh);
        }

        curY += resCardH + resGap;
      });
    }
  });

  return canvas;
}
</script>
"""
