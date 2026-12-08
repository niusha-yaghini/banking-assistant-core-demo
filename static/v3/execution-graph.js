'use strict';
/* M04 graph: render only persisted backend nodes, edges and status events. */
(() => {
  const $ = id => document.getElementById(id);
  const svg=$('v3-graph-svg'), empty=$('v3-graph-empty'), selection=$('v3-graph-selection');
  const stage=$('v3-graph-stage'), panel=$('v3-graph-panel'), dialog=$('v3-graph-dialog');
  const ns='http://www.w3.org/2000/svg';
  const nodes=new Map();
  let selected=null, viewport=null, bounds={width:300,height:180}, autoFit=true, drag=null;
  const statuses=new Set(['PENDING','RUNNING','SUCCESS','FAILED','REUSED','CANCELLED']);
  const nodeTypes=new Set(['USER_INTERACTION','INFERENCE','DATA_QUERY','OBSERVATION','RESPONSE']);
  const kinds={USER_INTERACTION:'User request',INFERENCE:'Inference',DATA_QUERY:'Tool',OBSERVATION:'Observation',RESPONSE:'Response'};
  const elem=(tag,attrs={},text=null)=>{const el=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))el.setAttribute(k,String(v));if(text!==null)el.textContent=text;return el;};
  function title(node){return node.node_type==='USER_INTERACTION'?'User request':node.node_type==='RESPONSE'?'Final response':node.node_type==='INFERENCE'?node.name.replace('inference-','Inference #'):node.node_type==='OBSERVATION'?'Obs: '+node.name:node.name;}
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
  function records(target,type,label){
    target.replaceChildren();let count=0;
    for(const node of nodes.values()){
      if(node.node_type!==type)continue;count++;
      const button=document.createElement('button');button.type='button';button.textContent=title(node)+' · '+node.status;
      button.addEventListener('click',()=>select(node.node_id,true));target.append(button);
    }
    if(!count){const p=document.createElement('p');p.textContent='No '+label+' recorded.';target.append(p);}
  }
  function render(){
    empty.hidden=nodes.size>0;svg.toggleAttribute('hidden',nodes.size===0);
    records($('v3-graph-tools'),'DATA_QUERY','tool calls');records($('v3-graph-observations'),'OBSERVATION','observations');
    if(!nodes.size){svg.replaceChildren();selection.hidden=true;return;}
    const levels=new Map(),layers=[];
    // Parents are earlier, validated backend nodes. Do not invent missing edges.
    for(const n of nodes.values()){
      const depth=n.parents.length?Math.max(...n.parents.map(p=>levels.get(p)??0))+1:0;
      levels.set(n.node_id,depth);(layers[depth]??=[]).push(n);
    }
    const w=198,h=58,gap=32,rowGap=48,pad=24;
    const widest=Math.max(...layers.map(row=>row?.length??0));
    bounds={width:Math.max(260,widest*w+(widest-1)*gap+pad*2),height:layers.length*(h+rowGap)-rowGap+pad*2};
    const positions=new Map();
    layers.forEach((row,i)=>{const rowWidth=row.length*w+(row.length-1)*gap;row.forEach((node,j)=>positions.set(node.node_id,{x:(bounds.width-rowWidth)/2+j*(w+gap),y:pad+i*(h+rowGap)}));});
    const defs=elem('defs');for(const [id,color] of [['edge-arrow','#94a3b8'],['data-arrow','#2563eb']]){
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
      g.append(elem('title',{},displayTitle+' · '+n.status));g.append(elem('rect',{x,y,width:w,height:h,rx:9}));
      g.append(elem('text',{x:x+w/2,y:y+22,'text-anchor':'middle',class:'graph-node-title'},short));
      const ms=n.details.duration_ms;
      g.append(elem('text',{x:x+w/2,y:y+42,'text-anchor':'middle',class:'graph-node-subtitle'},n.status+(typeof ms==='number'?' · '+ms+' ms':'')));
      g.addEventListener('click',event=>{event.stopPropagation();select(n.node_id);});
      g.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();select(n.node_id);}});
      group.append(g);
    }
    svg.replaceChildren(defs,group);
    if(autoFit||!viewport)fit();else applyViewport();
    if(selected&&nodes.has(selected))select(selected);
  }
  function reset(){nodes.clear();selected=null;viewport=null;autoFit=true;empty.textContent='Send a message or inspect a historical run.';render();}
  function event(item){
    const p=item.payload||{};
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
      if(!nodes.size)empty.textContent='No M04 graph recorded for this run.';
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
