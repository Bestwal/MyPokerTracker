CSS = """:root, [data-theme="light"] {
  --bg: #f4f7f5;
  --fg: #16211b;
  --mut: #5c6e64;
  --line: #d6e0da;
  --line-soft: #e6ede9;
  --felt: #1b6b45;
  --felt-hover: #145436;
  --felt-soft: rgba(27, 107, 69, 0.10);
  --neg: #c93b2b;
  --blue: #2364aa;
  --ev: #d99b08;
  --card: #ffffff;
  --card-alt: #f8fbf9;
  --shadow: 0 1px 3px rgba(16, 36, 26, 0.05), 0 1px 2px rgba(16, 36, 26, 0.03);
}

[data-theme="dark"] {
  --bg: #0c1015;
  --fg: #eef2f6;
  --mut: #7f8b99;
  --line: #212934;
  --line-soft: #1a212b;
  --felt: #2ec28b;
  --felt-hover: #26ad7b;
  --felt-soft: rgba(46, 194, 139, 0.14);
  --neg: #f05a5b;
  --blue: #58a6ff;
  --ev: #f2c94c;
  --card: #141920;
  --card-alt: #192029;
  --shadow: 0 4px 16px rgba(0, 0, 0, 0.38);
}

* { box-sizing: border-box; }

body {
  margin: 0;
  background: var(--bg);
  color: var(--fg);
  font: 14px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  font-variant-numeric: tabular-nums;
  -webkit-font-smoothing: antialiased;
}

main {
  max-width: 1240px;
  margin: 0 auto;
  padding: 18px 20px 64px;
}

/* Шапка */
.topbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 16px;
  margin-bottom: 16px;
  background: var(--card);
  border: 1px solid var(--line);
  border-radius: 12px;
  box-shadow: var(--shadow);
}

.topbar-left {
  display: flex;
  align-items: center;
  gap: 20px;
  flex-wrap: wrap;
}

h1 {
  font-size: 19px;
  font-weight: 800;
  letter-spacing: -0.3px;
  margin: 0;
  display: flex;
  align-items: center;
  gap: 8px;
}

.brand-dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: var(--felt);
  box-shadow: 0 0 8px var(--felt);
  display: inline-block;
}

nav {
  display: flex;
  gap: 6px;
  align-items: center;
}

nav a {
  display: inline-flex;
  align-items: center;
  height: 32px;
  padding: 0 15px;
  background: var(--card-alt);
  color: var(--fg);
  border: 1px solid var(--line);
  border-radius: 8px;
  text-decoration: none;
  font-size: 13px;
  font-weight: 600;
  transition: all 0.15s ease;
}

nav a:hover {
  border-color: var(--felt);
  background: var(--felt-soft);
}

nav a.active {
  background: var(--felt);
  color: #ffffff;
  border-color: var(--felt);
}

[data-theme="dark"] nav a.active {
  color: #081510;
  font-weight: 700;
}

button.theme-btn,
[data-theme="dark"] button.theme-btn {
  background: var(--card-alt);
  color: var(--fg);
  border: 1px solid var(--line);
  border-radius: 8px;
  height: 32px;
  padding: 0 13px;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

button.theme-btn:hover,
[data-theme="dark"] button.theme-btn:hover {
  border-color: var(--felt);
  background: var(--felt-soft);
}

h2 {
  font-size: 15px;
  font-weight: 700;
  margin: 22px 0 10px;
  letter-spacing: -0.1px;
}

a { color: var(--felt); }
.mut { color: var(--mut); }
.neg { color: var(--neg); font-weight: 600; }
.pos { color: var(--felt); font-weight: 600; }
.blue { color: var(--blue); font-weight: 600; }

/* Панель фильтров */
.toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin: 0 0 12px;
  padding: 12px 16px;
  background: var(--card);
  border: 1px solid var(--line);
  border-radius: 12px;
  box-shadow: var(--shadow);
}

.profile-group {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  margin: 0;
}

.profile-group label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  color: var(--mut);
  font-weight: 500;
}

.period-switch {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  font-size: 13px;
}

.period-switch > span {
  color: var(--mut);
  font-weight: 500;
  margin-right: 2px;
}

.period-switch a {
  display: inline-flex;
  align-items: center;
  height: 32px;
  padding: 0 13px;
  border: 1px solid var(--line);
  border-radius: 8px;
  text-decoration: none;
  font-size: 13px;
  font-weight: 600;
  color: var(--fg);
  background: var(--card-alt);
  transition: all 0.15s ease;
}

.period-switch a:hover {
  border-color: var(--felt);
  background: var(--felt-soft);
}

.period-switch a.selected {
  background: var(--felt);
  color: #ffffff;
  border-color: var(--felt);
  font-weight: 700;
}

[data-theme="dark"] .period-switch a.selected {
  color: #081510;
}

.date-range {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin: 0;
  padding-left: 6px;
}

/* Форма импорта */
.import-bar {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  align-items: center;
  margin: 0 0 16px;
  padding: 10px 16px;
  background: var(--card);
  border: 1px solid var(--line);
  border-radius: 12px;
  box-shadow: var(--shadow);
}

form {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  align-items: center;
  margin: 10px 0;
}

input, select, button {
  font: inherit;
  height: 32px;
  padding: 0 10px;
  border: 1px solid var(--line);
  background: var(--card-alt);
  color: var(--fg);
  border-radius: 8px;
  font-size: 13px;
}

input:focus, select:focus {
  outline: none;
  border-color: var(--felt);
}

input[type=date] {
  padding: 0 8px;
}

[data-theme="dark"] input[type=date]::-webkit-calendar-picker-indicator {
  filter: invert(0.82);
  cursor: pointer;
}

input[type=text] {
  flex: 1;
  min-width: 220px;
}

button {
  background: var(--felt);
  color: #ffffff;
  border-color: var(--felt);
  cursor: pointer;
  font-weight: 600;
  padding: 0 14px;
  transition: all 0.15s ease;
}

[data-theme="dark"] button {
  color: #081510;
  font-weight: 700;
}

button:hover {
  background: var(--felt-hover);
  border-color: var(--felt-hover);
}

button.sec,
[data-theme="dark"] button.sec {
  background: var(--card-alt);
  color: var(--fg);
  border-color: var(--line);
  font-weight: 600;
}

button.sec:hover,
[data-theme="dark"] button.sec:hover {
  border-color: var(--felt);
  background: var(--felt-soft);
}

/* Таблицы (в стиле pd stats) */
.wrap {
  overflow-x: auto;
  background: var(--card);
  border: 1px solid var(--line);
  border-radius: 12px;
  box-shadow: var(--shadow);
}

table {
  border-collapse: collapse;
  width: 100%;
  background: var(--card);
  font-size: 13px;
}

th, td {
  padding: 10px 10px;
  text-align: right;
  border-bottom: 1px solid var(--line-soft);
  white-space: nowrap;
}

th:first-child, td:first-child {
  text-align: left;
  padding-left: 16px;
}

th:last-child, td:last-child {
  padding-right: 16px;
}

th {
  font-weight: 700;
  color: var(--mut);
  font-size: 11px;
  text-transform: uppercase;
  letter-spacing: 0.4px;
  background: var(--card-alt);
  border-bottom: 1px solid var(--line);
  white-space: normal;
  vertical-align: bottom;
}

tbody tr:hover td {
  background: var(--felt-soft);
}

/* Пилюля лимита в первой колонке (как 25/50 на скриншоте) */
[data-theme="dark"] td:first-child a {
  display: inline-block;
  padding: 3px 10px;
  border-radius: 999px;
  background: #202834;
  border: 1px solid #2e3847;
  color: #e6edf5;
  text-decoration: none;
  font-weight: 600;
  font-size: 12px;
  transition: all 0.15s ease;
}

[data-theme="dark"] td:first-child a:hover {
  border-color: var(--felt);
  background: var(--felt-soft);
  color: var(--felt);
}

tr.total-row td {
  font-weight: 700;
  border-top: 2px solid var(--line);
  border-bottom: none;
  background: var(--card-alt);
}

tr.active-stake td {
  background: var(--felt-soft);
}

[data-theme="dark"] tr.active-stake td:first-child a {
  background: var(--felt);
  color: #081510;
  border-color: var(--felt);
  font-weight: 700;
}

/* Спойлер статистики по позициям */
details {
  margin-top: 16px;
}

details > summary {
  cursor: pointer;
  font-weight: 700;
  font-size: 14px;
  color: var(--fg);
  padding: 10px 14px;
  background: var(--card);
  border: 1px solid var(--line);
  border-radius: 12px;
  box-shadow: var(--shadow);
  user-select: none;
  list-style-position: inside;
}

details[open] > summary {
  border-bottom-left-radius: 0;
  border-bottom-right-radius: 0;
  border-bottom: none;
}

details[open] > .wrap {
  border-top-left-radius: 0;
  border-top-right-radius: 0;
}

/* Кнопки матрицы и графика */
.matrix-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin: 16px 0 10px;
}

.chart-switch {
  margin: 6px 0;
  font-size: 13px;
  color: var(--mut);
}

.chart-switch a, .btn-link {
  display: inline-flex;
  align-items: center;
  height: 30px;
  padding: 0 13px;
  border: 1px solid var(--line);
  border-radius: 8px;
  text-decoration: none;
  background: var(--card);
  color: var(--fg);
  font-size: 13px;
  font-weight: 600;
  box-shadow: var(--shadow);
}

.chart-switch a:hover, .btn-link:hover {
  border-color: var(--felt);
  background: var(--felt-soft);
}

.chart-switch a.selected, .btn-link.selected {
  background: var(--felt);
  color: #ffffff;
  border-color: var(--felt);
  font-weight: 700;
}

[data-theme="dark"] .chart-switch a.selected,
[data-theme="dark"] .btn-link.selected {
  color: #081510;
}

.chart-legend {
  font-size: 13px;
  margin: 8px 0;
}

svg {
  width: 100%;
  height: auto;
  background: var(--card);
  border: 1px solid var(--line);
  border-radius: 12px;
  box-shadow: var(--shadow);
  display: block;
}

/* Блок Итоги */
.summary {
  margin-top: 22px;
}

.summary-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}

.summary-grid > div {
  background: var(--card);
  border: 1px solid var(--line);
  border-top: 3px solid var(--felt);
  padding: 14px 16px;
  border-radius: 12px;
  min-width: 0;
  box-shadow: var(--shadow);
}

.summary-grid > div:nth-child(3) {
  border-top-color: var(--blue);
}

.summary-grid > div:nth-child(4) {
  border-top-color: var(--neg);
}

.summary-grid span {
  display: block;
  color: var(--mut);
  font-size: 12.5px;
  font-weight: 500;
}

.summary-grid strong {
  display: block;
  font-size: 20px;
  font-weight: 700;
  margin-top: 6px;
  letter-spacing: -0.3px;
}

@media (max-width: 720px) {
  .summary-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}

/* Остальные компоненты (сессии, матрица, пикер карт) */
.sessions-scroll { max-height: 360px; overflow: auto; border: 1px solid var(--line); border-radius: 12px; background: var(--card); box-shadow: var(--shadow); }
.sessions-scroll table { border: 0; }
.sessions-scroll thead th { position: sticky; top: 0; background: var(--card-alt); z-index: 2; box-shadow: 0 1px 0 var(--line); }
.sessions-scroll tfoot tr.total-row td { position: sticky; bottom: 0; background: var(--card-alt); z-index: 3; font-weight: 700; box-shadow: 0 -2px 0 var(--line); }
th a.sort-link { color: var(--mut); text-decoration: none; display: inline-flex; align-items: center; gap: 3px; }
th a.sort-link:hover, th a.sort-link.active { color: var(--felt); font-weight: 700; }
tr.hand-row { cursor: pointer; }
pre { background: var(--card); border: 1px solid var(--line); border-radius: 12px; padding: 12px; overflow-x: auto; font-size: 13px; }
.msg { background: var(--card); border: 1px solid var(--line); border-left: 4px solid var(--felt); border-radius: 8px; padding: 10px 14px; margin: 12px 0; box-shadow: var(--shadow); }

.matrix-grid { display: grid; grid-template-columns: repeat(13, minmax(56px, 1fr)); gap: 3px; background: #0c1015; padding: 6px; border-radius: 12px; border: 1px solid var(--line); overflow-x: auto; }
.m-cell { display: flex; flex-direction: column; align-items: center; justify-content: center; padding: 5px 2px; border-radius: 5px; text-decoration: none; color: #f5f5f5; min-height: 46px; border: 1px solid rgba(255,255,255,.08); }
.m-cell.pair { border: 1.5px solid rgba(255,255,255,.78); }
.m-cell:hover { outline: 2px solid #fff; z-index: 2; }
.m-combo { font-weight: 700; font-size: 12px; line-height: 1.15; }
.m-val { font-size: 11px; line-height: 1.15; margin-top: 2px; opacity: .95; }
.m-cnt { font-size: 9px; opacity: .7; }

.c-badge { display: inline-flex; align-items: center; justify-content: center; min-width: 26px; padding: 1px 5px; margin-right: 3px; border-radius: 5px; font-weight: 700; font-size: 12px; border: 1px solid rgba(127,127,127,.28); letter-spacing: -.2px; }
.c-s { color: #1d2420; background: rgba(100,110,105,.12); border-color: rgba(100,110,105,.35); }
.c-h { color: #c92a2a; background: rgba(201,42,42,.10); border-color: rgba(201,42,42,.35); }
.c-d { color: #1971c2; background: rgba(25,113,194,.10); border-color: rgba(25,113,194,.35); }
.c-c { color: #2b8a3e; background: rgba(43,138,62,.10); border-color: rgba(43,138,62,.35); }
[data-theme="dark"] .c-s { color: #e9ecef; background: rgba(255,255,255,.08); border-color: rgba(255,255,255,.24); }
[data-theme="dark"] .c-h { color: #ff8787; background: rgba(255,107,107,.14); border-color: rgba(255,107,107,.35); }
[data-theme="dark"] .c-d { color: #74c0fc; background: rgba(77,171,247,.14); border-color: rgba(77,171,247,.35); }
[data-theme="dark"] .c-c { color: #69db7c; background: rgba(81,207,102,.14); border-color: rgba(81,207,102,.35); }
.c-sep { margin: 0 4px; color: var(--mut); font-weight: 600; }

.rp-wrap { position: relative; display: inline-block; }
button.rp-btn,
[data-theme="dark"] button.rp-btn {
  background: var(--card-alt);
  color: var(--fg);
  border: 1px solid var(--line);
  font-weight: 600;
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
button.rp-btn:hover,
[data-theme="dark"] button.rp-btn:hover {
  border-color: var(--felt);
  background: var(--felt-soft);
}
button.rp-btn.has-val,
[data-theme="dark"] button.rp-btn.has-val {
  border-color: var(--felt);
  background: var(--felt-soft);
  color: var(--fg);
  font-weight: 600;
}
.rp-pop { display: none; position: absolute; top: calc(100% + 6px); left: 0; z-index: 50; background: var(--card); border: 1px solid var(--line); border-radius: 10px; padding: 10px; box-shadow: 0 12px 32px rgba(0,0,0,.38); width: 430px; max-width: 94vw; }
.rp-pop.open { display: block; }
.rp-presets { display: flex; flex-wrap: wrap; gap: 4px; margin-bottom: 8px; }
.rp-presets button,
[data-theme="dark"] .rp-presets button {
  padding: 0 8px;
  height: 26px;
  font-size: 11px;
  background: var(--bg);
  color: var(--fg);
  border: 1px solid var(--line);
  font-weight: 500;
}
.rp-presets button:hover,
[data-theme="dark"] .rp-presets button:hover {
  border-color: var(--felt);
}
.rp-grid { display: grid; grid-template-columns: repeat(13, 1fr); gap: 2px; user-select: none; }
.rp-cell { text-align: center; font-size: 11px; font-weight: 600; padding: 5px 0; border-radius: 4px; cursor: pointer; background: var(--bg); color: var(--fg); border: 1px solid transparent; }
.rp-cell.pair { border-color: rgba(127,127,127,.4); }
.rp-cell:hover { border-color: var(--fg); }
.rp-cell.sel-hero { background: #2ec28b; color: #081510; border-color: #2ec28b; }
.rp-cell.sel-opp { background: #f05a5b; color: #fff; border-color: #f05a5b; }
.rp-foot { display: flex; justify-content: space-between; align-items: center; margin-top: 8px; font-size: 12px; }
"""

THEME_SCRIPT = """<script>
(function() {
  const saved = localStorage.getItem('mpt-theme') || 'dark';
  document.documentElement.setAttribute('data-theme', saved);
})();
function toggleTheme() {
  const cur = document.documentElement.getAttribute('data-theme') || 'dark';
  const next = cur === 'light' ? 'dark' : 'light';
  document.documentElement.setAttribute('data-theme', next);
  localStorage.setItem('mpt-theme', next);
  updateThemeBtn();
}
function updateThemeBtn() {
  const btn = document.getElementById('theme-toggle');
  if (!btn) return;
  const cur = document.documentElement.getAttribute('data-theme') || 'dark';
  btn.textContent = cur === 'light' ? '🌙 Тёмная тема' : '☀️ Светлая тема';
}
document.addEventListener('DOMContentLoaded', updateThemeBtn);
</script>"""
