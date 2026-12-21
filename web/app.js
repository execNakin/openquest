(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const UI = window.GenesisUI, t = UI.t;
  const escape = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const stages = ['authorize', 'retrieve', 'audit_data', 'plan', 'discover', 'challenge', 'lock', 'replicate', 'report'];
  const agentStages = ['authorize', 'data', 'analysis', 'critic', 'replication', 'verification', 'report'];
  const stageKeys = {data: 'audit_data', analysis: 'discover', critic: 'challenge', replication: 'lockReplicate', verification: 'verify'};
  const workerKeys = {data: 'dataWorker', analysis: 'analysisWorker', critic: 'criticWorker', replication: 'replicationWorker', verification: 'verificationWorker'};
  const views = ['workbench', 'runs', 'sources', 'method'];
  let current = null, currentId = null, timer = null, selectedGene = null;
  let geneFilter = '', sortKey = 'score', sortDirection = -1;
  let activeView = 'workbench', renderedCompletion = null;
  let conversationRun = null, messageSignature = '', messageSending = false, runRequest = 0, system = null;
  let defaultQuestion = t('defaultQuestion');
  $('question').value = defaultQuestion;
  const fmt = value => value == null ? '—' : Number(value).toFixed(3);
  const pval = value => value == null ? '—' : value < 0.001 ? Number(value).toExponential(2) : Number(value).toFixed(4);
  const statusLabel = UI.status;
  const isAgent = run => run?.plan.execution === 'planner_workers_v1';
  const tag = (text, type = 'neutral') => `<span class="tag ${type}">${escape(text)}</span>`;
  const advancedButton = () => `<button class="button secondary" type="button" data-detail-mode="advanced">${t('advancedLink')}</button>`;
  function announce(message) {$('announcement').textContent = message;}
  function showError(error) {$('notice').textContent = UI.errorText(error.message || error); $('notice').hidden = false; announce($('notice').textContent);}
  function clearError() {$('notice').hidden = true;}
  async function api(path, body) {
    const response = await fetch('/api' + path, body === undefined ? {} : {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
    const data = await response.json().catch(() => ({error: t('unreadableServer')}));
    if (!response.ok) throw new Error(data.error || t('requestFailed', {status: response.status}));
    return data;
  }
  function stageStrip(run) {
    const items = isAgent(run) ? agentStages : stages;
    const workers = current?.agent?.workers || [];
    const next = workers.find(w => w.status !== 'completed')?.kind || agentStages.find(kind => kind !== 'authorize' && kind !== 'report' && !workers.some(w => w.kind === kind)) || 'report';
    const step = isAgent(run) ? run.status === 'awaiting_approval' ? 'authorize' : run.status === 'completed' ? 'report' : next : run?.stage;
    const index = run ? items.indexOf(step) : -1;
    $('stage-strip').classList.toggle('agent-stages', isAgent(run));
    $('stage-strip').innerHTML = items.map((id, i) => `<div class="stage ${i < index || run?.status === 'completed' ? 'done' : i === index ? 'current' : ''}" ${i === index ? 'aria-current="step"' : ''}>${t(stageKeys[id] || id)}</div>`).join('');
  }
  function navigate(view) {
    activeView = views.includes(view) ? view : 'workbench';
    for (const name of views) $('view-' + name).hidden = name !== activeView;
    for (const link of document.querySelectorAll('[data-view]')) {
      const active = link.dataset.view === activeView;
      link.classList.toggle('active', active);
      if (active) link.setAttribute('aria-current', 'page'); else link.removeAttribute('aria-current');
    }
    $('view-label').textContent = t(activeView);
    if (activeView === 'runs') loadHistory().catch(showError);
    if (activeView === 'sources') loadReferences().catch(showError);
  }
  function route() {
    const hash = location.hash.slice(1);
    if (hash.startsWith('search/')) navigate('sources');
    else if (hash.startsWith('run/')) {
      navigate('workbench');
      const id = hash.slice(4);
      if (id !== currentId) loadRun(id).catch(showError);
    } else if (hash === 'sample-form') {
      reset(false); navigate('workbench'); $('sample-form').scrollIntoView({block: 'start'}); $('question').focus();
    } else navigate(hash || 'workbench');
  }
  function reset(changeRoute = true) {
    clearTimeout(timer); runRequest++; current = null; currentId = null; renderedCompletion = null; selectedGene = null;
    $('setup-area').hidden = false; $('start-guide').hidden = false; $('approval-area').hidden = true; $('execution-area').hidden = true;
    $('results-area').hidden = true; $('conversation-area').hidden = true; $('new-experiment').hidden = true; clearError(); stageStrip(null);
    if (changeRoute) location.hash = 'workbench';
    $('question').focus();
  }
  function approval(data) {
    const run = data.run, plan = run.plan;
    const checked = $('approval-area').dataset.run === run.id && ($('approve-consent')?.checked || false);
    $('approval-area').dataset.run = run.id;
    const row = (key, value) => `<div><dt>${t(key)}</dt><dd>${value}</dd></div>`;
    $('approval-area').innerHTML = `<div class="approval-header"><div><h2>${t('reviewPlan')}</h2><p class="muted">${t('reviewPlanHint')}</p></div>${tag(t('approvalRequired'), 'warn')}</div>
      <p>${escape(plan.question)}</p><p class="plain-explanation simple-only">${t('approvalSummary')}</p>
      <dl class="plan-grid">${row('scenario', escape(t(plan.scenario)))}${row('data', t('dataValue'))}${row('executionMode', isAgent(run) ? t('liveConfigured', {model: escape(plan.llm_model)}) : plan.mode === 'live' ? t('historicalAI') : t('offline'))}</dl>
      <dl class="plan-grid advanced-only">${row('statisticalMethod', 'OLS · Student t · BH')}${row('covariates', t('covariatesValue'))}${row('discoveryGate', 'q ≤ 0.05 · |effect| ≥ 0.5')}${row('stability', '≥ 80% · ' + t('bootstrap'))}${row('candidateFamily', t('candidateCapValue'))}${row('replicationGate', t('replicationGateValue'))}${row('seed', plan.seed)}</dl>
      ${isAgent(run) ? `<p class="field-hint">${t('agentLimits', {calls: plan.agent_limits.model_calls, minutes: plan.agent_limits.elapsed_seconds / 60, tokens: Number(plan.agent_limits.reported_tokens).toLocaleString(UI.locale)})}</p>` : ''}
      <div class="hash advanced-only"><strong>Plan SHA-256</strong><br>${escape(run.plan_sha256)}</div>
      <label class="approval-consent" for="approve-consent"><input id="approve-consent" type="checkbox" ${checked ? 'checked' : ''}><span>${t('consent')}</span></label>
      <div class="approval-actions"><button id="back-to-question" class="button secondary">${t('newAnalysis')}</button><button id="approve-button" class="button primary" ${checked ? '' : 'disabled'}>${t('approve')}</button></div>`;
    $('approve-consent').addEventListener('change', e => {$('approve-button').disabled = !e.target.checked;});
    $('back-to-question').addEventListener('click', () => reset());
    $('approve-button').addEventListener('click', async () => {
      $('approve-button').disabled = true; $('approve-button').textContent = t('starting'); clearError();
      try {await api(`/runs/${run.id}/approve`, {plan_sha256: run.plan_sha256}); await loadRun(run.id);}
      catch (error) {showError(error); $('approve-button').disabled = false; $('approve-button').textContent = t('approve');}
    });
  }
  function execution(data) {
    const run = data.run, running = run.status === 'running', agent = data.agent;
    const calls = [data.planning, data.review?.advice].filter(a => a?.llm_used).length;
    const expanded = $('event-history')?.open || false;
    const openWorkers = new Set([...document.querySelectorAll('.worker-session[open]')].map(w => w.dataset.worker));
    const eventScroll = document.querySelector('#event-history>.event-log')?.scrollTop || 0;
    const modelLabel = isAgent(run) ? t('modelCalls', {count: agent?.provider_calls || 0, model: agent?.model || run.plan.llm_model}) : run.plan.mode === 'live' ? t('historicalCalls', {count: calls}) : t('offlineComputed');
    const workPlan = plan => `<ol class="agent-plan">${(plan || []).map(item => `<li class="${escape(item.status)}"><span>${escape(statusLabel(item.status))}</span>${escape(item.task)}</li>`).join('') || `<li>${t('noWorkers')}</li>`}</ol>`;
    $('execution-area').innerHTML = `<div class="execution-title"><div><h2>${t(running ? 'runningTitle' : run.status === 'completed' ? 'evidenceTrail' : 'stoppedTitle')}</h2><p>${running ? t('runningHint') : escape(statusLabel(run.status))}</p></div>${tag(modelLabel)}</div>
      ${running ? '<div class="running-indicator" aria-hidden="true"></div>' : ''}
      ${isAgent(run) ? `<div class="simple-progress simple-only"><h3>${t('progressTitle')}</h3><ol>${Object.entries(workerKeys).map(([kind, key]) => {
        const worker = agent?.workers?.find(w => w.kind === kind);
        return `<li><span>${t(key)}</span>${tag(statusLabel(worker?.status || 'pending'), worker?.status === 'completed' ? 'pass' : 'neutral')}</li>`;
      }).join('')}</ol>${advancedButton()}</div>
      <div class="agent-overview advanced-only"><div><div class="panel-heading"><h3>${t('plannerPlan')}</h3>${tag(t('round', {count: agent?.planner?.turns || 0}))}</div>${workPlan(agent?.planner?.plan)}</div><div class="worker-sessions"><h3>${t('workers')}</h3>${(agent?.workers || []).map(w => `<details class="worker-session" data-worker="${escape(w.id)}" ${openWorkers.has(w.id) ? 'open' : ''}><summary><span>${t(workerKeys[w.kind] || w.kind)} <small>${escape(w.id)} · ${t('turns', {count: w.turns})}</small></span>${tag(statusLabel(w.status), w.status === 'completed' ? 'pass' : ['blocked', 'stopped', 'budget_stopped'].includes(w.status) ? 'warn' : 'neutral')}</summary><p>${escape(w.task)}</p>${workPlan(w.plan)}<p>${escape(w.result?.summary || w.result?.reason || w.result?.blocker || '')}</p></details>`).join('') || `<p class="field-hint">${t('noWorkers')}</p>`}</div></div>` : ''}
      <div class="agent-control-row"><p>${t(run.holdout_used ? 'holdoutUsed' : 'holdoutClosed')}<span class="advanced-only"> · ${t('usage', {tokens: Number(agent?.provider_tokens || 0).toLocaleString(UI.locale)})}${agent?.unreported_usage_calls ? ' · ' + t('missingUsage', {count: agent.unreported_usage_calls}) : ''}</span></p>${running && isAgent(run) ? `<button id="stop-agent" class="button secondary" ${data.stop_requested ? 'disabled' : ''}>${t(data.stop_requested ? 'stopping' : 'stop')}</button>` : ''}</div>
      <details id="event-history" class="advanced-only" ${expanded || !isAgent(run) ? 'open' : ''}><summary>${t('actionHistory', {count: data.events.length})}</summary><ol class="event-log">${data.events.map(e => `<li><time datetime="${escape(e.at)}">${new Date(e.at).toLocaleTimeString(UI.locale, {hour12: false})}</time><strong>${escape(e.actor)}</strong><p>${escape(e.message)}</p></li>`).join('')}</ol></details>`;
    document.querySelector('#event-history>.event-log').scrollTop = eventScroll;
    $('stop-agent')?.addEventListener('click', async () => {
      const button = $('stop-agent'); button.disabled = true; button.textContent = t('requestingStop');
      try {await api(`/runs/${run.id}/stop`, {}); await loadRun(run.id); announce(t('stopAnnounce'));}
      catch (error) {showError(error); button.disabled = false;}
    });
  }
  function messageMode() {
    const steer = $('message-kind').value === 'steer';
    $('message-kind-hint').textContent = t(steer ? 'steerHint' : 'questionHint');
    $('send-message').textContent = t(steer ? 'sendDirection' : 'ask');
    const pending = current?.messages?.some(m => m.kind === 'question' && ['queued', 'answering'].includes(m.status));
    $('send-message').disabled = messageSending || (!steer && pending);
  }
  function conversation(data) {
    const available = isAgent(data.run) && data.run.status !== 'awaiting_approval';
    $('conversation-area').hidden = !available;
    if (!available) return;
    if (conversationRun !== data.run.id) {
      conversationRun = data.run.id; messageSignature = ''; $('agent-message').value = ''; $('message-error').hidden = true;
    }
    const messages = data.messages || [], signature = JSON.stringify(messages);
    if (signature !== messageSignature) {
      messageSignature = signature;
      const states = {failed: 'answerFailed'};
      $('agent-messages').innerHTML = messages.map(m => `<article class="agent-message"><div class="message-meta"><strong>${t(m.kind === 'steer' ? 'yourDirection' : 'yourQuestion')}</strong><span>${escape(t(states[m.status] || m.status))}${m.delivered_round ? ' · ' + t('round', {count: m.delivered_round}) : ''}</span></div><p>${escape(m.text)}</p>${m.response?.answer ? `<div class="agent-answer"><strong>${t('mainAgent')}</strong><p>${escape(m.response.answer)}</p>${researchSources(m.response.research_sources)}<p class="field-hint advanced-only">${t('snapshot', {time: escape(new Date(m.response.snapshot_at).toLocaleString(UI.locale))})} · ${t('evidence')}: ${escape((m.response.evidence_ids || []).join(', ') || t('runStatus'))} · ${t('modelCalls', {count: m.response.provider_calls, model: escape(m.response.model || '')})}</p></div>` : m.status === 'failed' ? `<p class="message-failure">${escape(UI.errorText(m.response?.error || t('answerInterrupted')))}</p>${m.response?.error ? `<p class="field-hint advanced-only">${escape(m.response.error)}</p>` : ''}` : ''}</article>`).join('');
    }
    const pending = messages.some(m => m.kind === 'question' && ['queued', 'answering'].includes(m.status));
    $('conversation-status').textContent = t(pending ? 'answering' : 'mainAgent');
    const steerOption = $('message-kind').querySelector('[value="steer"]');
    steerOption.disabled = data.run.status !== 'running' || data.stop_requested;
    if (steerOption.disabled && $('message-kind').value === 'steer') $('message-kind').value = 'question';
    $('message-progress').textContent = t(pending ? 'pendingQuestion' : 'publicOnly');
    messageMode();
  }
  function researchSources(sources) {
    if (!sources?.length) return '';
    return `<div class="agent-sources"><strong>${t('openedSources')}</strong><ul>${sources.map(source => {
      let link = null;
      try {const url = new URL(source.url); if (url.protocol === 'https:' && ['europepmc.org', 'clinicaltrials.gov', 'pubmed.ncbi.nlm.nih.gov'].includes(url.hostname)) link = url.href;} catch {}
      return `<li>${link ? `<a href="${escape(link)}" target="_blank" rel="noopener noreferrer">${escape(source.title)}</a>` : `<span>${escape(source.title)}</span>`}<span class="source-reading-level">${escape(t(['full_text', 'abstract', 'metadata', 'registry'].includes(source.access_level) ? source.access_level : 'sourceUnavailable'))}${source.full_text_status === 'excluded_retracted' ? ' · ' + t('retracted') : ''}</span><span class="source-evidence-id advanced-only">${escape(source.record_id)} · ${escape(source.artifact)}</span></li>`;
    }).join('')}</ul></div>`;
  }
  function advisory(data) {
    if (data.run.plan.mode !== 'live') return '';
    if (isAgent(data.run)) return `<section class="sheet prose agent-record"><h2>${t('agentRecord')}</h2><p class="advanced-only">${t('agentRecordHint', {calls: data.agent?.provider_calls || 0, workers: data.agent?.workers?.length || 0})} ${t('usage', {tokens: Number(data.agent?.provider_tokens || 0).toLocaleString(UI.locale)})}</p>${researchSources(data.research_sources)}</section>`;
    return `<section class="sheet prose advanced-only"><h2>${t('adviceRecord')}</h2>${[['planning', data.planning], ['critic', data.review?.advice]].map(([label, advice]) => `<h3>${t(label)} · ${escape(advice?.response_model || advice?.model || t('modelUnknown'))}</h3><p>${escape(advice?.summary)}</p><ul class="limitations">${(advice?.limitations || []).map(l => `<li>${escape(l)}</li>`).join('')}</ul><p class="field-hint">${t('evidence')}: ${escape((advice?.evidence_ids || []).join(', '))} · ${t('usage', {tokens: advice?.tokens ?? t('notReported')})}</p>`).join('')}</section>`;
  }
  function simpleResult(data) {
    const result = data.run.result;
    const replication = new Map(data.replication.rows.map(r => [r.gene, r]));
    const discovery = new Map(data.discovery.rows.map(r => [r.gene, r]));
    const meaning = {replicated: 'replicatedMeaning', not_replicated: 'notReplicatedMeaning', inconclusive: 'inconclusiveMeaning', null: 'nullMeaning'};
    return `<section class="sheet plain-result simple-only"><h2>${t('resultMeaning')}</h2><p>${t(meaning[result.outcome] || 'inconclusiveMeaning')}</p><p class="data-reminder">${t('syntheticReminder')}</p><h3>${t('geneOverview')}</h3>${data.registry.candidates.length ? `<div class="table-scroll"><table><thead><tr><th scope="col">${t('gene')}</th><th scope="col">${t('direction')}</th><th scope="col">${t('outcomeLabel')}</th></tr></thead><tbody>${data.registry.candidates.map(r => {
      const check = replication.get(r.gene), first = discovery.get(r.gene);
      return `<tr><th scope="row">${escape(r.gene)}</th><td>${first ? t(first.effect >= 0 ? 'higher' : 'lower') : '—'}</td><td>${tag(statusLabel(check?.status || 'pending'), check?.status === 'replicated' ? 'pass' : 'warn')}</td></tr>`;
    }).join('')}</tbody></table></div>` : `<p>${t('noCandidates')}</p>`}<h3>${t('nextStep')}</h3><p>${t('nextStepHint')}</p><div class="plain-actions">${advancedButton()}<a class="button secondary" href="#sources">${t('researchPath')}</a><a class="text-link" href="#method">${t('glossary')}</a></div></section>`;
  }
  function results(data) {
    const run = data.run, result = run.result;
    const download = `<div class="result-actions"><a class="button primary" href="/api/runs/${run.id}/bundle">${t('export')}</a><a class="button secondary" href="/api/runs/${run.id}/report">${t('downloadReport')}</a></div>`;
    if (['blocked', 'failed', 'stopped'].includes(run.status)) {
      const reason = run.error || result?.stopping_reason || '';
      $('results-area').innerHTML = `<div class="result-banner fail"><div><h2>${t(run.status === 'blocked' ? 'blockedTitle' : 'failedTitle')}</h2><p>${escape(UI.errorText(reason))}</p><p>${t('partialEvidence')}</p></div>${download}</div>`;
      return;
    }
    const titles = {replicated: t('replicatedTitle', {count: result.replicated, total: result.locked}), not_replicated: t('notReplicatedTitle'), inconclusive: t('inconclusiveTitle'), null: t('nullTitle')};
    $('results-area').innerHTML = `<div class="result-banner ${result.outcome === 'not_replicated' ? 'fail' : ''}"><div><h2>${escape(titles[result.outcome])}</h2><p>${t('syntheticReminder')}</p><p class="advanced-only">${t('verified')} · ${t('seconds', {count: (result.duration_ms / 1000).toFixed(2)})} · ${t(isAgent(run) ? 'modelDriven' : run.plan.mode === 'live' ? 'historicalAI' : 'offline')}</p></div>${download}</div>
      ${simpleResult(data)}
      <div class="result-layout advanced-only"><section class="sheet plot-panel"><div class="panel-heading"><div><h2>${t('landscape')}</h2><p>${t('landscapeHint')}</p></div><div class="legend"><span><i class="green"></i>${t('lockedCandidate')}</span><span><i class="gray"></i>${t('background')}</span></div></div><div id="volcano"></div><p class="chart-caption">${t('chartHint')}</p></section><section id="gene-detail" class="sheet selection-detail" aria-label="${t('candidateEvidence')}"></section></div>
      <section class="sheet table-panel advanced-only"><div class="panel-heading"><div><h2>${t('candidateEvidence')}</h2><p>${t('fdrHint')}</p></div>${tag(t('lockedCount', {count: data.registry.candidates.length}))}</div><div class="table-tools"><label for="gene-search" class="sr-only">${t('filterGenes')}</label><input id="gene-search" type="search" placeholder="${t('filterGenes')}" value="${escape(geneFilter)}"><span class="muted" id="gene-count"></span></div><div class="table-scroll"><table><caption class="sr-only">${t('candidateEvidence')} · ${t('synthetic')}</caption><thead><tr><th scope="col">${t('gene')}</th><th scope="col"><button class="sort-button" data-sort="effect">${t('effect')} ↕</button></th><th scope="col"><button class="sort-button" data-sort="q_value">${t('discoveryQ')} ↕</button></th><th scope="col"><button class="sort-button" data-sort="stability">${t('stability')} ↕</button></th><th scope="col">${t('holdoutEffect')}</th><th scope="col">${t('holdoutQ')}</th><th scope="col">${t('outcomeLabel')}</th></tr></thead><tbody id="gene-rows"></tbody></table></div><p class="table-footer">${t('tableHint')}</p></section>
      <div class="evidence-grid advanced-only"><section class="sheet"><div class="panel-heading"><h2>${t('review')}</h2>${tag(t(data.review?.advice?.llm_used ? 'llmAdvice' : 'ruleCritic'))}</div><ul class="review-checks">${(data.review?.checks || []).map(c => `<li><span class="check-mark" aria-hidden="true">✓</span>${escape(c.name)}</li>`).join('')}</ul><p class="advice-summary">${escape(data.review?.advice?.summary)}</p><ul class="limitations">${(data.review?.limitations || []).map(l => `<li>${escape(l)}</li>`).join('')}</ul></section><section class="sheet"><div class="panel-heading"><h2>${t('geneSets')}</h2>${tag(t('teachingSets'), 'warn')}</div><div class="table-scroll"><table><thead><tr><th scope="col">${t('set')}</th><th scope="col">NES</th><th scope="col">BH q</th></tr></thead><tbody>${data.discovery.enrichment.rows.map(r => `<tr><td>${escape(r.name)}</td><td>${fmt(r.nes)}</td><td>${pval(r.q_value)}</td></tr>`).join('')}</tbody></table></div><p class="advice-summary muted">${t('enrichmentHint')}</p></section></div>${advisory(data)}`;
    $('gene-search').addEventListener('input', e => {geneFilter = e.target.value; renderTable();});
    for (const button of document.querySelectorAll('[data-sort]')) button.addEventListener('click', () => {
      if (sortKey === button.dataset.sort) sortDirection *= -1; else {sortKey = button.dataset.sort; sortDirection = 1;}
      renderTable();
    });
    if (!data.discovery.rows.some(r => r.gene === selectedGene)) selectedGene = data.registry.candidates[0]?.gene || data.discovery.rows[0]?.gene;
    renderTable(); selectGene(selectedGene);
  }
  function renderTable() {
    if (!current?.discovery) return;
    const locked = new Set(current.registry.candidates.map(c => c.gene));
    const replication = new Map(current.replication.rows.map(r => [r.gene, r]));
    const rows = current.discovery.rows.filter(r => r.gene.toLowerCase().includes(geneFilter.toLowerCase())).sort((a, b) => (Number(locked.has(b.gene)) - Number(locked.has(a.gene))) || ((a[sortKey] - b[sortKey]) * sortDirection) || a.gene.localeCompare(b.gene));
    $('gene-count').textContent = t('geneCount', {count: rows.length, total: current.discovery.rows.length});
    const shown = rows.slice(0, 40);
    $('gene-rows').innerHTML = shown.length ? shown.map(r => {const h = replication.get(r.gene); return `<tr data-gene="${escape(r.gene)}" class="${selectedGene === r.gene ? 'selected' : ''}"><td><button class="gene-button" data-select-gene="${escape(r.gene)}">${escape(r.gene)}</button></td><td>${r.effect > 0 ? '+' : ''}${fmt(r.effect)}</td><td>${pval(r.q_value)}</td><td>${(r.stability * 100).toFixed(0)}%</td><td>${h?.effect != null ? `${h.effect > 0 ? '+' : ''}${fmt(h.effect)}` : '—'}</td><td>${pval(h?.q_value)}</td><td>${h ? tag(statusLabel(h.status), h.status === 'replicated' ? 'pass' : h.status === 'inconclusive' ? 'warn' : 'fail') : tag(locked.has(r.gene) ? t('pending') : t('notSelected'))}</td></tr>`;}).join('') : `<tr><td colspan="7">${t('noGeneMatches')}</td></tr>`;
    for (const row of $('gene-rows').querySelectorAll('[data-gene]')) row.addEventListener('click', () => selectGene(row.dataset.gene));
    if (rows.length > 40) $('gene-count').textContent += ' · ' + t('first40');
  }
  function selectGene(gene) {
    if (!current?.discovery) return;
    selectedGene = gene;
    const row = current.discovery.rows.find(r => r.gene === gene);
    if (!row) return;
    const holdout = current.replication.rows.find(r => r.gene === gene);
    $('gene-detail').innerHTML = `<h2>${t('effectHoldUp')}</h2><p>${t('compareHint')}</p><div class="gene-name">${escape(gene)}</div><div class="gene-comparison"><div><div class="comparison-head"><strong>${t('discovery')}</strong><span>${t('samples', {count: 80})}</span></div><span class="effect-value">${row.effect > 0 ? '+' : ''}${fmt(row.effect)} <small>log₂</small></span><p>95% CI [${fmt(row.ci_low)}, ${fmt(row.ci_high)}]</p><p>BH q = ${pval(row.q_value)} · ${t('stability')} ${(row.stability * 100).toFixed(0)}%</p></div><div><div class="comparison-head"><strong>${t('holdout')}</strong><span>${t('samples', {count: 80})}</span></div><span class="effect-value">${holdout?.effect != null ? `${holdout.effect > 0 ? '+' : ''}${fmt(holdout.effect)} <small>log₂</small>` : '—'}</span><p>${holdout?.effect != null ? `95% CI [${fmt(holdout.ci_low)}, ${fmt(holdout.ci_high)}]` : t('notTested')}</p><p>${holdout ? `Family BH q = ${pval(holdout.q_value)}` : t('holdoutHint')}</p></div></div>${holdout ? tag(statusLabel(holdout.status), holdout.status === 'replicated' ? 'pass' : 'warn') : tag(t('discoveryOnly'))}`;
    window.GenesisCharts.volcano($('volcano'), current.discovery.rows, current.registry.candidates, gene, selectGene);
    for (const tr of document.querySelectorAll('[data-gene]')) tr.classList.toggle('selected', tr.dataset.gene === gene);
  }
  function renderRun(data) {
    const run = data.run;
    $('setup-area').hidden = true; $('start-guide').hidden = true; $('new-experiment').hidden = false;
    $('approval-area').hidden = run.status !== 'awaiting_approval';
    $('execution-area').hidden = run.status === 'awaiting_approval';
    $('results-area').hidden = !['completed', 'blocked', 'failed', 'stopped'].includes(run.status);
    stageStrip(run);
    if (run.status === 'awaiting_approval') approval(data); else execution(data);
    conversation(data);
    if (['completed', 'blocked', 'failed', 'stopped'].includes(run.status) && renderedCompletion !== run.id) {
      renderedCompletion = run.id; results(data); announce(`${statusLabel(run.status)}. ${run.result ? statusLabel(run.result.outcome) : UI.errorText(run.error)}`);
      loadHistory().catch(showError);
    }
  }
  async function loadRun(id) {
    clearTimeout(timer);
    const request = ++runRequest, data = await api('/runs/' + encodeURIComponent(id));
    if (request !== runRequest) return;
    current = data; currentId = id; renderRun(data);
    if (data.run.status === 'running' || data.messages?.some(m => ['queued', 'answering'].includes(m.status) && m.kind === 'question')) timer = setTimeout(() => loadRun(id).catch(showError), 1200);
  }
  async function loadHistory() {
    const {runs} = await api('/runs');
    $('run-count').textContent = runs.length;
    $('history-list').innerHTML = runs.length ? runs.map(r => `<article class="history-row"><div><h2>${escape(r.plan.question)}</h2><p>${escape(t(r.plan.scenario))} · ${t(r.plan.mode === 'live' ? 'llmAdvice' : 'offline')} · ${new Date(r.created_at).toLocaleString(UI.locale)}<span class="advanced-only"> · seed ${r.plan.seed} · ${r.id.slice(0, 8)}</span></p></div><div class="history-actions">${tag(r.result?.outcome ? statusLabel(r.result.outcome) : statusLabel(r.status), ['blocked', 'failed'].includes(r.status) ? 'warn' : r.status === 'completed' ? 'pass' : 'neutral')}<a href="#run/${r.id}" class="button secondary small">${t('openRecord')}</a></div></article>`).join('') : `<div class="empty-state"><h2>${t('emptyHistory')}</h2><p>${t('emptyHistoryHint')}</p><a class="button primary" href="#workbench">${t('openWorkbench')}</a></div>`;
  }
  async function loadReferences() {
    const refs = await api('/references');
    $('reference-list').innerHTML = refs.map(r => `<article class="reference"><span class="reference-id">${escape(r.id)}</span><div><h2>${escape(r.title)}</h2><p>${escape(r.status)}</p><a href="${escape(r.url)}" target="_blank" rel="noopener noreferrer">${escape(r.doi || t('viewSource'))}</a></div></article>`).join('');
  }
  function executionHint() {
    $('mode-hint').textContent = t($('mode').value === 'live' ? 'liveHint' : 'offlineHint');
    const option = $('mode').querySelector('[value="live"]');
    option.disabled = !system?.llm_configured;
    option.textContent = system?.llm_configured ? t('liveConfigured', {model: system.llm_model || t('modelUnknown')}) : t('liveDisabled');
  }
  $('experiment-form').addEventListener('submit', async e => {
    e.preventDefault(); clearError(); const button = $('prepare-button'); button.disabled = true; button.textContent = t('preparing');
    try {
      const data = await api('/runs', {question: $('question').value, scenario: $('scenario').value, seed: Number($('seed').value), mode: $('mode').value});
      renderedCompletion = null; location.hash = 'run/' + data.run.id;
      await loadRun(data.run.id); announce(t('planReady'));
    } catch (error) {showError(error);}
    finally {button.disabled = false; button.textContent = t('prepare');}
  });
  $('new-experiment').addEventListener('click', () => reset());
  $('mode').addEventListener('change', executionHint);
  $('message-kind').addEventListener('change', messageMode);
  for (const button of document.querySelectorAll('[data-question]')) button.addEventListener('click', () => {
    $('message-kind').value = 'question'; messageMode(); $('agent-message').value = t(button.dataset.question); $('agent-message').focus();
  });
  $('agent-message-form').addEventListener('submit', async event => {
    event.preventDefault(); if (!currentId || messageSending) return;
    const id = currentId, kind = $('message-kind').value, text = $('agent-message').value.trim();
    if (!text) return;
    messageSending = true; messageMode(); $('message-error').hidden = true;
    try {
      await api(`/runs/${id}/messages`, {kind, text});
      if (currentId === id) {$('agent-message').value = ''; await loadRun(id); announce(t(kind === 'steer' ? 'directionSent' : 'questionSent'));}
    } catch (error) {$('message-error').textContent = UI.errorText(error.message); $('message-error').hidden = false;}
    finally {messageSending = false; messageMode();}
  });
  window.addEventListener('genesis:preferences', () => {
    if ($('question').value === defaultQuestion) {$('question').value = t('defaultQuestion'); defaultQuestion = $('question').value;}
    $('view-label').textContent = t(activeView); executionHint(); messageMode();
    if (system) $('connection-label').textContent = t('ready');
    renderedCompletion = null; messageSignature = '';
    if (current) renderRun(current); else stageStrip(null);
    loadHistory().catch(showError);
    announce(t(UI.mode));
  });
  window.addEventListener('hashchange', route);
  stageStrip(null); route(); executionHint();
  Promise.all([api('/system'), loadHistory()]).then(([value]) => {
    system = value; $('connection-label').textContent = t('ready'); executionHint();
  }).catch(error => {$('connection-label').textContent = t('unavailable'); showError(error);});
})();
