const number = new Intl.NumberFormat('en-US', { maximumFractionDigits: 2 });
const percent = new Intl.NumberFormat('en-US', { style: 'percent', maximumFractionDigits: 2 });
const charts = [];

function text(id, value) {
  document.getElementById(id).textContent = value;
}
function setTone(element, value) {
  element.classList.remove('positive', 'negative');
  element.classList.add(value >= 0 ? 'positive' : 'negative');
}
function baseOptions() {
  return {
    responsive: true,
    maintainAspectRatio: false,
    interaction: { intersect: false, mode: 'index' },
    plugins: {
      legend: { labels: { color: '#cbd5e1', usePointStyle: true, boxWidth: 8 } },
      tooltip: { backgroundColor: '#0f172a', borderColor: 'rgba(148,163,184,.3)', borderWidth: 1 },
    },
    scales: {
      x: { ticks: { color: '#8292aa', maxTicksLimit: 10 }, grid: { color: 'rgba(148,163,184,.06)' } },
      y: { ticks: { color: '#8292aa' }, grid: { color: 'rgba(148,163,184,.08)' } },
    },
  };
}

function renderTable(bodyId, rows, columns) {
  const body = document.getElementById(bodyId);
  body.replaceChildren();
  if (!rows || !rows.length) {
    const tr = document.createElement('tr');
    const td = document.createElement('td');
    td.colSpan = columns.length;
    td.textContent = 'No diagnostic results available.';
    tr.appendChild(td);
    body.appendChild(tr);
    return;
  }
  rows.forEach((row) => {
    const tr = document.createElement('tr');
    columns.forEach((column) => {
      const td = document.createElement('td');
      td.textContent = column.format ? column.format(row[column.key], row) : String(row[column.key] ?? '—');
      tr.appendChild(td);
    });
    body.appendChild(tr);
  });
}

const pct = (n) => (Number.isFinite(n) ? percent.format(n) : '—');
const signed = (n, suffix) => (n > 0 ? '+' : '') + n.toFixed(2) + suffix;
const central = (value) =>
  new Date(value).toLocaleString('en-US', {
    timeZone: 'America/Chicago',
    dateStyle: 'medium',
    timeStyle: 'short',
  });

function renderResearch(payload) {
  const { metadata: m, scores: s, comparisons, effects, forward } = payload;
  text('period', m.historical_sessions + ' sessions · ' + m.historical_start + ' to ' + m.historical_end);
  const tasks = [
    ['Direction accuracy', 'direction'],
    ['Return error', 'return_mae'],
    ['Move size error', 'magnitude_mae'],
    ['Drop risk · Brier', 'down_brier'],
    ['Gain odds · Brier', 'up_brier'],
  ];
  renderTable(
    'scoreBody',
    tasks.map(([name, key]) => ({ name, key, ...s[key] })),
    [
      { key: 'name' },
      ...['model', 'baseline'].map((key) => ({
        key,
        format: (value, row) => (row.key.endsWith('brier') ? value.toFixed(4) : pct(value)),
      })),
      {
        key: 'skill',
        format: (v, row) => (row.key === 'direction' ? signed(100 * row.gain, ' pp') : pct(v)),
      },
    ],
  );
  text(
    'scoreNote',
    'Baselines use always up, zero return, the prior 20 days’ mean move and prior event rates. ' +
      s.down_events +
      ' declines of at least 1%. Positive improvement favors RFUP. Lower error and Brier scores are better.',
  );
  renderTable('economicBody', comparisons, [
    { key: 'name' },
    { key: 'strategy_cagr', format: pct },
    { key: 'strategy_max_drawdown', format: pct },
  ]);

  text('forwardTitle', forward.settled + ' scored · ' + forward.elapsed + ' of 252 sessions elapsed');
  document.getElementById('progress').value = forward.elapsed;
  text(
    'forwardNote',
    forward.status +
      ' · ' +
      forward.missed.length +
      ' missed · ' +
      forward.pending.length +
      ' unresolved · ' +
      forward.total_locks +
      ' total locks. At least 240 settled forecasts required.' +
      (forward.conflicts.length
        ? ' Check provider or price changes for ' + forward.conflicts.join(', ')
        : ''),
  );
  if (forward.scores) {
    const f = forward.scores;
    text(
      'forwardResult',
      'Direction accuracy ' +
        pct(f.direction.model) +
        ' vs ' +
        pct(f.direction.baseline) +
        ' always up. Move size error reduction ' +
        pct(f.magnitude_mae.skill) +
        '. Drop risk Brier improvement ' +
        pct(f.down_brier.skill) +
        '.',
    );
  }
  if (forward.passed) {
    const verdicts = Object.entries(forward.passed).map(
      ([k, v]) => k.replaceAll('_', ' ') + ' ' + (v === null ? 'inconclusive' : v ? 'passed' : 'failed'),
    );
    document.getElementById('forwardResult').append(' Final results · ' + verdicts.join(' · '));
  }
  if (forward.recent.length) {
    document.getElementById('settledWrap').hidden = false;
    renderTable('settledBody', forward.recent, [
      { key: 'next_date' },
      { key: 'locked_at_utc', format: central },
      { key: 'predicted_return', format: pct },
      { key: 'actual_return', format: pct },
    ]);
  }
  const select = document.getElementById('task');
  select.onchange = () => {
    const key = select.value;
    const fmt = (n) => (key.endsWith('brier') ? n.toFixed(5) : signed(10000 * n, ' bp'));
    const rows = effects.map((r) => ({ ...r, ...r[key] })).sort((a, b) => b.gain - a.gain);
    text(
      'effectNote',
      'Positive values mean the input lowered error. The intervals use 10-session blocks. ' +
        'Treat the rankings as exploratory because many inputs were tested.',
    );
    renderTable('effectBody', rows, [
      { key: 'name', format: (v) => v.replaceAll('_', ' ') },
      {
        key: 'kind',
        format: (v) => ({ family: 'Remove group', removal: 'Remove input', addition: 'Add input' })[v],
      },
      { key: 'gain', format: fmt },
      { key: 'lo', format: (v, r) => fmt(v) + ' to ' + fmt(r.hi) },
      { key: 'hi', format: (v, r) => (r.lo > 0 ? 'Helped' : v < 0 ? 'Hurt' : 'Uncertain') },
    ]);
  };
  select.onchange();
}

function render(payload) {
  charts.splice(0).forEach((chart) => chart.destroy());
  const { metadata, forecast, series, feature_importance: features } = payload;
  const current =
    metadata.protocol === 'rfup-spy-v1' && metadata.target === 'SPY' && !metadata.using_proxy_target;
  const locked = current && metadata.status === 'locked' && forecast?.locked_at_utc;
  const opened = locked && Date.now() >= Date.parse(forecast.opens_at_utc);
  const badge = document.getElementById('statusBadge');
  const status = !current
    ? 'HISTORICAL ARCHIVE'
    : opened
      ? 'AWAITING REFRESH'
      : locked
        ? 'LOCKED'
        : metadata.status === 'preview'
          ? 'PREVIEW ONLY'
          : 'NO FORECAST';
  badge.textContent = status;
  badge.className = 'status-badge ' + (status === 'LOCKED' ? 'live' : 'demo');
  document.getElementById('sheetLink').href = metadata.sheet_url;
  const provider = forecast?.source || metadata.price_source;
  const providerName =
    { yahoo_chart: 'Yahoo Finance', alpha_vantage: 'Alpha Vantage' }[provider] || provider;
  text('instrumentSummary', metadata.target_name + ' · ' + providerName);
  text('dataThrough', 'Data through ' + metadata.data_through);
  text('targetMethod', metadata.target_name + (metadata.using_proxy_target ? ' · proxy archive only' : ''));
  text('featureCount', metadata.active_feature_count + ' active model features.');
  text(
    'footerMeta',
    metadata.model + ' · Updated ' + central(metadata.generated_at_utc) + ' Chicago time · Research only',
  );
  const warnings = [];
  if (!current) {
    warnings.push(
      'Archived results from the earlier model. No prospective SPY results are available in this file.',
    );
    for (const id of ['researchPanel', 'featurePanel', 'forwardPanel'])
      document.getElementById(id).hidden = true;
  } else {
    renderResearch(payload);
    if (!forecast) warnings.push('No eligible forecast was recorded before the cutoff.');
    if (opened)
      warnings.push(
        'The target session has opened. This is the last recorded forecast. Check the date before using it.',
      );
    if (status === 'PREVIEW ONLY')
      warnings.push('Preview for testing. This forecast will never enter the forward score.');
    if (locked) {
      const link = document.getElementById('lockLink');
      link.hidden = false;
      link.href = 'data/forward/' + forecast.next_date + '.forecast.json';
      link.textContent = 'Locked ' + central(locked) + ' CT ↗';
    }
    if (forecast) {
      text('forecastReturn', pct(forecast.predicted_return));
      setTone(document.getElementById('forecastReturn'), forecast.predicted_return);
      text('forecastDate', forecast.next_date + ' · SPY close $' + number.format(forecast.predicted_close));
      text('magnitude', pct(forecast.predicted_magnitude));
      text('downRisk', pct(forecast.down_probability));
      text('upRisk', pct(forecast.up_probability));
      text('baseRisk', 'Prior rate ' + pct(forecast.down_frequency));
      text('baseUp', 'Prior rate ' + pct(forecast.up_frequency));
    }
  }
  if (metadata.revision_bias_flag) warnings.push(metadata.revision_bias_note);
  if (typeof Chart === 'undefined') warnings.push('Charts unavailable. The tables are still readable.');
  if (warnings.length) {
    document.getElementById('warning').classList.remove('hidden');
    text('warning', warnings.join(' '));
  }
  if (typeof Chart === 'undefined') {
    document.querySelectorAll('.chart-card').forEach((el) => (el.hidden = true));
    return;
  }
  const labels = series.map((row) => row.date);
  charts.push(
    new Chart(document.getElementById('priceChart'), {
      type: 'line',
      data: {
        labels,
        datasets: [
          {
            label: `${metadata.target || 'Target'} actual close`,
            data: series.map((r) => r.actual_close),
            borderColor: '#38bdf8',
            backgroundColor: 'rgba(56,189,248,.12)',
            borderWidth: 2,
            pointRadius: 0,
            tension: 0.12,
          },
          {
            label: 'Predicted close',
            data: series.map((r) => r.predicted_close),
            borderColor: '#a78bfa',
            borderDash: [5, 5],
            borderWidth: 1.5,
            pointRadius: 0,
            tension: 0.12,
          },
        ],
      },
      options: baseOptions(),
    }),
  );

  charts.push(
    new Chart(document.getElementById('derivativeChart'), {
      type: 'line',
      data: {
        labels,
        datasets: [
          {
            label: 'Velocity',
            data: series.map((r) => r.velocity),
            borderColor: '#38bdf8',
            borderWidth: 1.5,
            pointRadius: 0,
          },
          {
            label: 'Acceleration',
            data: series.map((r) => r.acceleration),
            borderColor: '#fbbf24',
            borderWidth: 1.2,
            pointRadius: 0,
          },
          {
            label: 'Jerk',
            data: series.map((r) => r.jerk),
            borderColor: '#fb7185',
            borderWidth: 1,
            pointRadius: 0,
          },
          {
            label: 'Opposite velocity',
            data: series.map((r) => r.opposite_velocity),
            borderColor: '#94a3b8',
            borderDash: [4, 4],
            borderWidth: 1,
            pointRadius: 0,
          },
        ],
      },
      options: baseOptions(),
    }),
  );

  charts.push(
    new Chart(document.getElementById('equityChart'), {
      type: 'line',
      data: {
        labels,
        datasets: [
          {
            label: 'Signal strategy',
            data: series.map((r) => r.strategy_equity),
            borderColor: '#34d399',
            borderWidth: 2,
            pointRadius: 0,
          },
          {
            label: 'Buy and hold',
            data: series.map((r) => r.benchmark_equity),
            borderColor: '#94a3b8',
            borderWidth: 1.5,
            pointRadius: 0,
          },
        ],
      },
      options: baseOptions(),
    }),
  );

  const ordered = [...features].reverse();
  charts.push(
    new Chart(document.getElementById('featureChart'), {
      type: 'bar',
      data: {
        labels: ordered.map((r) => r.feature),
        datasets: [
          {
            label: 'Current contribution',
            data: ordered.map((r) => r.contribution),
            backgroundColor: ordered.map((r) =>
              r.contribution >= 0 ? 'rgba(52,211,153,.72)' : 'rgba(251,113,133,.72)',
            ),
            borderWidth: 0,
          },
        ],
      },
      options: {
        ...baseOptions(),
        indexAxis: 'y',
        plugins: { ...baseOptions().plugins, legend: { display: false } },
      },
    }),
  );
}

fetch('data/latest.json', { cache: 'no-store' })
  .then((response) => {
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return response.json();
  })
  .then(render)
  .catch((error) => {
    const warning = document.getElementById('warning');
    warning.classList.remove('hidden');
    warning.textContent = `Could not load model output: ${error.message}`;
    document.getElementById('statusBadge').textContent = 'DATA ERROR';
  });
