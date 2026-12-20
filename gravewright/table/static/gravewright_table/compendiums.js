import { gravewright } from '/static/gravewright_modules/frontend-api.js';
import { mountModal } from './modal.js';
import { openFormModal } from './form-modal.js';
import { openPermissions } from './permissions.js';
import { compendiumTree, folderPath } from './compendium-tree.js';
import { compendiumDocument, renderCompendiumContent } from './compendium-preview.js';

const mime = 'application/x-gravewright-compendium';
const targets = {actor:'#actors-panel',item:'#items-panel',journal:'#journals-panel',scene:'#maps-panel',deck:'.deck-upload'};
const text = (en,pt,params) => gravewright.i18n.t(en,params);
const nameOf = kind => ({actor:text('Characters','Personagens'),item:text('Items','Itens'),journal:text('Journals','Diários'),scene:text('Scenes','Cenas'),deck:text('Decks','Baralhos')})[kind] || kind;
const node = (tag,cls,value) => {const el=document.createElement(tag);el.className=cls||'';if(value!=null)el.textContent=value;return el;};
const normalized = value => String(value||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();

export function mountCompendiums(root, initial) {
  const campaign=document.getElementById('table-workspace').dataset.tableId;
  const gm=document.getElementById('table-workspace').dataset.role==='gm';
  let state=initial, query='', kind='', source='', busy=new Set(), dragged, highlighted;
  // Players may drag items into sheets they own; the sheet authorizes the drop.
  const draggable=entryKind=>gm||entryKind==='item';
  const opened=new Set(), openFolders=new Set(), previews=new Map(), container=node('section','gw-compendiums');
  const toolbar=node('div','gw-compendiums__toolbar'),filters=node('div','gw-compendiums__filters'),search=node('input'),type=node('select'),pack=node('select');
  search.type='search';
  const error=node('p','gw-compendiums__error');error.setAttribute('role','alert');error.hidden=true;
  const list=node('div','gw-compendiums__list');
  filters.append(type,pack);toolbar.append(search);container.append(toolbar,filters,error,list);root.replaceChildren(container);
  function fail(cause){error.textContent=cause.message;error.hidden=false;}
  function button(label,action){const b=node('button','',label);b.type='button';b.onclick=()=>Promise.resolve().then(action).catch(fail);return b;}
  const create=gm?button('',()=>{
    let created;
    return openFormModal(text('Create compendium','Criar compêndio'),[
      {name:'name',label:text('Name','Nome'),required:true},
    ],async form=>{
      created??=await gravewright.compendiums.create({name:form.elements.name.value});
      form.elements.name.readOnly=true;
      opened.add(created.id);query='';search.value='';kind='';update(await gravewright.compendiums.state(),created.id);
    },{key:'compendium:create',submitLabel:text('Create compendium','Criar compêndio')});
  }):null;
  if(create){create.className='gw-compendiums__create';toolbar.append(create);}
  function sorted(rows,name){
    const collator=new Intl.Collator(gravewright.i18n.locale,{sensitivity:'base',numeric:true});
    return [...rows].sort((a,b)=>collator.compare(name(a),name(b))||String(a.id).localeCompare(String(b.id)));
  }
  function focusEntry(packId,id){
    [...list.querySelectorAll('.gw-compendiums__entry')].find(row=>row.dataset.compendiumPack===packId&&row.dataset.compendiumEntry===id)?.querySelector('.gw-compendiums__name')?.focus();
  }
  function pending(packId,id){
    const active=busy.has(packId+':'+id);
    for(const row of list.querySelectorAll('.gw-compendiums__entry'))if(row.dataset.compendiumPack===packId&&row.dataset.compendiumEntry===id){
      row.draggable=draggable(row.dataset.compendiumKind)&&!active;row.querySelector('.gw-compendiums__import')?.toggleAttribute('disabled',active);
      row.setAttribute('aria-busy',String(active));
    }
  }
  async function importEntry(packId,id){
    const key=packId+':'+id;if(!gm||busy.has(key))return;
    busy.add(key);error.hidden=true;pending(packId,id);
    try{return await gravewright.compendiums.import({packId,id});}
    finally{busy.delete(key);pending(packId,id);}
  }
  async function preview(p,e){
    const modal=node('section','table-modal-window gw-compendium-preview');modal.dataset.movable='';
    const controller=new AbortController();
    previews.set(modal,{packId:p.id,id:e.id});
    modal.addEventListener('close',()=>{controller.abort();previews.delete(modal);focusEntry(p.id,e.id);},{once:true});
    const header=node('header');header.dataset.moveHandle='';const title=node('strong','',e.name);title.title=e.name;title.id='compendium-preview-'+crypto.randomUUID();modal.setAttribute('aria-labelledby',title.id);
    const close=button('×',()=>modal.close());close.dataset.close='';close.setAttribute('aria-label',text('Close','Fechar'));header.append(title,close);
    const body=node('div','table-modal-body');body.append(node('p','gw-compendium-preview__type',nameOf(e.kind)),node('p','',text('Loading…','Carregando…')));
    modal.append(header,body);mountModal(modal);
    try{
      const value=await gravewright.compendiums.read({packId:p.id,id:e.id},{signal:controller.signal});if(!modal.isConnected)return;
      if(controller.signal.aborted)return;
      const labels={Description:text('Description'),Notes:text('Notes'),Contents:text('Contents'),Quantity:text('Quantity'),Weight:text('Weight'),Cost:text('Cost'),Source:text('Source')};
      const document=compendiumDocument(value,{gm}),metadata=node('div','gw-compendium-preview__metadata');
      metadata.append(node('span','gw-compendium-preview__type',nameOf(e.kind)),node('span','gw-compendium-preview__source',p.name));
      body.replaceChildren(metadata);
      if(document.facts.length){const facts=node('dl','gw-compendium-preview__facts');for(const fact of document.facts){const pair=node('div');pair.append(node('dt','',labels[fact.label]),node('dd','',fact.value));facts.append(pair);}body.append(facts);}
      const contents=node('div','gw-compendium-preview__contents');let hasContent=false,remaining=200000,remainingNodes=2500,truncated=false;
      for(const section of document.sections){
        if(remaining<=0||remainingNodes<=0){truncated=true;break;}
        const content=renderCompendiumContent(body.ownerDocument,section.content,{gm,budget:remaining,maxNodes:remainingNodes});
        remaining-=content.textContent.length;remainingNodes-=Number(content.dataset.nodeCount);truncated ||= content.dataset.truncated==='true';
        if(!content.childElementCount)continue;hasContent=true;
        const block=node('section','gw-compendium-preview__section');
        if(section.title||document.sections.length>1)block.append(node('h2','',section.title||labels[section.label]));
        block.append(content);contents.append(block);
      }
      if(!hasContent)contents.append(node('p','gw-compendium-preview__text',text('No description.','Sem descrição.')));
      if(truncated)contents.append(node('p','gw-compendium-preview__notice',text('Preview shortened.')));
      body.append(contents);
      if(gm){const footer=node('footer');const add=button(text('Import','Importar'),async()=>{add.disabled=true;try{await importEntry(p.id,e.id);modal.close();}catch(cause){add.disabled=false;const alert=body.querySelector('[role=alert]')||node('p');alert.textContent=cause.message;alert.setAttribute('role','alert');body.append(alert);}});footer.append(add);modal.append(footer);}
    }catch(cause){if(modal.isConnected){body.replaceChildren(node('p','',cause.message));body.firstChild.setAttribute('role','alert');}}
  }
  // Inside a folder the path already names the collection; show the pack's own label.
  const packName=p=>folderPath(p).length?String(p.label||p.name):p.name;
  function paintPack({pack:p,entries},parent,filtering){
    const group=node('details','gw-compendiums__pack');group.open=filtering||opened.has(p.id);
    group.dataset.compendiumPack=p.id;
    group.ontoggle=()=>{if(group.open)opened.add(p.id);else opened.delete(p.id);};
    const heading=node('summary');heading.append(node('span','gw-compendiums__pack-name',packName(p)),node('small','',entries.length));group.append(heading);
    if(gm){const permissions=button('⋯',()=>openPermissions('compendiums',p.id));permissions.className='gw-compendiums__permissions';permissions.title=text('Permissions','Permissões');permissions.setAttribute('aria-label',text('Permissions','Permissões')+' '+p.name);group.append(permissions);}
    if(!entries.length)group.append(node('p','gw-compendiums__empty',text('Empty package.','Pacote vazio.')));
    for(const e of entries){
      const row=node('div','gw-compendiums__entry');row.dataset.compendiumEntry=e.id;row.dataset.compendiumPack=p.id;row.dataset.compendiumKind=e.kind;row.draggable=draggable(e.kind)&&!busy.has(p.id+':'+e.id);
      row.ondragstart=event=>{if(!row.draggable){event.preventDefault();return;}dragged={campaign,packId:p.id,id:e.id,kind:e.kind};event.dataTransfer.setData(mime,JSON.stringify(dragged));event.dataTransfer.effectAllowed='copy';};
      row.ondragend=clearDrag;
      const label=button(e.name,()=>preview(p,e));label.className='gw-compendiums__name';label.title=text('Preview','Prévia')+': '+e.name;
      row.append(label,node('small','',nameOf(e.kind)));
      if(gm){const add=button('↓',()=>importEntry(p.id,e.id));add.className='gw-compendiums__import';add.disabled=busy.has(p.id+':'+e.id);add.title=text('Import','Importar');add.setAttribute('aria-label',text('Import','Importar')+' '+e.name);row.append(add);}
      group.append(row);
    }
    parent.append(group);
  }
  function paintBranch(branch,parent,filtering){
    for(const folder of sorted([...branch.folders.values()],folder=>folder.name)){
      // The wrapper keeps the permissions control visible while the folder is closed.
      const wrapper=node('div','gw-compendiums__folder-group'),group=node('details','gw-compendiums__folder');group.open=filtering||openFolders.has(folder.id);
      group.dataset.compendiumFolder=folder.id;
      // Filters open matching folders without changing the folders kept open afterwards.
      group.ontoggle=()=>{if(filtering)return;if(group.open)openFolders.add(folder.id);else openFolders.delete(folder.id);};
      const heading=node('summary');heading.append(node('span','gw-compendiums__folder-name',folder.name),node('small','',folder.count));group.append(heading);
      paintBranch(folder,group,filtering);
      // Before the folder, so keyboard focus reaches it next to the folder's heading.
      if(gm&&folder.accessId){const permissions=button('⋯',()=>openPermissions('compendium-folders',folder.accessId));permissions.className='gw-compendiums__permissions';permissions.title=text('Folder permissions','Permissões da pasta');permissions.setAttribute('aria-label',permissions.title+' '+folder.name);wrapper.append(permissions);}
      wrapper.append(group);
      parent.append(wrapper);
    }
    for(const row of sorted(branch.packs,row=>packName(row.pack)))paintPack(row,parent,filtering);
  }
  function paint(){
    list.replaceChildren();
    const needle=normalized(query),rows=[];
    for(const p of state?.packs||[]){
      if(source&&source!==p.id)continue;
      const scope=normalized(p.name+' '+folderPath(p).join(' '));
      const entries=sorted(p.entries.filter(e=>(!kind||e.kind===kind)&&(!query||(normalized(e.name)+' '+scope).includes(needle))),e=>e.name);
      if(!entries.length&&(p.entries.length||query||kind))continue;
      rows.push({id:p.id,pack:p,entries});
    }
    paintBranch(compendiumTree(rows),list,!!query||!!kind||!!source);
    if(!list.children.length)list.append(node('p','gw-compendiums__empty',text('No matching content.','Nenhum conteúdo encontrado.')));
  }
  function update(next,previous=pack.value){
    state=next;
    for(const [modal,ref] of previews)if(!state?.packs?.some(pack=>pack.id===ref.packId&&pack.entries.some(entry=>entry.id===ref.id)))modal.close();
    search.placeholder=text('Search compendiums','Pesquisar compêndios');search.setAttribute('aria-label',search.placeholder);
    type.setAttribute('aria-label',text('Content type','Tipo de conteúdo'));pack.setAttribute('aria-label',text('Compendium','Compêndio'));
    type.replaceChildren(new Option(text('All types','Todos os tipos'),''));
    for(const value of sorted(Object.keys(targets).map(id=>({id})),row=>nameOf(row.id)))type.add(new Option(nameOf(value.id),value.id));
    type.value=kind;
    if(create){create.textContent='+';create.title=text('Create compendium','Criar compêndio');create.setAttribute('aria-label',create.title);}
    pack.replaceChildren(new Option(text('All compendiums','Todos os compêndios'),''));
    for(const p of sorted(state?.packs||[],p=>p.name))pack.add(new Option(p.name,p.id));
    pack.value=previous;source=pack.value;paint();
  }
  search.oninput=()=>{query=search.value;paint();};type.onchange=()=>{kind=type.value;paint();};pack.onchange=()=>{source=pack.value;paint();};
  function clearDrag(){highlighted?.classList.remove('gw-compendium-drop');highlighted=undefined;dragged=undefined;}
  function destination(event,data){return data?.campaign===campaign&&targets[data.kind]?event.target.closest(targets[data.kind]):null;}
  const controller=new AbortController(),options={capture:true,signal:controller.signal};
  document.addEventListener('dragover',event=>{
    if(!gm||!event.dataTransfer.types.includes(mime))return;
    const target=destination(event,dragged);highlighted?.classList.remove('gw-compendium-drop');highlighted=target;
    if(target){event.preventDefault();event.stopPropagation();event.dataTransfer.dropEffect='copy';target.classList.add('gw-compendium-drop');}
  },options);
  document.addEventListener('drop',event=>{
    if(!gm||!event.dataTransfer.types.includes(mime))return;
    let data;try{data=JSON.parse(event.dataTransfer.getData(mime));}catch{clearDrag();return;}
    const target=destination(event,data);clearDrag();if(!target)return;
    event.preventDefault();event.stopPropagation();
    const p=state?.packs.find(p=>p.id===data.packId),e=p?.entries.find(e=>e.id===data.id&&e.kind===data.kind);
    if(e)void importEntry(p.id,e.id).catch(fail);
  },options);
  window.addEventListener('gravewright:locale',()=>update(state),{signal:controller.signal});
  update(initial);
  return {update,dispose(){controller.abort();clearDrag();for(const modal of previews.keys())modal.close(true);}};
}
