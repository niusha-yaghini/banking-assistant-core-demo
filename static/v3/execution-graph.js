'use strict';
/* M04 graph: render only persisted backend nodes, edges and status events. */
(() => {
  const $ = id => document.getElementById(id);
  const svg=$('v3-graph-svg'), empty=$('v3-graph-empty'), selection=$('v3-graph-selection');
  const stage=$('v3-graph-stage'), panel=$('v3-graph-panel'), dialog=$('v3-graph-dialog');
  const emptyMessage=empty.textContent;
  const ns='http://www.w3.org/2000/svg';
  const nodes=new Map(), captures=new Map();
  const openTools=new Set();
  let llmTab='input', llmIteration=null, llmJson=null, llmManual=false;
  let selected=null, viewport=null, bounds={width:300,height:180}, autoFit=true, drag=null;
  const statuses=new Set(['PENDING','RUNNING','SUCCESS','FAILED','REUSED','CANCELLED']);
  const nodeTypes=new Set(['USER_INTERACTION','INFERENCE','DATA_QUERY','COMPUTATION','OBSERVATION','RESPONSE','WORKFLOW']);
  const kinds={USER_INTERACTION:'User request',INFERENCE:'Inference',DATA_QUERY:'Tool',COMPUTATION:'Computation',OBSERVATION:'Observation',RESPONSE:'Response',WORKFLOW:'Workflow outcome'};
  const elem=(tag,attrs={},text=null)=>{const el=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))el.setAttribute(k,String(v));if(text!==null)el.textContent=text;return el;};
  function title(node){if(node.node_type==='WORKFLOW')return node.details.member_index!==undefined?'Member '+(node.details.member_index+1)+' · '+node.details.business_outcome:'Workflow · '+(node.details.business_outcome||node.name);return node.node_type==='USER_INTERACTION'?'User request':node.node_type==='RESPONSE'?(node.name.startsWith('response-attempt-')?'Rejected response':'Final response'):node.node_type==='INFERENCE'?(node.details.phase==='SCHEMA_DISCOVERY_RECOVERY'?'Schema recovery #'+node.details.iteration:node.details.phase==='TOOL_CALL_REPAIR'?'Tool call repair #'+node.details.iteration:node.details.phase==='RESPONSE_REPAIR'?'Response repair #'+node.details.iteration:node.name.replace('inference-','Inference #')):node.node_type==='OBSERVATION'?'Obs: '+node.name:node.name;}
  function applyViewport(){if(viewport)svg.setAttribute('viewBox',`${viewport.x} ${viewport.y} ${viewport.w} ${viewport.h}`);}
  function fit(){autoFit=true;viewport={x:0,y:0,w:bounds.width,h:bounds.height};applyViewport();}
  function zoom(factor,centerX=null,centerY=null){
    if(!viewport||!nodes.size)return;
    autoFit=false;
    const cx=centerX??viewport.x+viewport.w/2, cy=centerY??viewport.y+viewport.h/2;
    const target=Math.max(70,Math.min(bounds.width*5,viewport.w*factor));const scale=target/viewport.w;
    viewport={x:cx-(cx-viewport.x)*scale,y:cy-(cy-viewport.y)*scale,w:target,h:viewport.h*scale};applyViewport();
  }
  function changeTab(name){
    if(name==='llm')renderLLM();
    for(const button of document.querySelectorAll('[data-inspector-tab]'))button.setAttribute('aria-pressed',String(button.dataset.inspectorTab===name));
    for(const view of document.querySelectorAll('[data-inspector-panel]'))view.hidden=view.dataset.inspectorPanel!==name;
  }
  function select(id,showGraph=false){
    if(!nodes.has(id))return;
    selected=id;const node=nodes.get(id);selection.hidden=false;
    $('v3-graph-selection-title').textContent=title(node)+' · '+node.status;
    $('v3-graph-selection-data').textContent=JSON.stringify({node_id:node.node_id,type:node.node_type,status:node.status,parents:node.parents,...node.details},null,2);
    for(const el of svg.querySelectorAll('.graph-node'))el.classList.toggle('is-selected',el.dataset.nodeId===id);
    if(showGraph)changeTab('graph');
  }
  // Clipboard API requires a secure context; the development LAN uses HTTP.
  // Use a transient textarea fallback, and always report failure honestly.
  async function copyJson(value){
    const text=JSON.stringify(value,null,2);const feedback=$('v3-trace-feedback');
    try{
      if(navigator.clipboard && window.isSecureContext){await navigator.clipboard.writeText(text);}
      else{
        const field=document.createElement('textarea');field.className='trace-copy-buffer';field.value=text;
        document.body.append(field);
        try{field.select();if(!document.execCommand('copy'))throw new Error('copy failed');}
        finally{field.remove();}
      }
      feedback.textContent='JSON copied.';
    }catch{feedback.textContent='Copy unavailable in this browser. Select the JSON text or export the trace.';}
  }
  function jsonSection(label,value){
    const section=document.createElement('details'),summary=document.createElement('summary');summary.textContent=label;
    const action=document.createElement('div'),button=document.createElement('button'),pre=document.createElement('pre');
    action.className='trace-actions';button.type='button';button.textContent='Copy JSON';button.addEventListener('click',()=>copyJson(value));
    pre.className='inspector-json';pre.textContent=JSON.stringify(value,null,2);action.append(button);section.append(summary,action,pre);return section;
  }
  function renderTools(){
    const target=$('v3-graph-tools');target.replaceChildren();let count=0;
    const observations=new Map();
    for(const n of nodes.values())if(n.node_type==='OBSERVATION'&&n.details.observation?.observation_id)observations.set(n.details.observation.observation_id,n.details.observation);
    for(const node of nodes.values()){
      if(!['DATA_QUERY','COMPUTATION'].includes(node.node_type))continue;count++;
      const details=document.createElement('details'),heading=document.createElement('summary');details.className='tool-record';
      heading.textContent=title(node)+' · '+node.status+(typeof node.details.duration_ms==='number'?' · '+node.details.duration_ms+' ms':'');
      details.open=openTools.has(node.node_id);details.append(heading);
      details.addEventListener('toggle',()=>{if(!details.isConnected)return;if(details.open)openTools.add(node.node_id);else openTools.delete(node.node_id);});
      const call=node.details.tool_call;
      if(call){
        details.append(jsonSection('Input arguments',call.proposed_arguments??{}),jsonSection('Resolved arguments',call.resolved_arguments??{}));
        const refs=call.observation_refs??[];
        details.append(jsonSection('Output / Observation',refs.map(id=>observations.get(id)??{observation_id:id,status:'NOT_RECORDED'})));
      }else{
        const note=document.createElement('p');note.className='muted';note.textContent='Validated call details are not recorded for this node.';details.append(note);
      }
      const metadata={node_id:node.node_id,status:node.status,parents:node.parents,data_parents:node.data_parents,tool_version:node.details.tool_version??call?.tool_version??null,duration_ms:node.details.duration_ms??null,error_code:node.details.error_code??null,result_status:node.details.result_status??null,observation_refs:call?.observation_refs??[]};
      details.append(jsonSection('Execution metadata',metadata));
      const graphButton=document.createElement('button');graphButton.type='button';graphButton.textContent='Show node in Graph';graphButton.addEventListener('click',()=>select(node.node_id,true));details.append(graphButton);target.append(details);
    }
    if(!count){const p=document.createElement('p');p.className='muted';p.textContent='No tool calls recorded.';target.append(p);}
  }
  function renderLLM(){
    const selector=$('v3-llm-inference'),status=$('v3-llm-status'),pre=$('v3-llm-json'),copy=$('v3-llm-copy');
    const inferences=[...nodes.values()].filter(n=>n.node_type==='INFERENCE');
    const iterations=inferences.map(n=>Number(n.details.iteration??n.node_id.replace('inference-',''))).filter(Number.isInteger);
    selector.replaceChildren();
    if(!llmManual||!iterations.includes(llmIteration))llmIteration=iterations.at(-1)??null;
    for(const n of inferences){const iteration=Number(n.details.iteration??n.node_id.replace('inference-',''));const opt=document.createElement('option');opt.value=String(iteration);opt.textContent=title(n)+' · '+n.status;selector.append(opt);}
    selector.disabled=!iterations.length;if(llmIteration!==null)selector.value=String(llmIteration);
    const node=inferences.find(n=>Number(n.details.iteration??n.node_id.replace('inference-',''))===llmIteration);
    const capture=captures.get(llmIteration)??{};
    const outcome=[...nodes.values()].find(n=>n.node_type==='RESPONSE'&&n.parents.includes(node?.node_id));
    const toolRejection=[...nodes.values()].find(n=>['DATA_QUERY','COMPUTATION'].includes(n.node_type)&&n.parents.includes(node?.node_id)&&n.status==='FAILED');
    const capturedValidation=capture.output?.validation;
    status.textContent=!node?'Select a run. Enable NIUSHA_V3_CAPTURE=true for new MOCK runs.':capture.input?.capture_status==='DISABLED'||capture.output?.capture_status==='DISABLED'?'Capture disabled by server configuration.':capture.input?.capture_status==='OMITTED_SIZE_LIMIT'||capture.output?.capture_status==='OMITTED_SIZE_LIMIT'?'A capture exceeded the size limit.':(capture.input||capture.output)?'Sanitized capture · Inference #'+llmIteration:'No payload captured for this inference. Enable NIUSHA_V3_CAPTURE=true and send a new message.';
    if(llmTab==='input')llmJson=capture.input??null;
    else if(llmTab==='output')llmJson=capture.output??null;
    else if(llmTab==='rendered')llmJson=capture.output?.response_binding?{response_mode:capture.output.response_binding.response_mode??'DATA_BINDING',rendered_content:capture.output.response_binding.rendered_content,binding_count:capture.output.response_binding.binding_count}:null;
    else if(llmTab==='validation')llmJson=node?{inference_status:node.status,output_validation:capturedValidation??null,response_diagnostics:capture.output?.response_diagnostics??null,tool_diagnostics:capture.output?.tool_diagnostics??toolRejection?.details.tool_diagnostics??null,response_status:outcome?.status??null,response_mode:outcome?.details.response_mode??null,binding_count:outcome?.details.binding_count??null,error_code:outcome?.details.error_code??toolRejection?.details.error_code??capturedValidation?.error_code??null}:null;
    else llmJson=node?{...node.details,status:node.status}:null;
    pre.textContent=llmJson?JSON.stringify(llmJson,null,2):'No capture available for this view.';copy.disabled=!llmJson;
    for(const button of document.querySelectorAll('[data-llm-tab]'))button.setAttribute('aria-pressed',String(button.dataset.llmTab===llmTab));
  }
  $('v3-llm-inference').addEventListener('change',e=>{llmManual=true;llmIteration=Number(e.target.value);renderLLM();});
  for(const button of document.querySelectorAll('[data-llm-tab]'))button.addEventListener('click',()=>{llmTab=button.dataset.llmTab;renderLLM();});
  $('v3-llm-copy').addEventListener('click',()=>{if(llmJson)void copyJson(llmJson);});
  function render(){
    empty.hidden=nodes.size>0;svg.toggleAttribute('hidden',nodes.size===0);
    renderTools();renderLLM();
    if(!nodes.size){svg.replaceChildren();selection.hidden=true;return;}
    const levels=new Map(),layers=[];
    // Parents are earlier, validated backend nodes. Do not invent missing edges.
    for(const n of nodes.values()){
      const depth=n.parents.length?Math.max(...n.parents.map(p=>levels.get(p)??0))+1:0;
      levels.set(n.node_id,depth);(layers[depth]??=[]).push(n);
    }
    const w=218,h=52,gap=20,rowGap=24,pad=14;
    const widest=Math.max(...layers.map(row=>row?.length??0));
    bounds={width:widest*w+(widest-1)*gap+pad*2,height:layers.length*(h+rowGap)-rowGap+pad*2};
    const positions=new Map();
    layers.forEach((row,i)=>{const rowWidth=row.length*w+(row.length-1)*gap;row.forEach((node,j)=>positions.set(node.node_id,{x:(bounds.width-rowWidth)/2+j*(w+gap),y:pad+i*(h+rowGap)}));});
    const defs=elem('defs');for(const [id,color] of [['edge-arrow','var(--graph-edge)'],['data-arrow','var(--graph-data)']]){
      const marker=elem('marker',{id,markerWidth:7,markerHeight:7,refX:6,refY:3,orient:'auto'});marker.append(elem('path',{d:'M0 0 L6 3 L0 6',fill:color}));defs.append(marker);
    }
    const group=elem('g');
    for(const n of nodes.values())for(const p of n.parents){
      const from=positions.get(p),to=positions.get(n.node_id);if(!from||!to)continue;
      const x1=from.x+w/2,y1=from.y+h,x2=to.x+w/2,y2=to.y-5,mid=(y1+y2)/2;
      const data=n.data_parents.includes(p);group.append(elem('path',{d:`M${x1} ${y1} C${x1} ${mid} ${x2} ${mid} ${x2} ${y2}`,class:'graph-edge'+(data?' data':''),'marker-end':`url(#${data?'data-arrow':'edge-arrow'})`}));
    }
    for(const n of nodes.values()){
      const {x,y}=positions.get(n.node_id);const g=elem('g',{class:'graph-node'+(selected===n.node_id?' is-selected':''),'data-node-id':n.node_id,'data-state':n.status,tabindex:0,role:'button','aria-label':title(n)+' '+n.status});
      const displayTitle=title(n), short=displayTitle.length>25?displayTitle.slice(0,24)+'…':displayTitle;
      g.append(elem('title',{},displayTitle+' · '+n.status));g.append(elem('rect',{x,y,width:w,height:h,rx:11}));
      g.append(elem('text',{x:x+14,y:y+21,class:'graph-node-title'},short));
      const ms=n.details.duration_ms;
      g.append(elem('circle',{cx:x+18,cy:y+37,r:3.5}));
      g.append(elem('text',{x:x+28,y:y+41,class:'graph-node-subtitle'},n.status+(typeof ms==='number'?' · '+ms+' ms':'')));
      g.addEventListener('click',event=>{event.stopPropagation();select(n.node_id);});
      g.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();select(n.node_id);}});
      group.append(g);
    }
    svg.replaceChildren(defs,group);
    if(autoFit||!viewport)fit();else applyViewport();
    if(selected&&nodes.has(selected))select(selected);
  }
  function reset(){nodes.clear();captures.clear();openTools.clear();llmIteration=null;llmManual=false;llmTab='input';selected=null;viewport=null;autoFit=true;empty.textContent=emptyMessage;render();}
  function event(item){
    const p=item.payload||{};
    if(['LLM_INPUT_CAPTURED','LLM_OUTPUT_CAPTURED'].includes(item.type)&&Number.isInteger(p.iteration)&&p.capture){
      const entry=captures.get(p.iteration)??{};entry[item.type==='LLM_INPUT_CAPTURED'?'input':'output']=p.capture;captures.set(p.iteration,entry);renderLLM();return;
    }
    if(typeof p.node_id==='string'&&statuses.has(p.status)){
      const prior=nodes.get(p.node_id);
      const {node_id,node_type,name,parents,data_parents,status,...details}=p;
      if(prior)nodes.set(node_id,{...prior,status,details:{...prior.details,...details}});
      else if(nodeTypes.has(node_type)&&typeof name==='string'&&Array.isArray(parents)){
        nodes.set(node_id,{node_id,node_type,name,status,parents,data_parents:Array.isArray(data_parents)?data_parents:[],details});
      }
      render();
    }
    if(['RUN_COMPLETED','RUN_FAILED','RUN_CANCELLED'].includes(item.type)){
      for(const [id,node] of nodes){if(['PENDING','RUNNING'].includes(node.status)){
        const status=item.type==='RUN_COMPLETED'&&node.node_type==='RESPONSE'&&node.status==='PENDING'?'SUCCESS':item.type==='RUN_CANCELLED'||node.node_type!=='RESPONSE'?'CANCELLED':'FAILED';
        nodes.set(id,{...node,status});
      }}
      if(!nodes.size)empty.textContent='برای این اجرا گرافی ثبت نشده است.';
      render();
    }
  }
  $('v3-graph-fit').addEventListener('click',fit);$('v3-graph-plus').addEventListener('click',()=>zoom(.75));$('v3-graph-minus').addEventListener('click',()=>zoom(1.33));
  $('v3-graph-expand').addEventListener('click',()=>{if(dialog.open)return;$('v3-graph-dialog-body').append(stage);dialog.showModal();$('v3-graph-expand').disabled=true;});
  $('v3-graph-close').addEventListener('click',()=>dialog.close());
  dialog.addEventListener('close',()=>{panel.append(stage);$('v3-graph-expand').disabled=false;});
  for(const button of document.querySelectorAll('[data-inspector-tab]'))button.addEventListener('click',()=>changeTab(button.dataset.inspectorTab));
  // Convert screen deltas through the SVG transform, including letterboxing.
  svg.addEventListener('pointerdown',event=>{
    if(event.button!==0||event.target.closest('.graph-node')||!viewport)return;
    const matrix=svg.getScreenCTM();if(!matrix)return;
    autoFit=false;drag={id:event.pointerId,x:event.clientX,y:event.clientY,v:{...viewport},sx:matrix.a,sy:matrix.d};
    svg.setPointerCapture(event.pointerId);svg.classList.add('is-panning');
  });
  svg.addEventListener('pointermove',event=>{if(!drag||drag.id!==event.pointerId)return;viewport={...drag.v,x:drag.v.x-(event.clientX-drag.x)/drag.sx,y:drag.v.y-(event.clientY-drag.y)/drag.sy};applyViewport();});
  const endDrag=()=>{drag=null;svg.classList.remove('is-panning');};svg.addEventListener('pointerup',endDrag);svg.addEventListener('pointercancel',endDrag);svg.addEventListener('lostpointercapture',endDrag);
  svg.addEventListener('wheel',event=>{if(!viewport||!nodes.size)return;event.preventDefault();const matrix=svg.getScreenCTM();if(!matrix)return;const p=new DOMPoint(event.clientX,event.clientY).matrixTransform(matrix.inverse());zoom(event.deltaY>0?1.15:.87,p.x,p.y);},{passive:false});
  window.NiushaGraph=Object.freeze({reset,event,changeTab});reset();
})();
