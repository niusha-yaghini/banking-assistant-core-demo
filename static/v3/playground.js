'use strict';
// M02 only: durable synthetic chat navigation, never model or bank execution.
const $ = id => document.getElementById(id);
const statusNode=$('v3-status'), environmentNode=$('v3-environment'), feedbackNode=$('v3-feedback'), refreshButton=$('v3-refresh');
const historyStatus=$('v3-history-status'), newChat=$('v3-new-chat'), chatList=$('v3-chat-list'), moreChats=$('v3-more-chats');
const rename=$('v3-rename'), titleInput=$('v3-title'), saveTitle=$('v3-save-title');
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
  deleteChat.disabled=!storageReady||!sessionReady||busy||!active;
  for(const button of chatList.querySelectorAll('button'))button.disabled=busy;
  moreChats.hidden=!nextCursor;
  moreChats.disabled=!storageReady||busy;
}
function clearSelection(){
  generation++;listGeneration++;active=null;conversations=[];nextCursor=null;olderCursor=null;
  rename.hidden=true;messageList.replaceChildren();older.hidden=true;
  $('chat-heading').textContent='گفت‌وگو با نیوشا'; $('v3-history').hidden=true; $('v3-empty').hidden=false;
  renderList();
}
function showError(error, target=historyStatus) {
  target.textContent=error.status===401?'Demo session expired. Refresh health to start a new session.':error.status===409?'Conversation changed. Open it again before saving.':error.status===503?'Storage unavailable. Check PostgreSQL and refresh health.':'Request failed. Please retry.';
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
function renderMessages(items,prepend=false){
  const nodes=items.map(item=>{const el=document.createElement('article');el.className='history-message '+(item.role==='user'?'user':'assistant');el.textContent=item.content;return el;});
  if(prepend)messageList.prepend(...nodes); else messageList.replaceChildren(...nodes);
}
async function openChat(id){
  const current=++generation;
  active=null; rename.hidden=true; renderList();
  $('v3-empty').hidden=true; $('v3-history').hidden=false; messageList.replaceChildren(); older.hidden=true; olderCursor=null;
  $('chat-heading').textContent='در حال بازیابی مکالمه…';chatStatus.textContent='در حال بازیابی مکالمه…';
  try{
    const [chat,data]=await Promise.all([api('/conversations/'+encodeURIComponent(id)),api('/conversations/'+encodeURIComponent(id)+'/messages?limit=30')]);
    if(current!==generation)return;
    active=chat; $('chat-heading').textContent=chat.title; titleInput.value=chat.title; rename.hidden=false;
    renderMessages(data.items); olderCursor=data.next_cursor; older.hidden=!olderCursor;
    chatStatus.textContent=data.items.length?'پیام‌های ذخیره‌شده؛ ارسال پیام از M03 فعال خواهد شد.':'این مکالمه هنوز پیامی ندارد. ارسال پیام از M03 فعال خواهد شد.';
    renderList();
  }catch(error){if(current===generation){$('chat-heading').textContent='گفت‌وگو با نیوشا';showError(error,chatStatus);}}
}
async function refreshHealth(){
  if(busy)return;
  refreshButton.disabled=true; statusNode.textContent='Checking…';
  try{
    const response=await fetch('/api/v3/health',{cache:'no-store',credentials:'same-origin'});
    if(![200,503].includes(response.status))throw new Error('Health unavailable');
    const data=await response.json();
    if(data.assistant_version!=='v3'||!['M01','M02'].includes(data.milestone)||!Object.hasOwn(messages,data.status))throw new Error('Invalid health response');
    statusNode.textContent=data.status;environmentNode.textContent=data.environment==='MOCK'?'MOCK':'—';
    storageReady=data.persistence_available===true; $('v3-storage').textContent=data.storage_status??'disabled'; $('v3-redis').textContent=data.redis_status??'disabled';
    feedbackNode.textContent=storageReady?'ذخیره‌سازی پایدار مکالمات آماده است.':messages[data.status];
    if(storageReady){
      try{const identity=await api('/demo-session',json('POST',{}));if(identity.new_identity)clearSelection();sessionReady=true;await loadChats();if(!active&&conversations.length)await openChat(conversations[0].conversation_id);}
      catch(error){sessionReady=false;showError(error);}
    }else{sessionReady=false;clearSelection();historyStatus.textContent='Enable M02 storage and run the migration.';}
  }catch{statusNode.textContent='unavailable';environmentNode.textContent='—';storageReady=false;sessionReady=false;clearSelection();$('v3-storage').textContent='unavailable';$('v3-redis').textContent='—';feedbackNode.textContent='دریافت وضعیت زیرساخت ممکن نیست.';}
  finally{refreshButton.disabled=false;setControls();}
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
  if(busy||!active||!sessionReady||!storageReady)return;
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
refreshButton.addEventListener('click',refreshHealth);refreshHealth();
