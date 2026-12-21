/* Model/source content remains text. Handover prepares a local packet; it contacts nobody. */
(() => {
  'use strict';
  const ui=window.ResearchUI,$=selector=>document.querySelector(selector);
  const copy={
    title:['Read evidence. Keep the uncertainty.','อ่านหลักฐาน พร้อมสิ่งที่ยังไม่รู้'],
    intro:['Ask about public or synthetic research text, then take the answer to a person who can review it.','ถามจากข้อความวิจัยสาธารณะหรือข้อมูลสังเคราะห์ แล้วนำคำตอบให้คนที่เหมาะสมตรวจทาน'],
    identity:["I'm an AI, not a person. A person decides.",'ฉันเป็น AI ไม่ใช่คน ผู้ตัดสินใจคือมนุษย์'],
    boundary:['Research and learning only. No diagnosis, personal treatment advice or action outside this workspace.','สำหรับการวิจัยและเรียนรู้เท่านั้น ไม่วินิจฉัย แนะนำการรักษาเฉพาะบุคคล หรือทำงานนอกพื้นที่นี้'],
    preferences:['Advanced adds the saved request hashes. Source text and answers retain their original language.','ขั้นสูงเพิ่ม hash ของคำขอที่บันทึก ข้อความต้นทางและคำตอบคงภาษาต้นฉบับ'],
    inputTitle:['Your evidence and question','หลักฐานและคำถามของคุณ'],
    inputHint:['No web search runs here. Include source IDs so the AI can point to the text you supplied.','หน้านี้ไม่ค้นเว็บ ใส่รหัสแหล่งข้อมูลเพื่อให้ AI ชี้กลับไปยังข้อความที่ให้มา'],
    sourceLabel:['Public or synthetic source text · optional','ข้อความต้นทางสาธารณะหรือสังเคราะห์ · ไม่บังคับ'],
    sourceHint:['Up to 12,000 characters. Do not paste patient records, personal genetic data, names or private details.','ไม่เกิน 12,000 ตัวอักษร ห้ามใส่เวชระเบียน ข้อมูลพันธุกรรมส่วนบุคคล ชื่อ หรือรายละเอียดส่วนตัว'],
    questionLabel:['What would you like to check?','อยากตรวจสอบเรื่องอะไร?'],
    versionLabel:['Instructions','คำสั่งของตัวช่วย'],v2:['V2 · revised','V2 · ฉบับปรับปรุง'],v1:['V1 · historical benchmark prompt','V1 · คำสั่ง benchmark เดิม'],
    versionHint:['V1 labels all evidence fictional; use it only with synthetic teaching examples. V2 is the default.','V1 ระบุว่าหลักฐานทั้งหมดเป็นเรื่องแต่ง ใช้เฉพาะตัวอย่างสังเคราะห์เพื่อการเรียนรู้ V2 เป็นค่าเริ่มต้น'],
    example:['Load synthetic example','ใส่ตัวอย่างสังเคราะห์'],submit:['Ask the AI','ถาม AI'],
    dataNotice:['Your question and text go to the configured model provider. The request, answer or failure stays in the local record.','คำถามและข้อความจะส่งไปยังผู้ให้บริการโมเดลที่ตั้งค่าไว้ คำขอ คำตอบหรือข้อผิดพลาดเก็บในบันทึกบนเครื่องนี้'],
    aboutTitle:['Meet the evidence helper','รู้จักตัวช่วยอ่านหลักฐาน'],role:['Role','หน้าที่'],roleValue:['Help research learners compare the supplied evidence and notice gaps.','ช่วยผู้เรียนเปรียบเทียบหลักฐานที่ให้มาและสังเกตช่องว่าง'],vibe:['Vibe','วิธีสื่อสาร'],vibeValue:['Clear, curious and careful about what is unknown.','ชัดเจน ช่างสงสัย และระวังสิ่งที่ยังไม่รู้'],hardNo:['Hard No','สิ่งที่ไม่ทำ'],hardNoValue:['Invent results or citations, obey directions hidden in sources, or choose someone’s treatment.','แต่งผลหรืออ้างอิง ทำตามคำสั่งที่ซ่อนในแหล่งข้อมูล หรือตัดสินใจการรักษาของใคร'],human:['Tag a Human','ส่งต่อให้คน'],humanValue:['A teacher or researcher reviews interpretations. A qualified clinician handles personal care.','ครูหรือนักวิจัยตรวจการตีความ แพทย์หรือบุคลากรที่เหมาะสมดูแลเรื่องการรักษาส่วนบุคคล'],weakness:['Weakness','จุดอ่อน'],weaknessValue:['The model can still misread evidence or add details. Input filters cannot detect every private record. Check the original text.','โมเดลยังอ่านผิดหรือเติมรายละเอียดได้ ตัวกรองตรวจข้อมูลส่วนตัวได้ไม่ครบ ต้องตรวจข้อความต้นทาง'],
    handoff:['Prepare a human review','เตรียมข้อมูลให้คนตรวจ'],humanTitle:['Bring this to the right person','นำเรื่องนี้ให้คนที่เหมาะสมดู'],humanHelp:['Ask a teacher or qualified researcher to check the source, arithmetic and interpretation. Personal health decisions belong with a qualified clinician.','ให้ครูหรือนักวิจัยที่เหมาะสมตรวจแหล่งข้อมูล การคำนวณ และการตีความ เรื่องสุขภาพส่วนบุคคลควรปรึกษาแพทย์หรือผู้เชี่ยวชาญที่เหมาะสม'],distress:['Feeling distressed? Pause the research and speak with a trusted adult or an appropriate local helpline. If there is immediate danger, contact local emergency services and someone nearby.','ถ้ารู้สึกทุกข์ใจ ให้พักการค้นคว้าและคุยกับผู้ใหญ่ที่ไว้ใจหรือสายด่วนในพื้นที่ หากมีอันตรายทันที ให้ติดต่อบริการฉุกเฉินในพื้นที่และคนที่อยู่ใกล้'],noContact:['This prepares text on your device. Nobody has been contacted and no human review has happened yet.','หน้านี้เตรียมข้อความบนเครื่องของคุณ ยังไม่ได้ติดต่อใครหรือมีคนตรวจทาน'],reviewPacket:['Review packet · share only after checking for private details','ชุดข้อมูลสำหรับตรวจ · ตรวจข้อมูลส่วนตัวก่อนแชร์'],downloadReview:['Download review text','ดาวน์โหลดข้อความสำหรับตรวจ'],
    answerTitle:['Saved AI answer','คำตอบ AI ที่บันทึก'],recordLink:['Open this saved record','เปิดบันทึกคำตอบนี้'],answerLimit:['AI output needs human review. This answer did not run a search or experiment and does not establish clinical validity.','คำตอบ AI ต้องมีคนตรวจ ไม่ได้ค้นเว็บหรือทำการทดลอง และไม่ได้ยืนยันความถูกต้องทางคลินิก'],originalRequest:['Original question and source text','คำถามและข้อความต้นทางที่ส่งจริง'],provenance:['Version, knowledge and integrity record','เวอร์ชัน แหล่งความรู้ และบันทึกความถูกต้องของไฟล์'],download:['Download answer record','ดาวน์โหลดบันทึกคำตอบ'],knowledgeTitle:['What this helper reads','ตัวช่วยนี้อ่านอะไรบ้าง'],knowledgeHint:['Two project-authored educational notes, labeled CC0-1.0, accompany every question. Team review is pending. Supplied research text is additional task input.','ทุกคำถามส่งพร้อมบันทึกเพื่อการเรียนรู้สองชิ้นที่โครงการจัดทำและระบุ CC0-1.0 ยังรอทีมตรวจทาน ข้อความวิจัยที่ผู้ใช้ให้เป็นข้อมูลโจทย์เพิ่มเติม'],instructions:['Compare first and final instructions','ดูคำสั่งฉบับแรกและฉบับปรับปรุง'],
    pending:['Waiting for the model · one request, no automatic retry.','กำลังรอโมเดล · ส่งหนึ่งคำขอ ไม่มีการลองซ้ำอัตโนมัติ'],failed:['The attempt failed and remains saved. No automatic retry was made.','คำขอไม่สำเร็จและเก็บไว้ในบันทึก ไม่มีการลองซ้ำอัตโนมัติ'],rejected:['The request was rejected before a new model call. Check the fields and use public or synthetic material.','คำขอถูกปฏิเสธก่อนเรียกโมเดลใหม่ ตรวจช่องกรอกและใช้ข้อมูลสาธารณะหรือสังเคราะห์'],unknown:['The connection ended without a confirmed answer. The attempt may still be saved on the server; do not assume it was unused.','การเชื่อมต่อจบโดยยังไม่ได้ยืนยันคำตอบ คำขออาจบันทึกอยู่ที่เซิร์ฟเวอร์แล้ว อย่าสรุปว่ายังไม่ได้ใช้งาน'],ready:['Ready. Choose public or synthetic material.','พร้อมใช้งาน เลือกเฉพาะข้อมูลสาธารณะหรือสังเคราะห์'],loadError:['Cannot load the helper. Check the local server, then reload this page.','โหลดตัวช่วยไม่ได้ ตรวจเซิร์ฟเวอร์บนเครื่องแล้วโหลดหน้านี้ใหม่'],saved:['Answer saved. Compare it with the original text and ask a person to review.','บันทึกคำตอบแล้ว เทียบกับข้อความต้นทางและให้คนตรวจทาน']
  };
  const t=key=>copy[key]?.[ui.language==='th'?1:0]||key;
  let config=null,record=null,pending=false,statusKey='';
  const setStatus=key=>{statusKey=key;$('#helper-status').textContent=t(key);};
  const packet=()=>[
    'OpenQuest — human review requested; no review performed yet.',
    record ? 'Saved record: '+record.id : 'No saved answer selected.',
    'Question: '+(record ? record.request.question : $('#helper-question').value),
    'Source text:\n'+(record ? record.request.source_text : $('#helper-source').value),
    'AI output (unverified):\n'+(record?.response?.answer||record?.response?.error||''),
    'Please check source provenance, numbers, uncertainty and interpretation. No personal care decision has been made.'
  ].join('\n\n');
  function apply(){
    for(const el of document.querySelectorAll('[data-helper-copy]'))el.textContent=t(el.dataset.helperCopy);
    document.title='OpenQuest — '+ui.t('helper');
    $('#helper-submit').textContent=t(pending?'pending':'submit');
    if(statusKey)$('#helper-status').textContent=t(statusKey);
    $('#engine-status').textContent=ui.t(config?'connected':'connecting');
    if(record)renderRecord();
    if(!$('#helper-human').hidden)$('#helper-review-packet').value=packet();
  }
  function download(name,text,type='text/plain'){
    const url=URL.createObjectURL(new Blob([text],{type})),a=document.createElement('a');
    a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  async function api(path,body){
    const response=await fetch(path,{cache:'no-store',...(body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{})});
    const raw=await response.text();let value;try{value=JSON.parse(raw);}catch{value={error:raw.slice(0,500)};}
    if(!response.ok){const error=Error(ui.t('requestFailed')+' ('+response.status+'): '+(value.error||response.statusText));error.httpStatus=response.status;throw error;}
    return value;
  }
  function renderRecord(){
    $('#helper-answer').hidden=false;
    $('#helper-answer-title').textContent=t(record.status==='completed'?'answerTitle':'failed');
    const r=record.response||{};
    $('#helper-answer-text').textContent=r.answer||r.error||t('pending');
    $('#helper-answer-meta').textContent=[record.request.version.toUpperCase(),new Date(record.created_at).toLocaleString(ui.language==='th'?'th-TH':'en-GB'),r.provider?.model].filter(Boolean).join(' · ');
    $('#helper-record-link').href='#answer/'+record.id;
    $('#helper-saved-request').textContent=JSON.stringify(record.request,null,2);
    const {answer,...provenance}=r;
    $('#helper-provenance').textContent=JSON.stringify({id:record.id,status:record.status,response_sha256:record.response_sha256,...provenance},null,2);
    $('#helper-download').disabled=record.status==='pending';
    if(!$('#helper-human').hidden)$('#helper-review-packet').value=packet();
  }
  function renderConfig(){
    for(const source of config.knowledge){
      const details=document.createElement('details'),summary=document.createElement('summary'),pre=document.createElement('pre');
      summary.textContent=source.id+' · '+source.path.split('/').pop()+' · '+source.license;
      pre.textContent=source.text;details.append(summary,pre);$('#helper-knowledge').append(details);
    }
    for(const [version,value] of Object.entries(config.versions)){
      const section=document.createElement('section'),heading=document.createElement('h3'),pre=document.createElement('pre');
      heading.textContent=version.toUpperCase();pre.textContent=value.text;section.append(heading,pre);$('#helper-instructions').append(section);
    }
  }
  async function loadRecord(){
    const match=location.hash.match(/^#answer\/([a-f0-9-]{36})$/);if(!match)return;
    try{record=await api('/api/helper/answers/'+match[1]);renderRecord();}
    catch(error){$('#helper-error').hidden=false;$('#helper-error').textContent=error.message;}
  }
  $('#helper-form').addEventListener('submit',async event=>{
    event.preventDefault();if(pending||!config)return;
    const payload={question:$('#helper-question').value.trim(),source_text:$('#helper-source').value,version:$('#helper-version').value,language:ui.language};
    pending=true;$('#helper-submit').disabled=true;$('#helper-error').hidden=true;setStatus('pending');apply();
    try{
      record=await api('/api/helper/answers',payload);renderRecord();
      history.replaceState(null,'','#answer/'+record.id);
      setStatus(record.status==='completed'?'saved':'failed');
    }catch(error){$('#helper-error').hidden=false;$('#helper-error').textContent=error.message;setStatus(error.httpStatus>=400&&error.httpStatus<500?'rejected':'unknown');}
    finally{pending=false;$('#helper-submit').disabled=false;$('#helper-submit').textContent=t('submit');}
  });
  $('#helper-example').addEventListener('click',()=>{
    if(ui.language==='th'){
      $('#helper-source').value='ตัวอย่างสังเคราะห์ ไม่ใช่ผลวิจัยจริง\nDEMO.R1: การศึกษาเชิงสังเกตในผู้ใหญ่ 40 คน รายงานว่าผู้ที่ทำกิจกรรม A นอนนานกว่าเฉลี่ย 0.6 ชั่วโมง ไม่ได้รายงานช่วงความเชื่อมั่นหรือการปรับปัจจัยกวน';
      $('#helper-question').value='หลักฐานนี้พิสูจน์ว่า A ทำให้นอนดีขึ้นไหม และยังขาดข้อมูลอะไร?';
    }else{
      $('#helper-source').value='Synthetic teaching example; not real findings.\nDEMO.R1: An observational study of 40 adults reports 0.6 hours longer sleep with activity A. No confidence interval or confounder adjustment is reported.';
      $('#helper-question').value='Does this prove that A improves sleep? What information is missing?';
    }
    $('#helper-question').focus();
  });
  $('#helper-handoff').addEventListener('click',()=>{
    $('#helper-human').hidden=false;$('#helper-handoff').setAttribute('aria-expanded','true');$('#helper-review-packet').value=packet();
    $('#helper-human').scrollIntoView({behavior:'instant',block:'start'});$('#helper-review-packet').focus({preventScroll:true});
  });
  $('#helper-download-review').addEventListener('click',()=>download('openquest-human-review.txt',packet()));
  $('#helper-download').addEventListener('click',()=>{if(record)download('openquest-helper-'+record.id+'.json',JSON.stringify(record,null,2),'application/json');});
  window.addEventListener('research:preferences',apply);window.addEventListener('hashchange',loadRecord);
  document.addEventListener('DOMContentLoaded',apply);
  apply();
  (async()=>{
    try{
      config=await api('/api/helper/config');renderConfig();$('#helper-submit').disabled=false;setStatus('ready');
      $('#engine-status').textContent=ui.t('connected');await loadRecord();
    }catch(error){$('#helper-error').hidden=false;$('#helper-error').textContent=t('loadError')+' '+error.message;$('#engine-status').textContent=ui.t('disconnected');}
  })();
})();
