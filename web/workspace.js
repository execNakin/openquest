/* Server-authorized research. All remote and model content is rendered as escaped text. */
(() => {
  'use strict';
  const ui = window.ResearchUI;
  const t = key => ui.t(key);
  const $ = selector => document.querySelector(selector);
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const clone = value => JSON.parse(JSON.stringify(value));
  const lines = value => String(value || '').split('\n').map(s => s.trim()).filter(Boolean);
  const ids = value => String(value || '').split(/[,\s]+/).filter(Boolean);
  const date = value => value ? new Date(value).toLocaleString(ui.language === 'th' ? 'th-TH' : 'en-GB') : t('unknown');
  const providerNames = {crossref:'Crossref',arxiv:'arXiv',europe_pmc:'Europe PMC',clinical_trials:'ClinicalTrials.gov',openaire:'OpenAIRE Graph',doaj:'DOAJ',datacite:'DataCite',opencitations:'OpenCitations',biorxiv:'bioRxiv',medrxiv:'medRxiv',dblp:'DBLP',biostudies:'BioStudies'};
  const proposalFields = ['hypothesis','method','measures','comparisons','success_criteria','failure_criteria','resources','ethics'];
  const kinds = ['source_facts','synthesis','speculative_ideas','proposed_experiments','limitations'];
  const budgetBounds = {searches:100,opens:100,model_calls:100,actions:160,tokens:5000000,seconds:7200};
  const appraisalFields = ['population','intervention','comparator','outcomes','limitations'];
  const comparisonFields = ['potential_benefit','risks','feasibility','uncertainty','rationale'];
  const studyTypes = ['unassessed','systematic_review','randomized_trial','observational','preclinical','registry'];
  let system = {}, data = null, activeID = '', activeTab = 'conversation', timer, requestSerial = 0;
  let planDraft = null, briefDraft = null, evidenceDraft = null, ideaDraft = null, proposalDraft = null, reportDraft = null, gapDraft = null;
  let planDirty = false, filter = 'all', actionHistory = null, busy = false;
  let finishDraft = '', exclusionDrafts = {}, reviewDraft = null;
  let eventStream = null, streamID = '', eventRevision = null, liveEvents = [], liveConnection = 'connecting';
  const threads = new Map(), detailStates = new Map(), scrollStates = new Map();
  let visibleEvents = 18, followConversation = false, prependEvents = false, composing = false, renderDeferred = false;
  const ignoredEvents = new Set(['resource_checkpoint','action_checkpoint','create','model_request','search_reserved','open_reserved']);
  const icons = {
    chat:'M4 4h16v12H9l-5 4V4Z', plan:'M7 4h10v3H7zM5 6H3v15h18V6h-2M7 12h10m-10 5h7',
    search:'m16 16 5 5M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0Z', evidence:'m8 12 3 3 5-6M5 3h14v18H5z',
    ideas:'M9 18h6m-5 3h4M8 14a7 7 0 1 1 8 0c-1 1-1 2-1 4H9c0-2 0-3-1-4Z',
    review:'M12 2 3 6v6c0 5 9 10 9 10s9-5 9-10V6l-9-4Zm-4 10 3 3 5-6',
    report:'M14 2H4v20h16V8l-6-6Zm0 0v6h6M8 12h8m-8 5h8', check:'m5 12 4 4L19 6',
    arrow:'M12 20V4m-6 6 6-6 6 6', tool:'m14 6 4 4M6 14l4 4M3 21l7-7m4-4 7-7M3 3l18 18'
  };
  function icon(name) {return `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${icons[name]||icons.tool}"/></svg>`;}
  function safeURL(value) { try { const url = new URL(value);return url.protocol === 'https:' ? url.href : ''; } catch { return ''; } }
  function external(value, label) {const url = safeURL(value);return url ? `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(label)}</a>` : esc(label);}
  function tag(value, text) { return `<span class="tag ${['failed','unavailable','interrupted'].includes(value)?'danger':['running','partial','budget_exhausted','paused'].includes(value)?'warning':''}">${esc(text || t(value))}</span>`; }
  function button(action, text, attrs = '', primary = false) {return `<button type="button" class="button ${primary?'primary':'secondary'}" data-action="${action}" ${attrs}>${esc(t(text))}</button>`;}
  function note(message, error = false) { const el = $('#notice');el.hidden = !message;el.textContent = message;el.classList.toggle('error',error);if(message)$('#announcement').textContent = message; }
  async function api(path, body) {
    const response = await fetch(path, {cache:'no-store', ...(body !== undefined ? {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)} : {})});
    const value = await response.json().catch(() => ({}));
    if (!response.ok) {const error=Error(`${t('requestFailed')} (${response.status}): ${value.error || response.statusText}`);error.httpStatus=response.status;throw error;}
    return value;
  }
  function routeURL(tab = activeTab) { return `#research/${activeID}/${tab}`; }
  function viewing(id) {return activeID===id&&location.hash.split('/')[1]===id&&location.hash.startsWith('#research/');}
  function current() { return data.investigation.state; }
  function medical() {return current().brief.research_mode === 'medical';}
  function tabs() {return ['overview','conversation','plan','sources','evidence','ideas',...(medical()?['medicalReview']:[]),'report','activity'];}
  function stopped() { return !data || current().status !== 'running'; }
  function disconnectEvents() {eventStream?.close();eventStream=null;streamID='';}
  function resetDrafts() {draftBases.clear();disconnectEvents();eventRevision=null;liveEvents=[];liveConnection='connecting';planDraft=briefDraft=evidenceDraft=ideaDraft=proposalDraft=reportDraft=gapDraft=reviewDraft=null;planDirty=false;actionHistory=null;filter='all';finishDraft='';exclusionDrafts={};visibleEvents=18;composing=false;renderDeferred=false;detailStates.clear();scrollStates.clear();}
  function actionLabel(action) {const label=t('tool_'+action);return label==='tool_'+action?action:label;}
  function searchFailure(code) {
    if(/^http_5\d\d$/.test(code||''))return `${t('searchServiceError')} (HTTP ${code.slice(5)})`;
    return t(({timeout:'searchTimeout',http_429:'searchRateLimited',network_error:'searchNetworkError'})[code]||'searchUnavailableHint');
  }
  function eventText(event) {
    const o=event.observation||{};
    if(event.action==='main_command')return o.message;
    if(event.action==='agent_handoff')return o.summary;
    if(event.action==='model_request')return t('choosingAction');
    if(event.action==='model_response')return o.summary||o.validation_error||t('responseRecorded');
    if(o.search)return `${providerNames[o.search.provider]||''} · ${o.search.query||''} · ${t(o.search.status)}${o.search.status==='unavailable'?' · '+searchFailure(o.search.error_code):' · '+(o.search.returned??0)+' '+t('sourcesCount')}`;
    if(event.action==='search_reserved')return `${providerNames[o.provider]||''} · ${o.query||''}`;
    if(['open_observation','open_saved'].includes(event.action))return `${o.source_id||''} · ${t(o.access_level||'unknown')}${o.full_text_status?' · '+o.full_text_status:''}${o.error?' · '+o.error:''}`;
    if(event.action==='read_source')return `${o.source_id||''} · ${o.locator||''} · ${o.characters??0} ${t('characters')}`;
    if(event.action==='write_report_section')return `${t('section')} ${o.saved_section+1} · ${o.section_count} ${t('reportSections')}`;
    if(event.action==='record_evidence_batch')return (o.items||[]).map(e=>e.evidence_id).join(' · ');
    if(event.action==='record_evidence')return o.evidence_id||'';
    if(event.action==='read_report_section')return `${t('section')} ${(o.index??0)+1} · ${o.characters??0} ${t('characters')}`;
    return o.error||o.reason||o.status&&t(o.status)||o.source_id||'';
  }
  function eventHTML(event) {
    const o=event.observation||{},role=o.provider?.research_role||(event.action==='model_request'?null:o.role);
    return `<li class="live-event" data-revision="${event.revision}"><div class="live-event-heading"><strong>${esc(role||actionLabel(event.action))}</strong><time datetime="${esc(event.at)}">${esc(date(event.at))}</time></div><p>${esc(eventText(event))}</p>${o.tool?`<span class="field-hint">${esc(actionLabel(o.tool))}</span>`:''}${event.actor==='user'?`<span class="field-hint">${esc(t('userAction'))}</span>`:''}</li>`;
  }
  function workflowNodes() {
    const s=current(),c=data.coverage,p=data.progress||{},pending=p.pending;
    const proposal=s.ideas.find(i=>i.selected&&i.proposal),sections=s.report?.sections||[];
    const nodes=[
      {id:'plan',icon:'plan',title:'plan',done:true,detail:`${s.plan.branches.length} ${t('branches')}`,role:'Planner'},
      {id:'sources',icon:'search',title:'flowSearch',done:c.criteria_met,partial:s.searches.length>0,detail:`${c.successful_rounds} / ${c.required_rounds} ${t('searchRounds')} · ${s.sources.length} ${t('sourcesCount')}`,role:'ARCHIVIST'},
      {id:'evidence',icon:'evidence',title:'evidence',done:s.evidence.length>=(medical()?3:2)&&data.citation_audit.valid&&(!medical()||new Set(s.evidence.filter(e=>!isExcluded(e.source_id)&&!data.source_checks?.[e.source_id]?.retracted).map(e=>s.sources.find(r=>r.record_id===e.source_id)?.canonical_id||e.source_id)).size>=3&&s.evidence.some(e=>['conflict','limitation'].includes(e.relation))),partial:s.evidence.length>0,detail:`${s.evidence.length} ${t('evidenceCount')}`,role:'ARCHIVIST'},
      {id:'ideas',icon:'ideas',title:'flowIdeas',done:s.ideas.length>=2,partial:s.ideas.length>0,detail:`${s.ideas.length} ${t('ideasCount')}`,role:'HYPOTHESIS'},
      ...(medical()?[{id:'medicalReview',icon:'review',title:'flowReview',done:!!data.medical_review_check?.current,partial:!!s.medical_review,detail:t(s.medical_review?data.medical_review_check?.current?'reviewCurrent':'reviewStale':'noReview'),role:'NEMESIS'}]:[]),
      {id:'proposal',tab:'ideas',icon:'plan',title:'proposal',done:!!proposal&&(!medical()||!!data.medical_review_check?.current&&proposal.id===s.medical_review?.review.selected_idea_id),partial:!!proposal,detail:proposal?.id||t('notExecuted'),role:'HYPOTHESIS'},
      {id:'report',icon:'report',title:'report',done:kinds.every(k=>sections.some(v=>v.kind===k))&&data.citation_audit.valid&&(!medical()||!!data.medical_review_check?.current),partial:sections.length>0,detail:`${sections.length} ${t('reportSections')}`,role:'REPORTER'},
      {id:'finish',tab:'report',icon:'check',title:'flowFinish',done:s.status==='completed',detail:t(s.status==='completed'?'workflowChecked':'workflowWaiting'),role:'Rust'}
    ];
    let next=nodes.find(n=>!n.done)?.id||'finish';
    if(s.status==='running') {
      const tool=liveEvents.findLast(e=>e.action==='model_response')?.observation?.tool;
      const toolNodes={search_branch:'sources',open_source:'sources',read_source:'evidence',record_evidence:'evidence',record_evidence_batch:'evidence',save_idea:'ideas',save_ideas:'ideas',review_medical:'medicalReview',develop_idea:'proposal',write_report:'report',write_report_section:'report',read_report_section:'report',set_gaps:'report',finish:'finish',revise_plan:'plan'};
      if(pending?.kind==='model')next=pending.role==='NEMESIS'?'medicalReview':pending.role==='HYPOTHESIS'?(s.ideas.length<2?'ideas':'proposal'):pending.role==='REPORTER'?(p.next_action==='finish'?'finish':'report'):!c.criteria_met?'sources':'evidence';
      else if(pending)next='sources';
      else if(toolNodes[tool])next=toolNodes[tool];
    }
    return nodes.map(n=>({...n,status:n.id===next&&s.status!=='completed'?(s.status==='running'?'running':['failed','interrupted'].includes(s.status)?'failed':s.status==='ready'?'queued':'paused'):n.done?'saved':n.partial?'partial':'queued'}));
  }
  function progressHTML() {
    const s=current(),p=data.progress||{},pending=p.pending,running=s.status==='running',role=pending?.role||p.next_role;
    const workerText=pending&&pending.kind!=='model'?`${actionLabel(pending.kind==='search'?'search_branch':'open_source')} · ${pending.branch?.query||pending.source_id||''}`:t(running?'waitingForDecision':'noActiveWorker');
    return `<aside class="live-process workflow-panel" aria-labelledby="live-process-heading"><div class="live-heading"><h2 id="live-process-heading">${esc(t('researchFlow'))}</h2><span class="connection-dot ${liveConnection==='connected'?'connected':''}" aria-hidden="true"></span></div><p class="flow-intro">${esc(t('flowHint'))}</p><ol class="research-flow">${workflowNodes().map(n=>`<li class="flow-node ${n.status}" data-flow-node="${n.id}" data-state="${n.status}"><a href="${routeURL(n.tab||n.id)}"${n.status==='running'?' aria-current="step"':''}><span class="flow-marker">${icon(n.status==='saved'?'check':n.icon)}</span><span class="flow-copy"><strong>${esc(t(n.title))}</strong><small>${esc(n.detail)}</small><span class="flow-state">${esc(n.role)} · ${esc(t('flow_'+n.status))}</span></span></a>${n.id==='sources'?`<div class="flow-branches">${s.plan.branches.map(b=>{const attempt=s.searches.findLast(q=>q.branch_id===b.id),active=running&&pending?.kind==='search'&&pending.branch?.id===b.id;const completed=attempt?.status==='ok'||attempt?.status==='partial',label=active?t('flow_running'):!attempt?t('flow_queued'):completed?`${t(attempt.status==='partial'?'searchPartial':'searchCompleted')} · ${attempt.records?.length||0} ${t('sourcesCount')}`:t(attempt.status);return `<a href="${routeURL('plan')}" class="flow-branch ${active?'running':attempt?.status==='unavailable'?'failed':''}" title="${esc(b.query)}"><span>${esc(providerNames[b.provider])}</span><small>${esc(label)}</small></a>`;}).join('')}</div>`:''}</li>`).join('')}</ol><p class="flow-limit">${esc(t('coverageLimit'))}</p><details class="execution-details" data-detail-key="execution-details" open><summary>${esc(t('liveProcess'))}</summary><div class="live-work"><div><h3>Planner <span>${esc(role||'')}</span></h3><p id="planner-state">${esc(t(running?pending?.kind==='model'?'choosingAction':'decisionExecuting':['ready','paused'].includes(s.status)?'plannerIdle':s.status))}</p></div><div><h3>Worker</h3><p id="worker-state">${esc(workerText)}</p>${pending?.at?`<p class="field-hint">${esc(t('startedAt'))}: ${esc(date(pending.at))}</p>`:''}</div></div><div class="role-strip" role="group" aria-label="${esc(t('workerRoles'))}">${['ARCHIVIST','HYPOTHESIS','NEMESIS','REPORTER'].filter(r=>medical()||r!=='NEMESIS').map(r=>`<span class="role-state ${running&&r===role?'active':''}">${r}<small>${esc(t(running&&r===role?'roleActive':liveEvents.some(e=>e.action==='model_response'&&e.observation?.provider?.research_role===r)?'roleRecorded':'roleWaiting'))}</small></span>`).join('')}</div><p class="live-budget-hint">${s.usage.model_calls} / ${s.plan.budget.model_calls} ${esc(t('rounds'))}<br>${s.usage.searches} / ${s.plan.budget.searches} ${esc(t('searches'))} · ${s.usage.tokens.toLocaleString()} / ${s.plan.budget.tokens.toLocaleString()} ${esc(t('tokens'))}</p></details><a class="flow-history-link" href="${routeURL('activity')}">${esc(t('allActivity'))}</a></aside>`;
  }
  function renderProgress() {if(data){capture();render();}}
  function mergeEvents(events) {
    const known=new Set(liveEvents.map(e=>e.revision)),feed=$('#conversation-feed');let added=0;
    for(const e of events)if(!known.has(e.revision)){liveEvents.push(e);known.add(e.revision);if(!ignoredEvents.has(e.action))added++;}
    if(feed&&feed.scrollHeight-feed.scrollTop-feed.clientHeight>=60)visibleEvents+=added;
    liveEvents.sort((a,b)=>a.revision-b.revision);
  }
  async function pollActivity(id) {
    const cursor = eventRevision === null ? '' : '?after=' + eventRevision;
    const result = await api(`/api/investigations/${id}/activity${cursor}`);
    if (!viewing(id)) return;
    if (!result.chain_verified) throw Error(t('liveVerificationError'));
    mergeEvents(result.activity);
    // A commit between detail and activity must still deliver its detail over SSE.
    const through = Math.min(result.revision, data.investigation.revision);
    eventRevision = Math.max(eventRevision ?? 0, through);
  }
  function thread(id=activeID) {
    if(!threads.has(id)) {
      let saved={};try{saved=JSON.parse(localStorage.getItem('openquest.conversation.'+id)||'{}');}catch{}
      const messages=Array.isArray(saved.messages)?saved.messages.filter(m=>m&&typeof m.question==='string'&&typeof m.at==='string').map(m=>({...m,status:m.id?'loading':m.status==='pending'?'unknown':m.status||'unknown',snapshot:m.snapshot?{...m.snapshot,evidenceIDs:Array.isArray(m.snapshot.evidenceIDs)?m.snapshot.evidenceIDs:[],sourceIDs:Array.isArray(m.snapshot.sourceIDs)?m.snapshot.sourceIDs:[]}:null})):[];
      threads.set(id,{draft:typeof saved.draft==='string'?saved.draft:'',messages,pending:false,loaded:false});
    }
    return threads.get(id);
  }
  function saveThread(id=activeID) {
    const value=thread(id);
    try{localStorage.setItem('openquest.conversation.'+id,JSON.stringify({draft:value.draft,messages:value.messages.map(({record,...message})=>message)}));}catch{}
  }
  async function restoreAnswers(id) {
    const value=thread(id);if(value.loading)return;
    const pending=value.messages.filter(m=>m.id&&(!value.loaded||['loading','pending'].includes(m.status)));if(!pending.length)return;
    value.loaded=true;value.loading=true;
    await Promise.allSettled(pending.map(async m=>{
      try{m.record=await api('/api/helper/answers/'+encodeURIComponent(m.id));m.status=m.record.status;delete m.error;}
      catch(error){m.status='unknown';m.error=error.message;}
    }));
    value.loading=false;saveThread(id);if(viewing(id)&&data){capture();render();schedule();}
  }
  function evidenceSnapshot() {
    const s=current(),at=new Date().toISOString(),revision=data.investigation.revision,sourceIDs=[],evidenceIDs=[];
    const clip=(text,max)=>{const chars=Array.from(String(text||''));return chars.length>max?chars.slice(0,max).join('')+' [excerpt truncated]':chars.join('');};
    let text=`OpenQuest saved public research snapshot\nInvestigation: ${activeID}\nRevision: ${revision}\nSnapshot time: ${at}\nStatus: ${s.status}\nTopic: ${clip(s.brief.topic,240)}\nGoal: ${clip(s.brief.goal,600)}\nStop reason: ${clip(s.stop_reason,500)}\nWorkflow coverage thresholds met: ${data.coverage.criteria_met}\nSuccessful searches: ${data.coverage.successful_rounds}/${data.coverage.required_rounds}\nSaved sources: ${s.sources.length}; evidence: ${s.evidence.length}; ideas: ${s.ideas.length}; report sections: ${s.report?.sections?.length||0}\nSource facts, researcher/model interpretations and prior answers are distinct. Proposals are unperformed. Missing evidence remains unknown.\nRemaining gaps: ${clip(s.gaps.join('; '),600)}\n`;
    let truncated=false;
    const append=block=>{if(Array.from(text+block).length>11600){truncated=true;return false;}text+=block;return true;};
    const prior=thread().messages.filter(m=>m.record?.status==='completed').slice(-2);
    for(const m of prior)append(`\nPrior conversation (unverified model output, not evidence):\nQuestion: ${clip(m.question,180)}\nAnswer: ${clip(m.record.response?.answer,400)}\n`);
    const review=s.medical_review?.review;
    if(review)append(`\nSaved medical review (model/researcher interpretation; current: ${!!data.medical_review_check?.current}):\nSelected idea: ${review.selected_idea_id}\nSelection reason: ${clip(review.selection_reason,450)}\nNext validation, not performed: ${clip(review.next_validation,350)}\n`);
    const proposal=s.ideas.find(i=>i.selected&&i.proposal);
    if(proposal)append(`\nSelected proposal ${proposal.id} (unperformed):\n${proposalFields.map(k=>k+': '+clip(proposal.proposal[k],150)).join('\n')}\n`);
    if(s.report)for(const kind of kinds){const section=s.report.sections.find(v=>v.kind===kind);if(section)append(`\nSaved report excerpt (${kind}; ${kind==='source_facts'?'source claims, check original citations':'unverified interpretation or unperformed work'}):\n${clip(section.text,300)}\nCitations: ${clip(section.citations.join(', '),200)}\n`);}
    const evidenceStart=Array.from(text).length;
    for(const e of s.evidence) {
      const block=`\nEvidence ${e.id}, source ${e.source_id}, locator ${e.locator}\nInclusion: ${isExcluded(e.source_id)?'excluded':'included'}; retraction: ${data.source_checks?.[e.source_id]?.retracted?'recorded':'not established here'}\nSaved quote excerpt: ${clip(e.quote,550)}\nInterpretation (unverified): ${clip(e.claim,200)}\nRelation: ${e.relation}\nLimitations: ${clip(e.limitations,140)}\nUncertainty: ${clip(e.uncertainty,140)}\n`;
      if(Array.from(text+block).length-evidenceStart>4000){truncated=true;continue;}if(append(block))evidenceIDs.push(e.id);
    }
    const referenced=new Set(s.evidence.filter(e=>evidenceIDs.includes(e.id)).map(e=>e.source_id));
    const ordered=[...s.sources].sort((a,b)=>Number(referenced.has(b.record_id))-Number(referenced.has(a.record_id)));
    for(const r of ordered)if(append(`\nSource ${r.record_id}\nTitle: ${clip(r.title,180)}\nIndex: ${r.source_database}; year: ${r.year??'unknown'}; access: ${r.access_level}; ${isExcluded(r.record_id)?'excluded':'included'}\nAbstract excerpt: ${clip(r.abstract||'No abstract saved',350)}\n`))sourceIDs.push(r.record_id);
    for(const idea of s.ideas)append(`\nSpeculative idea ${idea.id}: ${clip(idea.title,140)}\nSaved public rationale (unverified): ${clip(idea.reasoning_bridge,220)}\n`);
    text+='\nBounded excerpts only; not the complete research record or a new search. Some long text may be truncated. Omitted sources: '+(s.sources.length-sourceIDs.length)+'. Omitted evidence entries: '+(s.evidence.length-evidenceIDs.length)+'.';
    return {text,at,revision,sourceIDs,evidenceIDs,truncated};
  }
  function eventDestination(event) {
    const action=event.action==='model_response'?event.observation?.tool:event.action;
    if(['search_branch','search_observation','open_source','open_observation','open_saved'].includes(action))return 'sources';
    if(['read_source','record_evidence','record_evidence_batch'].includes(action))return 'evidence';
    if(['save_idea','save_ideas','develop_idea'].includes(action))return 'ideas';
    if(action==='review_medical')return 'medicalReview';
    if(['write_report','write_report_section','read_report_section','finish'].includes(action))return 'report';
    if(action==='revise_plan'||action==='edit_brief')return 'plan';
    return 'activity';
  }
  function transcriptEventHTML(event) {
    const o=event.observation||{},planner=event.action==='model_response',failure=!!o.error||!!o.validation_error||o.search?.status==='unavailable'||['model_failure','action_rejected'].includes(event.action);
    const agent=o.provider?.agent||o.agent||(planner?'Planner':local('System','ระบบ'));
    return `<li class="transcript-item ${planner?'planner-message':'tool-message'} ${failure?'event-failed':''}" data-revision="${event.revision}"><span class="transcript-avatar" aria-hidden="true">${icon(planner?'chat':eventDestination(event)==='sources'?'search':'tool')}</span><article><header class="transcript-meta"><strong>${esc(event.actor==='user'?t('userAction'):agent)}</strong>${o.provider?.research_role?`<span class="role-label">${esc(o.provider.research_role)}</span>`:''}<time datetime="${esc(event.at)}">${esc(date(event.at))}</time></header><h3>${esc(actionLabel(planner?o.tool||event.action:event.action))}</h3>${eventText(event)?`<p>${esc(eventText(event))}</p>`:''}${planner&&o.validation_error?`<p class="message-failure">${esc(o.validation_error)}</p>`:''}<a class="transcript-record-link" href="${routeURL(eventDestination(event))}">${esc(t('inspectRecord'))}</a></article></li>`;
  }
  function answerHTML(message,index) {
    const record=message.record,response=record?.response||{},snapshot=message.snapshot;
    const snapshotHTML=snapshot?`<span>${esc(t('snapshot'))} · ${esc(t('revision'))} ${esc(snapshot.revision)} · ${esc(date(snapshot.at))}</span>`:'';
    return `<li class="conversation-turn" data-message-index="${index}"><article class="user-message"><header><strong>${esc(t('you'))}</strong><time datetime="${esc(message.at)}">${esc(date(message.at))}</time></header><p>${esc(message.question)}</p></article><article class="helper-message"><header class="transcript-meta"><span class="transcript-avatar" aria-hidden="true">${icon('chat')}</span><strong>OpenQuest</strong><span>${esc(t('evidenceReader'))}</span></header>${snapshotHTML?`<p class="snapshot-meta">${snapshotHTML}</p>`:''}<p class="answer-text ${['failed','unknown','rejected'].includes(message.status)?'message-failure':''}">${esc(response.answer||t('answer_'+message.status))}</p>${response.error||message.error?`<p class="message-failure">${esc(response.error||message.error)}</p>`:''}${snapshot?`<details data-detail-key="answer-context-${index}"><summary>${esc(t('answerContext'))} · ${snapshot.evidenceIDs?.length||0} ${esc(t('evidenceCount'))} · ${snapshot.sourceIDs?.length||0} ${esc(t('sourcesCount'))}</summary><p class="field-hint">${esc(t('snapshotLimit'))}</p><div class="citations">${citationLinks(snapshot.evidenceIDs||[])}${(snapshot.sourceIDs||[]).map(id=>`<a class="citation-link" href="${routeURL('sources')}" data-source-focus="${esc(id)}">${esc(id)}</a>`).join('')}</div></details>`:''}${message.id?`<a class="transcript-record-link" href="/helper.html#answer/${esc(message.id)}" target="_blank" rel="noopener">${esc(t('savedAnswer'))}</a>`:''}</article></li>`;
  }
  const directions=new Map();
  const local=(en,th)=>ui.language==='th'?th:en;
  const selectedPapers=new Map();
  const roomKeys=['conversation','main','planner','workers'];
  const inChat=()=>roomKeys.includes(activeTab);
  function overviewHTML(){
    const s=current(), papers=s.sources;
    if(!papers.length)return `<section class="map-empty"><h2>${local('Research connections','ความเชื่อมโยงของงานวิจัย')}</h2><p>${local('Papers will appear here as searches return.','เมื่อค้นพบเอกสาร ผังจะแสดงความเชื่อมโยงที่นี่')}</p><a href="${routeURL('plan')}">${esc(t('openPlan'))} →</a></section>`;
    const nodes=[],edges=[],byKey=new Map();
    const clip=(text,max)=>Array.from(text||'').slice(0,max).join('');
    const sections=s.report?.sections||[];
    let column=0;
    function group(items,type,describe){
      if(!items.length)return;
      const columns=Math.ceil(Math.sqrt(items.length/5));
      const rows=Math.ceil(items.length/columns);
      items.forEach((item,i)=>{
        const col=Math.floor(i/rows), count=Math.min(rows,items.length-col*rows);
        const node={type,index:nodes.length,x:(column+col)*260,y:(i%rows-(count-1)/2)*142,...describe(item,i)};
        nodes.push(node);byKey.set(node.key,node);
      });
      column+=columns;
    }
    function link(from,to,reason,similar=false){
      const a=byKey.get(from),b=byKey.get(to);
      if(a&&b)edges.push({a,b,reason,similar});
    }
    const paperKey=id=>'p:'+id, evidenceKey=id=>'e:'+id;
    group([s.brief],'plan',b=>({key:'topic',label:local('Research question','คำถามวิจัย'),title:b.topic,body:b.goal}));
    group(s.searches,'plan',(r,i)=>({key:'q:'+i,label:`${local('Search','ค้นหา')} ${i+1} · ${providerNames[r.provider]||r.provider}`,title:r.query,body:t(r.status)}));
    group(papers,'sources',(p,i)=>({key:paperKey(p.record_id),label:`#${String(i+1).padStart(2,'0')} · ${p.year||'—'}`,title:p.title,source:p.record_id,body:providerNames[p.source_database]||p.source_database}));
    group(s.evidence,'evidence',e=>({key:evidenceKey(e.id),label:`${e.id} · ${t(e.relation)}`,title:e.claim,quote:e.quote,evidence:e.id,body:e.limitations}));
    group(s.ideas,'ideas',i=>({key:'i:'+i.id,label:`${local('Idea','ไอเดีย')} ${i.id}`,title:i.title,body:i.reasoning_bridge}));
    const proposals=s.ideas.filter(i=>i.proposal);
    group(proposals,'ideas',i=>({key:'proposal:'+i.id,label:local('Proposal','ข้อเสนอ')+' · '+i.id,title:i.proposal.hypothesis,body:i.proposal.method}));
    for(const i of proposals)link('i:'+i.id,'proposal:'+i.id,local('Developed from','พัฒนาจาก'));
    group(sections,'report',(r,i)=>({key:'r:'+i,label:`${i+1} · ${t(r.kind)}`,title:clip(r.text,110),body:r.text}));
    s.searches.forEach((r,i)=>{
      link('topic','q:'+i,local('Search','ค้นหา'));
      const ids=new Set((r.records||[]).map(p=>p.record_id));
      for(const id of ids)link('q:'+i,paperKey(id),local('Search result','ผลการค้นหา'));
    });
    for(const e of s.evidence)link(paperKey(e.source_id),evidenceKey(e.id),t('quote'));
    for(const i of s.ideas)for(const id of i.evidence_ids)link(evidenceKey(id),'i:'+i.id,t('ideas'));
    sections.forEach((r,i)=>{for(const id of r.citations)link(evidenceKey(id),'r:'+i,t('report'));});
    const focus=byKey.get(selectedPapers.get(activeID))||byKey.get(paperKey(s.evidence[0]?.source_id))||byKey.get(paperKey(papers[0].record_id));
    if(focus.source){
      const stop=new Set('the and with from into that study using through effects effect students their between among about research'.split(' '));
      const terms=title=>new Set((title.toLowerCase().match(/[\p{L}\p{M}]{3,}/gu)||[]).filter(w=>!stop.has(w)));
      const words=terms(focus.title);
      for(const p of papers){
        if(p.record_id===focus.source)continue;
        const common=[...terms(p.title)].filter(w=>words.has(w));
        if(common.length)link(focus.key,paperKey(p.record_id),common.join(', '),true);
      }
    }
    const related=edges.filter(e=>e.a===focus||e.b===focus);
    const edge=({a,b,similar})=>{
      const dir=Math.sign(b.x-a.x), x=a.x+104*dir, y=b.x-104*dir;
      const mid=dir?(x+y)/2:a.x+155;
      return `<path class="${similar?'similar':''} ${a===focus||b===focus?'active':''}" d="M${x} ${a.y} C${mid} ${a.y} ${mid} ${b.y} ${y} ${b.y}"/>`;
    };
    const node=n=>`<foreignObject x="${n.x-105}" y="${n.y-52}" width="210" height="104"><button type="button" class="paper-node ${focus===n?'chosen':''}" data-kind="${n.type}" data-node="${n.index}" aria-pressed="${focus===n}" title="${esc(n.title)}"><small>${esc(n.label)}</small><span>${esc(n.title)}</span></button></foreignObject>`;
    const control=(action,text,label=text)=>`<button type="button" data-map="${action}" title="${label}" aria-label="${label}">${text}</button>`;
    const name=local('Research connections','ความเชื่อมโยงของงานวิจัย');
    mapNodes=nodes;
    return `<section class="paper-map"><header><h2>${name} · ${nodes.length}</h2><select id="paper-picker" aria-label="${local('Find a node','เลือกข้อมูล')}">${nodes.map(n=>`<option value="${n.index}" ${n===focus?'selected':''}>${esc(n.label)} · ${esc(clip(n.title,95))}</option>`).join('')}</select></header>
      <div class="map-body"><div class="map-plot"><div class="paper-space"><svg tabindex="0" aria-label="${name}"><g>${edges.map(edge).join('')}${nodes.map(node).join('')}</g></svg></div>
      <div class="map-controls">${control('out','−',local('Zoom out','ซูมออก'))}<output></output>${control('in','+',local('Zoom in','ซูมเข้า'))}${control('fit',local('Fit all','ดูทั้งหมด'))}${control('focus','◎',local('Focus selection','ไปที่รายการที่เลือก'))}${control('expand','⛶',local('Toggle full screen','สลับเต็มจอ'))}</div>
      <div class="map-key"><span>━ ${local('Saved links','ข้อมูลที่เชื่อมกัน')}</span><span>┄ ${local('Shared title terms','คำร่วมในชื่อเรื่อง')}</span><span>${local('Drag to pan · Scroll to zoom','ลากเพื่อเลื่อน · เลื่อนล้อหรือใช้สองนิ้วเพื่อซูม')}</span></div></div>
      <aside class="paper-detail" data-scroll-key="map-${esc(focus.key)}"><small>${esc(focus.label)}</small><h3>${esc(focus.title)}</h3>
      ${focus.source&&(isExcluded(focus.source)||data.source_checks?.[focus.source]?.retracted)?`<p>${esc(t('citationInvalid'))}</p>`:''}
      ${focus.quote?`<blockquote>${esc(focus.quote)}</blockquote>`:''}<p>${esc(focus.body)}</p>
      <a href="${routeURL(focus.type)}" ${focus.source?`data-source-focus="${esc(focus.source)}"`:focus.evidence?`data-evidence-focus="${esc(focus.evidence)}"`:''}>${esc(t('inspectRecord'))} ↗</a>
      <h4>${local('Connections','รายการที่เชื่อมโยง')} · ${related.length}</h4>
      ${focus.source?`<p>${local('Shared title words alone do not imply agreement.','คำร่วมในชื่อเรื่องไม่ได้ยืนยันว่าผลตรงกัน')}</p>`:''}
      ${related.map(({a,b,reason,similar})=>{const n=a===focus?b:a;return `<button type="button" data-node="${n.index}"><small>${similar?'┄':'━'} ${esc(n.label)} · ${esc(reason)}</small>${esc(n.title)}</button>`;}).join('')}</aside></div></section>`;
  }
  let mapNodes=[],mapObserver;
  const cameras=new Map();
  function mountMap(root){
    mapObserver?.disconnect();
    const map=root.querySelector('.paper-map');if(!map)return;
    const svg=map.querySelector('svg'),world=svg.querySelector('g'),picker=map.querySelector('select');
    const camera=cameras.get(activeID)||{fit:true,expanded:false};cameras.set(activeID,camera);
    map.classList.toggle('expanded',camera.expanded);
    const bounds=world.getBBox();
    function draw(){
      const w=svg.clientWidth,h=svg.clientHeight;if(!w||!h)return;
      if(camera.fit){
        camera.z=Math.min((w-28)/bounds.width,(h-82)/bounds.height,1.25);
        camera.x=bounds.x+bounds.width/2;camera.y=bounds.y+bounds.height/2+23/camera.z;
      }
      world.setAttribute('transform',`translate(${w/2} ${h/2}) scale(${camera.z}) translate(${-camera.x} ${-camera.y})`);
      map.querySelector('output').textContent=Number((camera.z*100).toPrecision(3))+'%';
    }
    function move(factor,from,to=from){
      const rect=svg.getBoundingClientRect(),cx=rect.left+rect.width/2,cy=rect.top+rect.height/2;
      from??={x:cx,y:cy};to??=from;
      const z=Math.min(32,Math.max(1e-12,camera.z*factor));
      camera.x+=(from.x-cx)/camera.z-(to.x-cx)/z;
      camera.y+=(from.y-cy)/camera.z-(to.y-cy)/z;
      camera.fit=false;camera.z=z;draw();
    }
    function select(index,center){
      const node=mapNodes[index];if(!node)return;
      if(center)Object.assign(camera,{fit:false,x:node.x,y:node.y,z:1});
      selectedPapers.set(activeID,node.key);render();
      if(center)root.querySelector('.paper-space')?.scrollIntoView({block:'nearest'});
    }
    picker.onchange=()=>select(picker.value,true);
    function command(action){
      if(action==='focus')return select(picker.value,true);
      if(action==='fit')camera.fit=true;
      if(action==='expand')camera.expanded=map.classList.toggle('expanded');
      if(action==='in'||action==='out')return move(action==='in'?1.4:1/1.4);
      draw();
    }
    const fingers=new Map();let dragged=false,origin;
    function gesture(){
      const [a,b]=fingers.values();
      return b?{x:(a.x+b.x)/2,y:(a.y+b.y)/2,d:Math.max(1,Math.hypot(a.x-b.x,a.y-b.y))}:{...a,d:1};
    }
    svg.onpointerdown=e=>{
      if(e.button!==0)return;
      if(!fingers.size){dragged=false;origin={x:e.clientX,y:e.clientY};}
      fingers.set(e.pointerId,{x:e.clientX,y:e.clientY});
      e.target.setPointerCapture(e.pointerId);
    };
    svg.onpointermove=e=>{
      if(!fingers.has(e.pointerId))return;
      if(!dragged&&fingers.size===1&&Math.hypot(e.clientX-origin.x,e.clientY-origin.y)<4)return;
      dragged=true;const prev=gesture();fingers.set(e.pointerId,{x:e.clientX,y:e.clientY});
      const next=gesture();move(next.d/prev.d,prev,next);
    };
    svg.onpointerup=svg.onpointercancel=svg.onlostpointercapture=e=>fingers.delete(e.pointerId);
    svg.addEventListener('wheel',e=>{e.preventDefault();move(Math.exp(-Math.sign(e.deltaY)*Math.min(.6,Math.abs(e.deltaY)*(e.deltaMode ? .08 : .003))),{x:e.clientX,y:e.clientY});},{passive:false});
    map.onclick=e=>{
      const action=e.target.closest('[data-map]')?.dataset.map;if(action)return command(action);
      const button=e.target.closest('[data-node]');if(!button)return;
      if(svg.contains(button)&&dragged&&e.detail)return;
      select(button.dataset.node,!svg.contains(button)||e.detail===2);
    };
    map.onkeydown=e=>{
      if(e.key==='Escape'&&camera.expanded)return command('expand');
      if(!svg.contains(e.target))return;
      const direction={ArrowLeft:[50,0],ArrowRight:[-50,0],ArrowUp:[0,50],ArrowDown:[0,-50]}[e.key];
      if(direction){e.preventDefault();move(1,{x:0,y:0},{x:direction[0],y:direction[1]});}
      const action={'+':'in','=':'in','-':'out','0':'fit'}[e.key];if(action){e.preventDefault();command(action);}
    };
    mapObserver=new ResizeObserver(draw);mapObserver.observe(svg);draw();
  }
  function conversationHTML(){
    const s=current(), value=thread(), team=s.team, main=activeTab==='main';
    const waiting=value.pending||value.messages.some(m=>['loading','pending'].includes(m.status));
    const labels={conversation:local('Ask AI','ถาม AI'),main:'Main Agent',planner:'Planner',workers:local('Workers','งานย่อย')};
    const hints={conversation:local('Ask about saved evidence','ถามจากหลักฐานที่บันทึกไว้'),main:local('Direct the research','สั่งงานวิจัย'),planner:local('Decisions and progress','การตัดสินใจและความคืบหน้า'),workers:local('Search and reading tasks','งานค้นและอ่านเอกสาร')};
    const rooms=roomKeys.map(key=>`<a href="${routeURL(key)}" ${key===activeTab?'aria-current="page"':''}>${icon(key==='planner'?'plan':key==='workers'?'search':'chat')}<span>${labels[key]}<small>${hints[key]}</small></span></a>`).join('');
    let content='',composer='';
    if(activeTab==='conversation'){
      content=value.messages.map(answerHTML).join('')||`<li class="chat-welcome"><h2>${esc(t('askEvidence'))}</h2><p>${esc(s.brief.topic)}</p>${['suggestProgress','suggestGaps','suggestConflict'].map(k=>`<button type="button" data-action="suggest-question" data-key="${k}">${esc(t(k))} ↗</button>`).join('')}</li>`;
      composer=`<form id="conversation-form" class="research-composer"><textarea id="conversation-question" aria-label="${esc(t('askEvidence'))}" name="question" rows="2" minlength="3" maxlength="2000" required placeholder="${esc(t('conversationPlaceholder'))}">${esc(value.draft)}</textarea><button class="button primary" type="submit" ${waiting||!system.llm_configured?'disabled':''}>${esc(t(waiting?'answer_pending':'sendQuestion'))}</button></form><small>${esc(!system.llm_configured?t('noModel'):t('questionProvider'))}</small>`;
    }else if(activeTab==='workers'){
      content=(team?.jobs||[]).map(j=>{
        const b=j.branch, e=s.evidence.find(item=>item.id===j.id);
        return `<li><details class="agent-job" data-detail-key="job-${esc(j.id)}" data-state="${esc(j.status)}"><summary><strong>${esc(b?providerNames[b.provider]:`Reader ${j.id}`)}</strong> · ${esc(t(j.status))}</summary><small>${esc(date(j.at))}</small><p>${esc(b?.query||j.focus)}</p><p>${esc(j.error||(b?`${j.count??'…'} ${t('sourcesCount')}`:e?.quote||j.sources.join(' · ')))}</p><a href="${routeURL(b?'sources':'evidence')}">${esc(t('inspectRecord'))} ↗</a></details></li>`;
      }).join('');
    }else{
      const events=[];
      let lastDecision=null;
      for(const e of liveEvents){
        const agent=e.observation?.provider?.agent;
        if(e.action==='model_response'){
          lastDecision=(main?agent==='Main':!agent||agent==='Planner')?e:null;
          if(lastDecision)events.push(e);
        }else if(e.action==='action_rejected'&&lastDecision){
          const observation={...lastDecision.observation,summary:local('Rejected · No changes saved','ระบบปฏิเสธ · ยังไม่ได้บันทึก'),validation_error:e.observation?.error};
          events[events.indexOf(lastDecision)]={...lastDecision,observation};
          lastDecision=null;
        }else if(!ignoredEvents.has(e.action)){
          lastDecision=null;
          if(main?e.action==='main_command':['execution_end','stop_boundary'].includes(e.action))events.push(e);
        }
      }
      content=events.slice(-visibleEvents).map(transcriptEventHTML).join('');
      if(events.length>visibleEvents)content=`<li class="earlier-events">${button('earlier-events','earlierActivity')}</li>`+content;
      if(s.pending_operation?.agent===(main?'Main':'Planner'))content+=`<li class="pending-action"><span class="working-dot"></span>${esc(t('choosingAction'))}</li>`;
      if(main){
        const enabled=['running','paused','ready'].includes(s.status)&&!s.stop_requested&&(s.status!=='running'||team);
        const hint=enabled?(s.status==='running'?local('Main takes the next turn. Planner resumes automatically.','Main รับคำสั่งรอบถัดไป จากนั้น Planner ทำงานต่อเอง'):local('Queued until you start research.','คำสั่งจะรอจนเริ่มวิจัย')):local('Research is inactive. Open Overview for controls.','งานไม่ได้กำลังรัน ดูปุ่มควบคุมที่ภาพรวม');
        composer=`<form id="main-command" class="research-composer"><textarea id="main-message" rows="2" required minlength="3" maxlength="1200" aria-label="${hints.main}" placeholder="${hints.main}" ${enabled?'':'disabled'}>${esc(directions.get(activeID)||'')}</textarea><button class="button primary" type="submit" ${enabled?'':'disabled'}>${local('Send','ส่ง')}</button></form><small>${hint} · <a href="${routeURL('overview')}">${t('overview')} ↗</a></small>`;
      }
    }
    return `<section class="chat-shell"><nav aria-label="${t('conversation')}">${rooms}</nav><div class="chat-room"><ol tabindex="0" aria-label="${labels[activeTab]}" id="conversation-feed" class="conversation-feed" data-scroll-key="room-${activeTab}">${content||`<li class="chat-welcome"><h2>${hints[activeTab]}</h2><p>${local('No messages yet','ยังไม่มีข้อความ')}</p></li>`}</ol>${composer}</div></section>`;
  }
  async function askQuestion(form) {
    const id=activeID,value=thread(id);if(value.pending||value.messages.some(m=>['loading','pending'].includes(m.status))||!system.llm_configured)return;
    const question=form.elements.question.value.trim();if(Array.from(question).length<3)return;
    capture();const snapshot=evidenceSnapshot(),{text,...meta}=snapshot;
    const message={question,at:new Date().toISOString(),snapshot:meta,status:'pending'};
    value.messages.push(message);value.pending=true;value.draft='';saveThread(id);form.elements.question.value='';followConversation=true;render();
    try {
      message.record=await api('/api/helper/answers',{question,source_text:text,version:'v2',language:ui.language});
      message.id=message.record.id;message.status=message.record.status;
    } catch(error) {message.status=error.httpStatus>=400&&error.httpStatus<500?'rejected':'unknown';message.error=error.message;}
    finally {value.pending=false;saveThread(id);if(viewing(id)&&data){capture();render();schedule();$('#announcement').textContent=t('answer_'+message.status);}}
  }
  function connectEvents() {
    if(!data||!activeID||!location.hash.startsWith('#research/')||typeof EventSource!=='function')return;
    if(eventStream&&streamID===activeID)return;
    disconnectEvents();const id=activeID;streamID=id;
    const stream=new EventSource(`/api/investigations/${id}/events${eventRevision===null?'':'?after='+eventRevision}`);eventStream=stream;
    stream.onopen=()=>{if(eventStream!==stream||activeID!==id)return;liveConnection='connected';renderProgress();schedule();};
    stream.addEventListener('progress',event=>{
      if(activeID!==id||eventStream!==stream)return;
      try {
        const packet=JSON.parse(event.data),revision=packet.detail.investigation.revision;
        if(!packet.chain_verified||packet.detail.investigation.id!==id)throw Error(t('liveVerificationError'));
        capture();mergeEvents(packet.activity);
        eventRevision=Math.max(eventRevision??0,revision);liveConnection='connected';
        if(revision>=data.investigation.revision)data=packet.detail;
        render();schedule();
        const recent=packet.activity.filter(e=>['model_response','search_observation','model_failure','execution_end'].includes(e.action)).at(-1);
        if(recent)$('#announcement').textContent=eventText(recent);
      } catch(error) {liveConnection='connecting';note(error.message,true);disconnectEvents();renderProgress();schedule();}
    });
    stream.addEventListener('activity_error',()=>{liveConnection='connecting';disconnectEvents();note(t('liveVerificationError'),true);renderProgress();schedule();});
    stream.onerror=()=>{if(eventStream!==stream)return;liveConnection='connecting';renderProgress();schedule();};
  }
  function field(name, label, value = '', opts = {}) {
    const id = opts.id || `field-${name}`;
    const attrs = `id="${esc(id)}" name="${esc(name)}" ${opts.required===false?'':'required'} ${opts.max?`maxlength="${opts.max}"`:''}`;
    const control = opts.input ? `<input ${attrs} type="${opts.number?'number':'text'}" value="${esc(value)}" ${opts.min!==undefined?`min="${opts.min}"`:''} ${opts.bound?`max="${opts.bound}"`:''}>` : `<textarea ${attrs} rows="${opts.rows||3}">${esc(value)}</textarea>`;
    return `<div class="${opts.full?'full-field':''}"><label for="${esc(id)}">${esc(t(label))}</label>${control}</div>`;
  }
  function selectField(name,label,value,options) {return `<div><label for="field-${esc(name)}">${esc(t(label))}</label><select id="field-${esc(name)}" name="${esc(name)}">${options.map(([id,label])=>`<option value="${esc(id)}" ${value===id?'selected':''}>${esc(label)}</option>`).join('')}</select></div>`;}
  function empty(title,hint) {return `<div class="empty-state"><h3>${esc(t(title))}</h3>${hint?`<p>${esc(t(hint))}</p>`:''}</div>`;}
  function citationLinks(evidenceIDs) {return evidenceIDs.map(id=>`<a class="citation-link" href="${routeURL('evidence')}" data-evidence-focus="${esc(id)}">${esc(id)}</a>`).join('');}
  function coverageHTML() {
    const c=data.coverage,s=current(),u=s.usage,b=s.plan.budget;
    return `<section class="coverage-block"><h3>${esc(t('coverage'))}</h3><p>${esc(t(c.criteria_met?'criteriaMet':'criteriaUnmet'))}</p><ul><li>${esc(t('minSources'))}: ${c.included_sources} / ${c.required_sources}</li><li>${esc(t('minRounds'))}: ${c.successful_rounds} / ${c.required_rounds} · ${c.searched_branches} ${esc(t('branches'))}</li></ul><p>${esc(t('coverageLimit'))}</p><details class="advanced-only"><summary>${esc(t('usage'))}</summary><dl class="usage-list">${['searches','opens','model_calls','actions','tokens','seconds'].map(k=>`<div><dt>${esc(t(k))}</dt><dd>${u[k==='seconds'?'elapsed_seconds':k]} / ${b[k]}</dd></div>`).join('')}</dl><p>${esc(t('unknownUsage'))}: ${u.unknown_usage}</p><p class="field-hint">${esc(t('costUnknown'))}</p></details></section>`;
  }
  function planHTML() {
    const s=current(),p=planDraft||s.plan,b=briefDraft||s.brief;
    return `<h2>${esc(t('plan'))}</h2><p>${esc(t(s.searches.length?'branchesHint':'noSearchYet'))}</p><form id="plan-form" class="sheet"><fieldset ${stopped()?'':'disabled'}><div id="plan-branches">${p.branches.map((branch,i)=>`<section class="plan-branch" data-branch-index="${i}"><h3>${esc(branch.id)}</h3><div class="branch-row">${field('query-'+i,'query',branch.query,{rows:2,max:240})}${selectField('provider-'+i,'provider',branch.provider,Object.entries(providerNames))}</div>${field('purpose-'+i,'purpose',branch.purpose,{rows:2,max:600})}<div class="branch-actions"><p>${esc(providerNames[branch.provider])} · ${esc(branch.id)}</p>${button('search','runBranch',`data-id="${esc(branch.id)}"`)}${p.branches.length>2?button('remove-branch','remove',`data-index="${i}"`):''}</div></section>`).join('')}</div>${p.branches.length<8?button('add-branch','addBranch'):''}<div class="plan-rules">${field('inclusion','inclusion',p.inclusion,{max:2000})}${field('exclusion','exclusion',p.exclusion,{max:2000})}${field('questions','coverageQuestions',p.questions.join('\n'),{full:true})}${field('min_sources','minSources',p.min_sources,{input:true,number:true,min:1,bound:40})}${field('min_rounds','minRounds',p.min_rounds,{input:true,number:true,min:2,bound:8})}</div><details class="plan-budget"><summary>${esc(t('budget'))}</summary><div class="budget-fields">${Object.entries(p.budget).map(([k,v])=>field(k,k,v,{input:true,number:true,min:{searches:2,opens:0,model_calls:1,actions:8,tokens:1000,seconds:30}[k],bound:budgetBounds[k]})).join('')}</div><p class="field-hint">${esc(t('costUnknown'))}</p></details><div class="inline-actions"><button class="button primary" type="submit">${esc(t('save'))}</button><p id="plan-save-state">${esc(t(planDirty?'dirtyPlan':'reviewBeforeStart'))}</p></div></fieldset></form>${coverageHTML()}<form id="gaps-form"><fieldset ${stopped()?'':'disabled'}>${field('gaps','gaps',(gapDraft||s.gaps).join('\n'),{rows:3})}<div class="inline-actions"><button type="submit" class="button secondary">${esc(t('saveGaps'))}</button></div></fieldset></form><details class="brief-options"><summary>${esc(t('editBrief'))}</summary><form id="edit-brief-form"><fieldset ${stopped()?'':'disabled'}>${field('topic','topic',b.topic,{max:240})}${field('goal','goal',b.goal,{max:1200})}${field('audience','audience',b.audience,{input:true,max:1200})}${field('constraints','constraints',b.constraints,{required:false,max:1200})}${field('deliverables','deliverables',b.deliverables,{max:1200})}<div class="inline-actions"><button class="button secondary" type="submit">${esc(t('saveBrief'))}</button></div></fieldset></form></details>${queryHTML()}`;
  }
  function queryHTML() {return `<section class="query-history"><h3>${esc(t('queryHistory'))}</h3>${current().searches.map(q=>`<article class="query-attempt"><div class="entry-heading"><h3>${esc(providerNames[q.provider])} · ${esc(q.branch_id)} · ${esc(date(q.searched_at))}</h3>${tag(q.status)}</div><code>${esc(q.query)}</code>${q.status==='unavailable'?`<p class="search-failure">${esc(searchFailure(q.error_code))}</p><p>${esc(t('searchUnavailableHint'))}</p>`:`<p>${esc(t('responseCount'))}: ${q.records.length} · ${esc(t('totalAvailable'))}: ${esc(q.total_available??t('unknown'))}${q.capped?' · '+esc(t('capped')):''}</p>`}<details class="advanced-only"><summary>${esc(t('details'))}</summary><pre>${esc(JSON.stringify({error_code:q.error_code,parameters:q.parameters,request_log:q.request_log,call_counts:q.call_counts,excluded_records:q.excluded_records,inventory_links:q.inventory_links,limitations:q.limitations},null,2))}</pre></details></article>`).join('')||`<p class="field-hint">${esc(t('noSearchYet'))}</p>`}</section>`;}
  function isExcluded(id) {return data.source_checks?.[id]?.excluded||false;}
  function sourceHTML(r) {
    const s=current(),excluded=isExcluded(r.record_id),d=s.documents.find(d=>d.record_id===r.record_id),access=d?.access_level||r.access_level;
    return `<article class="research-source ${excluded?'excluded':''}" id="source-${esc(r.record_id)}"><div class="entry-heading"><h3>${external(r.source_record_url,r.title)}</h3>${tag(excluded?'excluded':access)}</div><p class="source-meta">${esc(providerNames[r.source_database])} · ${esc(r.year??t('unknown'))} · ${esc(r.evidence_type)} · ${esc(r.integrity_status)}</p><p class="source-meta">${esc((r.authors||[]).slice(0,5).join(', '))}</p><p class="source-meta">${esc(r.doi||r.arxiv_id||r.nct_id||r.pmid||r.record_id)}</p><details class="source-details" data-detail-key="source-${esc(r.record_id)}"><summary>${esc(t('sourceText'))}</summary><p>${esc(r.abstract||t('noAbstract'))}</p><dl class="definition-list"><dt>${esc(t('sourceId'))}</dt><dd>${esc(r.record_id)}</dd><dt>${esc(t('retrieved'))}</dt><dd>${esc(date(r.retrieved_at))} · ${esc(r.origin)}</dd><dt>${esc(t('license'))}</dt><dd>${esc(typeof(d?.license||r.license)==='string'?(d?.license||r.license):JSON.stringify(d?.license||r.license||t('unknown')))}</dd></dl>${d?`<p>${esc(d.full_text_status)} · ${esc(d.limitations?.join(' ')||'')}</p>`:''}${d?.passages?.length?`<details data-detail-key="paragraphs-${esc(r.record_id)}"><summary>${esc(t('locators'))} (${d.passages.length})</summary>${d.passages.map(p=>`<div class="source-paragraph"><code>${esc(p.locator)}</code><p>${esc(p.text)}</p></div>`).join('')}</details>`:''}<p class="field-hint">${esc(t('fullTextHint'))}</p><div class="inline-actions">${button('open-source','openSource',`data-id="${esc(r.record_id)}" ${!stopped()||excluded?'disabled':''}`)}${button('use-evidence','useEvidence',`data-id="${esc(r.record_id)}" ${!stopped()||excluded?'disabled':''}`)}</div><details><summary>${esc(t(excluded?'restoreSource':'excludeSource'))}</summary><p class="field-hint">${esc(t('restoreHint'))}</p><form class="source-exclusion-form" data-source="${esc(r.record_id)}"><fieldset ${stopped()?'':'disabled'}><label for="reason-${esc(r.record_id)}">${esc(t('exclusionReason'))}</label><textarea id="reason-${esc(r.record_id)}" name="reason" required minlength="5" maxlength="1000" rows="2"></textarea><button type="submit" class="button secondary">${esc(t(excluded?'restoreSource':'excludeSource'))}</button></fieldset></form></details><details class="advanced-only"><summary>${esc(t('details'))}</summary><pre>${esc(JSON.stringify(r,null,2))}</pre></details></details></article>`;
  }
  function sourcesHTML() {
    const s=current(),sources=s.sources.filter(r=>filter==='all'||isExcluded(r.record_id)===(filter==='excluded'));
    return `<h2>${esc(t('sources'))}</h2><p class="field-hint">${esc(t('originalHint'))}</p><div class="source-tools"><p>${s.sources.length} ${esc(t('sourcesCount'))}</p><div><label for="source-filter" class="sr-only">${esc(t('sourceFilter'))}</label><select id="source-filter">${['all','included','excluded'].map(k=>`<option value="${k}" ${filter===k?'selected':''}>${esc(t(k))}</option>`).join('')}</select></div></div>${sources.map(sourceHTML).join('')||empty(s.sources.length?'noResults':'noSources',s.sources.length?null:'noSourcesHint')}${s.exclusions.length?`<details><summary>${esc(t('exclusions'))}</summary>${s.exclusions.map(e=>`<p class="research-note">${esc(e.source_id)} · ${esc(t(e.excluded?'excluded':'included'))}<br>${esc(e.reason)}</p>`).join('')}</details>`:''}`;
  }
  function evidenceHTML() {
    const s=current(),d=evidenceDraft;
    return `<h2>${esc(t('evidence'))}</h2><p>${esc(t('evidenceHint'))}</p>${button('new-evidence','addEvidence',!stopped()||!s.sources.length?'disabled':'')}<div>${s.evidence.map(e=>`<article class="evidence-entry" id="evidence-${esc(e.id)}"><div class="entry-heading"><h3>${esc(e.id)} · ${esc(t(e.relation))}</h3>${button('edit-evidence','edit',`data-id="${esc(e.id)}" ${stopped()?'':'disabled'}`)}</div><p class="entry-meta"><a href="${routeURL('sources')}" data-source-focus="${esc(e.source_id)}">${esc(s.sources.find(r=>r.record_id===e.source_id)?.title||e.source_id)}</a> · ${esc(e.locator)}</p><blockquote class="source-quote">${esc(e.quote)}</blockquote><p>${esc(e.claim)}</p><p><strong>${esc(t('limitations'))}:</strong> ${esc(e.limitations)}</p><p><strong>${esc(t('uncertainty'))}:</strong> ${esc(e.uncertainty)}</p><p class="field-hint">${esc(t(isExcluded(e.source_id)?'citationInvalid':'quoteCheck'))}</p></article>`).join('')||empty('noEvidence','evidenceHint')}</div>${d?`<section class="artifact-editor" id="evidence-editor"><div class="editor-heading"><h3>${esc(t('addEvidence'))}</h3>${button('close-evidence','closeEditor')}</div><form id="evidence-form"><fieldset ${stopped()?'':'disabled'}><div class="form-two">${field('id','evidenceId',d.id,{input:true,max:40})}${selectField('source_id','sourceId',d.source_id,s.sources.map(r=>[r.record_id,r.title]))}</div>${field('locator','locator',d.locator,{input:true})}${field('quote','quote',d.quote,{max:2000})}${field('claim','claim',d.claim,{max:2000})}${selectField('relation','relation',d.relation,['support','conflict','indirect','limitation'].map(k=>[k,t(k)]))}<div class="form-two">${field('limitations','limitations',d.limitations,{max:1200})}${field('uncertainty','uncertainty',d.uncertainty,{max:1200})}</div><div class="inline-actions"><button class="button primary" type="submit">${esc(t('saveEvidence'))}</button></div></fieldset></form></section>`:''}`;
  }
  function ideasHTML() {
    const s=current(),d=ideaDraft,p=proposalDraft;
    return `<h2>${esc(t('ideas'))}</h2><p>${esc(t('ideasHint'))}</p>${button('new-idea','addIdea',!stopped()||!s.evidence.length?'disabled':'')}${s.ideas.map(i=>`<article class="idea-entry"><div class="entry-heading"><h3>${esc(i.title)}</h3>${button('edit-idea','edit',`data-id="${esc(i.id)}" ${stopped()?'':'disabled'}`)}</div><p class="field-hint">${esc(i.id)} · ${esc(t('speculative'))}</p>${i.selected?tag('selected'):''}<div class="citations">${citationLinks(i.evidence_ids)}</div><dl>${['reasoning_bridge','assumptions','novelty','feasibility','risks','falsifiers'].map(k=>`<dt>${esc(t(k))}</dt><dd>${Array.isArray(i[k])?`<ul>${i[k].map(v=>`<li>${esc(v)}</li>`).join('')}</ul>`:esc(i[k])}</dd>`).join('')}</dl>${i.proposal?`<details data-detail-key="proposal-${esc(i.id)}" open><summary>${esc(t('proposal'))}</summary><p class="field-hint">${esc(t('notExecuted'))}</p><dl>${proposalFields.map(k=>`<dt>${esc(t(k))}</dt><dd>${esc(i.proposal[k])}</dd>`).join('')}</dl></details>`:''}<div class="inline-actions">${button('develop-idea','develop',`data-id="${esc(i.id)}" ${stopped()?'':'disabled'}`)}</div></article>`).join('')||empty('noIdeas','ideasHint')}${d?`<section class="artifact-editor" id="idea-editor"><div class="editor-heading"><h3>${esc(t('addIdea'))}</h3>${button('close-idea','closeEditor')}</div><form id="idea-form"><fieldset ${stopped()?'':'disabled'}><div class="form-two">${field('id','ideaId',d.id,{input:true,max:40})}${field('title','title',d.title,{input:true,max:300})}</div>${field('evidence_ids','evidenceIds',d.evidence_ids.join(', '),{input:true})}${field('reasoning_bridge','reasoning_bridge',d.reasoning_bridge,{max:3000})}${field('novelty','novelty',d.novelty,{max:1500})}<p class="field-hint">${esc(t('onePerLine'))}</p><div class="form-two">${['assumptions','feasibility','risks','falsifiers'].map(k=>field(k,k,d[k].join('\n'))).join('')}</div><div class="inline-actions"><button type="submit" class="button primary">${esc(t('saveIdea'))}</button></div></fieldset></form></section>`:''}${p?`<section class="artifact-editor" id="proposal-editor"><div class="editor-heading"><h3>${esc(t('proposal'))}</h3>${button('close-proposal','closeEditor')}</div><p class="field-hint">${esc(t('notExecuted'))}</p><form id="proposal-form"><fieldset ${stopped()?'':'disabled'}>${proposalFields.map(k=>field(k,k,p.proposal[k],{max:8000,rows:6})).join('')}<div class="inline-actions"><button class="button primary" type="submit">${esc(t('saveProposal'))}</button></div></fieldset></form></section>`:''}`;
  }
  function definitions(value, fields) {return `<dl class="review-definitions">${fields.map(k=>`<dt>${esc(t(k))}</dt><dd>${esc(value[k])}</dd>`).join('')}</dl>`;}
  function reviewHTML() {
    const s=current(),r=s.medical_review?.review,d=reviewDraft;
    const ready=s.ideas.length>=2&&s.evidence.length>=3;
    return `<h2>${esc(t('medicalReview'))}</h2><p>${esc(t('reviewIntro'))}</p><p class="research-note">${esc(t('reviewLimit'))}</p>${r?`<p class="review-status" role="status">${esc(t(data.medical_review_check?.current?'reviewCurrent':'reviewStale'))}</p><section class="review-selection"><h3>${esc(r.research_question)}</h3><p><strong>${esc(t('selected_idea_id'))}: ${esc(s.ideas.find(i=>i.id===r.selected_idea_id)?.title||r.selected_idea_id)}</strong></p><p>${esc(r.selection_reason)}</p></section><h3>${esc(t('appraisals'))}</h3>${r.appraisals.map(a=>`<article class="appraisal-entry"><h4>${esc(a.evidence_id)} · ${esc(t(a.study_type))}</h4><div class="citations">${citationLinks([a.evidence_id])}</div>${definitions(a,appraisalFields)}</article>`).join('')}<h3>${esc(t('alternatives'))}</h3>${r.comparisons.map(c=>`<article class="comparison-entry"><h4>${esc(s.ideas.find(i=>i.id===c.idea_id)?.title||c.idea_id)}</h4>${c.idea_id===r.selected_idea_id?tag('selected'):''}<div class="citations">${citationLinks(c.evidence_ids)}</div>${definitions(c,comparisonFields)}</article>`).join('')}<h3>${esc(t('critical_challenges'))}</h3>${r.critical_challenges.map(c=>`<article class="challenge-entry"><p>${esc(c.concern)}</p><div class="citations">${citationLinks(c.evidence_ids)}</div>${definitions(c,['required_check'])}</article>`).join('')}<section class="review-selection"><h3>${esc(t('next_validation'))}</h3><p>${esc(r.next_validation)}</p></section>`:empty('noReview','reviewNeeds')}<div class="inline-actions">${button('edit-review','editReview',stopped()&&ready?'':'disabled')}</div>${d?`<section class="artifact-editor" id="review-editor"><div class="editor-heading"><h3>${esc(t('editReview'))}</h3>${button('close-review','closeEditor')}</div><form id="review-form"><fieldset ${stopped()?'':'disabled'}>${field('research_question','research_question',d.research_question,{max:3000})}<h3>${esc(t('appraisals'))}</h3>${d.appraisals.map((a,i)=>`<section class="review-editor-group"><h4>${esc(a.evidence_id)}</h4>${selectField('appraisal-'+i+'-study_type','study_type',a.study_type,studyTypes.map(k=>[k,t(k)]))}${appraisalFields.map(k=>field('appraisal-'+i+'-'+k,k,a[k],{max:2000})).join('')}</section>`).join('')}<h3>${esc(t('alternatives'))}</h3>${d.comparisons.map((c,i)=>`<section class="review-editor-group"><h4>${esc(s.ideas.find(idea=>idea.id===c.idea_id)?.title||c.idea_id)}</h4>${field('comparison-'+i+'-evidence_ids','evidenceIds',c.evidence_ids.join(', '),{input:true})}${comparisonFields.map(k=>field('comparison-'+i+'-'+k,k,c[k],{max:2000})).join('')}</section>`).join('')}${selectField('selected_idea_id','selected_idea_id',d.selected_idea_id,s.ideas.map(i=>[i.id,i.title]))}${field('selection_reason','selection_reason',d.selection_reason,{max:3000})}<h3>${esc(t('critical_challenges'))}</h3>${d.critical_challenges.map((c,i)=>`<section class="review-editor-group">${field('challenge-'+i+'-concern','concern',c.concern,{max:2000})}${field('challenge-'+i+'-evidence_ids','evidenceIds',c.evidence_ids.join(', '),{input:true})}${field('challenge-'+i+'-required_check','required_check',c.required_check,{max:2000})}${d.critical_challenges.length>2?button('remove-challenge','remove',`data-index="${i}"`):''}</section>`).join('')}${d.critical_challenges.length<8?button('add-challenge','addChallenge'):''}${field('next_validation','next_validation',d.next_validation,{max:3000})}<div class="inline-actions"><button class="button primary" type="submit">${esc(t('saveReview'))}</button></div></fieldset></form></section>`:''}`;
  }
  function reportHTML() {
    const s=current(),r=s.report,d=reportDraft,a=data.citation_audit;
    const preview=r?`<article class="report-preview"><h2>${esc(r.title)}</h2>${r.sections.map(section=>`<section class="report-section"><h3>${esc(t(section.kind))}</h3><p>${esc(section.text)}</p><div class="citations">${citationLinks(section.citations)}</div></section>`).join('')}</article>`:empty('noReport','reportHint');
    const editor=d?`<section class="artifact-editor" id="report-editor"><div class="editor-heading"><h3>${esc(t('reportDraft'))}</h3>${button('close-report','closeEditor')}</div><form id="report-form"><fieldset ${stopped()?'':'disabled'}>${field('title','reportTitle',d.title,{input:true,max:300})}${d.sections.map((section,i)=>`<div class="report-editor-section" data-section-index="${i}">${selectField('kind-'+i,'section',section.kind,kinds.map(k=>[k,t(k)]))}${field('text-'+i,section.kind,section.text,{max:12000,rows:10})}${field('citations-'+i,'evidenceIds',section.citations.join(', '),{input:true,required:section.kind!=='limitations'})}${d.sections.length>1?button('remove-section','remove',`data-index="${i}"`):''}</div>`).join('')}<div class="inline-actions">${d.sections.length<100?button('add-section','addSection'):''}<button class="button primary" type="submit">${esc(t('saveReport'))}</button></div></fieldset></form></section>`:'';
    return `<h2>${esc(t('report'))}</h2><p>${esc(t('reportHint'))}</p><div class="research-note"><p>${esc(t(a.valid&&r?'citationValid':'draftNotice'))}</p><p>${esc(t('citationMeaningHint'))}</p>${a.issues.map(i=>`<p>${esc(i)}</p>`).join('')}</div>${preview}<div class="inline-actions">${button('edit-report','edit',stopped()?'':'disabled')}${r&&a.valid?`<a class="button secondary" href="/api/investigations/${activeID}/report" download>${esc(t('downloadReport'))}</a>`:''}</div>${editor}<section class="coverage-block"><h3>${esc(t('finish'))}</h3><p>${esc(t('finishHint'))}</p><form id="finish-form"><fieldset ${stopped()?'':'disabled'}>${field('reason','finishReason','',{rows:2,max:1500})}<div class="inline-actions"><button class="button secondary" type="submit">${esc(t('finish'))}</button></div></fieldset></form></section>`;
  }
  function activityHTML() {return `<h2>${esc(t('activity'))}</h2><p>${esc(t('historyHint'))}</p><ol class="activity-timeline">${liveEvents.filter(e=>!['resource_checkpoint','action_checkpoint'].includes(e.action)).slice().reverse().map(eventHTML).join('')}</ol>${button('history','showHistory')}${actionHistory?`<p class="research-note">${esc(t('chainVerified'))}</p>${actionHistory.map(h=>`<article class="action-entry"><div class="action-header"><h3>${h.revision} · ${esc(h.action)}</h3><time>${esc(date(h.at))}</time></div><p>${esc(t('actor'))}: ${esc(h.actor)}</p>${h.observation?.decision?.summary?`<div class="action-summary">${esc(h.observation.decision.summary)}</div>`:''}<details><summary>${esc(t('details'))}</summary><pre>${esc(JSON.stringify({arguments:h.arguments,observation:h.observation,hash:h.hash,previous_hash:h.previous_hash},null,2))}</pre></details></article>`).join('')}`:''}`;}
  const draftBases = new Map();
  const draftSources = {
    revise_plan: s => s.plan,
    edit_brief: s => s.brief,
    set_gaps: s => s.gaps,
    record_evidence: s => s.evidence,
    save_idea: s => s.ideas,
    develop_idea: s => s.ideas.find(i => i.id === proposalDraft?.idea_id),
    review_medical: s => [s.medical_review, s.evidence, s.ideas, s.brief, s.plan, s.exclusions],
    write_report: s => s.report
  };
  function rememberBase(tool) {
    draftBases.set(tool, {
      revision: data.investigation.revision,
      content: draftSources[tool](current())
    });
  }
  function capture() {
    const composer=$('#conversation-question');if(composer&&activeID){thread().draft=composer.value;saveThread();}
    if(!data||!stopped()||$('#research-workspace fieldset:disabled'))return;
    const form=$('#plan-form');
    if(form&&planDirty){const values=new FormData(form),p=clone(planDraft||current().plan);p.branches.forEach((b,i)=>{for(const k of ['query','provider','purpose'])b[k]=values.get(k+'-'+i)??b[k];});for(const k of ['inclusion','exclusion'])p[k]=values.get(k)??p[k];p.questions=lines(values.get('questions')??p.questions.join('\n'));for(const k of ['min_sources','min_rounds'])p[k]=Number(values.get(k)??p[k]);for(const k of Object.keys(p.budget))p.budget[k]=Number(values.get(k)??p.budget[k]);planDraft=p;}
    if($('#edit-brief-form') && draftBases.has('edit_brief'))briefDraft={...current().brief,...Object.fromEntries(new FormData($('#edit-brief-form')))};
    if($('#gaps-form') && draftBases.has('set_gaps'))gapDraft=lines(new FormData($('#gaps-form')).get('gaps')??current().gaps.join('\n'));
    if($('#evidence-form'))evidenceDraft=Object.fromEntries(new FormData($('#evidence-form')));
    if($('#idea-form')){const v=Object.fromEntries(new FormData($('#idea-form')));ideaDraft={...ideaDraft,...v,evidence_ids:ids(v.evidence_ids)};for(const k of ['assumptions','feasibility','risks','falsifiers'])ideaDraft[k]=lines(v[k]);}
    if($('#proposal-form'))proposalDraft.proposal=Object.fromEntries(new FormData($('#proposal-form')));
    if($('#review-form')){const v=new FormData($('#review-form'));for(const k of ['research_question','selected_idea_id','selection_reason','next_validation'])reviewDraft[k]=v.get(k);reviewDraft.appraisals.forEach((a,i)=>{for(const k of ['study_type',...appraisalFields])a[k]=v.get('appraisal-'+i+'-'+k);});reviewDraft.comparisons.forEach((c,i)=>{c.evidence_ids=ids(v.get('comparison-'+i+'-evidence_ids'));for(const k of comparisonFields)c[k]=v.get('comparison-'+i+'-'+k);});reviewDraft.critical_challenges.forEach((c,i)=>{c.concern=v.get('challenge-'+i+'-concern');c.evidence_ids=ids(v.get('challenge-'+i+'-evidence_ids'));c.required_check=v.get('challenge-'+i+'-required_check');});}
    if($('#report-form')){const v=new FormData($('#report-form'));reportDraft.title=v.get('title');reportDraft.sections.forEach((s,i)=>{s.kind=v.get('kind-'+i)??s.kind;s.text=v.get('text-'+i)??s.text;s.citations=ids(v.get('citations-'+i));});}
    if($('#finish-form'))finishDraft=new FormData($('#finish-form')).get('reason')||'';
    for(const form of document.querySelectorAll('.source-exclusion-form'))exclusionDrafts[form.dataset.source]=new FormData(form).get('reason')||'';
  }
  function render() {
    if(!data)return;
    if(composing){renderDeferred=true;return;}renderDeferred=false;
    const root=$('#research-workspace'),priorTab=root.dataset.tab;
    for(const e of root.querySelectorAll('details[data-detail-key]'))detailStates.set(e.dataset.detailKey,e.open);
    for(const e of root.querySelectorAll('[data-scroll-key]'))scrollStates.set(e.dataset.scrollKey,{top:e.scrollTop,left:e.scrollLeft,bottom:e.scrollHeight-e.scrollTop-e.clientHeight<60,height:e.scrollHeight});
    const pageScroll=window.scrollY;
    const focus=document.activeElement,focusID=focus?.id,focusKey=focus?.dataset.focusKey,selection=typeof focus?.selectionStart==='number'?[focus.selectionStart,focus.selectionEnd,focus.selectionDirection]:null;
    const s=current(),u=s.usage,canStart=['ready','paused'].includes(s.status),canRecover=['failed','interrupted','cancelled','budget_exhausted'].includes(s.status),running=s.status==='running';
    const panel=activeTab==='medicalReview'&&medical()?reviewHTML:({overview:overviewHTML,conversation:conversationHTML,plan:planHTML,sources:sourcesHTML,evidence:evidenceHTML,ideas:ideasHTML,report:reportHTML,activity:activityHTML}[activeTab]||conversationHTML);
    const currentNode=workflowNodes().find(n=>['running','paused','failed'].includes(n.status));
    root.dataset.tab=activeTab;
    root.innerHTML=`<div class="page-heading investigation-heading"><div><h1>${esc(s.brief.topic)}</h1><div class="research-overview"><span>${s.sources.length} ${esc(t('sourcesCount'))}</span><span>${s.evidence.length} ${esc(t('evidenceCount'))}</span><span>${s.ideas.length} ${esc(t('ideasCount'))}</span><span class="advanced-only">${esc(t(s.llm_used?'usedAI':'noAI'))} · ${esc(t('revision'))} ${data.investigation.revision}</span></div></div></div><div class="research-status"><div class="status-copy">${tag(s.status)}<p id="live-connection" role="status">${esc(t(liveConnection==='connected'?'liveConnected':'liveReconnecting'))}</p>${running&&s.stop_requested?`<p>${esc(t('stopping'))}</p>`:''}</div><div class="research-actions">${canStart?button('start','startAI',system.llm_configured?'':'disabled',true):''}${running?button('stop','stop',s.stop_requested?'disabled':''):''}${canRecover?button('recover','recover',u.recoveries>=3?'disabled':''):''}${!running?`<a class="button secondary" href="/api/investigations/${activeID}/bundle" download>${esc(t('download'))}</a>`:''}</div></div>${s.stop_reason?`<details class="stop-reason" data-detail-key="stop-reason"><summary>${esc(t('stopReason'))} · ${esc(t(s.status))}</summary><p>${esc(s.stop_reason)}</p></details>`:''}${canStart?`<p class="field-hint start-hint">${esc(t(!system.llm_configured?'noModel':medical()?'medicalStartHint':'startAIHint'))}</p>`:''}${canRecover?`<p class="field-hint">${esc(t('recoverHint'))}</p>`:''}<div class="research-layout"><div class="research-main"><nav class="research-tabs" aria-label="${esc(t('workspace'))}" data-scroll-key="research-tabs">${tabs().map(k=>`<a href="${routeURL(k)}" ${(activeTab===k||k==='conversation'&&inChat())?'aria-current="page"':''}>${esc(t(k))}</a>`).join('')}</nav><div class="research-panel">${panel()}</div></div><details class="flow-disclosure" data-detail-key="flow-disclosure" ${matchMedia('(min-width: 1150px)').matches?'open':''}><summary>${icon('plan')}<span>${esc(t('researchFlow'))}${currentNode?`<small>${esc(t(currentNode.title))} · ${esc(t('flow_'+currentNode.status))}</small>`:''}</span></summary>${progressHTML()}</details></div>`;
    root.classList.toggle('chat-page',inChat());
    if(inChat()||activeTab==='overview')root.querySelector('.flow-disclosure').remove();
    if(activeTab==='overview'){
      const status=root.querySelector('.research-status');
      const reason=root.querySelector('.stop-reason');
      if(reason)status.querySelector('.status-copy').append(reason);
      for(const hint of root.querySelectorAll(':scope > .field-hint'))root.append(hint);
    }
    if(inChat()){
      root.querySelectorAll('.research-status,.start-hint,.stop-reason,:scope > .field-hint').forEach(el=>el.remove());
      root.querySelector('.investigation-heading h1').title=s.brief.topic;
    }
    root.querySelectorAll('details:not([data-detail-key])').forEach((el,index)=>{el.dataset.detailKey=activeTab+'-'+index;});
    for(const [key,open] of detailStates){const el=root.querySelector(`details[data-detail-key="${CSS.escape(key)}"]`);if(el)el.open=open;}
    const focusCounts=new Map();root.querySelectorAll('a,button,summary,[tabindex]').forEach(e=>{const key=[e.tagName,e.dataset.action||e.getAttribute('href')||e.parentElement?.dataset.detailKey||'',e.dataset.id||e.dataset.index||e.dataset.key||'',e.dataset.sourceFocus||e.dataset.evidenceFocus||''].join(':');const count=focusCounts.get(key)||0;focusCounts.set(key,count+1);e.dataset.focusKey=key+':'+count;});
    for(const e of root.querySelectorAll('[data-scroll-key]')){const saved=scrollStates.get(e.dataset.scrollKey);if(saved){e.scrollLeft=saved.left;e.scrollTop=e.dataset.scrollKey.startsWith('room-')?(prependEvents?saved.top+e.scrollHeight-saved.height:followConversation||saved.bottom?e.scrollHeight:saved.top):saved.top;}}
    const feed=root.querySelector('#conversation-feed');if(feed&&!scrollStates.has('room-'+activeTab))feed.scrollTop=feed.scrollHeight;
    if(priorTab!==activeTab)root.querySelector('.research-tabs [aria-current]')?.scrollIntoView({block:'nearest',inline:'nearest'});
    if(feed&&followConversation)feed.scrollTop=feed.scrollHeight;followConversation=false;prependEvents=false;
    for(const form of root.querySelectorAll('.source-exclusion-form'))form.elements.reason.value=exclusionDrafts[form.dataset.source]||'';
    if(medical()){
      const finishHint=root.querySelector('#finish-form')?.previousElementSibling;if(finishHint)finishHint.textContent=t('medicalFinishHint');
      for(const b of root.querySelectorAll('[data-action="develop-idea"]')){if(!data.medical_review_check?.current||s.medical_review?.review.selected_idea_id!==b.dataset.id){b.disabled=true;b.insertAdjacentHTML('afterend',`<a href="${routeURL('medicalReview')}" class="review-link">${esc(t('reviewBeforeDevelop'))}</a>`);}}
    }
    const finish=root.querySelector('#finish-form');if(finish)finish.elements.reason.value=finishDraft;
    for(const source of root.querySelectorAll('.research-source')){const id=source.id.slice(7);if(data.source_checks?.[id]?.retracted){const warning=document.createElement('p');warning.className='research-note';warning.textContent=t('retracted');source.querySelector('.entry-heading').after(warning);}}
    for(const e of s.evidence){if(data.source_checks?.[e.source_id]?.retracted){const note=document.getElementById('evidence-'+e.id)?.querySelector('.field-hint');if(note)note.textContent=t('citationInvalid');}}
    if(priorTab===activeTab){const target=focusID?document.getElementById(focusID):focusKey?root.querySelector(`[data-focus-key="${CSS.escape(focusKey)}"]`):null;target?.focus({preventScroll:true});if(selection&&target?.setSelectionRange)target.setSelectionRange(...selection);window.scrollTo({top:pageScroll,behavior:'instant'});}
    mountMap(root);
    root.dispatchEvent(new CustomEvent('research:rendered',{bubbles:true,detail:{id:activeID,tab:activeTab,revision:data.investigation.revision}}));
  }
  async function loadInvestigation(id, refresh = false) {
    const serial=++requestSerial;
    const next=await api(`/api/investigations/${id}`);
    if(serial!==requestSerial||!viewing(id))return;
    capture();if(!data||next.investigation.revision>=data.investigation.revision)data=next;if(!refresh)actionHistory=null;
    if(liveConnection!=='connected')try{await pollActivity(id);}catch(error){if(activeID===id)note(error.message,true);}
    if(serial!==requestSerial||!viewing(id))return;
    capture();render();connectEvents();schedule();void restoreAnswers(id);
  }
  function schedule() {clearTimeout(timer);const id=activeID;if(data&&(current().status==='running'||liveConnection!=='connected'||thread().messages.some(m=>m.id&&m.status==='pending'))&&viewing(id))timer=setTimeout(()=>loadInvestigation(id,true).catch(error=>{if(viewing(id)){note(error.message,true);schedule();}}),liveConnection==='connected'?10000:2500);}
  async function act(tool,argumentsValue,clear) {
    if(!stopped())throw Error(t('stopBeforeEdit'));
    const base = draftBases.get(tool);
    // Committed snapshots are replaced on refresh. Compare only the edited item.
    const target = content => ['record_evidence', 'save_idea'].includes(tool)
      ? content.find(item => item.id === argumentsValue.id)
      : content;
    if (base && base.revision !== data.investigation.revision &&
        JSON.stringify(target(base.content)) !== JSON.stringify(target(draftSources[tool](current())))) {
      note(ui.language === 'th'
        ? 'ข้อมูลนี้ถูกแก้ไขจากที่อื่น ฉบับร่างยังอยู่และยังไม่ได้บันทึก'
        : 'This item changed elsewhere. Your draft is still here and has not been saved.', true);
      const reload = document.createElement('button');
      reload.type = 'button';
      reload.className = 'button secondary small';
      reload.textContent = ui.language === 'th'
        ? 'ทิ้งฉบับร่างและเปิดข้อมูลล่าสุด'
        : 'Discard draft and show latest version';
      reload.addEventListener('click', () => {
        draftBases.delete(tool);
        clear();
        render();
        note('');
      }, {once:true});
      $('#notice').append(' ', reload);
      return;
    }
    const id=activeID,next=await api(`/api/investigations/${id}/actions`,{revision:data.investigation.revision,tool,arguments:argumentsValue});
    if(!viewing(id))return;
    draftBases.delete(tool);clear?.();if(next.investigation.revision>=data.investigation.revision)data=next;actionHistory=null;render();connectEvents();schedule();note(t('saved'));
  }
  async function guarded(task) {if(busy)return;const id=activeID;busy=true;try {note('');await task();}catch(error){if(activeID===id){note(error.message,true);if(viewing(id))await loadInvestigation(id,true).catch(()=>{});}}finally{busy=false;}}
  function newEvidence(sourceID) {const r=current().sources.find(r=>r.record_id===sourceID)||current().sources.find(r=>!isExcluded(r.record_id));if(!r)throw Error(t('noSources'));evidenceDraft={id:'E'+(current().evidence.length+1),source_id:r.record_id,locator:r.abstract?'abstract':'title',quote:'',claim:'',relation:r.abstract?'support':'indirect',limitations:'',uncertainty:''};}
  function focusEditor(id) {requestAnimationFrame(()=>{const el=document.getElementById(id);el?.scrollIntoView({block:'start',behavior:'instant'});el?.querySelector('input,textarea')?.focus({preventScroll:true});});}
  async function historyView() {const value=await api('/api/investigations');$('#history-list').innerHTML=value.investigations.map(r=>`<a class="history-row" href="#research/${esc(r.id)}/overview"><div><h2>${esc(r.topic)}</h2><p>${esc(date(r.updated_at))} · ${r.sources} ${esc(t('sourcesCount'))}</p></div><div class="history-actions">${tag(r.status)}</div></a>`).join('')||empty('noHistory');$('#history-list').dispatchEvent(new CustomEvent('research:history-ready',{bubbles:true}));}
  function capabilities() {const keys={crossref:'capCrossref',arxiv:'capArxiv',europe_pmc:'capPmc',clinical_trials:'capTrials'};$('#capabilities').innerHTML=(system.capabilities?.adapters||[]).map(p=>`<div class="capability-row"><h3>${esc(p.name)}</h3><p>${esc(keys[p.id]?t(keys[p.id]):p.scope)}</p>${tag('anonymous')}</div>`).join('');}
  async function route() {
    note('');
    capture();clearTimeout(timer);
    const hash=location.hash.slice(1)||'new',parts=hash.split('/'),research=parts[0]==='research'&&/^[a-f0-9-]{36}$/.test(parts[1]||'');
    const view=research?'workspace':['history','guide','feedback'].includes(hash)?hash:'new';
    for(const el of document.querySelectorAll('.view'))el.hidden=el.id!=='view-'+view;
    for(const el of document.querySelectorAll('[data-nav]')){const selected=el.dataset.nav===(research?'history':view);el.classList.toggle('active',selected);if(selected)el.setAttribute('aria-current','page');else el.removeAttribute('aria-current');}
    $('#view-label').textContent=t(research?'workspace':view==='new'?'newResearch':view);
    if(research){const changed=activeID!==parts[1];activeID=parts[1];activeTab=[...roomKeys,'overview','plan','sources','evidence','ideas','medicalReview','report','activity'].includes(parts[2])?parts[2]:'overview';window.scrollTo({top:0,behavior:'instant'});if(changed){data=null;resetDrafts();$('#research-workspace').innerHTML=`<p>${esc(t('loading'))}</p>`;}if(data){render();connectEvents();schedule();}else await loadInvestigation(activeID);}else {disconnectEvents();if(view==='history')await historyView();else if(view==='guide')capabilities();}
  }
  document.addEventListener('input',event=>{if(event.target.id==='main-message')directions.set(activeID,event.target.value);});
  document.addEventListener('submit',event=>{
    if(event.target.id==='main-command'){
      event.preventDefault();const id=activeID,message=$('#main-message').value;
      void guarded(async()=>{
        const next=await api(`/api/investigations/${id}/steer`,{message});
        if(directions.get(id)===message)directions.delete(id);
        if(!viewing(id))return;
        if(next.investigation.revision>=data.investigation.revision)data=next;
        render();schedule();note(local('Direction queued','รับคำสั่งแล้ว'));
      });return;
    }
    if(event.target.matches('#conversation-form')){event.preventDefault();void askQuestion(event.target);return;}
    const form=event.target;if(!form.matches('#brief-form,#plan-form,#gaps-form,#edit-brief-form,#evidence-form,#idea-form,#proposal-form,#review-form,#report-form,#finish-form,.source-exclusion-form'))return;
    const formID=form.getAttribute('id');
    event.preventDefault();guarded(async()=>{
      if(formID==='brief-form'){const payload={topic:$('#topic').value.trim(),research_mode:$('#research-mode').value};for(const k of ['goal','audience','constraints','deliverables'])if($('#'+k).value.trim())payload[k]=$('#'+k).value.trim();const next=await api('/api/investigations',payload);activeID='';data=null;resetDrafts();location.hash=`#research/${next.investigation.id}/overview`;return;}
      capture();
      const values=Object.fromEntries(new FormData(form));
      if(formID==='plan-form'){if(!planDirty)rememberBase('revise_plan');planDirty=true;capture();await act('revise_plan',planDraft,()=>{planDraft=null;planDirty=false;});}
      else if(formID==='gaps-form')await act('set_gaps',{gaps:lines(values.gaps)},()=>{gapDraft=null;});
      else if(formID==='edit-brief-form')await act('edit_brief',briefDraft||current().brief,()=>{briefDraft=null;});
      else if(formID==='evidence-form')await act('record_evidence',evidenceDraft,()=>{evidenceDraft=null;});
      else if(formID==='idea-form')await act('save_idea',ideaDraft,()=>{ideaDraft=null;});
      else if(formID==='proposal-form')await act('develop_idea',proposalDraft,()=>{proposalDraft=null;});
      else if(formID==='review-form')await act('review_medical',reviewDraft,()=>{reviewDraft=null;});
      else if(formID==='report-form')await act('write_report',reportDraft,()=>{reportDraft=null;});
      else if(formID==='finish-form')await act('finish',{reason:values.reason},()=>{finishDraft='';});
      else await act('exclude_source',{source_id:form.dataset.source,excluded:!isExcluded(form.dataset.source),reason:values.reason},()=>{delete exclusionDrafts[form.dataset.source];});
    });
  });
  document.addEventListener('input', event => {
    const tool = {'plan-form':'revise_plan','edit-brief-form':'edit_brief','gaps-form':'set_gaps'}[event.target.form?.id];
    if (tool && !draftBases.has(tool)) rememberBase(tool);
    if(event.target.id==='conversation-question'){thread().draft=event.target.value;saveThread();}if(event.target.closest('#plan-form')){planDirty=true;const el=$('#plan-save-state');if(el)el.textContent=t('dirtyPlan');}});
  document.addEventListener('compositionstart',event=>{if(event.target.closest('#research-workspace'))composing=true;});
  document.addEventListener('compositionend',()=>{composing=false;if(renderDeferred){capture();render();}});
  document.addEventListener('keydown',event=>{if(['conversation-question','main-message'].includes(event.target.id)&&event.key==='Enter'&&!event.shiftKey&&!event.isComposing&&!composing){event.preventDefault();event.target.form.requestSubmit();}});
  document.addEventListener('change',event=>{if(event.target.id==='source-filter'){capture();filter=event.target.value;render();}});
  document.addEventListener('click',event=>{
    if(event.target.closest('.skip-link')){event.preventDefault();$('#main').focus();return;}
    const cite=event.target.closest('[data-evidence-focus],[data-source-focus]');
    if(cite){const type=cite.dataset.evidenceFocus?'evidence':'source',id=cite.dataset.evidenceFocus||cite.dataset.sourceFocus;setTimeout(()=>{const el=document.getElementById(type+'-'+id);el?.querySelector('details')?.setAttribute('open','');el?.scrollIntoView({block:'start',behavior:'instant'});},70);}
    const el=event.target.closest('[data-action]');if(!el)return;
    guarded(async()=>{
      capture();const action=el.dataset.action,id=el.dataset.id;
      if(['search','start'].includes(action)&&planDirty)throw Error(t('dirtyPlan'));
      if(action==='start'||action==='recover'||action==='stop'){const investigationID=activeID,next=await api(`/api/investigations/${investigationID}/${action}`,action==='stop'?{}:{revision:data.investigation.revision});if(!viewing(investigationID))return;if(next.investigation.revision>=data.investigation.revision)data=next;render();connectEvents();schedule();}
      else if(action==='search')await act('search_branch',{branch_id:id});
      else if(action==='open-source')await act('open_source',{source_id:id});
      else if(action==='add-branch'||action==='remove-branch'){if(!planDirty)rememberBase('revise_plan');planDraft=planDraft||clone(current().plan);if(action==='add-branch')planDraft.branches.push({id:'branch-'+Date.now().toString(36),query:current().brief.topic,provider:'crossref',purpose:ui.language==='th'?'ค้นช่องว่างหรือข้อจำกัดเพิ่มเติม':'Explore an evidence gap or limitation'});else planDraft.branches.splice(Number(el.dataset.index),1);planDirty=true;render();}
      else if(action==='use-evidence'){newEvidence(id);rememberBase('record_evidence');location.hash=routeURL('evidence');setTimeout(()=>focusEditor('evidence-editor'),90);}
      else if(action==='new-evidence'||action==='edit-evidence'){if(action==='new-evidence')newEvidence();else evidenceDraft=clone(current().evidence.find(e=>e.id===id));rememberBase('record_evidence');render();focusEditor('evidence-editor');}
      else if(action==='close-evidence'){evidenceDraft=null;$('#evidence-form')?.remove();render();}
      else if(action==='new-idea'||action==='edit-idea'){ideaDraft=action==='edit-idea'?clone(current().ideas.find(i=>i.id===id)):{id:'I'+(current().ideas.length+1),title:'',evidence_ids:[],reasoning_bridge:'',assumptions:[],novelty:'',feasibility:[],risks:[],falsifiers:[]};rememberBase('save_idea');render();focusEditor('idea-editor');}
      else if(action==='close-idea'){ideaDraft=null;$('#idea-form')?.remove();render();}
      else if(action==='develop-idea'){const idea=current().ideas.find(i=>i.id===id);proposalDraft={idea_id:id,proposal:clone(idea.proposal||Object.fromEntries(proposalFields.map(k=>[k,''])))};rememberBase('develop_idea');render();focusEditor('proposal-editor');}
      else if(action==='close-proposal'){proposalDraft=null;$('#proposal-form')?.remove();render();}
      else if(action==='edit-review'){
        const s=current(),r=s.medical_review?.review;
        reviewDraft={research_question:r?.research_question||s.brief.topic,selected_idea_id:r?.selected_idea_id||s.ideas[0].id,selection_reason:r?.selection_reason||'',next_validation:r?.next_validation||'',
          appraisals:s.evidence.map(e=>clone(r?.appraisals.find(a=>a.evidence_id===e.id)||{evidence_id:e.id,study_type:s.sources.find(source=>source.record_id===e.source_id)?.source_database==='clinical_trials'?'registry':'unassessed',...Object.fromEntries(appraisalFields.map(k=>[k,'']))})),
          comparisons:s.ideas.map(i=>clone(r?.comparisons.find(c=>c.idea_id===i.id)||{idea_id:i.id,evidence_ids:i.evidence_ids,...Object.fromEntries(comparisonFields.map(k=>[k,'']))})),
          critical_challenges:clone(r?.critical_challenges||[0,1].map(()=>({concern:'',evidence_ids:[],required_check:''})))};rememberBase('review_medical');render();focusEditor('review-editor');
      }
      else if(action==='close-review'){reviewDraft=null;$('#review-form')?.remove();render();}
      else if(action==='add-challenge'||action==='remove-challenge'){if(action==='add-challenge')reviewDraft.critical_challenges.push({concern:'',evidence_ids:[],required_check:''});else reviewDraft.critical_challenges.splice(Number(el.dataset.index),1);render();}
      else if(action==='edit-report'){reportDraft=clone(current().report||{title:current().brief.topic,sections:kinds.map(kind=>({kind,text:'',citations:[]}))});rememberBase('write_report');render();focusEditor('report-editor');}
      else if(action==='close-report'){reportDraft=null;$('#report-form')?.remove();render();}
      else if(action==='add-section'||action==='remove-section'){if(action==='add-section')reportDraft.sections.push({kind:'synthesis',text:'',citations:[]});else reportDraft.sections.splice(Number(el.dataset.index),1);render();}
      else if(action==='earlier-events'){visibleEvents+=18;prependEvents=true;render();}
      else if(action==='suggest-question'){thread().draft=t(el.dataset.key);render();$('#conversation-question')?.focus();}
      else if(action==='history'){const investigationID=activeID,result=await api(`/api/investigations/${investigationID}/history`);if(!viewing(investigationID))return;if(!result.chain_verified)throw Error(t('liveVerificationError'));actionHistory=result.history.reverse();render();}
    });
  });
  window.addEventListener('hashchange',()=>route().catch(e=>note(e.message,true)));
  window.addEventListener('research:preferences',()=>{capture();if(data)render();$('#engine-status').textContent=t(system.engine?'connected':'disconnected');capabilities();if(location.hash==='#history')historyView().catch(e=>note(e.message,true));$('#view-label').textContent=t(location.hash.startsWith('#research/')?'workspace':['history','guide','feedback'].includes(location.hash.slice(1))?location.hash.slice(1):'newResearch');});
  document.addEventListener('DOMContentLoaded',async()=>{try{system=await api('/api/system');$('#engine-status').textContent=t('connected');await route();}catch(error){$('#engine-status').textContent=t('disconnected');note(error.message,true);}});
})();
