// 잡핏 — 정적 페이지. data/postings.json 과 data/taxonomy.json 만 읽습니다.

const $ = (s, el = document) => el.querySelector(s);
const PAGE = 30;
const store = {
  get(k, d) { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* 저장 불가 환경 */ } },
};

const state = {
  tax: null, all: [], meta: {},
  prefs: { sectors: [], fields: [], targets: [], q: '', soon: false, rolling: true, hasInfo: false, sort: 'rec' },
  tab: 'all', shown: PAGE,
  saved: new Set(store.get('jf.saved', [])),
};

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const safeUrl = (u) => (/^https?:\/\//i.test(u || '') ? u : '');

// ── 날짜 ────────────────────────────────────────────────
function todayKST() {
  const now = new Date(Date.now() + 9 * 3600e3);
  return now.toISOString().slice(0, 10);
}
const TODAY = todayKST();
function daysLeft(end) {
  if (!end) return null;
  return Math.round((Date.parse(end) - Date.parse(TODAY)) / 86400e3);
}
function fmtDate(d) {
  if (!d) return '';
  const [y, m, day] = d.split('-');
  const wd = '일월화수목금토'[new Date(`${d}T00:00:00Z`).getUTCDay()];
  return `${y === TODAY.slice(0, 4) ? '' : y.slice(2) + '.'}${+m}.${+day}(${wd})`;
}
function periodText(p) {
  if (p.deadline_type === 'asap') return `${p.start ? fmtDate(p.start) + ' ~ ' : ''}채용 시 마감`;
  if (p.deadline_type === 'always') return '상시 모집';
  if (p.start && p.end) return `${fmtDate(p.start)} ~ ${fmtDate(p.end)}`;
  return p.end ? `~ ${fmtDate(p.end)}` : '원문 확인';
}
function ddayBadge(p) {
  if (p.deadline_type === 'asap') return '<span class="dday soft">채용 시 마감</span>';
  if (p.deadline_type === 'always') return '<span class="dday soft">상시</span>';
  const d = daysLeft(p.end);
  if (d === null) return '';
  const cls = d <= 3 ? 'hot' : d <= 7 ? 'warm' : '';
  return `<span class="dday ${cls}">${d === 0 ? 'D-DAY' : 'D-' + d}</span>`;
}

// ── 추천 점수 ───────────────────────────────────────────
function score(p, prefs) {
  let s = 0; const why = [];
  const fl = state.tax.fieldLabel;
  if (prefs.fields.length) {
    const hit = (p.fields || []).filter((f) => prefs.fields.includes(f));
    if (hit.length) {
      s += 40 + 10 * (hit.length - 1) + (prefs.fields.includes(p.fields[0]) ? 10 : 0);
      why.push(hit.map((f) => fl[f]).join('·') + ' 분야');
    }
  }
  if (prefs.targets.length) {
    const t = p.targets || [];
    if (t.some((x) => prefs.targets.includes(x))) { s += 15; why.push(state.tax.targetLabel[t.find((x) => prefs.targets.includes(x))] + ' 대상'); }
    else if (t.includes('anyone')) { s += 10; why.push('대상 제한 없음'); }
    else if (!t.length) s += 4;
  }
  const d = daysLeft(p.end);
  if (p.deadline_type === 'date' && d !== null) {
    s += d <= 3 ? 12 : d <= 7 ? 10 : d <= 14 ? 6 : d <= 30 ? 3 : 0;
    if (d <= 7) why.push('곧 마감');
  } else s += p.deadline_type === 'asap' ? 4 : 1;
  const age = p.first_seen ? daysLeft(p.first_seen) : -99;
  if (age !== null && age >= -3) { s += 5; why.push('새 공고'); }
  s += (p.headcount ? 2 : 0) + (p.target_text ? 2 : 0) + (p.start ? 1 : 0);
  return { s, why };
}

function passes(p, prefs, tab) {
  if (p.deadline_type === 'date' && (!p.end || p.end < TODAY)) return false;
  if (tab === 'saved') return state.saved.has(p.id);
  if (prefs.sectors.length && !prefs.sectors.includes(p.sector)) return false;
  if (prefs.fields.length && !(p.fields || []).some((f) => prefs.fields.includes(f))) return false;
  if (prefs.targets.length) {
    const t = p.targets || [];
    if (t.length && !t.includes('anyone') && !t.some((x) => prefs.targets.includes(x))) return false;
  }
  if (!prefs.rolling && p.deadline_type !== 'date') return false;
  const d = daysLeft(p.end);
  if ((prefs.soon || tab === 'week') && !(p.deadline_type === 'date' && d !== null && d <= 7)) return false;
  if (prefs.hasInfo && !(p.headcount || p.target_text)) return false;
  if (prefs.q) {
    const hay = `${p.title} ${p.org} ${(p.tags || []).join(' ')} ${p.target_text || ''}`.toLowerCase();
    if (!prefs.q.toLowerCase().split(/\s+/).every((w) => hay.includes(w))) return false;
  }
  return true;
}

function sorted(list, prefs) {
  const withScore = list.map((p) => ({ p, ...score(p, prefs) }));
  const endKey = (p) => (p.deadline_type === 'date' ? p.end : '9999');
  if (prefs.sort === 'deadline') withScore.sort((a, b) => endKey(a.p).localeCompare(endKey(b.p)));
  else if (prefs.sort === 'new') withScore.sort((a, b) => (b.p.first_seen || '').localeCompare(a.p.first_seen || '') || endKey(a.p).localeCompare(endKey(b.p)));
  else withScore.sort((a, b) => b.s - a.s || endKey(a.p).localeCompare(endKey(b.p)));
  return withScore;
}

// ── 렌더링 ──────────────────────────────────────────────
function chip(key, label, on, count, extra = '') {
  return `<button class="chip${on ? ' on' : ''}" data-key="${esc(key)}" aria-pressed="${on}" ${extra}>${esc(label)}${count != null ? `<em>${count}</em>` : ''}</button>`;
}

function renderFilters() {
  const { tax, prefs, all } = state;
  const open = all.filter((p) => passes(p, { ...prefs, sectors: [], fields: [], targets: [], q: '', soon: false, hasInfo: false }, 'all'));
  const cnt = (fn) => open.reduce((m, p) => { fn(p).forEach((k) => { m[k] = (m[k] || 0) + 1; }); return m; }, {});
  const bySector = cnt((p) => [p.sector]);
  const inSector = prefs.sectors.length ? open.filter((p) => prefs.sectors.includes(p.sector)) : open;
  const byField = inSector.reduce((m, p) => { (p.fields || []).forEach((f) => { m[f] = (m[f] || 0) + 1; }); return m; }, {});

  $('#sector-chips').innerHTML = tax.sectors.map((s) => chip(s.key, s.label, prefs.sectors.includes(s.key), bySector[s.key] || 0, `title="${esc(s.desc)}"`)).join('');
  const groups = [...new Set(tax.fields.map((f) => f.group))];
  $('#field-groups').innerHTML = groups.map((g) => `
    <div class="fgroup"><div class="fgroup-name">${esc(g)}</div><div class="chips">
      ${tax.fields.filter((f) => f.group === g).map((f) => chip(f.key, f.label, prefs.fields.includes(f.key), byField[f.key] || 0)).join('')}
    </div></div>`).join('');
  $('#target-chips').innerHTML = tax.targets.map((t) => chip(t.key, t.label, prefs.targets.includes(t.key), null, `title="${esc(t.desc)}"`)).join('');
  $('#q').value = prefs.q; $('#soon').checked = prefs.soon; $('#rolling').checked = prefs.rolling; $('#has-info').checked = prefs.hasInfo; $('#sort').value = prefs.sort;

  const pills = [
    ...prefs.sectors.map((k) => ['sectors', k, tax.sectorLabel[k]]),
    ...prefs.fields.map((k) => ['fields', k, tax.fieldLabel[k]]),
    ...prefs.targets.map((k) => ['targets', k, tax.targetLabel[k]]),
  ];
  $('#active-filters').innerHTML = pills.length
    ? pills.map(([g, k, l]) => `<button class="pill" data-group="${g}" data-key="${esc(k)}">${esc(l)} <span aria-hidden="true">×</span></button>`).join('')
    : '<button class="hint" id="hint-open">조건을 고르면 딱 맞는 공고부터 보여드려요</button>';
}

function card(item) {
  const { p, why } = item;
  const tax = state.tax;
  const saved = state.saved.has(p.id);
  const rows = [
    ['모집기간', periodText(p)],
    ['모집대상', p.target_text || '원문 확인'],
    ['모집인원', p.headcount || '원문 확인'],
  ];
  if (p.reward) rows.push([p.sector === 'contest' ? '시상·혜택' : p.source === 'jobaba' ? '급여' : '혜택', p.reward]);
  if (p.employment && ['intern', 'recruit', 'career'].includes(p.sector)) rows.push(['고용형태', p.employment]);
  if (p.region) rows.push(['지역', p.region]);
  const cal = p.deadline_type === 'date' && p.end
    ? `https://calendar.google.com/calendar/render?action=TEMPLATE&text=${encodeURIComponent('[마감] ' + p.title)}&dates=${p.end.replace(/-/g, '')}/${p.end.replace(/-/g, '')}&details=${encodeURIComponent(p.url)}`
    : '';
  return `
  <article class="card s-${esc(p.sector)}">
    <div class="card-top">
      <span class="sector">${esc(tax.sectorLabel[p.sector] || p.sector)}</span>
      ${ddayBadge(p)}
      ${p.first_seen && daysLeft(p.first_seen) >= -2 ? '<span class="new">NEW</span>' : ''}
      <button class="save${saved ? ' on' : ''}" data-id="${esc(p.id)}" aria-pressed="${saved}" title="${saved ? '저장 취소' : '저장'}">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 3h12v18l-6-4-6 4z"/></svg>
      </button>
    </div>
    <h3><a href="${esc(safeUrl(p.url))}" target="_blank" rel="noopener">${esc(p.title)}</a></h3>
    <p class="org">${esc(p.org)}${p.org_type ? ` <span>· ${esc(p.org_type)}</span>` : ''}</p>
    <dl class="facts">${rows.map(([k, v]) => `<div><dt>${k}</dt><dd>${esc(v)}</dd></div>`).join('')}</dl>
    <div class="card-foot">
      <div class="tags">${(p.fields || []).filter((f) => f !== 'etc').map((f) => `<span class="tag${state.prefs.fields.includes(f) ? ' hit' : ''}">${esc(tax.fieldLabel[f])}</span>`).join('')}</div>
      <div class="actions">
        ${cal ? `<a class="act" href="${esc(cal)}" target="_blank" rel="noopener" title="구글 캘린더에 마감일 추가">캘린더</a>` : ''}
        ${safeUrl(p.apply_url) ? `<a class="act" href="${esc(p.apply_url)}" target="_blank" rel="noopener">접수·홈페이지</a>` : ''}
        <a class="act primary" href="${esc(safeUrl(p.url))}" target="_blank" rel="noopener">원문 보기</a>
      </div>
    </div>
    <p class="meta">${why.length && state.tab !== 'saved' ? `<span class="why">추천 이유 · ${esc(why.slice(0, 3).join(', '))}</span>` : ''}<span class="src">출처 ${esc(tax.sourceLabel[p.source] || p.source)}</span></p>
  </article>`;
}

function render() {
  const { prefs, tab } = state;
  renderFilters();
  const list = sorted(state.all.filter((p) => passes(p, prefs, tab)), prefs);
  const counts = {
    all: state.all.filter((p) => passes(p, prefs, 'all')).length,
    week: state.all.filter((p) => passes(p, prefs, 'week')).length,
    saved: state.all.filter((p) => passes(p, prefs, 'saved')).length,
  };
  for (const k of Object.keys(counts)) $(`#cnt-${k}`).textContent = counts[k];
  $('#list').innerHTML = list.slice(0, state.shown).map(card).join('');
  $('#more').hidden = list.length <= state.shown;
  $('#more').textContent = `더 보기 (${list.length - state.shown}건 남음)`;
  const empty = $('#empty');
  if (!state.all.length) {
    empty.hidden = false;
    empty.innerHTML = '<strong>아직 모은 공고가 없어요.</strong><p>GitHub Actions 가 첫 수집을 마치면 자동으로 채워져요. (보통 배포 후 5~10분)</p>';
  } else if (!list.length) {
    empty.hidden = false;
    empty.innerHTML = tab === 'saved'
      ? '<strong>저장한 공고가 없어요.</strong><p>카드 오른쪽 위 책갈피를 누르면 여기에 모여요. (이 브라우저에만 저장돼요)</p>'
      : '<strong>조건에 맞는 공고가 없어요.</strong><p>분야나 대상을 조금 넓혀 보세요.</p>';
  } else empty.hidden = true;
}

// ── 상태 저장 · URL 공유 ─────────────────────────────────
function savePrefs() {
  store.set('jf.prefs', state.prefs);
  const u = new URL(location.href);
  const { sectors, fields, targets, q } = state.prefs;
  [['s', sectors], ['f', fields], ['t', targets]].forEach(([k, v]) => (v.length ? u.searchParams.set(k, v.join(',')) : u.searchParams.delete(k)));
  q ? u.searchParams.set('q', q) : u.searchParams.delete('q');
  history.replaceState(null, '', u);
}
function loadPrefs() {
  Object.assign(state.prefs, store.get('jf.prefs', {}));
  const u = new URL(location.href);
  const list = (k) => (u.searchParams.get(k) || '').split(',').filter(Boolean);
  if (u.searchParams.has('s') || u.searchParams.has('f') || u.searchParams.has('t')) {
    state.prefs.sectors = list('s'); state.prefs.fields = list('f'); state.prefs.targets = list('t');
  }
  if (u.searchParams.has('q')) state.prefs.q = u.searchParams.get('q');
  // 예전 버전에 저장된 없는 키(예: 청소년)는 버림
  const valid = { sectors: state.tax.sectorLabel, fields: state.tax.fieldLabel, targets: state.tax.targetLabel };
  for (const k of Object.keys(valid)) state.prefs[k] = (state.prefs[k] || []).filter((x) => x in valid[k]);
}
function update() { state.shown = PAGE; savePrefs(); render(); }
function toast(msg) {
  const t = $('#toast'); t.textContent = msg; t.classList.add('show');
  clearTimeout(toast.t); toast.t = setTimeout(() => t.classList.remove('show'), 2000);
}

// ── 이벤트 ──────────────────────────────────────────────
function toggle(arr, k) { const i = arr.indexOf(k); i >= 0 ? arr.splice(i, 1) : arr.push(k); }
function bind() {
  $('#sector-chips').addEventListener('click', (e) => { const b = e.target.closest('.chip'); if (b) { toggle(state.prefs.sectors, b.dataset.key); update(); } });
  $('#field-groups').addEventListener('click', (e) => { const b = e.target.closest('.chip'); if (b) { toggle(state.prefs.fields, b.dataset.key); update(); } });
  $('#target-chips').addEventListener('click', (e) => { const b = e.target.closest('.chip'); if (b) { toggle(state.prefs.targets, b.dataset.key); update(); } });
  $('#active-filters').addEventListener('click', (e) => { const b = e.target.closest('.pill'); if (b) { toggle(state.prefs[b.dataset.group], b.dataset.key); update(); } });
  let qt; $('#q').addEventListener('input', (e) => { clearTimeout(qt); qt = setTimeout(() => { state.prefs.q = e.target.value.trim(); update(); }, 200); });
  $('#soon').addEventListener('change', (e) => { state.prefs.soon = e.target.checked; update(); });
  $('#rolling').addEventListener('change', (e) => { state.prefs.rolling = e.target.checked; update(); });
  $('#has-info').addEventListener('change', (e) => { state.prefs.hasInfo = e.target.checked; update(); });
  $('#sort').addEventListener('change', (e) => { state.prefs.sort = e.target.value; update(); });
  $('#reset').addEventListener('click', () => { Object.assign(state.prefs, { sectors: [], fields: [], targets: [], q: '', soon: false, rolling: true, hasInfo: false }); update(); });
  $('#more').addEventListener('click', () => { state.shown += PAGE; render(); });
  document.querySelectorAll('.tab').forEach((t) => t.addEventListener('click', () => {
    state.tab = t.dataset.tab; state.shown = PAGE;
    document.querySelectorAll('.tab').forEach((x) => { x.classList.toggle('on', x === t); x.setAttribute('aria-selected', x === t); });
    render();
  }));
  $('#list').addEventListener('click', (e) => {
    const b = e.target.closest('.save'); if (!b) return;
    const id = b.dataset.id;
    state.saved.has(id) ? state.saved.delete(id) : state.saved.add(id);
    store.set('jf.saved', [...state.saved]);
    toast(state.saved.has(id) ? '저장했어요' : '저장을 취소했어요');
    render();
  });
  $('#share').addEventListener('click', async () => {
    try { await navigator.clipboard.writeText(location.href); toast('지금 조건이 담긴 링크를 복사했어요'); }
    catch { prompt('아래 링크를 복사하세요', location.href); }
  });
  const setPanel = (open) => { document.body.classList.toggle('panel-open', open); $('#open-panel').textContent = open ? '닫고 결과 보기' : '조건 설정'; };
  $('#open-panel').addEventListener('click', () => setPanel(!document.body.classList.contains('panel-open')));
  $('#active-filters').addEventListener('click', (e) => { if (e.target.id === 'hint-open' && matchMedia('(max-width: 900px)').matches) setPanel(true); });
  $('#panel').addEventListener('click', (e) => { if (e.target === e.currentTarget) setPanel(false); });
}

// ── 시작 ────────────────────────────────────────────────
async function main() {
  // 저장소 링크: user.github.io/repo → github.com/user/repo
  const m = location.hostname.match(/^([^.]+)\.github\.io$/);
  if (m) $('#repo-link').href = `https://github.com/${m[1]}/${location.pathname.split('/')[1] || m[1] + '.github.io'}`;

  try {
    const [tax, data] = await Promise.all([
      fetch('data/taxonomy.json', { cache: 'no-cache' }).then((r) => r.json()),
      fetch('data/postings.json', { cache: 'no-cache' }).then((r) => r.json()),
    ]);
    tax.sectorLabel = Object.fromEntries(tax.sectors.map((s) => [s.key, s.label]));
    tax.fieldLabel = Object.fromEntries(tax.fields.map((f) => [f.key, f.label]));
    tax.targetLabel = Object.fromEntries(tax.targets.map((t) => [t.key, t.label]));
    tax.sourceLabel = Object.fromEntries(Object.entries(tax.sources).map(([k, v]) => [k, v.label]));
    state.tax = tax; state.all = data.postings || []; state.meta = data.meta || {};
  } catch (err) {
    $('#status-line').textContent = '공고 데이터를 불러오지 못했어요. 잠시 후 새로고침 해 주세요.';
    console.error(err);
    return;
  }
  const meta = state.meta;
  const open = state.all.filter((p) => passes(p, { ...state.prefs, sectors: [], fields: [], targets: [], q: '', soon: false, hasInfo: false, rolling: true }, 'all')).length;
  $('#status-line').innerHTML = meta.updated_at
    ? `지금 모집 중인 공고 <b>${open.toLocaleString()}</b>건 · ${esc(meta.updated_at.replace('T', ' ').slice(0, 16))} 업데이트`
    : '첫 수집을 기다리는 중이에요';
  const st = meta.sources || {};
  $('#source-status ul').innerHTML = Object.entries(st).map(([k, v]) => {
    const label = state.tax.sourceLabel[k] || k;
    const when = (t) => (t ? t.slice(5, 16).replace('-', '/').replace('T', ' ') : '');
    const txt = v.state === 'ok' ? `정상 · ${v.count}건 확인${v.at ? ` (${when(v.at)})` : ''}`
      : v.state === 'skipped' ? '사용 안 함 (API 키 미설정)'
      : `최근 시도 실패${v.at ? ` (${when(v.at)})` : ''} — ${v.last_ok ? `${when(v.last_ok)}에 받은 공고 유지 중` : '이전 데이터 유지'}`;
    return `<li><b>${esc(label)}</b> ${esc(txt)}</li>`;
  }).join('') || '<li>아직 수집 기록이 없어요</li>';

  loadPrefs();
  bind();
  render();
}
main();
