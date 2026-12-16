/* Adapter for a local rendering of the existing Gravewright house menu. */
window.createExampleHouse = function (options) {
  const host=document.querySelector('#house-host');
  const {t,icon,dock}=options;
  const defaults=JSON.parse(JSON.stringify(dock));
  const preferences={section:'table',profile:'performance',conditions:'classic',pingColor:'#f2c679',pointers:true,sharing:true,focus:false};
  let life=new AbortController(),returnFocus;
  const $=selector=>host.querySelector(selector);
  const esc=value=>String(value).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  function select(section){
    preferences.section=section;
    host.querySelectorAll('[data-house-section]').forEach(button=>{
      const active=button.dataset.houseSection===section;
      button.classList.toggle('house-menu__section--on',active);button.setAttribute('aria-selected',active);button.tabIndex=active?0:-1;
    });
    host.querySelectorAll('.house-menu__pane > [role=tabpanel]').forEach(panel=>panel.hidden=panel.id!==`house-${section}`);
    $('.house-menu__head > strong').textContent=$(`[data-house-section=${section}]`).textContent;
  }
  function renderDock(){
    const groups=[['panels','Panels',options.panels],...dock.layers.map(layer=>[layer.id,layer.label,dock.tools[layer.id]])];
    $('[data-dock-settings-list]').innerHTML=groups.map(([key,label,entries])=>`<details class="dock-preference-group"><summary>${esc(t(label))}</summary><ol>${entries.map((entry,index)=>`<li class="dock-preference-row"><label><input type="checkbox" data-control-toggle="${key}:${entry.id}" ${options.isVisible(key,entry.id)?'checked':''}> ${esc(t(entry.label))}</label><span class="dock-preference-move"><button type="button" data-reorder="${key}:${index}:-1" title="${esc(t('Move up'))}" ${index===0?'disabled':''}>${icon('ArrowUp')}</button><button type="button" data-reorder="${key}:${index}:1" title="${esc(t('Move down'))}" ${index===entries.length-1?'disabled':''}>${icon('ArrowDown')}</button></span></li>`).join('')}</ol></details>`).join('');
  }
  function renderShortcuts(){
    $('[data-shortcut-list]').innerHTML=dock.layers.map(layer=>`<div class="shortcut-group"><h3>${esc(t(layer.label))}</h3>${dock.tools[layer.id].filter(tool=>tool.key).map(tool=>`<div class="shortcut-row"><label for="key-${layer.id}-${tool.id}">${esc(t(tool.label))}</label><input id="key-${layer.id}-${tool.id}" data-shortcut="${layer.id}:${tool.id}" value="${esc(tool.key)}" readonly></div>`).join('')}</div>`).join('');
  }
  function render(){
    life.abort();life=new AbortController();
    host.innerHTML=window.prototypeHouseTemplates[options.getLocale()];
    const sheet=$('.house-menu');sheet.tabIndex=-1;
    $('[data-table-modules]').innerHTML=`<h3>${esc(t('Installed extensions'))}</h3><div class="house-extension"><span>Gravewright Translator</span><span class="muted">${esc(t('Available'))}</span></div>`;
    // Online campaign/package operations remain unavailable in this offline study.
    $('[data-table-marketplace]')?.remove();
    const controls=document.createElement('div');controls.className='house-classic-controls';
    controls.innerHTML=`<label>${esc(t('Width'))}<input type="range" data-sidebar-width min="280" max="520" step="8" value="${options.getWidth()}" aria-label="${esc(t('Width'))}"></label>`;
    $('[data-table-language]').after(controls);
    renderDock();renderShortcuts();
    $('[name=pingColor]').disabled=false;$('[name=pingColor]').value=preferences.pingColor;
    $('[data-map-pointer-visibility]').checked=preferences.pointers;
    $('[data-map-pointer-sharing]').checked=preferences.sharing;
    $('[data-automation-camera-preference]').checked=preferences.focus;
    host.querySelectorAll('[data-render-choice]').forEach(button=>button.setAttribute('aria-checked',button.dataset.renderChoice===preferences.profile));
    host.querySelectorAll('[data-condition-choice]').forEach(button=>button.setAttribute('aria-pressed',button.dataset.conditionChoice===preferences.conditions));
    $('.dice-preferences__choices').disabled=false;
    host.querySelectorAll('[name=faces]').forEach(input=>input.checked=options.getDice().includes(input.value));
    select(preferences.section);
    host.addEventListener('submit',event=>{
      event.preventDefault();
      if(!event.target.matches('[data-dice-settings-form]'))return;
      const selected=[...host.querySelectorAll('[name=faces]:checked')].map(input=>input.value);
      const error=$('[data-dice-settings-error]');error.hidden=selected.length>0;
      if(!selected.length){error.textContent=t('Choose at least one die from the available types.');return;}
      options.setDice(selected);
      const status=$('[data-dice-settings-status]');status.textContent=t('Dice selection saved.');status.hidden=false;
    },{signal:life.signal});
    host.addEventListener('input',event=>{
      if(event.target.matches('[data-sidebar-width]'))options.setWidth(Number(event.target.value));
      if(event.target.name==='pingColor'){preferences.pingColor=event.target.value;options.setPingColor(preferences.pingColor);}
    },{signal:life.signal});
    host.addEventListener('change',event=>{
      const node=event.target;
      if(node.matches('#table-language')){options.setLocale(node.value);render();$('#table-language').focus();}
      if(node.matches('[data-map-pointer-visibility]'))preferences.pointers=node.checked;
      if(node.matches('[data-map-pointer-sharing]'))preferences.sharing=node.checked;
      if(node.matches('[data-automation-camera-preference]'))preferences.focus=node.checked;
      if(node.matches('[data-control-toggle]')){const[group,id]=node.dataset.controlToggle.split(':');options.setVisible(group,id,node.checked);}
    },{signal:life.signal});
    host.addEventListener('click',event=>{
      event.stopPropagation();const node=event.target.closest('button');
      if(event.target.matches('.house-menu-scrim')||node?.matches('.house-menu__close')){close();return;}
      if(!node)return;
      if(node.matches('[data-house-section]'))select(node.dataset.houseSection);
      if(node.matches('[data-render-choice]')){preferences.profile=node.dataset.renderChoice;host.querySelectorAll('[data-render-choice]').forEach(button=>button.setAttribute('aria-checked',button===node));}
      if(node.matches('[data-condition-choice]')){preferences.conditions=node.dataset.conditionChoice;host.querySelectorAll('[data-condition-choice]').forEach(button=>button.setAttribute('aria-pressed',button===node));}
      if(node.matches('[data-dice-settings-reset]'))host.querySelectorAll('[name=faces]').forEach(input=>input.checked=true);
      if(node.matches('[data-dock-reset]')){dock.tools=JSON.parse(JSON.stringify(defaults.tools));options.resetDock();renderDock();}
      if(node.matches('[data-shortcut-reset]')){for(const layer of dock.layers)for(const tool of dock.tools[layer.id])tool.key=defaults.tools[layer.id].find(original=>original.id===tool.id).key;renderShortcuts();options.refreshTools();}
      if(node.matches('[data-reorder]')){const[group,index,direction]=node.dataset.reorder.split(':');options.reorder(group,Number(index),Number(direction));renderDock();$(`[data-control-toggle="${group}:${(group==='panels'?options.panels:dock.tools[group])[Number(index)+Number(direction)].id}"]`)?.focus();}
    },{signal:life.signal});
    host.addEventListener('keydown',event=>{
      event.stopPropagation();
      if(event.key==='Escape'){event.preventDefault();close();return;}
      const field=event.target.closest('[data-shortcut]');
      if(field&&event.key.length===1&&!event.ctrlKey&&!event.altKey&&!event.metaKey){event.preventDefault();const[group,id]=field.dataset.shortcut.split(':');dock.tools[group].find(tool=>tool.id===id).key=event.key.toUpperCase();field.value=event.key.toUpperCase();options.refreshTools();return;}
      const tab=event.target.closest('[data-house-section]');
      if(tab&&['ArrowLeft','ArrowRight','ArrowUp','ArrowDown','Home','End'].includes(event.key)){
        event.preventDefault();const tabs=[...host.querySelectorAll('[data-house-section]')],index=tabs.indexOf(tab);
        const next=event.key==='Home'?0:event.key==='End'?tabs.length-1:(index+(['ArrowUp','ArrowLeft'].includes(event.key)?-1:1)+tabs.length)%tabs.length;
        select(tabs[next].dataset.houseSection);tabs[next].focus();return;
      }
      if(event.key==='Tab'){
        const fields=[...sheet.querySelectorAll('button:not(:disabled),input:not(:disabled),select:not(:disabled),a,summary')].filter(node=>node.tabIndex>=0&&node.getClientRects().length);
        const first=fields[0],last=fields.at(-1);
        if(event.shiftKey&&(document.activeElement===first||document.activeElement===sheet)){event.preventDefault();last?.focus();}
        else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first?.focus();}
      }
    },{signal:life.signal});
  }
  function open(section){returnFocus=document.activeElement;if(section)preferences.section=section;host.hidden=false;render();$(`[data-house-section=${preferences.section}]`).focus();}
  function close(){life.abort();host.hidden=true;host.replaceChildren();if(returnFocus?.isConnected)returnFocus.focus();else document.querySelector('.brand-button')?.focus();}
  return{open,close,get opened(){return !host.hidden;},destroy:()=>{life.abort();}};
};
