/* Feedback never receives the webhook URL. Only an explicit submit sends a message. */
(() => {
  'use strict';
  const key = 'openquest.feedback', ui = window.ResearchUI, $ = selector => document.querySelector(selector);
  const t = label => ui.t(label), special = name => ['suri','su','ri','ซูริ','bb','บีบี'].includes(name.trim().toLowerCase());
  const statuses = ['draft','pending','delivered','failed','unknown','rejected','not_saved'];
  const textLimits = {task:300,results:500,strengths:300,issues:500};
  const quality = ['relevance','clarity','sources','ease','speed'];
  let record = {status:'draft'}, configured = null, configError = false, sending = false, checking = false, timer;
  const onPage = () => location.hash === '#feedback';
  const locked = () => ['pending','delivered','failed','unknown'].includes(record.status);
  function save() {try {localStorage.setItem(key,JSON.stringify(record));}catch {}}
  function readDraft() {
    const form = $('#feedback-form'), fields = new FormData(form);
    record.name = $('#feedback-name').value;
    record.message = $('#feedback-message').value;
    record.rating = Number(fields.get('rating')) || null;
    record.flirt_answer = special(record.name) ? fields.get('flirt_answer') || null : null;
    const experience = {purposes:fields.getAll('purposes'),features:fields.getAll('features'),outcome:fields.get('outcome') || null,ratings:{}};
    for(const name of Object.keys(textLimits))experience[name] = fields.get(name) || '';
    for(const name of quality)experience.ratings[name] = Number(fields.get(name)) || null;
    record.experience = experience;
  }
  function extra() {
    const el = $('#feedback-extra'), show = special($('#feedback-name').value);
    el.hidden = !show;el.disabled = !show;
    if(!show)for(const input of el.querySelectorAll('input'))input.checked = false;
  }
  function renderStatus() {
    const status = record.status, hasStatus = status !== 'draft';
    $('#feedback-fields').disabled = locked() || sending;
    $('#feedback-send').hidden = locked();
    $('#feedback-send').disabled = configured !== true || sending;
    $('#feedback-send').textContent = t(sending?'feedbackSending':'feedbackSend');
    $('#feedback-check').hidden = !['pending','unknown'].includes(status);
    $('#feedback-check').disabled = checking || sending;
    $('#feedback-new').hidden = !['delivered','failed','unknown'].includes(status);
    $('#feedback-config').textContent = t(configError?'feedbackConfigError':configured===null?'feedbackConfigLoading':configured?'feedbackReady':'feedbackNotConfigured');
    const panel = $('#feedback-status');panel.hidden = !hasStatus;panel.dataset.status = status;
    $('#feedback-status-title').textContent = hasStatus ? t(sending?'feedbackSending':'feedback_'+status) : '';
    $('#feedback-status-copy').textContent = hasStatus ? record.error_code === 'discord_rate_limited' ? t('feedback_rate_limited') : record.error_code === 'busy' ? t('feedback_busy') : t('feedback_'+status+'_hint') : '';
    $('#feedback-receipt').textContent = record.id ? t('feedbackReceipt')+': '+record.id : '';
  }
  function populate() {
    const form = $('#feedback-form');form.reset();
    $('#feedback-name').value = record.name || '';$('#feedback-message').value = record.message || '';
    for(const input of form.querySelectorAll('[name="rating"]'))input.checked = Number(input.value) === record.rating;
    extra();
    if(special(record.name||''))for(const input of form.querySelectorAll('[name="flirt_answer"]'))input.checked = input.value === record.flirt_answer;
    const experience = record.experience || {};
    for(const name of ['purposes','features'])for(const input of form.querySelectorAll(`[name="${name}"]`))input.checked = Array.isArray(experience[name]) && experience[name].includes(input.value);
    for(const name of Object.keys(textLimits))$('#feedback-'+name).value = typeof experience[name] === 'string' ? experience[name] : '';
    const outcome = $('#feedback-outcome');outcome.value = experience.outcome || '';if(outcome.selectedIndex<0)outcome.value = '';
    for(const name of quality)$('#feedback-'+name).value = [1,2,3,4,5].includes(experience.ratings?.[name]) ? String(experience.ratings[name]) : '';
    renderStatus();
  }
  function schedule() {clearTimeout(timer);if(onPage() && record.status === 'pending')timer = setTimeout(()=>void check(),1500);}
  async function check() {
    clearTimeout(timer);if(!record.id || checking || sending)return;
    const id = record.id;checking = true;renderStatus();
    try {
      const response = await fetch('/api/feedback/'+encodeURIComponent(id),{cache:'no-store'});
      if(record.id !== id)return;
      if(response.status === 404){record.status = 'not_saved';record.error_code = null;}
      else {
        if(!response.ok)throw Error('status unavailable');
        const result = await response.json();if(record.id !== id)return;
        if(result.id !== id || !['pending','delivered','failed','unknown'].includes(result.status))throw Error('invalid status');
        record.status = result.status;record.error_code = result.error_code;
      }
    } catch {if(record.id === id){record.status = 'unknown';record.error_code = null;}}
    finally {checking = false;save();renderStatus();schedule();}
  }
  async function connect() {
    if(!onPage()){clearTimeout(timer);return;}
    configured = null;configError = false;renderStatus();
    try {
      const response = await fetch('/api/feedback/config',{cache:'no-store'});
      if(!response.ok)throw Error('config unavailable');
      configured = (await response.json()).configured === true;
    } catch {configError = true;}
    renderStatus();if(['pending','unknown'].includes(record.status))void check();
  }
  async function submit(event) {
    event.preventDefault();if(sending || locked() || configured !== true)return;
    readDraft();
    const name = $('#feedback-name'), message = $('#feedback-message');
    name.setCustomValidity(Array.from(record.name.trim()).length<1 || Array.from(record.name.trim()).length>80 ? t('feedbackInvalidName') : '');
    message.setCustomValidity(Array.from(record.message.trim()).length<5 || Array.from(record.message.trim()).length>3000 ? t('feedbackInvalidMessage') : '');
    for(const [field,limit] of Object.entries(textLimits)){
      const input = $('#feedback-'+field);
      input.setCustomValidity(input.value.trim().length>limit ? t('feedbackInvalidExperience').replace('{limit}',limit) : '');
    }
    if(!event.target.reportValidity())return;
    record.id ||= crypto.randomUUID();
    const id = record.id, body = {submission_id:id,name:record.name.trim(),rating:record.rating,message:record.message.trim(),flirt_answer:record.flirt_answer};
    const experience = record.experience;
    if(experience && (experience.purposes.length || experience.features.length || experience.outcome || Object.keys(textLimits).some(name=>experience[name].trim()) || quality.some(name=>experience.ratings[name])))body.experience = {...experience,...Object.fromEntries(Object.keys(textLimits).map(name=>[name,experience[name].trim()]))};
    sending = true;record.status = 'pending';record.error_code = null;save();renderStatus();
    try {
      const response = await fetch('/api/feedback',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
      if(record.id !== id)return;
      if(!response.ok) {
        if(response.status === 503){configured = false;record.status = 'draft';}
        else if(response.status === 429){record.status = 'rejected';record.error_code = 'busy';}
        else record.status = [400,413,415,422].includes(response.status)?'rejected':'unknown';
      } else {
        const result = await response.json();
        if(result.id !== id || !['pending','delivered','failed','unknown'].includes(result.status))throw Error('invalid receipt');
        record.status = result.status;record.error_code = result.error_code;
      }
    } catch {if(record.id === id)record.status = 'unknown';}
    finally {sending = false;save();renderStatus();schedule();}
  }
  document.addEventListener('DOMContentLoaded',()=>{
    try {
      const saved = JSON.parse(localStorage.getItem(key)||'null');
      if(saved && statuses.includes(saved.status) && (!saved.id || /^[a-f0-9-]{36}$/.test(saved.id)))record = {status:saved.status,id:saved.id,name:typeof saved.name==='string'?saved.name:'',message:typeof saved.message==='string'?saved.message:'',rating:saved.rating,flirt_answer:saved.flirt_answer,error_code:saved.error_code,experience:saved.experience && typeof saved.experience==='object' ? saved.experience : null};
    } catch {}
    for(const select of document.querySelectorAll('[data-quality-rating]')){
      const blank = new Option(t('feedbackUnrated'),'');blank.dataset.copy = 'feedbackUnrated';select.add(blank);
      for(let score=1;score<=5;score++)select.add(new Option(String(score),String(score)));
    }
    populate();void connect();
    $('#feedback-form').addEventListener('submit',submit);
    const remember = event=>{
      if(locked() || sending)return;
      event.target.setCustomValidity?.('');extra();readDraft();record.status = 'draft';record.error_code = null;save();renderStatus();
    };
    $('#feedback-form').addEventListener('input',remember);
    $('#feedback-form').addEventListener('change',remember);
    $('#feedback-check').addEventListener('click',()=>void check());
    $('#feedback-new').addEventListener('click',()=>{if(sending)return;clearTimeout(timer);record = {status:'draft'};save();populate();$('#feedback-name').focus();});
    window.addEventListener('hashchange',()=>void connect());
    window.addEventListener('research:preferences',renderStatus);
  });
})();
