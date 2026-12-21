(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const UI = window.GenesisUI, t = UI.t;
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const names = {europe_pmc: 'Europe PMC', pubmed: 'PubMed', clinical_trials: 'ClinicalTrials.gov', crossref: 'Crossref'};
  const stamp = value => value ? new Date(value).toLocaleString(UI.locale) : t('unknown');
  const safeURL = value => {try {const url = new URL(value); return url.protocol === 'https:' ? esc(url.href) : '#';} catch {return '#';}};
  const errors = {contact_required: 'contactRequired', timeout: 'sourceTimeout', network_error: 'sourceNetwork', retry_after_exceeds_budget: 'sourceWait', call_budget: 'callBudget', job_deadline: 'timeBudget'};
  let reviewed = null, timer = null, searchId = null, result = null, saved = false, searching = false;
  async function api(path, body) {
    const response = await fetch('/api/literature' + path, body === undefined ? {} : {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
    const data = await response.json().catch(() => ({error: t('searchUnreadable')}));
    if (!response.ok) throw new Error(data.error || t('searchFailed', {status: response.status}));
    return data;
  }
  function error(value) {$('literature-notice').hidden = false; $('literature-notice').textContent = UI.errorText(value.message || value);}
  function clearError() {$('literature-notice').hidden = true;}
  function concepts() {
    const aliases = id => $(id).value.split(',').map(v => v.trim()).filter(Boolean);
    return {condition: $('lit-condition').value, condition_synonyms: aliases('lit-condition-aliases'), intervention: $('lit-intervention').value, intervention_synonyms: aliases('lit-intervention-aliases'), comparator: $('lit-comparator').value, outcome: $('lit-outcome').value, population: $('lit-population').value, date_from: $('lit-from').value ? Number($('lit-from').value) : null, date_to: $('lit-to').value ? Number($('lit-to').value) : null, language: $('lit-language').value, evidence_type: $('lit-type').value, page_size: Number($('lit-size').value), max_pages: Number($('lit-pages').value), verify_dois: true};
  }
  function queryHTML(queries) {
    return Object.entries(queries).map(([provider, branches]) => `<div class="source-query"><h3>${esc(names[provider] || provider)}</h3>${branches.map(branch => `<p>${esc(branch.branch.replaceAll('_', ' '))}</p><code>${esc(typeof branch.query === 'string' ? branch.query : JSON.stringify(branch.query))}</code>`).join('')}</div>`).join('');
  }
  function preview() {
    const fields = {condition: 'condition', condition_synonyms: 'conditionAliases', intervention: 'intervention', intervention_synonyms: 'interventionAliases', comparator: 'comparator', outcome: 'outcome', population: 'population', language: 'publicationLanguage', date_from: 'fromYear', date_to: 'toYear', evidence_type: 'articleFilter', page_size: 'recordsPerPage', max_pages: 'pagesPerBranch'};
    $('literature-preview').hidden = false;
    $('literature-preview').innerHTML = `<h2>${t('reviewQueries')}</h2><p class="muted">${t('exactQueriesHint')}</p><dl class="plan-grid">${Object.entries(fields).map(([field, key]) => {
      let value = reviewed.query_plan[field];
      if (field === 'evidence_type') value = t(({all: 'allTypes', systematic_review: 'reviews', clinical_trial: 'trials'})[value] || value);
      if (Array.isArray(value)) value = value.join(', ');
      return value == null || value === '' ? '' : `<div><dt>${t(key)}</dt><dd>${esc(value)}</dd></div>`;
    }).join('')}</dl><div class="query-grid advanced-only">${queryHTML(reviewed.queries)}</div><ul class="limitations advanced-only">${reviewed.warnings.map(w => `<li>${esc(w)}</li>`).join('')}</ul><div class="form-footer"><p>${t('searchBudget', {calls: reviewed.limits.max_calls, seconds: reviewed.limits.deadline_seconds})}</p><button id="run-literature" class="button primary">${t('searchNow')}</button></div>`;
    $('run-literature').disabled = searching;
    $('run-literature').addEventListener('click', startSearch);
  }
  $('literature-form').addEventListener('input', () => {reviewed = null; $('literature-preview').hidden = true;});
  $('literature-form').addEventListener('submit', async event => {
    event.preventDefault(); clearError(); const button = $('preview-literature'); button.disabled = true;
    try {reviewed = await api('/plan', concepts()); preview(); $('literature-preview').scrollIntoView({block: 'start'});}
    catch (value) {error(value);} finally {button.disabled = false;}
  });
  async function startSearch() {
    if (!reviewed || searching) return;
    clearError(); searching = true; $('run-literature').disabled = true;
    try {
      const job = await api('/searches', {plan: reviewed.query_plan, plan_sha256: reviewed.plan_sha256});
      searchId = job.id; saved = false; location.hash = 'search/' + job.id;
      await load(job.id);
    } catch (value) {error(value);} finally {searching = false; if ($('run-literature')) $('run-literature').disabled = false;}
  }
  function loading() {
    $('literature-result').innerHTML = `<div class="sheet literature-loading"><h2>${t('searching')}</h2><p>${t('searchingHint')}</p><div class="running-indicator" aria-hidden="true"></div></div>`;
  }
  async function load(id) {
    clearTimeout(timer); searchId = id;
    const data = await api('/searches/' + encodeURIComponent(id));
    if (searchId !== id) return;
    $('literature-result').hidden = false;
    if (data.job.status === 'searching') {
      result = null; loading(); timer = setTimeout(() => load(id).catch(error), 1000);
    } else if (data.result) {
      result = data.result; saved = false; render(); await history();
    } else {
      result = null;
      $('literature-result').innerHTML = `<div class="notice"><h2>${t('searchStopped')}</h2><p>${esc(data.job.error)}</p><p>${t('searchRecovery')}</p></div>`;
      await history();
    }
  }
  function render() {
    const filter = $('record-filter')?.value || 'all';
    const count = result.records.length;
    const heading = result.status === 'unavailable' ? t('searchUnavailable') : count ? t('distinctRecords', {count}) : t('zeroRecords');
    const providerRows = result.providers.map(p => `<tr><th scope="row">${esc(names[p.provider])}</th><td>${esc(p.status === 'ok' && p.result_count === 0 ? t('noRecords') : UI.status(p.status))}</td><td>${p.result_count}</td><td>${t(p.capped ? 'capReached' : 'withinBudget')}${p.error_code ? `<br>${esc(t(errors[p.error_code] || p.error_code))}` : ''}</td></tr>`).join('');
    $('literature-result').innerHTML = `<div class="result-banner ${result.status === 'unavailable' ? 'fail' : ''}"><div><h2>${esc(heading)}</h2><p>${t(saved ? 'savedDate' : 'searchDate')}: ${esc(stamp(result.searched_at))} · ${esc(UI.status(result.status))}</p><p>${t(result.status === 'partial' ? 'partialSearch' : 'boundedSearch')} ${t('notTreatment')}</p></div>${saved ? `<span class="tag warn">${t('savedLabel')}</span>` : `<a class="button secondary" href="/api/literature/searches/${esc(searchId)}/download">${t('exportSearch')}</a>`}</div>
      <div class="sheet provider-status"><h2>${t('coverage')}</h2><div class="table-scroll"><table><caption class="sr-only">${t('coverage')}</caption><thead><tr><th scope="col">${t('source')}</th><th scope="col">${t('status')}</th><th scope="col">${t('records')}</th><th scope="col">${t('coverageRecovery')}</th></tr></thead><tbody>${providerRows}</tbody></table></div><p class="field-hint">${t('countHint')}</p><details class="search-options advanced-only"><summary>${t('queriesAndLimits')}</summary><div class="query-grid">${queryHTML(Object.fromEntries(result.providers.map(p => [p.provider, p.queries])))}</div><ul class="limitations">${result.limitations.map(l => `<li>${esc(l)}</li>`).join('')}</ul><p class="field-hint">${t('omitted')}: ${esc(result.omitted_providers.join(', '))}</p></details></div>
      <p class="source-original-notice">${t('originalSourceHint')}</p><div class="literature-result-tools"><h2>${t('publicationRecords')}</h2><div><label for="record-filter" class="sr-only">${t('filterRecords')}</label><select id="record-filter"><option value="all">${t('allRecords')}</option><option value="article">${t('articlesOnly')}</option><option value="trial">${t('trialsOnly')}</option></select></div></div><div id="literature-records"></div>`;
    $('record-filter').value = filter;
    $('record-filter').addEventListener('change', renderRecords); renderRecords();
  }
  function renderRecords() {
    const type = $('record-filter').value;
    const records = result.records.filter(r => type === 'all' || r.record_type === type);
    $('literature-records').innerHTML = records.length ? records.map(r => {
      const ids = ['doi', 'pmid', 'pmcid', 'nct_id'].filter(k => r[k]).map(k => `${k.toUpperCase()}: ${r[k]}`).join(' · ');
      const trial = r.record_type === 'trial';
      const abstract = r.abstract ? `<h3>${t(trial ? 'registrySummary' : 'sourceAbstract')}</h3><p class="source-abstract">${esc(r.abstract)}</p>` : `<p class="muted">${t('noAbstract')}</p>`;
      const outcomes = trial ? `<dl class="definition-list"><div><dt>${t('studyStatus')}</dt><dd>${esc(r.study_status || t('unknown'))} · ${esc(r.study_design || t('unknown'))}</dd></div><div><dt>${t('resultsPosted')}</dt><dd>${t(r.results_available === true ? 'yesRegistry' : r.results_available === false ? 'no' : 'unknown')}</dd></div><div><dt>${t('outcomes')}</dt><dd>${r.outcomes.length ? r.outcomes.map(o => esc(o.measure || t('notSupplied')) + (o.timeFrame ? ` (${esc(o.timeFrame)})` : '')).join('<br>') : t('notSupplied')}</dd></div><div><dt>${t('lastUpdate')}</dt><dd>${esc(r.last_updated || t('unknown'))}</dd></div></dl>` : '';
      const provenance = r.provenance.map(p => `<li>${esc(names[p.provider] || p.provider)} · ${esc(p.origin)} · ${esc(stamp(p.retrieved_at))}<br><a href="${safeURL(p.source_record_url)}" target="_blank" rel="noopener noreferrer">${t('inspectSource')}</a><code>${esc(p.raw_payload_hash)}</code></li>`).join('');
      const integrity = ['retracted', 'retraction_notice'].includes(r.integrity_status) ? `<span class="tag fail">${t('excludedRetraction')}</span>` : `<span class="tag neutral advanced-only">${t('integrity')}: ${esc(r.integrity_status)}</span>`;
      return `<article class="literature-record" data-record="${esc(r.record_id)}">
        <div class="record-type">${t(trial ? 'trialRegistration' : 'articlesOnly')} · ${esc(r.year || t('yearUnknown'))} · ${saved ? t('saved') : esc(r.origin)}</div>
        <h3><a href="${safeURL(r.source_record_url)}" target="_blank" rel="noopener noreferrer">${esc(r.title)}</a></h3>
        <p class="record-byline">${esc(r.authors.length ? r.authors.slice(0, 4).join(', ') : r.journal_or_registry || t('authorsUnknown'))}${r.authors.length > 4 ? ' et al.' : ''}</p>
        <p class="record-identifiers advanced-only">${esc(ids || t('identifiersUnknown'))}</p>
        <div class="record-tags">${integrity}<span class="tag neutral advanced-only">${esc(r.publication_type.join(' · ') || t('publicationUnknown'))}</span>
          ${r.doi_verification ? `<span class="tag advanced-only ${r.doi_verification.status === 'matched' ? 'pass' : 'warn'}">${t('doiMetadata')}: ${esc(r.doi_verification.status.replaceAll('_', ' '))}</span>` : ''}
          ${r.metadata_conflicts.length ? `<span class="tag warn">${t('metadataDifferences')}</span>` : ''}
        </div>
        <details class="record-details"><summary>${t(r.abstract ? 'readSource' : 'inspectDetails')}</summary>
          ${abstract}${outcomes}<p class="field-hint">${t('access')}: ${esc(t(r.access_level))} · ${t('noFullText')}</p>
          <p class="field-hint advanced-only">${t('oaStatus')}: ${esc(r.open_access_status)} · ${t('license')}: ${esc(r.license || t('notSupplied'))}</p>
          ${r.metadata_conflicts.length ? `<h3>${t('metadataDifferences')}</h3><pre>${esc(JSON.stringify(r.metadata_conflicts, null, 2))}</pre>` : ''}
          <div class="advanced-only"><h3>${t('provenance')}</h3><p class="record-identifiers">${esc(r.record_id)}${r.study_id ? ` · ${t('underlyingStudy')} ${esc(r.study_id)}` : ''}</p><ul class="provenance-list">${provenance}</ul></div>
        </details>
      </article>`;
    }).join('') : `<div class="empty-state"><h2>${t('emptyRecords')}</h2><p>${t('emptyRecordsHint')}</p></div>`;
  }
  async function history() {
    const {searches} = await api('/searches');
    $('literature-history').innerHTML = searches.length ? searches.map(s => `<div class="literature-history-row"><a href="#search/${esc(s.id)}">${esc(s.plan.condition)}${s.plan.intervention ? ` · ${esc(s.plan.intervention)}` : ''}</a><span>${esc(UI.status(s.status))} · ${esc(stamp(s.created_at))}</span></div>`).join('') : `<p class="field-hint">${t('emptySearchHistory')}</p>`;
  }
  $('saved-literature').addEventListener('click', async () => {
    clearError(); clearTimeout(timer);
    try {result = await api('/example'); saved = true; searchId = null; location.hash = 'sources'; $('literature-result').hidden = false; render(); $('literature-result').scrollIntoView({block: 'start'});} catch (value) {error(value);}
  });
  function route() {
    const hash = location.hash.slice(1);
    if (hash.startsWith('search/')) {saved = false; load(hash.slice(7)).catch(error);}
    if (hash === 'sources' || hash.startsWith('search/')) history().catch(error);
  }
  window.addEventListener('genesis:preferences', () => {
    const open = new Set([...document.querySelectorAll('.literature-record:has(.record-details[open])')].map(el => el.dataset.record));
    if (reviewed) preview();
    if (result) {
      render();
      for (const el of document.querySelectorAll('.literature-record')) if (open.has(el.dataset.record)) el.querySelector('details').open = true;
    } else if (!$('literature-result').hidden && timer) loading();
    history().catch(error);
  });
  window.addEventListener('hashchange', route); route();
})();
