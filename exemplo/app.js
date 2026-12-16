/* Disposable, browser-only UI study. All state lives in this page's memory. */
(() => {
  'use strict';
  const $ = selector => document.querySelector(selector);
  const escape = value => String(value).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const requested = new URLSearchParams(location.search).get('lang') || 'en';
  let locale = Object.hasOwn(window.prototypeCatalogs, requested) ? requested : 'en';
  function applyLocale() {
    window.gravewrightLocale = {id: locale, messages: window.prototypeCatalogs[locale]};
    document.documentElement.lang = locale;
  }
  applyLocale();
  const translator = createTranslator();
  const t = key => translator.t(key);
  const dock = window.prototypeDock;
  const icons = window.prototypeIcons;
  const life = new AbortController();
  let panelLife = new AbortController(), modalLife = new AbortController();
  const on = (node,event,handler,options={}) => node.addEventListener(event,handler,{...options,signal:node.closest?.('#modal')?modalLife.signal:node.closest?.('#panel-body')?panelLife.signal:life.signal});
  function renewPanel(){panelLife.abort();panelLife=new AbortController();}
  function icon(name,extra='') {
    const raw=icons[name]||icons.DiceFive;
    if(['CombatIcon','ItemsIcon','JournalIcon'].includes(name)) {
      const uri='data:image/svg+xml,'+encodeURIComponent(raw).replace(/'/g,'%27');
      return `<span class="icon rpg-icon ${extra}" aria-hidden="true" style="mask-image:url('${uri}');-webkit-mask-image:url('${uri}')"></span>`;
    }
    return raw.slice(raw.indexOf('<svg')).replace(/<svg[^>]*>/,tag => tag.replace(/\s(?:width|height|class)="[^"]*"/g,'').replace('<svg',`<svg class="icon ${extra}" aria-hidden="true" focusable="false"`));
  }
  const ib = (name,label,action,extra='') => `<button type="button" class="icon-button" data-action="${action}" title="${escape(t(label))}" aria-label="${escape(t(label))}" ${extra}>${icon(name)}</button>`;
  const button = (label,action,name='',extra='') => `<button type="button" data-action="${action}" ${extra}>${name?icon(name):''}${escape(t(label))}</button>`;
  const state = {
    layer:'game',tool:'select',tab:'chat',sceneIndex:0,round:1,turn:0,combat:false,volume:45,muted:true,
    persons:[{name:'Lia',type:'Exploradora'},{name:'Doran',type:'Guardião'},{name:'Mira',type:'Arcanista'},{name:'Kael',type:'Batedor'}],
    items:[{name:'Lanterna',type:'Equipamento'},{name:'Chave de bronze',type:'Objeto'},{name:'Corda',type:'Equipamento'}],
    journals:[{name:'A cripta',type:'Anotações',text:'A entrada fica ao norte da estrada. Há marcas recentes junto à porta.'},{name:'Pistas encontradas',type:'Anotações',text:'Uma chave de bronze. Pegadas no corredor.'}],
    scenes:[{name:'Cripta dos Ecos',type:'Dungeon'},{name:'Santuário',type:'Dungeon'},{name:'Entrada da cripta',type:'Dungeon'}],
    folders:{actors:[],items:[],journals:[],scenes:[]},
    messages:[
      {author:'Mestre',text:'O corredor termina em uma porta de madeira. Uma luz fraca escapa por baixo dela.',time:'21:14'},
      {author:'Lia',text:'Vou me aproximar e ouvir do outro lado.',time:'21:15'},
      {author:'Lia',text:'Percepção',time:'21:15',roll:{formula:'1d20 + 4',total:18}},
      {author:'Mestre',text:'Você ouve dois passos lentos. E então, silêncio.',time:'21:16'}
    ], visibleDice:['4','6','8','10','12','20','100'], draft:'', expression:'1d20',modifier:0,keepOpen:false,hand:['A♠','7♦','K♣']
  };
  const panels = [
    {id:'chat',label:'Chat',icon:'ChatCircleText'},
    {id:'actors',label:'Actors',icon:'UsersThree'},
    {id:'combat',label:'Combat',icon:'CombatIcon'},
    {id:'scenes',label:'Scenes',icon:'MapTrifold'},
    {id:'journals',label:'Journals',icon:'JournalIcon'},
    {id:'items',label:'Items',icon:'ItemsIcon'},
    {id:'content',label:'Compendiums',icon:'Books'}
  ];
  const hiddenControls=new Set();
  const panelDefaults=panels.map(p=>({...p}));
  const visiblePanels=()=>panels.filter(p=>!hiddenControls.has(`panels:${p.id}`));
  const imageAssets=[];
  let scene, house, modalReturn, modalKind, audioUrl;
  const sound = new Audio(); sound.loop=true;
  function renderHeader() {
    $('#menubar').innerHTML=`
      <button class="brand-button" data-action="house" title="${escape(t('Settings'))}" aria-label="${escape(t('Settings'))}"><span class="gw-mark"></span></button>
      <div class="campaign"><strong>Cripta dos Ecos</strong><span class="presence"></span></div>
      <nav class="layers" aria-label="${escape(t('Layers'))}">${dock.layers.map(layer=>`<button class="layer" data-action="layer:${layer.id}" aria-pressed="${state.layer===layer.id}" title="${escape(t(layer.label))}">${icon(layer.icon)}<span>${escape(t(layer.label))}</span></button>`).join('')}<button class="layer edit" data-action="edit-scene" title="${escape(t('Edit Scene'))}">${icon('MapTrifold')}<span>${escape(t('Edit Scene'))}</span></button></nav>
      <div class="header-actions"><button class="library-button" data-action="library" title="${escape(t('Library'))}">${icon('FolderOpen')}<span>${escape(t('Library'))}</span></button>
      ${ib(state.muted?'SpeakerSlash':'SpeakerHigh','Audio on this device','mute',`aria-pressed="${!state.muted}"`)}
      <input type="range" id="volume" min="0" max="100" value="${state.volume}" aria-label="${escape(t('Volume'))}">
      ${ib('SlidersHorizontal','Scene mixer','audio')}
      <button class="icon-button players-button" data-action="players" aria-label="${escape(t('Players'))}" title="${escape(t('Players'))}">${icon('UsersThree')}<small>3</small></button></div>`;
  }
  function renderTools() {
    $('#tools').setAttribute('aria-label',t('Tools'));
    $('#tools').innerHTML=dock.tools[state.layer].filter(tool=>!hiddenControls.has(`${state.layer}:${tool.id}`)).map(tool=>`<button class="tool" type="button" data-action="tool:${tool.id}" aria-pressed="${state.tool===tool.id}" title="${escape(t(tool.label))}${tool.key?' · '+tool.key:''}" aria-label="${escape(t(tool.label))}">${icon(tool.icon)}</button>`).join('')+`<div class="rail-bottom">${ib('Gear','Interface','settings')}</div>`;
  }
  function renderViewControls(){
    $('#view-controls').innerHTML=`${ib('Minus','Zoom out','zoom-out')}<button class="icon-button zoom-value" data-action="fit" title="${escape(t('Reset zoom'))}">${scene?Math.round(scene.state.scale*100):100}%</button>${ib('Plus','Zoom in','zoom-in')}${ib('GridFour','Show grid','grid',`aria-pressed="${scene?.state.grid??true}"`)}`;
    $('#map').setAttribute('aria-label',t('Map'));$('#resize-handle').setAttribute('aria-label',t('Width'));
    $('#restore-panel').innerHTML=icon('CaretLeft');$('#restore-panel').title=t('Sidebar panels');$('#restore-panel').setAttribute('aria-label',t('Sidebar panels'));$('#restore-panel').dataset.action='restore-panel';
  }
  function renderTabs(){
    $('#tabs').setAttribute('aria-label',t('Panels'));
    $('#tabs').innerHTML=visiblePanels().map(p=>`<button role="tab" id="tab-${p.id}" class="panel-tab" data-action="tab:${p.id}" aria-selected="${p.id===state.tab}" aria-controls="panel-body" tabindex="${p.id===state.tab?'0':'-1'}" title="${escape(t(p.label))}" aria-label="${escape(t(p.label))}">${icon(p.icon)}</button>`).join('')+`<button class="panel-tab" data-action="panels" title="${escape(t('Panels'))}" aria-label="${escape(t('Panels'))}">${icon('GridFour')}</button>${ib('Minus','Minimize','panel-close')}`;
  }
  function actions(prefix='panel') {return `${ib('ArrowCounterClockwise','Reset window layout',`${prefix}-reset`)}${ib('ArrowsOutSimple','Maximize',`${prefix}-expand`)}${ib('Minus','Minimize',`${prefix}-close`)}${ib('X','Close',`${prefix}-close`)}`;}
  function renderChat(){
    renewPanel();
    const messages=state.messages.map(m=>`<article class="chat-message ${m.private?'whisper':''}"><header><b>${escape(m.author)}${m.private?' · '+escape(t('To GM')):''}</b><time>${escape(m.time)}</time></header><p>${escape(m.text)}</p>${m.roll?`<div class="roll-result"><span class="formula">${icon('DiceFive')}${escape(m.roll.formula)}</span><strong>${m.roll.total}</strong></div>`:''}</article>`).join('');
    $('#panel-body').innerHTML=`<div class="chat-log" id="chat-log" role="log" aria-live="polite">${messages||`<div class="empty">${icon('ChatCircleText')}<strong>${escape(t('The table is quiet'))}</strong></div>`}</div>
      <div class="dice-trigger">${button('Dice tray','dice','DiceFive')}</div>
      <form class="chat-form" id="chat-form"><textarea id="chat-draft" maxlength="2000" aria-label="${escape(t('Message… (/ for commands)'))}" placeholder="${escape(t('Message… (/ for commands)'))}">${escape(state.draft)}</textarea><p class="form-error" id="chat-error" role="alert" hidden></p><footer><button type="submit" ${state.draft.trim()?'':'disabled'}>${escape(t('Send'))}</button></footer></form>`;
    on($('#chat-draft'),'input',e=>{state.draft=e.target.value;$('#chat-form button').disabled=!state.draft.trim();});
    on($('#chat-draft'),'keydown',e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();sendChat();}});
    on($('#chat-form'),'submit',e=>{e.preventDefault();sendChat();});
  }
  function time(){return new Intl.DateTimeFormat(locale,{hour:'2-digit',minute:'2-digit'}).format(new Date());}
  function addMessage(message){state.messages.push({...message,time:time()});state.tab='chat';restorePanel();renderPanel();$('#chat-log').scrollTop=$('#chat-log').scrollHeight;}
  function roll(expression){
    const match=/^\s*(\d{0,3})d(\d{1,4}|F)(?:\s*([+-])\s*(\d{1,4}))?\s*$/i.exec(expression);
    if(!match)return null;
    const count=Number(match[1]||1),fate=match[2].toUpperCase()==='F',faces=fate?3:Number(match[2]),modifier=Number(match[4]||0)*(match[3]==='-'?-1:1);
    if(count<1||count>100||faces<2||faces>1000)return null;
    const random=new Uint32Array(count);crypto.getRandomValues(random);
    return{formula:expression.trim(),total:Array.from(random,n=>Math.floor(n/4294967296*faces)+(fate?-1:1)).reduce((a,b)=>a+b,modifier)};
  }
  function sendChat(){
    const text=state.draft.trim();if(!text)return;
    let result;
    if(/^\/(r|roll)\s/i.test(text)){
      result=roll(text.replace(/^\/(r|roll)\s+/i,''));
      if(!result){$('#chat-error').textContent=t('Invalid dice expression.');$('#chat-error').hidden=false;return;}
    }
    state.draft='';addMessage({author:'Mestre',text:result?'':text,roll:result});$('#chat-draft').focus();
  }
  const collections={actors:'persons',items:'items',journals:'journals',scenes:'scenes'};
  function renderDirectory(){
    renewPanel();
    const tab=state.tab;
    const addLabel={actors:'New character',items:'Create item',journals:'New journal',scenes:'New scene'}[tab];
    const searchLabel={actors:'Search characters',items:'Search items',journals:'Search journals',scenes:'Search scenes'}[tab];
    $('#panel-body').innerHTML=`<div class="directory"><div class="directory-actions">${button(addLabel,`create:${tab}`,'Plus')}${button('Create folder',`folder:${tab}`,'FolderPlus')}</div><label class="search">${icon('MagnifyingGlass')}<input id="directory-search" aria-label="${escape(t(searchLabel))}" placeholder="${escape(t(searchLabel))}"></label><div id="directory-list"></div></div>`;
    const rows=()=>{
      const query=$('#directory-search').value.toLocaleLowerCase();
      const entries=state[collections[tab]].map((entry,index)=>({entry,index})).filter(({entry})=>entry.name.toLocaleLowerCase().includes(query));
      $('#directory-list').innerHTML=entries.map(({entry,index})=>`<button class="directory-row" data-action="entry:${tab}:${index}" ${tab==='scenes'?`aria-current="${index===state.sceneIndex}"`:''}>
        ${tab==='actors'?`<span class="token-mini">${escape(entry.name.slice(0,1))}</span>`:tab==='scenes'?'<span class="scene-mini"></span>':icon(tab==='items'?'ItemsIcon':'JournalIcon')}
        <span><strong>${escape(entry.name)}</strong><small>${escape(entry.type||'')}</small></span>${icon('CaretRight','trailing')}</button>`).join('')||`<p class="empty">${escape(t('No results found.'))}</p>`;
      $('#directory-list').innerHTML+=state.folders[tab].map(folder=>`<details><summary class="folder-title">${icon('FolderOpen')}${escape(folder)}<span>0</span></summary><p class="muted">${escape(t('No results found.'))}</p></details>`).join('');
    };rows();on($('#directory-search'),'input',rows);
  }
  function renderCombat(){
    renewPanel();
    $('#panel-body').innerHTML=`<div class="directory"><div class="round-label"><strong>${escape(t(state.combat?'Round':'Out of combat'))}${state.combat?' '+state.round:''}</strong></div>
      <div class="combat-controls">${ib('Play','Start combat','combat-start')}${ib('ArrowLeft','Previous turn','combat-prev')}${ib('ArrowRight','Next turn','combat-next')}${ib('ArrowCounterClockwise','End combat','combat-end')}</div>
      ${state.persons.map((p,i)=>`<div class="combat-row ${state.combat&&state.turn===i?'active':''}"><span class="initiative">${[19,17,15,12][i%4]}</span><span class="token-mini">${escape(p.name.slice(0,1))}</span><span>${escape(p.name)}</span>${ib('MagnifyingGlass','Show element on the map',`focus:${i}`,'style="margin-left:auto"')}</div>`).join('')}</div>`;
  }
  function renderCompendiums(){
    renewPanel();
    $('#panel-body').innerHTML=`<div class="directory"><label class="search">${icon('MagnifyingGlass')}<input aria-label="${escape(t('Search'))}" placeholder="${escape(t('Search'))}"></label><p class="empty">${escape(t('No results found.'))}</p></div>`;
  }
  function renderPanel(){
    renderTabs();$('#panel-body').setAttribute('aria-label',t(panels.find(p=>p.id===state.tab).label));
    if(state.tab==='chat')renderChat();else if(state.tab==='combat')renderCombat();else if(state.tab==='content')renderCompendiums();else renderDirectory();
  }
  function renderAll(){renderHeader();renderTools();renderPanel();renderViewControls();}
  function restorePanel(){document.body.classList.remove('panel-hidden');$('#restore-panel').hidden=true;}
  function closePanel(){document.body.classList.add('panel-hidden');$('#restore-panel').hidden=false;$('#restore-panel').focus();}
  function setWidth(width){const value=Math.round(Math.min(520,Math.max(280,width)));document.documentElement.style.setProperty('--sidebar-width',value+'px');$('#resize-handle').setAttribute('aria-valuenow',value);}
  function resetLayout(){document.body.classList.remove('panel-wide');document.documentElement.style.removeProperty('--sidebar-width');restorePanel();$('#resize-handle').setAttribute('aria-valuenow','320');requestAnimationFrame(()=>scene.fit());}
  function closePopover(){const wasOpen=!$('#popover').hidden;$('#popover').hidden=true;return wasOpen;}
  function showPopover(anchor,content){
    const box=anchor.getBoundingClientRect();$('#popover').innerHTML=content;$('#popover').hidden=false;
    const width=$('#popover').offsetWidth,height=$('#popover').offsetHeight;
    $('#popover').style.left=Math.max(8,Math.min(innerWidth-width-8,box.right-width))+'px';$('#popover').style.top=Math.min(innerHeight-height-8,box.bottom+6)+'px';
    $('#popover').querySelector('button')?.focus();
  }
  function showModal(title,content,kind='form'){
    modalLife.abort();modalLife=new AbortController();
    modalReturn=document.activeElement;modalKind=kind;$('#modal-backdrop').hidden=false;$('#modal').classList.remove('wide');
    $('#modal').innerHTML=`<header class="panel-heading"><strong id="modal-title">${icon(kind==='dice'?'DiceFive':'NotePencil')}${escape(t(title))}</strong><div class="window-actions">${actions('modal')}</div></header><div class="window-content">${content}</div>`;
    $('#modal').setAttribute('aria-labelledby','modal-title');
    ($('#modal').querySelector('input,textarea,select')||$('#modal')).focus();
  }
  function closeModal(){if($('#modal-backdrop').hidden)return;modalLife.abort();$('#modal-backdrop').hidden=true;$('#modal').replaceChildren();if(modalReturn?.isConnected)modalReturn.focus();else $('#tabs button').focus();}
  function dice(){
    showModal('Dice tray',`<div class="dice-grid">${state.visibleDice.map(n=>`<button data-action="die:${n}">${icon('DiceFive')}<span>d${n}</span></button>`).join('')}</div>
      <div class="dice-extra"><span>${escape(t('Other faces'))}</span><input type="number" min="2" max="1000" value="24" id="other-die" aria-label="${escape(t('Other faces'))}">${button('Add','die-other')}</div>
      <div class="dice-extra"><label for="modifier">${escape(t('Modifier'))}</label><input type="number" id="modifier" min="-999" max="999" value="${state.modifier}"></div>
      <label>${escape(t('Final expression'))}<input class="dice-expression" id="dice-expression" value="${escape(state.expression)}" placeholder="1d20 + 4"></label>
      <div class="dice-actions">${button('Clear roll','dice-clear','Trash')}</div>
      <p class="form-error" id="dice-error" role="alert" hidden></p>
      <label class="check-label"><input type="checkbox" id="keep-open" ${state.keepOpen?'checked':''}>${escape(t('Keep open'))}</label>
      <footer>${button('Roll','dice-roll','DiceFive','class="primary"')}${button('To GM','dice-private','Shield')}</footer>`,'dice');
    on($('#dice-expression'),'input',e=>state.expression=e.target.value);
    on($('#modifier'),'input',e=>{
      state.modifier=Math.max(-999,Math.min(999,Number(e.target.value)||0));
      const base=state.expression.replace(/\s*[+-]\s*\d+\s*$/,'')||'1d20';state.expression=base+(state.modifier?` ${state.modifier>0?'+':'-'} ${Math.abs(state.modifier)}`:'');$('#dice-expression').value=state.expression;
    });
    on($('#keep-open'),'change',e=>state.keepOpen=e.target.checked);
  }
  function addDie(faces){
    if(faces!=='F'&&(!Number.isInteger(Number(faces))||Number(faces)<2||Number(faces)>1000))return;
    const match=/^(\d+)d(\d+|F)/i.exec(state.expression);const count=match&&match[2].toUpperCase()===String(faces).toUpperCase()?Number(match[1])+1:1;
    state.expression=`${Math.min(count,100)}d${faces}`+(state.modifier?` ${state.modifier>0?'+':'-'} ${Math.abs(state.modifier)}`:'');$('#dice-expression').value=state.expression;
  }
  function entryForm(tab,index=null,folder=false){
    const collection=state[collections[tab]],entry=index===null?{}:collection[index];
    showModal(folder?'Create folder':index===null?'Create':entry.name,`<form id="entry-form"><label>${escape(t('Name'))}<input id="entry-name" value="${escape(entry.name||'')}" required maxlength="100"></label>${tab==='journals'&&!folder?`<label>${escape(t('Content'))}<textarea id="entry-text" rows="7">${escape(entry.text||'')}</textarea></label>`:''}<footer>${button('Cancel','modal-close')}<button type="submit" class="primary">${escape(t('Save'))}</button></footer></form>`);
    on($('#entry-form'),'submit',e=>{
      e.preventDefault();const name=$('#entry-name').value.trim();if(!name)return;
      if(folder)state.folders[tab].push(name);else if(index===null)collection.push({name,type:'',text:$('#entry-text')?.value||''});else Object.assign(entry,{name,text:$('#entry-text')?.value||entry.text});
      closeModal();renderPanel();
    });
  }
  function editScene(){
    showModal('Edit Scene',`<form id="scene-form"><label>${escape(t('Name'))}<input id="edit-scene-name" value="${escape(state.scenes[state.sceneIndex].name)}" required maxlength="100"></label><label class="check-label"><input type="checkbox" id="edit-scene-grid" ${scene.state.grid?'checked':''}>${escape(t('Show grid'))}</label><footer>${button('Cancel','modal-close')}<button type="submit" class="primary">${escape(t('Save'))}</button></footer></form>`);
    on($('#scene-form'),'submit',e=>{e.preventDefault();const name=$('#edit-scene-name').value.trim();if(!name)return;state.scenes[state.sceneIndex].name=name;$('#scene-name').textContent=name;scene.state.grid=$('#edit-scene-grid').checked;scene.redraw();renderViewControls();closeModal();if(state.tab==='scenes')renderPanel();});
  }
  function audio(){
    showModal('Scene mixer',`<label>${escape(t('Audio'))}<input type="file" id="sound-file" accept="audio/*"></label><audio id="audio-preview" controls style="width:100%"></audio>`,'audio');
    const preview=$('#audio-preview');if(audioUrl)preview.src=audioUrl;preview.volume=state.volume/100;
    on($('#sound-file'),'change',e=>{const file=e.target.files[0];if(!file)return;if(audioUrl)URL.revokeObjectURL(audioUrl);audioUrl=URL.createObjectURL(file);sound.src=audioUrl;preview.src=audioUrl;});
    on(preview,'play',()=>{sound.pause();state.muted=false;renderHeader();});
  }
  function visibility(){
    showModal('Visibility',`<label>${escape(t('Darkness'))}<input id="scene-darkness" type="range" min="0" max="1" step="0.05" value="${scene.state.darkness}"></label>
      <label class="check-label"><input id="scene-light" type="checkbox" ${scene.state.lightsOn?'checked':''}>${escape(t('Scene light'))}</label>
      <label class="check-label"><input id="scene-fog" type="checkbox" ${scene.state.fog?'checked':''}>${escape(t('Fog of war (F)'))}</label>
      <label class="check-label"><input id="scene-grid" type="checkbox" ${scene.state.grid?'checked':''}>${escape(t('Show grid'))}</label>`,'visibility');
    on($('#scene-darkness'),'input',e=>{scene.state.darkness=Number(e.target.value);scene.redraw();});
    for(const [id,key] of [['scene-light','lightsOn'],['scene-fog','fog'],['scene-grid','grid']])on($('#'+id),'change',e=>{scene.state[key]=e.target.checked;scene.redraw();renderViewControls();});
  }
  function library(){
    showModal('Library',`<label>${escape(t('Images'))}<input id="image-file" type="file" accept="image/png,image/jpeg,image/webp"></label><p id="image-error" class="form-error" hidden role="alert"></p><div id="image-library" class="image-library"></div>`,'images');
    const container=$('#image-library');
    const rows=()=>{container.innerHTML=imageAssets.map((asset,index)=>`<button data-image-index="${index}" title="${escape(t('Add'))}"><img src="${escape(asset.url)}" alt=""><span>${escape(asset.name)}</span>${icon('Plus')}</button>`).join('')||`<p class="muted">${escape(t('No results found.'))}</p>`;};rows();
    on(container,'click',e=>{const item=e.target.closest('[data-image-index]');if(!item)return;scene.addImage(imageAssets[Number(item.dataset.imageIndex)].image);closeModal();});
    on($('#image-file'),'change',async e=>{
      const file=e.target.files[0];if(!file)return;
      const error=$('#image-error');const currentLife=modalLife.signal;
      if(!['image/png','image/jpeg','image/webp'].includes(file.type)||file.size>10*1024*1024){error.textContent=t('Invalid file or unsupported format.');error.hidden=false;return;}
      const url=URL.createObjectURL(file),image=new Image();image.src=url;
      try{await image.decode();}catch{URL.revokeObjectURL(url);if(!currentLife.aborted){error.textContent=t('Invalid file or unsupported format.');error.hidden=false;}return;}
      if(currentLife.aborted){URL.revokeObjectURL(url);return;}
      imageAssets.push({name:file.name,url,image});error.hidden=true;rows();
    });
  }
  function setTool(tool){
    if(tool==='cards'){showModal('Your hand',`<div class="cards">${state.hand.map(c=>`<span class="playing-card">${escape(c)}</span>`).join('')}</div>`,'cards');return;}
    if(tool==='visibility'||tool==='lighting'){visibility();return;}
    if(tool==='sounds'||tool==='sound'){audio();return;}
    if(tool==='images'){library();return;}
    if(tool==='clear-effects'){scene.state.effects=[];scene.redraw();return;}
    if(tool==='clear-walls'){scene.state.walls=[];scene.redraw();return;}
    if(tool==='clear-lights'){scene.state.lights=[];scene.redraw();return;}
    if(tool==='shader'){scene.state.fog=!scene.state.fog;scene.redraw();return;}
    if(tool==='automation'){
      showModal('Automation',scene.state.doors.map((d,i)=>`<div class="dice-extra"><span>${escape(t('Door'))} ${i+1}</span>${button(d.open?'Opened':'Closed',`door-state:${i}`,'Door')}</div>`));return;
    }
    state.tool=tool;scene.setTool(tool);renderTools();
  }
  function handleAction(action,target){
    const [kind,id,index]=action.split(':');
    if(kind!=='players'&&kind!=='panels')closePopover();
    if(kind==='tab'){state.tab=id;restorePanel();renderPanel();return;}
    if(kind==='layer'){state.layer=id;state.tool='select';scene.state.layer=id;scene.setTool('select');renderHeader();renderTools();return;}
    if(kind==='tool'){setTool(id);return;}
    if(kind==='house'||kind==='settings'){house.open(kind==='settings'?'interface':undefined);return;}
    if(kind==='library'){library();return;}
    if(kind==='panels'){showPopover(target,`${panels.map(p=>button(p.label,`tab:${p.id}`,p.icon)).join('')}${state.tab==='chat'?button('Clear chat history','clear-chat','Trash'):''}${button('Interface','settings','Gear')}`);return;}
    if(kind==='players'){showPopover(target,'<p><span class="presence" style="display:inline-block"></span> Mestre</p><p>Lia</p><p>Doran</p>');return;}
    if(kind==='mute'){state.muted=!state.muted;sound.muted=state.muted;if($('#audio-preview'))$('#audio-preview').muted=state.muted;renderHeader();return;}
    if(kind==='audio'){audio();return;}
    if(kind==='edit-scene'){editScene();return;}
    if(kind==='clear-chat'){state.messages=[];renderChat();return;}
    if(kind==='panel-reset'){resetLayout();return;}
    if(kind==='panel-expand'){document.body.classList.toggle('panel-wide');return;}
    if(kind==='panel-close'){closePanel();return;}
    if(kind==='restore-panel'){restorePanel();$('#tabs button').focus();return;}
    if(kind==='grid'){scene.state.grid=!scene.state.grid;scene.redraw();renderViewControls();return;}
    if(kind==='fit'){scene.fit();return;}
    if(kind==='zoom-in'){scene.zoom(1.2);return;}
    if(kind==='zoom-out'){scene.zoom(1/1.2);return;}
    if(kind==='dice'){dice();return;}
    if(kind==='die'){addDie(id);return;}
    if(kind==='die-other'){addDie(Number($('#other-die').value));return;}
    if(kind==='dice-clear'){state.expression='';state.modifier=0;$('#modifier').value=0;$('#dice-expression').value='';return;}
    if(kind==='dice-roll'||kind==='dice-private'){
      const result=roll(state.expression);if(!result){$('#dice-error').textContent=t('Invalid dice expression.');$('#dice-error').hidden=false;return;}
      addMessage({author:'Mestre',text:'',roll:result,private:kind==='dice-private'});if(!state.keepOpen)closeModal();return;
    }
    if(kind==='modal-close'){closeModal();return;}
    if(kind==='modal-expand'){$('#modal').classList.toggle('wide');return;}
    if(kind==='modal-reset'){$('#modal').classList.remove('wide');return;}
    if(kind==='create'){entryForm(id);return;}
    if(kind==='folder'){entryForm(id,null,true);return;}
    if(kind==='entry'){
      if(id==='scenes'){state.sceneIndex=Number(index);scene.setScene(Number(index));$('#scene-name').textContent=state.scenes[index].name;renderPanel();}
      else entryForm(id,Number(index));return;
    }
    if(kind==='focus'){scene.focusToken(Number(id)%scene.tokens.length);return;}
    if(kind==='combat-start'){state.combat=true;renderCombat();return;}
    if(kind==='combat-end'){state.combat=false;state.turn=0;state.round=1;renderCombat();return;}
    if(kind==='combat-next'){state.combat=true;state.turn++;if(state.turn>=state.persons.length){state.turn=0;state.round++;}renderCombat();return;}
    if(kind==='combat-prev'){if(state.turn>0)state.turn--;else if(state.round>1){state.round--;state.turn=state.persons.length-1;}renderCombat();return;}
    if(kind==='door-state'){const door=scene.state.doors[id];door.open=!door.open;scene.redraw();target.innerHTML=icon('Door')+escape(t(door.open?'Opened':'Closed'));return;}
  }
  on(document,'click',e=>{
    const target=e.target.closest('[data-action]');if(target&&!target.disabled)handleAction(target.dataset.action,target);
    else if(!e.target.closest('#popover'))closePopover();
  });
  on(document,'input',e=>{if(e.target.id==='volume'){state.volume=Number(e.target.value);sound.volume=state.volume/100;if($('#audio-preview'))$('#audio-preview').volume=state.volume/100;}});
  on($('#modal-backdrop'),'click',e=>{if(e.target===$('#modal-backdrop'))closeModal();});
  on(document,'keydown',e=>{
    if(house?.opened)return;
    if(!$('#modal-backdrop').hidden){
      if(e.key==='Escape'){e.preventDefault();closeModal();return;}
      if(e.key==='Tab'){
        const focusable=[...$('#modal').querySelectorAll('button:not(:disabled), input, textarea, select, [tabindex="0"]')].filter(n=>n.getClientRects().length);
        const first=focusable[0],last=focusable.at(-1);
        if(e.shiftKey&&(document.activeElement===first||document.activeElement===$('#modal'))){e.preventDefault();last?.focus();}
        else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first?.focus();}
      }
      return;
    }
    if(e.key==='Escape'){if(!closePopover())setTool('select');return;}
    if(e.target.closest('input,textarea,select')||e.ctrlKey||e.metaKey||e.altKey)return;
    if(e.target.closest('[role=tablist]')&&['ArrowLeft','ArrowRight','Home','End'].includes(e.key)){
      e.preventDefault();const focused=e.target.closest('[role=tab]')?.id.replace('tab-','')||state.tab;const available=visiblePanels();if(!available.length)return;const old=Math.max(0,available.findIndex(p=>p.id===focused));const next=e.key==='Home'?0:e.key==='End'?available.length-1:(old+(e.key==='ArrowRight'?1:-1)+available.length)%available.length;
      state.tab=available[next].id;renderPanel();$(`#tab-${state.tab}`).focus();return;
    }
    const key=e.key.toUpperCase();if(key==='F'){scene.state.fog=!scene.state.fog;scene.redraw();return;}const tool=dock.tools[state.layer].find(t=>t.key===key);if(tool){e.preventDefault();setTool(tool.id);return;}
    const tab=dock.directories.find(p=>p.key===key&&panels.some(panel=>panel.id===p.id));if(tab){e.preventDefault();state.tab=tab.id;restorePanel();renderPanel();}
  });
  const resize=$('#resize-handle');let resizing=false;
  on(resize,'pointerdown',e=>{if(e.button!==0)return;resizing=true;document.body.classList.remove('panel-wide');resize.setPointerCapture(e.pointerId);});
  on(resize,'pointermove',e=>{if(resizing)setWidth(innerWidth-e.clientX);});
  on(resize,'pointerup',()=>resizing=false);on(resize,'pointercancel',()=>resizing=false);on(resize,'lostpointercapture',()=>resizing=false);
  on(resize,'keydown',e=>{if(['ArrowLeft','ArrowRight','Home'].includes(e.key)){e.preventDefault();const width=$('#sidebar').getBoundingClientRect().width;setWidth(e.key==='Home'?320:width+(e.key==='ArrowLeft'?16:-16));}});
  scene=createExampleScene($('#map'),()=>renderViewControls());
  house=createExampleHouse({t,icon,dock,panels,
    getLocale:()=>locale,setLocale:value=>{locale=value;applyLocale();window.dispatchEvent(new Event('gravewright:locale'));renderAll();},
    getWidth:()=>parseInt(getComputedStyle(document.documentElement).getPropertyValue('--sidebar-width'))||320,setWidth,
    isVisible:(group,id)=>!hiddenControls.has(`${group}:${id}`),
    setVisible:(group,id,visible)=>{const key=`${group}:${id}`;if(visible)hiddenControls.delete(key);else hiddenControls.add(key);renderTools();renderTabs();},
    resetDock:()=>{hiddenControls.clear();panels.splice(0,panels.length,...panelDefaults.map(p=>({...p})));renderTools();renderTabs();},
    reorder:(group,index,direction)=>{const list=group==='panels'?panels:dock.tools[group];const [entry]=list.splice(index,1);list.splice(index+direction,0,entry);renderTools();renderTabs();},
    refreshTools:renderTools,getDice:()=>state.visibleDice,setDice:value=>state.visibleDice=value,
    setPingColor:value=>scene.state.pingColor=value
  });
  renderAll();
  on(window,'beforeunload',()=>{house.destroy();scene.destroy();imageAssets.forEach(asset=>URL.revokeObjectURL(asset.url));sound.pause();if(audioUrl)URL.revokeObjectURL(audioUrl);panelLife.abort();modalLife.abort();life.abort();});
})();
