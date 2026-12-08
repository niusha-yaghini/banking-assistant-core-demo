'use strict';
// M08: persistent chat, scoped graph, semantic lab and read-only memory inspector.
const $ = id => document.getElementById(id);
const statusNode=$('v3-status'), environmentNode=$('v3-environment'), feedbackNode=$('v3-feedback'), refreshButton=$('v3-refresh');
const historyStatus=$('v3-history-status'), newChat=$('v3-new-chat'), chatList=$('v3-chat-list'), moreChats=$('v3-more-chats');
const rename=$('v3-rename'), titleInput=$('v3-title'), saveTitle=$('v3-save-title');
const composer=$('v3-message'), send=$('v3-send'), runStatus=$('v3-run-status'), runEvents=$('v3-run-events');
let agentReady=false, bankingReady=false, runPending=false, watcher=null, pendingDraft=null, inspectedRun=null, exporting=false;
const graph=window.NiushaGraph;
const mockData=$('v3-mock-data'), mockStatus=$('v3-mock-status'), mockRefresh=$('v3-mock-refresh');
const semanticLab=$('v3-semantic-lab'),semanticInput=$('v3-semantic-input'),semanticStatus=$('v3-semantic-status'),semanticJSON=$('v3-semantic-json');
let memoryReady=false,memorySerial=0;
let interactionReady=false,pendingInteractions=new Set(),interactionExpiryTimer=null;
const memoryPanel=$('v3-memory-panel'),memoryJSON=$('v3-memory-json'),memoryStatus=$('v3-memory-status'),memoryRefresh=$('v3-memory-refresh');
let computationReady=false,semanticReady=false,semanticBusy=false,semanticSerial=0,semanticPage=null;
const deleteChat=$('v3-delete-chat');
const messageList=$('v3-message-list'), older=$('v3-older'), chatStatus=$('v3-chat-status');
let active=null, conversations=[], nextCursor=null, olderCursor=null, generation=0, listGeneration=0, storageReady=false, sessionReady=false, busy=false;
const messages=Object.freeze({
  foundation_ready:'زیرساخت نسخه سوم آماده است.',
  disabled:'برای فعال کردن نسخه سوم، NIUSHA_V3_ENABLED=true را به فایل .env اضافه و سرور را مجدداً راه‌اندازی کن.',
  invalid_configuration:'تنظیمات V3 معتبر نیست. متغیرهای NIUSHA_V3_* را بررسی کن.',
  not_started:'زیرساخت نسخه سوم هنوز راه‌اندازی نشده است.',
  storage_unavailable:'PostgreSQL در دسترس نیست یا Migration انجام نشده است.'
});
async function api(path, options={}) {
  const response=await fetch('/api/v3'+path,{cache:'no-store',credentials:'same-origin',...options});
  if (!response.ok) { const error=new Error('Request failed'); error.status=response.status; throw error; }
  return response.json();
}
function json(method,body) { return {method,headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}; }
function setControls() {
  newChat.disabled=!storageReady||!sessionReady||busy;
  saveTitle.disabled=!storageReady||!sessionReady||busy||!active;
  deleteChat.disabled=!storageReady||!sessionReady||busy||!active||runPending;
  saveTitle.disabled=saveTitle.disabled||runPending;
  composer.disabled=!agentReady||!storageReady||!sessionReady||busy||!active||runPending;
  send.disabled=composer.disabled||!composer.value.trim();
  for(const button of chatList.querySelectorAll('button'))button.disabled=busy;
  for(const button of messageList.querySelectorAll('.inspect-run-button'))button.disabled=busy||runPending;
  if(interactionExpiryTimer!==null){clearTimeout(interactionExpiryTimer);interactionExpiryTimer=null;}
  let nextExpiry=Infinity;
  for(const fieldset of messageList.querySelectorAll('.interaction-fields')){
    const expiry=Date.parse(fieldset.dataset.expiresAt),expired=expiry<=Date.now();
    if(!expired&&pendingInteractions.has(fieldset.dataset.interactionId))nextExpiry=Math.min(nextExpiry,expiry);
    fieldset.disabled=!interactionReady||!active||busy||runPending||!pendingInteractions.has(fieldset.dataset.interactionId)||expired;
    const status=fieldset.parentElement.querySelector('.interaction-status');
    if(status)status.textContent=expired?'زمان این تعامل گذشته است.':!pendingInteractions.has(fieldset.dataset.interactionId)?'این تعامل دیگر فعال نیست.':'فقط ورودی آزمایشی؛ بدون اجرای مالی.';
  }
  if(Number.isFinite(nextExpiry))interactionExpiryTimer=setTimeout(setControls,Math.min(2147483647,Math.max(50,nextExpiry-Date.now()+20)));
  mockRefresh.disabled=!bankingReady||!active||!sessionReady;
  memoryPanel.hidden=!memoryReady;memoryRefresh.disabled=!memoryReady||!active||!sessionReady;
  semanticLab.hidden=!semanticReady;
  const semanticDisabled=!semanticReady||!active||!sessionReady||busy||semanticBusy;
  $('v3-semantic-query').disabled=semanticDisabled;
  $('v3-semantic-catalog').disabled=semanticDisabled;
  $('v3-semantic-next').disabled=semanticDisabled||!semanticPage;
  $('v3-compute-run').disabled=semanticDisabled||!computationReady;
  $('v3-compute-example').disabled=semanticDisabled||!computationReady;
  semanticInput.disabled=!semanticReady||!active||!sessionReady;
  moreChats.hidden=!nextCursor;
  moreChats.disabled=!storageReady||busy;
  $('v3-export-run').disabled=exporting||busy||runPending||!sessionReady||!active||inspectedRun?.chatId!==active.conversation_id;
  $('v3-export-conversation').disabled=exporting||busy||runPending||!sessionReady||!active||!agentReady;
}
function closeWatch(){if(watcher){watcher.close();watcher=null;}}
function resetSemantic(){
  semanticSerial++;semanticBusy=false;semanticPage=null;
  semanticStatus.textContent='Select a query.';semanticJSON.textContent='No query selected.';
}
function clearSelection(){
  resetMemory();resetSemantic();
  closeWatch();runPending=false;inspectedRun=null;$('v3-trace-feedback').textContent='';pendingDraft=null;composer.value='';runEvents.replaceChildren();runStatus.textContent='No run selected.';graph.reset();
  mockData.replaceChildren();mockStatus.textContent='Select a conversation to view mock data.';
  generation++;listGeneration++;active=null;pendingInteractions.clear();conversations=[];nextCursor=null;olderCursor=null;
  rename.hidden=true;messageList.replaceChildren();older.hidden=true;
  $('chat-heading').textContent='گفت‌وگو با نیوشا'; $('v3-history').hidden=true; $('v3-empty').hidden=false;
  renderList();
}
function showError(error, target=historyStatus) {
  target.textContent=error.status===401?'Demo session expired. Refresh health to start a new session.':error.status===409?'Conversation changed. Open it again before saving.':error.status===503?'Storage or agent unavailable. Check server and refresh health.':error.status===422?'متن نامعتبر یا حساس است. فقط داده آزمایشی وارد کنید.':'Request failed. Please retry.';
  if(error.status===401){sessionReady=false;clearSelection();historyStatus.textContent='Demo session expired. Refresh health.';setControls();}
}
function renderList() {
  chatList.replaceChildren();
  for(const chat of conversations){
    const button=document.createElement('button'); button.type='button'; button.dir='auto';
    button.setAttribute('aria-current',String(active?.conversation_id===chat.conversation_id));
    const title=document.createElement('span'); title.textContent=chat.title;
    const stamp=document.createElement('small'); stamp.textContent=new Date(chat.updated_at).toLocaleString('fa-IR');
    button.append(title,stamp); button.addEventListener('click',()=>{if(!busy)openChat(chat.conversation_id);}); chatList.append(button);
  }
  setControls();
}
async function loadChats(append=false) {
  const current=++listGeneration;
  const cursor=append?nextCursor:null;
  const data=await api('/conversations?limit=20'+(cursor?'&cursor='+encodeURIComponent(cursor):''));
  if(current!==listGeneration) return;
  conversations=append?[...conversations,...data.items.filter(item=>!conversations.some(x=>x.conversation_id===item.conversation_id))]:data.items;
  nextCursor=data.next_cursor; renderList();
  historyStatus.textContent=conversations.length?'Saved conversations · MOCK':'No saved conversations yet.';
}
// Render the backend's bounded pipe-table presentation as DOM text nodes only.
// Arbitrary Markdown/HTML remains plain text; never interpret it as markup.
function renderAssistantContent(el, content){
  const lines=content.split('\n');
  const cells=line=>{const t=line.trim();return t.startsWith('|')&&t.endsWith('|')?t.slice(1,-1).split('|').map(v=>v.trim()):null;};
  let i=0, plain=[];
  const flush=()=>{if(plain.length){el.append(document.createTextNode(plain.join('\n')+'\n'));plain=[];}};
  while(i<lines.length){
    const head=cells(lines[i]),rule=i+1<lines.length?cells(lines[i+1]):null;
    if(head&&head.length<=6&&head.every(Boolean)&&rule&&rule.length===head.length&&rule.every(v=>v==='---')){
      const rows=[];let end=i+2;
      while(end<lines.length&&rows.length<100){const row=cells(lines[end]);if(!row||row.length!==head.length)break;rows.push(row);end++;}
      if(rows.length){
        flush();const wrap=document.createElement('div'),table=document.createElement('table');wrap.className='response-table-wrap';table.className='response-table';
        const thead=document.createElement('thead'),tbody=document.createElement('tbody');
        const rowNode=(values,header)=>{const tr=document.createElement('tr');for(const value of values){const td=document.createElement(header?'th':'td');if(header)td.scope='col';td.textContent=value;tr.append(td);}return tr;};
        thead.append(rowNode(head,true));for(const row of rows)tbody.append(rowNode(row,false));table.append(thead,tbody);wrap.append(table);el.append(wrap);i=end;continue;
      }
    }
    plain.push(lines[i++]);
  }
  if(plain.length)el.append(document.createTextNode(plain.join('\n')));
}
// M10: every action is a fixed, same-origin typed event. Never execute a
// component callback or read endpoint/handler/financial authority from the model.
function renderInteraction(b, response){
  const kinds=['single_select','multi_select','action_buttons','form','text_input','amount_input','date_input','date_range_input'];
  const identifier=v=>typeof v==='string'&&/^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$/.test(v);
  if(!identifier(b.interaction_id)||!Array.isArray(response.interaction_refs)||response.interaction_refs.length!==1||response.interaction_refs[0]!==b.interaction_id||
     !Number.isSafeInteger(b.revision)||b.revision<0||!kinds.includes(b.kind)||!['collect','agent'].includes(b.continuation)||typeof b.prompt!=='string'||
     typeof b.expires_at!=='string'||!Number.isFinite(Date.parse(b.expires_at))||!Array.isArray(b.options)||!Array.isArray(b.fields)||b.options.length>12||b.fields.length>6)throw new Error('Invalid interaction');
  const selection=['single_select','multi_select','action_buttons'].includes(b.kind);
  if(selection?(!b.options.length||b.fields.length):(!b.fields.length||b.options.length))throw new Error('Invalid interaction shape');
  if(!selection&&b.kind!=='form'&&(b.fields.length!==1||b.fields[0].kind+'_input'!==b.kind))throw new Error('Invalid input shape');
  const draftValues=b.draft_values??{};
  if(!draftValues||typeof draftValues!=='object'||Array.isArray(draftValues)||Object.keys(draftValues).some(k=>!b.fields.some(f=>f.field_id===k)))throw new Error('Invalid draft');
  const ids=new Set([b.interaction_id]);
  const validateId=id=>{if(!identifier(id)||ids.has(id))throw new Error('Duplicate interaction ID');ids.add(id);};
  const wrap=document.createElement('section');wrap.className='response-interaction';
  const form=document.createElement('form'),fieldset=document.createElement('fieldset'),legend=document.createElement('legend');
  legend.textContent=b.prompt;fieldset.className='interaction-fields';fieldset.dataset.interactionId=b.interaction_id;fieldset.dataset.expiresAt=b.expires_at;
  fieldset.disabled=true;fieldset.append(legend);form.append(fieldset);
  const status=document.createElement('small');status.className='interaction-status';status.textContent='در انتظار بررسی وضعیت تعامل…';
  const error=document.createElement('div');error.className='interaction-error';error.setAttribute('role','status');
  const actionRow=document.createElement('div');actionRow.className='interaction-actions';
  const choices=[],inputs=[];let draft=null;
  const submit=async(action,selected=[],values={},clear_fields=[])=>{
    if(fieldset.disabled||!active||busy||runPending||Date.parse(b.expires_at)<=Date.now())return;
    const event={action,selected,values,clear_fields,revision:b.revision};const key=JSON.stringify(event);
    if(!draft||draft.key!==key)draft={key,id:clientId()};
    error.textContent='';
    try{await submitInteraction(b,{...event,client_event_id:draft.id});}
    catch(e){error.textContent=e.status===422?'ورودی معتبر نیست؛ نوع، مقدار و فیلدهای ضروری را بررسی کنید.':e.status===409?'این تعامل تغییر کرده یا دیگر فعال نیست.':'ثبت ورودی ناموفق بود؛ دوباره تلاش کنید.';}
  };
  if(selection){
    for(const option of b.options){
      if(!option||typeof option.label!=='string')throw new Error('Invalid option');validateId(option.option_id);
      if(b.kind==='action_buttons'){
        const button=document.createElement('button');button.type='button';button.textContent=option.label;button.addEventListener('click',()=>void submit('submit',[option.option_id]));fieldset.append(button);
      }else{
        const label=document.createElement('label'),input=document.createElement('input');label.className='interaction-option';
        input.type=b.kind==='multi_select'?'checkbox':'radio';input.name=b.interaction_id;input.value=option.option_id;input.required=b.kind==='single_select';
        label.append(input,document.createTextNode(option.label));fieldset.append(label);choices.push(input);
      }
    }
  }else{
    for(const field of b.fields){
      if(!field||typeof field.label!=='string'||typeof field.required!=='boolean'||!['text','amount','date','date_range'].includes(field.kind)||
        (field.kind==='amount'?!['IRR','TOMAN'].includes(field.unit):field.unit!==null))throw new Error('Invalid field');validateId(field.field_id);
      const label=document.createElement('label');label.className='interaction-input-label';label.textContent=field.label+(field.kind==='amount'?' ('+(field.unit==='IRR'?'ریال':'تومان')+')':'')+(field.required?' *':'');
      const makeInput=(type)=>{const input=document.createElement('input');input.type=type;input.required=field.required;if(type==='date'){input.min='1900-01-01';input.max='2100-12-31';}else if(type==='number'){input.min='1';input.max='1000000000000';input.step='1';input.inputMode='numeric';}else input.maxLength=480;return input;};
      const input=makeInput(field.kind==='amount'?'number':field.kind==='text'?'text':'date');
      if(field.kind==='date_range'){
        const start=document.createElement('label'),end=document.createElement('label'),second=makeInput('date');start.textContent='از';end.textContent='تا';start.append(input);end.append(second);const pair=document.createElement('div');pair.className='interaction-date-range';pair.append(start,end);fieldset.append(label,pair);
        if(Object.hasOwn(draftValues,field.field_id)){const v=draftValues[field.field_id];if(!v||typeof v.start!=='string'||typeof v.end!=='string')throw new Error('Invalid date range draft');input.value=v.start;second.value=v.end;}
        inputs.push({field,input,second});
      }else{
        if(Object.hasOwn(draftValues,field.field_id)){const v=draftValues[field.field_id];if(field.kind==='amount'?!Number.isSafeInteger(v):typeof v!=='string')throw new Error('Invalid draft value');input.value=String(v);}
        label.append(input);fieldset.append(label);inputs.push({field,input});
      }
    }
  }
  const gather=(action)=>{
    if(fieldset.disabled||(action==='submit'&&!form.reportValidity()))return;
    const selected=choices.filter(c=>c.checked).map(c=>c.value),values={},clearFields=[];
    if(selection&&!selected.length){error.textContent='حداقل یک گزینه انتخاب کنید.';return;}
    for(const {field,input,second} of inputs){
      if(!input.value&&!second?.value){if(Object.hasOwn(draftValues,field.field_id))clearFields.push(field.field_id);continue;}
      if(field.kind==='date_range'){
        if(!input.value||!second.value||input.value>second.value){error.textContent='بازه تاریخ معتبر نیست.';return;}values[field.field_id]={start:input.value,end:second.value};
      }else if(field.kind==='amount'){
        const amount=Number(input.value);if(!Number.isSafeInteger(amount)||amount<1||amount>1000000000000){error.textContent='مبلغ صحیح و معتبر وارد کنید.';return;}values[field.field_id]=amount;
      }else values[field.field_id]=input.value;
    }
    if(!selected.length&&!Object.keys(values).length&&!clearFields.length){error.textContent='حداقل یک مقدار وارد کنید.';return;}
    void submit(action,selected,values,clearFields);
  };
  if(b.kind!=='action_buttons'){
    const send=document.createElement('button');send.type='submit';send.textContent=b.continuation==='agent'?'ثبت و ادامه':'ثبت ورودی';actionRow.append(send);
  }
  if(!selection&&b.revision<24){const save=document.createElement('button');save.type='button';save.textContent='ذخیره پیش‌نویس';save.addEventListener('click',()=>gather('revise'));actionRow.append(save);}
  const cancel=document.createElement('button');cancel.type='button';cancel.textContent='لغو';cancel.addEventListener('click',()=>void submit('cancel'));actionRow.append(cancel);fieldset.append(actionRow);
  form.addEventListener('submit',event=>{event.preventDefault();gather('submit');});
  wrap.append(form,status,error);return wrap;
}

async function submitInteraction(block,event){
  if(!active||busy||runPending||!pendingInteractions.has(block.interaction_id))return;
  const chat=active;busy=true;setControls();
  try{
    const path='/conversations/'+encodeURIComponent(chat.conversation_id)+'/interactions/'+encodeURIComponent(block.interaction_id)+'/events';
    const run=await api(path,json('POST',{...event,expected_version:chat.state_version}));
    await openChat(chat.conversation_id);
    if(!watcher&&active?.conversation_id===chat.conversation_id)watchRun(chat.conversation_id,run.run_id,runPending);
    await loadChats();
  }catch(e){
    if(e.status===409){await openChat(chat.conversation_id);chatStatus.textContent='تعامل دیگر فعال نیست یا وضعیت مکالمه تغییر کرده است.';}
    else showError(e,chatStatus);
    throw e;
  }finally{busy=false;setControls();}
}

// M09: render only versioned backend-owned informational snapshots. Never
// interpret model text, component values or labels as HTML, scripts or events.
function renderResponseSnapshot(el, response){
  if(!response||response.schema_version!==1||response.component_version!==1||!Array.isArray(response.blocks)||!response.blocks.length||response.blocks.length>256)return false;
  const frag=document.createDocumentFragment();
  const textNode=(tag,value,cls)=>{if(typeof value!=='string')throw new Error('Invalid response text');const e=document.createElement(tag);if(cls)e.className=cls;e.textContent=value;return e;};
  const table=(headers,rows)=>{
    if(!Array.isArray(headers)||!headers.length||headers.length>6||!Array.isArray(rows)||!rows.length||rows.length>100||!rows.every(r=>Array.isArray(r)&&r.length===headers.length))throw new Error('Invalid response collection');
    const wrap=document.createElement('div'),t=document.createElement('table'),head=document.createElement('thead'),body=document.createElement('tbody');wrap.className='response-table-wrap';t.className='response-table';
    const row=(values,isHeader)=>{const tr=document.createElement('tr');for(const v of values){const td=textNode(isHeader?'th':'td',v);if(isHeader)td.scope='col';tr.append(td);}return tr;};
    head.append(row(headers,true));for(const r of rows)body.append(row(r,false));t.append(head,body);wrap.append(t);return wrap;
  };
  const svgNode=(tag,attrs={},value)=>{const e=document.createElementNS('http://www.w3.org/2000/svg',tag);for(const [k,v] of Object.entries(attrs))e.setAttribute(k,String(v));if(value!==undefined)e.textContent=value;return e;};
  try{
    for(const b of response.blocks){
      if(!b||typeof b.type!=='string')throw new Error('Invalid response block');
      if(['text','heading','summary'].includes(b.type))frag.append(textNode(b.type==='heading'?'h3':'div',b.content,'response-'+b.type));
      else if(b.type==='divider')frag.append(document.createElement('hr'));
      else if(b.type==='interaction')frag.append(renderInteraction(b,response));
      else if(b.type==='metric'||b.type==='progress'){
        const box=document.createElement('div');box.className='response-metric';box.append(textNode('div',b.label,'response-metric-label'),textNode('strong',b.value));
        if(b.type==='progress'){
          if(!Number.isInteger(b.basis_points)||b.basis_points<0||b.basis_points>10000)throw new Error('Invalid progress');
          const p=document.createElement('progress');p.max=10000;p.value=b.basis_points;p.setAttribute('aria-label',b.label);box.append(p);
        }
        frag.append(box);
      }else if(['table','list','key_value','collapsible'].includes(b.type)){
        // Validate the same rectangular collection even when its visual layout differs.
        const rendered=table(b.headers,b.rows);
        if(b.type==='table')frag.append(rendered);
        else if(b.type==='collapsible'){
          const details=document.createElement('details');details.className='response-details';details.open=true;details.append(textNode('summary','نمایش جزئیات'),rendered);frag.append(details);
        }else if(b.type==='key_value'){
          if(b.headers.length!==2)throw new Error('Invalid key/value');
          const dl=document.createElement('dl');dl.className='response-key-values';for(const r of b.rows)dl.append(textNode('dt',r[0]),textNode('dd',r[1]));frag.append(dl);
        }else{
          const ul=document.createElement('ul');ul.className='response-list';for(const r of b.rows)ul.append(textNode('li',r.map((v,i)=>b.headers[i]+': '+v).join('؛ ')));frag.append(ul);
        }
      }else if(b.type==='chart'){
        if(!['bar','line'].includes(b.chart_type)||!Array.isArray(b.points)||!b.points.length||b.points.length>100)throw new Error('Invalid chart');
        const points=b.points,rows=points.map(p=>[p.label,p.value]);
        const nums=points.map(p=>{if(typeof p.number!=='string'||! /^-?(?:0|[1-9][0-9]{0,18})(?:\.[0-9]{1,6})?$/.test(p.number))throw new Error('Invalid chart number');const n=Number(p.number);if(!Number.isFinite(n))throw new Error('Invalid chart number');return n;});
        const figure=document.createElement('figure');figure.className='response-chart';figure.append(textNode('figcaption',b.y_label+' — '+b.x_label));
        // Numeric conversion is ONLY for geometry. All displayed values are exact
        // backend-formatted strings; no sums, ratios or currency conversion in JS.
        const w=Math.max(340,points.length*32+56),h=180,lo=Math.min(0,...nums),hi=Math.max(0,...nums),range=hi-lo||1;
        const y=n=>14+(hi-n)/range*136,step=(w-48)/points.length,x=i=>24+step*(i+.5);
        const scroll=document.createElement('div');scroll.className='response-chart-scroll';
        const svg=svgNode('svg',{viewBox:`0 0 ${w} ${h}`,width:w,height:h,role:'img','aria-label':b.y_label});
        svg.append(svgNode('line',{x1:20,x2:w-14,y1:y(0),y2:y(0),stroke:'currentColor','stroke-opacity':'.35'}));
        if(b.chart_type==='line')svg.append(svgNode('polyline',{points:nums.map((n,i)=>`${x(i)},${y(n)}`).join(' '),fill:'none',stroke:'#168579','stroke-width':2}));
        nums.forEach((n,i)=>{
          const mark=b.chart_type==='bar'?svgNode('rect',{x:x(i)-Math.min(step*.32,18),y:Math.min(y(n),y(0)),width:Math.min(step*.64,36),height:Math.abs(y(n)-y(0)),fill:'#168579',rx:2}):svgNode('circle',{cx:x(i),cy:y(n),r:3,fill:'#168579'});
          mark.append(svgNode('title',{},points[i].label+' — '+points[i].value));svg.append(mark);
          if(i===0||i===nums.length-1||i%Math.max(1,Math.ceil(nums.length/6))===0)svg.append(svgNode('text',{x:x(i),y:171,'text-anchor':'middle','font-size':9,fill:'currentColor'},points[i].label.length>14?points[i].label.slice(0,13)+'…':points[i].label));
        });
        scroll.append(svg);figure.append(scroll);if(b.chart_type==='line')figure.append(textNode('small','محور افقی ترتیب رکوردها را نشان می‌دهد، نه فاصله زمانی.'));figure.append(table([b.x_label,b.y_label],rows));frag.append(figure);
      }else throw new Error('Unsupported response block');
    }
  }catch(_){return false;}
  el.append(frag);return true;
}
function renderMessages(items,prepend=false){
  const scroll=$('v3-history'),beforeHeight=scroll.scrollHeight,beforeTop=scroll.scrollTop;
  const nodes=items.map(item=>{
    const group=document.createElement('div'),el=document.createElement('article');el.className='history-message '+(item.role==='user'?'user':'assistant');if(item.role==='assistant'){if(!renderResponseSnapshot(el,item.response))renderAssistantContent(el,item.content);}else el.textContent=item.content;group.append(el);
    if(item.run_id&&item.role==='user'){
      const inspect=document.createElement('button');inspect.type='button';inspect.className='inspect-run-button';inspect.textContent='Inspect run';
      inspect.disabled=busy||runPending;inspect.addEventListener('click',()=>{if(!active||busy||runPending)return;runEvents.replaceChildren();graph.reset();graph.changeTab('graph');watchRun(active.conversation_id,item.run_id,false);});group.append(inspect);
    }
    return group;
  });
  if(prepend){messageList.prepend(...nodes);scroll.scrollTop=beforeTop+scroll.scrollHeight-beforeHeight;}
  else{messageList.replaceChildren(...nodes);scroll.scrollTop=scroll.scrollHeight;requestAnimationFrame(()=>{scroll.scrollTop=scroll.scrollHeight;});}
  setControls();
}
function renderMock(snapshot){
  mockData.replaceChildren();
  const labels={customer:'Customer',accounts:'Accounts',cards:'Cards',transactions:'Transactions',loans:'Loans',installments:'Installments'};
  const fieldLabel=k=>k.replaceAll('_',' ');
  for(const [key,label] of Object.entries(labels)){
    const result=snapshot.entities?.[key];if(!result||!Array.isArray(result.items))continue;
    const section=document.createElement('details'),summary=document.createElement('summary');summary.textContent=label+' · '+result.count;section.append(summary);
    if(result.coverage&&!result.coverage.complete){const coverage=document.createElement('p');coverage.className='mock-coverage';coverage.textContent='Partial sample: '+result.coverage.from+' — '+result.coverage.to;section.append(coverage);}
    for(const row of result.items){const block=document.createElement('div');block.className='mock-row';const list=document.createElement('dl');
      for(const [field,value] of Object.entries(row)){const dt=document.createElement('dt'),dd=document.createElement('dd');dt.textContent=fieldLabel(field);dd.textContent=typeof value==='number'?value.toLocaleString('en-US'):String(value);list.append(dt,dd);}
      block.append(list);section.append(block);
    }
    if(result.summary){const p=document.createElement('p');p.textContent='Total: '+result.summary.total_balance_toman.toLocaleString('en-US')+' toman';section.append(p);}
    const raw=document.createElement('details'),rawTitle=document.createElement('summary'),pre=document.createElement('pre');rawTitle.textContent='Raw API JSON';pre.textContent=JSON.stringify(result,null,2);raw.append(rawTitle,pre);section.append(raw);mockData.append(section);
  }
  mockStatus.textContent='Synthetic dataset · Read only · IRR / toman';
}
async function loadBankData(id,current=generation){
  mockData.replaceChildren();
  if(!bankingReady){mockStatus.textContent='Mock banking is disabled.';return;}
  if(!id){mockStatus.textContent='Select a conversation to view mock data.';return;}
  mockStatus.textContent='Loading synthetic bank data…';
  try{const snapshot=await api('/conversations/'+encodeURIComponent(id)+'/mock-banking');if(current===generation&&active?.conversation_id===id)renderMock(snapshot);}
  catch{if(current===generation&&active?.conversation_id===id)mockStatus.textContent='Mock data unavailable. Refresh to retry.';}
}
async function openChat(id,inspect=true){
  resetMemory();closeWatch();runPending=false;pendingInteractions.clear();
  if(inspect){inspectedRun=null;$('v3-trace-feedback').textContent='';runEvents.replaceChildren();runStatus.textContent='No run selected.';graph.reset();}
  if(active?.conversation_id!==id){composer.value='';pendingDraft=null;resetSemantic();}
  resetSemantic();
  const current=++generation;
  active=null; rename.hidden=true; renderList();mockData.replaceChildren();mockStatus.textContent='Loading conversation…';
  $('v3-empty').hidden=true; $('v3-history').hidden=false; messageList.replaceChildren(); older.hidden=true; olderCursor=null;
  $('chat-heading').textContent='در حال بازیابی مکالمه…';chatStatus.textContent='در حال بازیابی مکالمه…';
  try{
    const path='/conversations/'+encodeURIComponent(id);
    const state=await api(path+'/state');
    const [chat,data]=await Promise.all([api(path),api(path+'/messages?limit=30')]);
    if(current!==generation)return;
    active=chat; $('chat-heading').textContent=chat.title; titleInput.value=chat.title; rename.hidden=false;
    // State and chat versions must agree before controls become enabled.
    pendingInteractions=new Set(state.version===chat.state_version&&Array.isArray(state.pending_interaction_refs)?state.pending_interaction_refs:[]);
    runPending=Boolean(state.active_run_ref);
    renderMessages(data.items); olderCursor=data.next_cursor; older.hidden=!olderCursor;
    chatStatus.textContent=runPending?'در حال پردازش درخواست…':agentReady?(data.items.length?'':'این مکالمه هنوز پیامی ندارد.'):'Agent فعال نیست.';
    if(agentReady && (inspect || state.active_run_ref)){
      const lastRun=state.active_run_ref||data.items.at(-1)?.run_id;
      if(lastRun)watchRun(id,lastRun,Boolean(state.active_run_ref)||data.items.at(-1)?.role==='user');
    }
    renderList();
    void loadBankData(id,current);
    if(memoryPanel.open)void loadMemory();
  }catch(error){if(current===generation){$('chat-heading').textContent='گفت‌وگو با نیوشا';showError(error,chatStatus);}}
}
async function refreshHealth(){
  if(busy)return;
  busy=true;setControls();refreshButton.disabled=true; statusNode.textContent='Checking…';
  try{
    const response=await fetch('/api/v3/health',{cache:'no-store',credentials:'same-origin'});
    if(![200,503].includes(response.status))throw new Error('Health unavailable');
    const data=await response.json();
    if(data.assistant_version!=='v3'||!['M01','M02','M03','M04','M05','M06','M07','M08','M09','M10'].includes(data.milestone)||!Object.hasOwn(messages,data.status))throw new Error('Invalid health response');
    $('v3-version').textContent='V3 · '+data.milestone;agentReady=data.agent_available===true; $('v3-agent').textContent=agentReady?'Runtime ready':'Disabled / unavailable';$('v3-provider').textContent=data.provider??'—';bankingReady=data.banking_available===true;semanticReady=data.semantic_query_available===true;computationReady=data.computation_available===true;memoryReady=data.memory_available===true;interactionReady=data.interaction_available===true;$('v3-banking').textContent=bankingReady?'MOCK · read only':'Disabled / unavailable';
    $('v3-context-profile').textContent=data.context_profile??'—';$('v3-tool-catalog').textContent=data.tool_catalog_mode??'—';
    statusNode.textContent=data.status;environmentNode.textContent=data.environment==='MOCK'?'MOCK':'—';
    storageReady=data.persistence_available===true; $('v3-storage').textContent=data.storage_status??'disabled'; $('v3-redis').textContent=data.redis_status??'disabled';
    feedbackNode.textContent=storageReady?'ذخیره‌سازی پایدار مکالمات آماده است.':messages[data.status];
    if(storageReady){
      try{const identity=await api('/demo-session',json('POST',{}));if(identity.new_identity)clearSelection();sessionReady=true;await loadChats();if(active)await openChat(active.conversation_id);else if(conversations.length)await openChat(conversations[0].conversation_id);}
      catch(error){sessionReady=false;showError(error);}
    }else{sessionReady=false;clearSelection();historyStatus.textContent='Enable M02 storage and run the migration.';}
  }catch{$('v3-context-profile').textContent='—';$('v3-tool-catalog').textContent='—';agentReady=false;bankingReady=false;semanticReady=false;computationReady=false;$('v3-banking').textContent='Unavailable';$('v3-agent').textContent='Unavailable';statusNode.textContent='unavailable';environmentNode.textContent='—';storageReady=false;sessionReady=false;clearSelection();$('v3-storage').textContent='unavailable';$('v3-redis').textContent='—';feedbackNode.textContent='دریافت وضعیت زیرساخت ممکن نیست.';}
  finally{busy=false;refreshButton.disabled=false;setControls();}
}
newChat.addEventListener('click',async()=>{
  if(busy||!sessionReady)return;busy=true;setControls();
  try{const chat=await api('/conversations',json('POST',{}));await loadChats();await openChat(chat.conversation_id);}
  catch(error){showError(error);}finally{busy=false;setControls();}
});
moreChats.addEventListener('click',async()=>{if(busy||!nextCursor)return;busy=true;setControls();try{await loadChats(true);}catch(error){showError(error);}finally{busy=false;setControls();}});
saveTitle.addEventListener('click',async()=>{
  if(busy||!active)return;const chat=active;const current=generation;busy=true;setControls();
  try{const updated=await api('/conversations/'+encodeURIComponent(chat.conversation_id),json('PATCH',{title:titleInput.value,expected_version:chat.state_version}));await loadChats();if(current===generation)await openChat(updated.conversation_id);}
  catch(error){showError(error);}finally{busy=false;setControls();}
});
deleteChat.addEventListener('click',async()=>{
  if(busy||!active||runPending||!sessionReady||!storageReady)return;
  const chat=active;
  if(!window.confirm('این مکالمه از تاریخچه حذف شود؟'))return;
  busy=true;setControls();
  try{
    await api('/conversations/'+encodeURIComponent(chat.conversation_id)+'?expected_version='+encodeURIComponent(chat.state_version),{method:'DELETE'});
    clearSelection();
    await loadChats();
    if(conversations.length)await openChat(conversations[0].conversation_id);
    historyStatus.textContent='Conversation deleted.';
  }catch(error){showError(error);}
  finally{busy=false;setControls();}
});
older.addEventListener('click',async()=>{
  if(!active||!olderCursor)return;const current=generation;const id=active.conversation_id;older.disabled=true;
  try{const data=await api('/conversations/'+encodeURIComponent(id)+'/messages?limit=30&cursor='+encodeURIComponent(olderCursor));if(current===generation){renderMessages(data.items,true);olderCursor=data.next_cursor;older.hidden=!olderCursor;}}
  catch(error){if(current===generation)showError(error,chatStatus);}finally{older.disabled=false;}
});
function watchRun(chatId,runId,refreshOnEnd){
  closeWatch();
  const current=generation;
  inspectedRun={chatId,runId};$('v3-trace-feedback').textContent='';setControls();
  const base='/api/v3/conversations/'+encodeURIComponent(chatId)+'/runs/'+encodeURIComponent(runId);
  runStatus.textContent='Run: '+runId+' · Connecting…';
  const source=new EventSource(base+'/events');watcher=source;
  let failures=0,lastSequence=0;
  const valid=()=>current===generation&&watcher===source;
  source.onopen=()=>{if(valid())failures=0;};
  source.addEventListener('progress',event=>{
    if(!valid())return;
    const item=JSON.parse(event.data);
    if(item.sequence<=lastSequence)return;lastSequence=item.sequence;
    const li=document.createElement('li');
    graph.event(item);
    if(['LLM_INPUT_CAPTURED','LLM_OUTPUT_CAPTURED'].includes(item.type))return;
    const details=Object.entries(item.payload||{}).filter(([k,v])=>!['node_id','node_type','parents','data_parents','tool_call','observation'].includes(k)&&typeof v!=='object').map(([k,v])=>k+': '+String(v)).join(' · ');
    li.textContent=item.type+(details?' · '+details:'');runEvents.append(li);
    if(runEvents.children.length>100)runEvents.firstElementChild.remove();
    runStatus.textContent='Run: '+runId+' · '+item.type;
    if(runPending)chatStatus.textContent=item.type==='RUN_QUEUED'?'در صف پردازش…':'در حال پردازش درخواست…';
  });
  source.addEventListener('end',async event=>{
    if(!valid())return;const result=JSON.parse(event.data);closeWatch();runPending=false;
    runStatus.textContent='Run: '+runId+' · '+result.status+(result.termination_reason?' · '+result.termination_reason:'');
    if(refreshOnEnd){
      await openChat(chatId,false);
      if(active?.conversation_id===chatId){chatStatus.textContent=result.status==='COMPLETED'?(result.termination_reason==='VERIFIED_EVIDENCE_FALLBACK'?'پاسخ کامل تأیید نشد؛ نتیجه معتبر موجود ذخیره شد.':'پاسخ ذخیره شد.'):'درخواست تکمیل نشد: '+(result.termination_reason||result.status);}
      try{await loadChats();}catch(error){showError(error);}
    }else if(active?.conversation_id===chatId && result.status!=='COMPLETED'){
      chatStatus.textContent='آخرین درخواست تکمیل نشد: '+(result.termination_reason||result.status);
    }
    setControls();
  });
  source.addEventListener('unavailable',()=>{if(valid()){closeWatch();runStatus.textContent='Run status unavailable. Refresh health.';chatStatus.textContent='وضعیت اجرا نامشخص است؛ Refresh health را بزنید.';}});
  source.onerror=()=>{if(!valid())return;if(++failures>=3){closeWatch();runStatus.textContent='Event stream unavailable. Refresh health.';chatStatus.textContent='ارتباط با رویدادها قطع شد؛ Refresh health را بزنید.';}else{runStatus.textContent='Reconnecting…';}};
}
async function exportTrace(runOnly){
  if(exporting||!active||!sessionReady)return;
  const chatId=active.conversation_id, run=inspectedRun;
  if(runOnly&&run?.chatId!==chatId)return;
  const current=generation, feedback=$('v3-trace-feedback');
  exporting=true;setControls();feedback.textContent='Preparing trace…';
  try{
    const path='/conversations/'+encodeURIComponent(chatId)+(runOnly?'/runs/'+encodeURIComponent(run.runId):'')+'/trace';
    const data=await api(path);
    if(current!==generation||active?.conversation_id!==chatId||(runOnly&&inspectedRun?.runId!==run.runId))return;
    const blob=new Blob([JSON.stringify(data,null,2)],{type:'application/json'}),url=URL.createObjectURL(blob);
    const a=document.createElement('a');a.href=url;a.download='niusha-v3-'+(runOnly?'run-'+run.runId:'conversation-'+chatId)+'.json';document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
    feedback.textContent='Trace exported. Review synthetic data before sharing.';
  }catch(error){if(current===generation)feedback.textContent=error.status===413?'Trace exceeds export limits. Export one run instead.':'Trace export failed. Refresh health or inspect the run again.';}
  finally{exporting=false;setControls();}
}
$('v3-export-run').addEventListener('click',()=>exportTrace(true));
$('v3-export-conversation').addEventListener('click',()=>exportTrace(false));
function clientId(){const bytes=new Uint8Array(16);crypto.getRandomValues(bytes);return Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join('');}
async function submitMessage(){
  if(send.disabled||!active)return;
  const chat=active,content=composer.value;
  if(!pendingDraft||pendingDraft.chatId!==chat.conversation_id||pendingDraft.content!==content){pendingDraft={chatId:chat.conversation_id,content,id:clientId()};}
  const draft=pendingDraft;
  busy=true;setControls();
  try{
    const run=await api('/conversations/'+encodeURIComponent(chat.conversation_id)+'/messages',json('POST',{content,client_message_id:draft.id,expected_version:chat.state_version}));
    composer.value='';pendingDraft=null;
    await openChat(chat.conversation_id);
    // If run completed between admission and read, historical inspection still shows its events.
    if(!watcher&&active?.conversation_id===chat.conversation_id)watchRun(chat.conversation_id,run.run_id,runPending);
    await loadChats();
  }catch(error){
    showError(error,chatStatus);
    if(error.status===409){await openChat(chat.conversation_id);if(active?.conversation_id===chat.conversation_id){composer.value=content;pendingDraft=draft;chatStatus.textContent='وضعیت مکالمه تغییر کرده است. وضعیت را بررسی کنید.';}}
  }finally{busy=false;setControls();}
}
composer.addEventListener('input',setControls);
composer.addEventListener('keydown',event=>{if(event.key==='Enter'&&!event.shiftKey&&!event.isComposing){event.preventDefault();submitMessage();}});
send.addEventListener('click',submitMessage);
mockRefresh.addEventListener('click',()=>{if(active&&bankingReady)void loadBankData(active.conversation_id);});
async function semanticAction(mode){
  if(!active||!semanticReady||!sessionReady||busy||semanticBusy||(mode==='compute'&&!computationReady))return;
  const chat=active.conversation_id,current=generation,serial=++semanticSerial;
  const path='/conversations/'+encodeURIComponent(chat)+'/semantic-banking';
  const valid=()=>serial===semanticSerial&&current===generation&&active?.conversation_id===chat;
  let args;
  try{
    args=mode==='next'&&semanticPage?{...semanticPage.args,cursor:semanticPage.cursor}:JSON.parse(semanticInput.value);
    if(!args||typeof args!=='object'||Array.isArray(args))throw new Error('Invalid query');
  }catch{semanticStatus.textContent='Invalid JSON object.';semanticPage=null;setControls();return;}
  semanticBusy=true;semanticPage=null;setControls();semanticStatus.textContent='Reading synthetic data…';
  try{
    const result=mode==='catalog'?await api(path+'/catalog'+(args.entity?'?entity='+encodeURIComponent(args.entity):'')):
      await api(path+(mode==='compute'?'/compute':'/query'),json('POST',args));
    if(!valid())return;
    semanticJSON.textContent=JSON.stringify(result,null,2);
    semanticStatus.textContent=mode==='catalog'?'Catalog version '+result.catalog_version:
      mode==='compute'?result.status+' · '+result.operation+' · '+result.input_count+' input rows · '+(result.complete?'snapshot':'partial coverage'):
      result.count+' rows · '+result.page.total_matches+' matching · '+(result.coverage.complete?'snapshot':'partial coverage');
    if(mode!=='catalog'&&mode!=='compute'&&result.page?.next_cursor){const next={...args};delete next.cursor;semanticPage={args:next,cursor:result.page.next_cursor};}
  }catch(error){if(valid()){semanticJSON.textContent='No result.';semanticStatus.textContent='Query rejected ('+(error.status??'network')+'). Check schema, scope or cursor.';}}
  finally{if(valid()){semanticBusy=false;setControls();}}
}
semanticInput.addEventListener('input',()=>{resetSemantic();setControls();});
$('v3-semantic-query').addEventListener('click',()=>void semanticAction('query'));
$('v3-compute-run').addEventListener('click',()=>void semanticAction('compute'));
$('v3-compute-example').addEventListener('click',()=>{semanticInput.value=JSON.stringify({query:{entity:'transactions',filter:{field:'direction',op:'EQ',value:'DEBIT'}},operation:'SUM',field:'amount_rial',group_by:['category']},null,2);resetSemantic();setControls();});
$('v3-semantic-catalog').addEventListener('click',()=>void semanticAction('catalog'));
$('v3-semantic-next').addEventListener('click',()=>{if(semanticPage)void semanticAction('next');});
for(const button of document.querySelectorAll('[data-mobile-view]'))button.addEventListener('click',()=>{
  document.querySelector('.workspace').dataset.mobilePanel=button.dataset.mobileView;
  for(const item of document.querySelectorAll('[data-mobile-view]'))item.setAttribute('aria-pressed',String(item===button));
});
function resetMemory(){memorySerial++;memoryStatus.textContent='Select a conversation.';memoryJSON.textContent='No state selected.';}
async function loadMemory(){
  const id=active?.conversation_id,serial=++memorySerial,current=generation;
  if(!id||!memoryReady||!sessionReady)return;
  memoryStatus.textContent='Loading durable memory…';
  const valid=()=>serial===memorySerial&&current===generation&&active?.conversation_id===id;
  try{
    const data=await api('/conversations/'+encodeURIComponent(id)+'/memory');
    if(!valid())return;
    memoryJSON.textContent=JSON.stringify(data,null,2);
    memoryStatus.textContent='Version '+data.version+' · '+data.task_records.length+' tasks · '+data.presentations.length+' presentations · '+data.facts.length+' entity facts · '+data.notes.length+' notes';
  }catch(error){if(valid()){memoryJSON.textContent='No result.';memoryStatus.textContent='Memory unavailable ('+(error.status??'network')+').';}}
}
memoryRefresh.addEventListener('click',()=>void loadMemory());
memoryPanel.addEventListener('toggle',()=>{if(memoryPanel.open)void loadMemory();});
refreshButton.addEventListener('click',refreshHealth);refreshHealth();
