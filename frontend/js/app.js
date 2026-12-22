const state = { data: null, activeView: 'overview', chart: null };
const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];

async function api(path, options = {}) {
    const response = await fetch(path, { headers: { 'Content-Type': 'application/json', ...(options.headers || {}) }, ...options });
    if (!response.ok) throw new Error((await response.json().catch(() => ({}))).detail || `Request failed (${response.status})`);
    return response.json();
}

function fmtPct(value) { return value == null ? '—' : `${Math.round(Number(value) * 100)}%`; }

function fmtOdds(value) { return value == null ? '—' : Number(value).toFixed(3); }

function showToast(message) { const toast = $('#toast');
    toast.textContent = message;
    toast.classList.add('show');
    setTimeout(() => toast.classList.remove('show'), 3200); }

function escapeHtml(value) { return String(value ?? '').replace(/[&<>"']/g, (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#039;' }[char])); }

function navigate(view) {
    state.activeView = view;
    $$('.nav-item').forEach((item) => item.classList.toggle('active', item.dataset.view === view));
    $$('.view').forEach((section) => section.classList.toggle('active', section.id === `view-${view}`));
    const active = $(`.nav-item[data-view="${view}"]`);
    $('#page-title').textContent = active ? active.textContent.trim() : view;
    $('#sidebar').classList.remove('open');
    if (view !== 'overview') renderDetailView(view);
}

function renderDailyCard(prediction) {
    const target = state.data.settings.daily_target_odds;
    $('#daily-target').textContent = fmtOdds(target);
    $('#daily-source').textContent = prediction?.odds_source?.split(' — ')[0] || 'No eligible provider feed';
    if (!prediction) { $('#daily-card-content').innerHTML = '<div class="empty-state"><strong>No eligible selection</strong>Nothing meets your target, tolerance and probability threshold.</div>'; return; }
    const provenance = state.data.provider || 'Provider';
    const ev = prediction.expected_value == null ? '—' : `${(prediction.expected_value*100).toFixed(1)}%`;
    $('#daily-card-content').innerHTML = `<div class="match-kicker">${escapeHtml(prediction.sport.toUpperCase())} · ${escapeHtml(prediction.competition)} · ${escapeHtml(prediction.kickoff)}</div><div class="match-name">${escapeHtml(prediction.match)}</div><div class="selection-row"><div><div class="selection-market">${escapeHtml(prediction.market)}</div><div class="selection">${escapeHtml(prediction.selection)}</div></div><div><div class="odds-big">${fmtOdds(prediction.odds)}</div><span class="odds-label">ODDS · ${provenance}</span></div></div><div class="confidence-track"><div class="confidence-fill" style="width:${Math.round((prediction.probability || 0)*100)}%"></div></div><div class="probability-line"><span>MODEL / FAIR PROBABILITY <strong>${fmtPct(prediction.probability)}</strong></span><span>EV <strong>${ev}</strong></span></div><div class="field-note">Provider: ${escapeHtml(prediction.provider_timestamp || 'Unavailable')} · Price changed: ${escapeHtml(prediction.price_changed_at || 'Unavailable')}</div>`;
}

function renderAccumulatorCard(acc) {
    $('#acc-target').textContent = fmtOdds(state.data.settings.accumulator_target_odds);
    if (!acc) { $('#acc-card-content').innerHTML = '<div class="empty-state"><strong>No accumulator yet</strong>Unique eligible matches do not reach the configured target.</div>'; return; }
    $('#acc-card-content').innerHTML = `<div class="acc-total"><strong>${fmtOdds(acc.combined_odds)}</strong><span>COMBINED ODDS</span></div><div class="acc-meta">${fmtPct(acc.combined_probability)} estimated combined probability · ${acc.selections.length} selections</div><div class="mini-selections">${acc.selections.map(item => `<div class="mini-selection"><span class="tiny-dot"></span><span>${escapeHtml(item.match)} · ${escapeHtml(item.selection)}</span><em>${fmtOdds(item.odds)}</em></div>`).join('')}</div>`;
}

function renderOverview() {
  const data = state.data;
  const sportStatus = data.sport_status || {};
  const footballStatus = sportStatus.Football || {};
  const basketballStatus = sportStatus.Basketball || {};
  const live = data.provider_status === 'CONNECTED' && data.odds_verified;
  const fixtureConnected = data.provider_status === 'CONNECTED' || data.provider_status === 'PARTIAL' || data.events.length > 0;
  const loading = !data.provider_status || data.provider_status === 'LOADING';
  const quotaExceeded = data.provider_status === 'QUOTA_EXCEEDED' || /monthly request limit|monthly quota|quota exceeded/i.test(String(data.message || ''));
  const quotaLimited = /rate limit|request limit|quota/i.test(String(data.message || ''));
  const rateLimited = quotaLimited || [footballStatus, basketballStatus, sportStatus.Tennis || {}].some((status) => status.status === 'RATE_LIMITED');
  $('#provider-chip-label').textContent = live ? `${data.provider || 'apisport-online'} / Odds` : loading ? 'Loading' : quotaExceeded ? `${data.provider || 'apisport-online'} / Request limit reached` : 'Not live';
  $('#provider-delay').textContent = live
    ? 'VERIFIED ODDS'
    : loading
      ? 'Checking feed'
      : quotaExceeded
        ? 'MONTHLY QUOTA REACHED'
        : rateLimited
          ? 'REQUEST RATE LIMITED'
          : 'ODDS NOT VERIFIED';
  $('#workspace-state').textContent = live ? 'LIVE WORKSPACE' : loading ? 'CHECKING FEED' : 'NOT LIVE';
  $('#today-label').textContent = new Date().toLocaleDateString('en-GB', { timeZone: data.timezone || 'Africa/Douala', weekday: 'long', day: 'numeric', month: 'short', year: 'numeric' }).replace(',', ' ·').toUpperCase();
  $('#provider-dot').className = `status-dot ${live ? 'mint' : 'amber'}`;
  const notice = $('#provider-notice');
  if (live) {
    notice.innerHTML = `<div class="notice-icon">i</div><div><strong>Provider is connected.</strong><span>${escapeHtml(data.message)}</span></div><button class="text-button" data-view="settings">Review settings →</button>`;
  } else if (loading) {
    notice.innerHTML = `<div class="notice-icon">i</div><div><strong>Loading provider status.</strong><span>Current odds are not yet available or verified.</span></div><button class="text-button" data-view="settings">Review settings →</button>`;
  } else if (quotaExceeded) {
    notice.innerHTML = `<div class="notice-icon">i</div><div><strong>${escapeHtml(data.provider || 'apisport-online')} request limit reached.</strong><span>${escapeHtml(data.message || 'Wait before refreshing the provider feed. No new odds are being requested.')}</span></div><button class="text-button" data-view="settings">Review settings →</button>`;
  } else if (fixtureConnected) {
    notice.innerHTML = `<div class="notice-icon">i</div><div><strong>Provider fixtures connected.</strong><span>${escapeHtml(data.message)}. Odds are not currently verified.</span></div><button class="text-button" data-view="settings">Review settings →</button>`;
  } else {
    notice.innerHTML = `<div class="notice-icon">i</div><div><strong>${escapeHtml(data.provider || 'apisport-online')} is not live.</strong><span>${escapeHtml(data.message || 'The current provider odds are not currently verified. No prediction or bet slip can use these odds.')}</span></div><button class="text-button" data-view="settings">Review settings →</button>`;
  }
  renderDailyCard(data.daily); renderAccumulatorCard(data.accumulator);
  $('#stat-total').textContent = data.stats.total_predictions;
  $('#stat-accuracy').textContent = data.stats.accuracy == null ? '—' : `${data.stats.accuracy}%`;
  $('#stat-average').textContent = data.stats.average_odds == null ? '—' : fmtOdds(data.stats.average_odds);
  $('#stat-model').textContent = data.model.status;
  const updateDate = data.integration.odds.last_updated ? new Date(data.integration.odds.last_updated) : null;
  $('#last-updated').textContent = updateDate && !Number.isNaN(updateDate.getTime()) ? updateDate.toLocaleString([], { dateStyle:'short', timeStyle:'short' }) : 'Unavailable';
  $('#health-time').textContent = new Date().toLocaleTimeString([], { hour:'2-digit', minute:'2-digit' });
  const feedStatus = (sport, status) => {
    const connected = status.status === 'CONNECTED';
    const limited = status.status === 'RATE_LIMITED';
    return [
      `${sport} feed`,
      connected ? 'Live' : limited ? 'Limited' : 'Unavailable',
      status.message || 'The provider has not returned verified odds for this sport.',
      connected ? 'mint-tag' : 'amber-tag',
    ];
  };
  $('#integration-list').innerHTML = [
    feedStatus('Football', footballStatus),
    feedStatus('Basketball', basketballStatus),
    ['External betting', data.integration.xbet.status, data.integration.xbet.detail, 'neutral'],
    ['WhatsApp notifications', data.integration.whatsapp.status, data.integration.whatsapp.detail, 'neutral'],
  ].map(([name,status,detail,tag]) => `<div class="integration-item"><span class="status-dot ${status==='Live'?'mint':'amber'}"></span><div><strong>${name}</strong><p>${detail}</p></div><span class="tag ${tag}">${status}</span></div>`).join('');
  $('#event-table').innerHTML = fixtureConnected && data.events.length
    ? data.events.map(event => `<article class="event-card"><div class="event-sport"><span>${event.sport.toUpperCase()}</span><span class="status-dot mint"></span></div><h4>${escapeHtml(event.home)} <span class="muted">vs</span> ${escapeHtml(event.away)}</h4><div class="competition">${escapeHtml(event.competition)}</div><div class="event-footer"><span>${escapeHtml(event.kickoff)} Cameroon time</span><strong>${event.markets.length} market${event.markets.length===1?'':'s'}</strong></div></article>`).join('')
    : '<div class="empty-state"><strong>No scheduled or live events</strong>The provider has no verified odds available.</div>';
  renderChart();
}

function renderChart() {
  if (typeof Chart === 'undefined') return;
  const canvas = $('#performance-chart'); if (!canvas) return;
  if (state.chart) state.chart.destroy();
  state.chart = new Chart(canvas, { type:'line', data:{ labels:['W-4','W-3','W-2','W-1','NOW'], datasets:[{ data:[], borderColor:'#4d7cfe', backgroundColor:'#4d7cfe14', borderWidth:2, fill:true, tension:.38, pointRadius:0 }] }, options:{ responsive:true, maintainAspectRatio:false, plugins:{legend:{display:false}}, scales:{x:{display:true,grid:{display:false},ticks:{color:'#65758d',font:{family:'IBM Plex Mono',size:9}}},y:{display:true,min:0,max:100,grid:{color:'#24344b'},ticks:{color:'#65758d',font:{family:'IBM Plex Mono',size:9},callback:(v)=>`${v}%`}}}}});
}

function predictionTable(items) { return `<div class="detail-card"><table class="detail-table"><thead><tr><th>SPORT / EVENT</th><th>MARKET</th><th>SELECTION</th><th>ODDS</th><th>MODEL / FAIR</th><th>PROVENANCE</th></tr></thead><tbody>${items.map(item => {
    const live = item.odds_verified;
    const provenance = live ? `${state.data.provider || 'Provider'}${item.odds_source ? ` / ${item.odds_source}` : ''}` : 'NOT LIVE';
    const timestamps = `<br><span class="field-note">Provider: ${escapeHtml(item.provider_timestamp || 'Unavailable')} · Changed: ${escapeHtml(item.price_changed_at || 'Unavailable')}</span>`;
    return `<tr><td><strong>${escapeHtml(item.match)}</strong><br><span class="field-note">${escapeHtml(item.sport)} · ${escapeHtml(item.competition)}</span>${timestamps}</td><td>${escapeHtml(item.market)}</td><td>${escapeHtml(item.selection)}</td><td class="odds-cell">${fmtOdds(item.odds)}</td><td class="mono">${fmtPct(item.probability)}</td><td><span class="tag ${live?'mint-tag':'amber-tag'}">${provenance}</span></td></tr>`;
  }).join('')}</tbody></table></div>`; }
function renderDetailView(view) {
  if (!state.data) return;
  if (view === 'predictions') { const target = $('#daily-detail'); target.innerHTML = state.data.daily ? `<div class="detail-card"><div class="detail-header"><div><span class="section-kicker">STRONGEST INDIVIDUAL OPPORTUNITY</span><h3>${escapeHtml(state.data.daily.match)}</h3><p class="detail-note">${escapeHtml(state.data.daily.reasoning)}</p></div><div class="odds-big">${fmtOdds(state.data.daily.odds)}</div></div>${predictionTable([state.data.daily])}</div>` : '<div class="empty-state"><strong>No eligible daily prediction</strong>Adjust the target band or minimum probability in Settings.</div>'; }
  if (view === 'accumulator') { const target = $('#acc-detail'); const acc = state.data.accumulator; target.innerHTML = acc ? `<div class="detail-card"><div class="detail-header"><div><span class="section-kicker">CURRENT ACCUMULATOR · MANUAL REVIEW</span><h3>${fmtOdds(acc.combined_odds)} combined odds</h3><p class="detail-note">${fmtPct(acc.combined_probability)} estimated combined probability. Refresh odds again before any external action.</p></div><button class="primary-button" id="review-slip">Review manual slip</button></div>${predictionTable(acc.selections)}</div>` : '<div class="empty-state"><strong>No accumulator available</strong>Unique selections do not reach the configured target.</div>'; $('#review-slip')?.addEventListener('click', () => openPredictionChoice('accumulator')); }
  if (['football','basketball','tennis'].includes(view)) {
    const sport = view[0].toUpperCase()+view.slice(1);
    const sportState = (state.data.sport_status || {})[sport] || {};
    const events = state.data.events.filter(event => event.sport === sport);
    if (!events.length && sportState.status !== 'CONNECTED') {
      $(`#${view}-detail`).innerHTML = '<div class="empty-state"><strong>No scheduled or live odds available</strong>The provider returned no verified markets.</div>';
    } else {
      const flat = events.flatMap(event => event.markets.map(market => ({...market, match:`${event.home} vs ${event.away}`, sport:event.sport, competition:event.competition, odds_verified:true, provider_timestamp:market.provider_timestamp||event.last_updated, price_changed_at:market.changed_at})));
      $(`#${view}-detail`).innerHTML = flat.length ? predictionTable(flat) : '<div class="empty-state"><strong>No current odds for this sport</strong>The provider returned no eligible markets.</div>';
    }
  }
  if (view === 'history') $('#history-detail').innerHTML = '<div class="empty-state"><strong>History is append-only.</strong>Download the CSV export to inspect saved bet-slip and prediction records.</div>';
  if (view === 'performance') $('#performance-detail').innerHTML = `<div class="detail-card"><div class="panel-heading"><div><span class="section-kicker">MODEL PERFORMANCE</span><h3>Awaiting resolved outcomes</h3></div><span class="tag amber-tag">UNRESOLVED EXCLUDED</span></div><p class="detail-note">The application will calculate accuracy, precision, recall, log loss and Brier score only after a legitimate training dataset and resolved prediction outcomes are present.</p></div>`;
  if (view === 'model') $('#model-detail').innerHTML = `<div class="detail-card"><div class="panel-heading"><div><span class="section-kicker">MODEL TELEMETRY</span><h3>${state.data.model.status}</h3></div><span class="tag amber-tag">NO TRAINING CLAIM</span></div><p class="detail-note">${escapeHtml(state.data.model.message)}</p><div class="integration-list"><div class="integration-item"><span class="status-dot amber"></span><div><strong>Football pipeline</strong><p>Historical dataset not configured</p></div><span class="tag neutral">PENDING</span></div><div class="integration-item"><span class="status-dot amber"></span><div><strong>Basketball pipeline</strong><p>Historical dataset not configured</p></div><span class="tag neutral">PENDING</span></div></div></div>`;
  if (view === 'settings') populateSettings(state.data.settings);
}

function populateSettings(settings) {
  const form = $('#settings-form'); if (!form) return;
  form.preferred_mode.value = settings.preferred_mode;
  form.daily_target_odds.value = settings.daily_target_odds;
  form.accumulator_target_odds.value = settings.accumulator_target_odds;
  form.accumulator_target_odds.min = '3.50';
  form.accumulator_target_odds.max = '6.75';
  $$('input[name="sport"]').forEach(input => input.checked = settings.supported_sports.includes(input.value));
  const card = $('#provider-settings-card');
  if (!card || !state.data) return;
  const live = state.data.provider_status === 'CONNECTED' && state.data.odds_verified;
  const loading = !state.data.provider_status || state.data.provider_status === 'LOADING';
  const quotaExceeded = state.data.provider_status === 'QUOTA_EXCEEDED' || /monthly request limit|monthly quota|quota exceeded/i.test(String(state.data.message || ''));
  const rateLimited = !quotaExceeded && /rate limit|request limit|quota/i.test(String(state.data.message || ''));
  card.innerHTML = live
    ? `<div><strong>Provider connected</strong><p>apisport-online · Provider odds.<br>Latest provider timestamp: ${escapeHtml(state.data.provider_timestamp || 'Unavailable')}</p></div><span class="tag mint-tag">Connected</span>`
    : loading
      ? `<div><strong>Loading</strong><p>Checking provider status.</p></div><span class="tag neutral">Loading</span>`
      : quotaExceeded
      ? `<div><strong>apisport-online request limit reached</strong><p>${escapeHtml(state.data.message || 'Wait before refreshing the provider feed. No odds or predictions are displayed.')}</p></div><span class="tag amber-tag">Request limit reached</span>`
      : rateLimited
      ? `<div><strong>apisport-online request limit reached</strong><p>Wait before refreshing the apisport-online feed. No odds or predictions are currently refreshed.</p></div><span class="tag amber-tag">Rate limited</span>`
      : `<div><strong>${escapeHtml(state.data.provider || 'apisport-online')} not live</strong><p>${escapeHtml(state.data.message || 'Current provider odds are not currently verified.')}</p></div><span class="tag amber-tag">Not live</span>`;
}
async function load() { try { state.data = await api('/api/overview'); renderOverview(); } catch (error) { showToast(error.message); } }
async function refresh() {
  showToast('Refreshing apisport-online feed…');
  try {
    await api('/api/refresh', {method: 'POST'});
    await load();
    const provider = state.data?.provider || 'apisport-online';
    showToast(state.data?.provider_status === 'CONNECTED'
      ? `${provider} odds refreshed.`
      : state.data?.provider_status === 'QUOTA_EXCEEDED'
        ? `${provider} monthly quota reached.`
        : `${provider} odds are not live.`);
  } catch (error) {
    showToast(`Failed to refresh ${state.data?.provider || 'apisport-online'}: ${error.message}`);
  }
}
async function saveSettings(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const save = $('#save-state');
  save.textContent = 'Saving…';
  save.classList.add('saving');
  const payload = {
    preferred_mode: form.preferred_mode.value,
    daily_target_odds: Number(form.daily_target_odds.value),
    accumulator_target_odds: Math.max(3.50, Math.min(6.75, Number(form.accumulator_target_odds.value))),
    supported_sports: $$('input[name="sport"]:checked').map(input => input.value),
  };
  try {
    await api('/api/settings', {method:'PUT', body:JSON.stringify(payload)});
    save.textContent = 'Saved just now';
    save.classList.remove('saving');
    await load();
    showToast('Preferences saved to CSV.');
  } catch (error) {
    save.textContent = 'Save failed';
    showToast(error.message);
  }
}

function openPredictionChoice(mode) {
  const dialog = $('#bet-confirm-dialog');
  $('#bet-confirm-content').innerHTML = `
    <span class="section-kicker">${mode.toUpperCase()} PREDICTIONS · PREDICTIONS_READY</span>
    <h3>Your provider predictions are ready. Save them for review; no bet will be placed.</h3>
    <div class="bet-confirm-actions">
      <button class="primary-button" id="save-predictions-only">SAVE PREDICTIONS ONLY</button>
      <button class="secondary-button" id="close-confirm-choice">CANCEL</button>
    </div>`;
  dialog.showModal();
  $('#save-predictions-only').addEventListener('click', () => savePredictionsOnly(mode));
  $('#close-confirm-choice').addEventListener('click', () => dialog.close());
}

async function savePredictionsOnly(mode) {
  try {
    const result = await api('/api/predictions/save', {method:'POST', body:JSON.stringify({mode})});
    $('#bet-confirm-content').innerHTML = `<h3>${escapeHtml(result.message)}</h3><div class="bet-confirm-actions"><button class="primary-button" id="close-confirm">Close</button></div>`;
    $('#close-confirm').addEventListener('click', () => $('#bet-confirm-dialog').close());
  } catch (error) {
    showToast(error.message);
  }
}

async function prepareSlip(mode) {
  const content = $('#bet-confirm-content');
  content.innerHTML = '<span class="section-kicker">REFRESHING_ODDS</span><h3>Refreshing and verifying the latest odds…</h3>';
  try {
    const result = await api('/api/betslip/prepare', {method:'POST', body:JSON.stringify({mode})});
    if (!result.slip_id) {
      content.innerHTML = `<span class="section-kicker">${escapeHtml(result.status)}</span><h3>${escapeHtml(result.message)}</h3><div class="bet-confirm-actions"><button class="primary-button" id="close-confirm">Close</button></div>`;
      $('#close-confirm').addEventListener('click', () => $('#bet-confirm-dialog').close());
      return;
    }
    const rows = result.selections.map(item => `<tr><td>${escapeHtml(item.sport)}</td><td>${escapeHtml(item.match)}</td><td>${escapeHtml(item.competition)}</td><td>${escapeHtml(item.market)}</td><td>${escapeHtml(item.selection)}</td><td>${fmtOdds(item.odds)}</td><td>${escapeHtml(item.odds_timestamp || item.provider_timestamp || item.read_at || 'Unavailable')}</td></tr>`).join('');
    content.innerHTML = `
      <span class="section-kicker">${escapeHtml(result.status)}</span>
      <h3>Final bet slip</h3>
      <table class="bet-slip-table"><thead><tr><th>SPORT</th><th>MATCH</th><th>COMPETITION</th><th>MARKET</th><th>SELECTION</th><th>ODDS</th><th>ODDS TIMESTAMP</th></tr></thead><tbody>${rows}</tbody></table>
      <p class="confirm-slip-muted"><strong>Provider:</strong> ${escapeHtml(result.provider)}<br><strong>Feed freshness:</strong> ${escapeHtml(result.feed)}<br><strong>Total odds:</strong> ${fmtOdds(result.total_odds)}</p>
      ${result.status === 'MANUAL_SLIP_ONLY'
        ? `<p class="confirm-slip-muted">Automatic bet placement is unavailable. This is a manual bet slip. No bet was placed.</p><div class="bet-confirm-actions"><a class="secondary-button" href="${escapeHtml(result.official_1xbet_url)}" target="_blank" rel="noopener noreferrer">OPEN OFFICIAL 1XBET</a><button class="primary-button" id="close-confirm">Close</button></div>`
        : `<p>I have refreshed the selections and odds. Do you explicitly confirm that you want to submit this bet?</p><div class="bet-confirm-actions"><button class="secondary-button" id="cancel-slip">CANCEL</button><button class="primary-button" id="confirm-place-bet">CONFIRM AND PLACE BET</button></div>`}
    `;
    $('#close-confirm')?.addEventListener('click', () => $('#bet-confirm-dialog').close());
    $('#cancel-slip')?.addEventListener('click', () => $('#bet-confirm-dialog').close());
    $('#confirm-place-bet')?.addEventListener('click', () => confirmSlip(result.slip_id));
  } catch (error) {
    content.innerHTML = `<span class="section-kicker">MATCH_UNAVAILABLE</span><h3>${escapeHtml(error.message)}</h3><div class="bet-confirm-actions"><button class="primary-button" id="close-confirm">Close</button></div>`;
    $('#close-confirm').addEventListener('click', () => $('#bet-confirm-dialog').close());
  }
}

async function confirmSlip(slipId) {
  const button = $('#confirm-place-bet');
  if (!button) return;
  button.disabled = true;
  button.textContent = 'SUBMITTING';
  try {
    const result = await api('/api/betslip/confirm', {method:'POST', body:JSON.stringify({slip_id: slipId, explicit_confirmation:true})});
    $('#bet-confirm-content').innerHTML = `<span class="section-kicker">${escapeHtml(result.status)}</span><h3>${escapeHtml(result.message)}</h3>${result.api_result ? `<pre class="confirm-slip-muted">${escapeHtml(JSON.stringify(result.api_result, null, 2))}</pre>` : ''}<div class="bet-confirm-actions"><button class="primary-button" id="close-confirm">Close</button></div>`;
    $('#close-confirm').addEventListener('click', () => $('#bet-confirm-dialog').close());
  } catch (error) {
    $('#bet-confirm-content').innerHTML = `<span class="section-kicker">PLACEMENT_FAILED</span><h3>${escapeHtml(error.message)}</h3><div class="bet-confirm-actions"><button class="primary-button" id="close-confirm">Close</button></div>`;
    $('#close-confirm').addEventListener('click', () => $('#bet-confirm-dialog').close());
  }
}

document.addEventListener('click', (event) => {
  const item = event.target.closest('[data-view]');
  if (item) navigate(item.dataset.view);
});
$('#mobile-menu').addEventListener('click', () => $('#sidebar').classList.toggle('open'));
$('#sidebar-close').addEventListener('click', () => $('#sidebar').classList.remove('open'));
$('#refresh-btn').addEventListener('click', refresh); $('#overview-refresh').addEventListener('click', refresh);
$('#settings-form').addEventListener('submit', saveSettings);
$('#save-daily').addEventListener('click', () => openPredictionChoice('daily'));
$('#save-acc').addEventListener('click', () => openPredictionChoice('accumulator'));
$('#retrain-btn').addEventListener('click', async () => { const result = await api('/api/model/retrain', {method:'POST'}); showToast(result.message); });
$$('[data-export]').forEach(button => button.addEventListener('click', () => { window.location.href = `/api/export/${button.dataset.export}`; showToast('CSV download started.'); }));

async function searchTeams(sport) {
  const input = $(`#${sport}-team-search`);
  const target = $(`#${sport}-search-results`);
  const term = input.value.trim();
  if (!term) {
    showToast('Enter a team name.');
    return;
  }
  target.innerHTML = '<div class="empty-state"><strong>Searching provider fixtures…</strong></div>';
  try {
    const result = await api(`/api/search/teams?sport=${encodeURIComponent(sport)}&q=${encodeURIComponent(term)}`);
    if (!result.teams.length) {
      target.innerHTML = '<div class="empty-state"><strong>No team found</strong>Try another name or a shorter search.</div>';
      return;
    }
    target.innerHTML = result.teams.map(team =>
      `<button class="secondary-button team-result" data-team-id="${escapeHtml(team.id)}" data-sport="${escapeHtml(sport)}">${escapeHtml(team.name)}</button>`
    ).join('');
  } catch (error) {
    target.innerHTML = `<div class="empty-state"><strong>Team search unavailable</strong>${escapeHtml(error.message)}</div>`;
  }
}

async function loadTeamMatches(sport, teamId) {
  const target = $(`#${sport}-search-results`);
  target.innerHTML = '<div class="empty-state"><strong>Loading live and upcoming matches…</strong></div>';
  try {
    const result = await api(`/api/search/matches?sport=${encodeURIComponent(sport)}&team_id=${encodeURIComponent(teamId)}`);
    if (!result.matches.length) {
      target.innerHTML = '<div class="empty-state"><strong>No live or upcoming match returned</strong></div>';
      return;
    }
    target.innerHTML = result.matches.map(match =>
      `<article class="event-card"><h4>${escapeHtml(match.home)} <span class="muted">vs</span> ${escapeHtml(match.away)}</h4><div class="competition">${escapeHtml(match.competition)}</div><div class="event-footer"><span>${escapeHtml(match.kickoff)} Cameroon time</span><strong>${match.status}</strong></div></article>`
    ).join('');
  } catch (error) {
    target.innerHTML = `<div class="empty-state"><strong>Match search unavailable</strong>${escapeHtml(error.message)}</div>`;
  }
}

for (const sport of ['football', 'basketball']) {
  $(`#${sport}-team-search-btn`)?.addEventListener('click', () => searchTeams(sport));
  $(`#${sport}-team-search`)?.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') searchTeams(sport);
  });
}
document.addEventListener('click', (event) => {
  const teamButton = event.target.closest('.team-result');
  if (teamButton) loadTeamMatches(teamButton.dataset.sport, teamButton.dataset.teamId);
});
load();