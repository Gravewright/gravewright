import { gravewright } from '/static/gravewright_modules/frontend-api.js';
import { openPresentation, presentationLabel } from '/static/gravewright_journals/presentation.js';
import { mountModal } from './modal.js';
import { withIcon } from './ui-icons.js';

export function addShowPlayers(element, reference, flush=async()=>{}) {
  if (document.querySelector('#table-workspace')?.dataset.role !== 'gm') return;
  const button=document.createElement('button');button.type='button';button.className='gw-show-players';
  button.textContent=presentationLabel();withIcon(button,'Eye');button.setAttribute('aria-label',presentationLabel());
  button.dataset.showPlayers=reference.kind;
  const header=element.querySelector('header');header.append(button);
  button.onclick=async()=>{
    button.disabled=true;
    try {
      if (await flush() === false) return;
      const state=await gravewright.journals.state();if(!element.isConnected)return;
      openPresentation({id:reference.id,title:reference.name},{members:state.members,targeted:state.targeted_handouts_enabled,temporaryOnly:true,
        send:({targets})=>gravewright.table.present({kind:reference.kind,id:reference.id,...reference.tokenId?{tokenId:reference.tokenId}:{},targets})});
    } catch(error) {
      const alert=element.querySelector('[role=alert]');if(alert){alert.textContent=gravewright.i18n.t(error.message);alert.hidden=false;}
    } finally {button.disabled=false;}
  };
}

let current, generation=0;
const seen=new Set();
window.addEventListener('gravewright:handout.presented',async({detail})=>{
  if(!['actor','item','clock','clue','mindmap'].includes(detail.resource_type)||seen.has(detail.requestId))return;
  seen.add(detail.requestId);if(seen.size>256)seen.delete(seen.values().next().value);
  const revision=++generation;current?.close(true);current=null;
  try {
    const result=await gravewright.table.presentation(detail.ticket);
    if(revision!==generation)return;
    const {view}=result;let element,close,update;
    if(result.kind==='actor'){
      const {openSheet}=await import('/static/gravewright_actors/sheet.js');
      if(revision!==generation)return;
      const sheet=openSheet(document.querySelector('#table-workspace').dataset.tableId,view,result.tokenId?{id:result.tokenId}:null,false,()=>{}, {presentationTicket:detail.ticket});
      element=sheet.element;close=sheet.close;
    } else if (result.kind !== 'item') {
      const { openToolPresentation } = await import('./tool-presentation.js');
      if(revision!==generation)return;
      ({element,close,update}=await openToolPresentation(result,detail.ticket));
      if(revision!==generation){close(true);return;}
    } else {
      element=document.createElement('section');element.className='table-modal-window item-sheet document-presentation';
      element.setDefaultVisible=()=>{};
      element.dataset.itemId=view.id;element.dataset.presentationTicket=detail.ticket;element.dataset.systemId=view.systemId;
      const header=document.createElement('header'),title=document.createElement('strong'),exit=document.createElement('button');
      title.textContent=view.name;exit.type='button';exit.dataset.close='';exit.textContent='×';exit.setAttribute('aria-label',gravewright.i18n.t('Close'));
      header.append(title,exit);element.append(header);element.setAttribute('aria-label',view.name);
      mountModal(element,{nested:true});exit.onclick=()=>element.close();close=force=>element.close(force);
    }
    element.classList.add('document-presentation');
    const entry={close,update,ticket:detail.ticket,element};current=entry;
    const timer=setTimeout(()=>{if(current===entry)current=null;close(true);},result.expiresIn*1000);
    element.addEventListener('close',()=>{clearTimeout(timer);if(current===entry)current=null;},{once:true});
  } catch(error) {console.error(error);}
});
window.addEventListener('gravewright:access-revoked',()=>{generation++;current?.close(true);current=null;});
let checking=false;
window.addEventListener('gravewright:api-event',async({detail})=>{
  if(!current||checking||!['actors.state','tokens.state','resources.state','clocks.state','clues.state','mindmaps.state','ownership.state'].includes(detail?.type))return;
  const entry=current;checking=true;
  try{const result=await gravewright.table.presentation(entry.ticket);if(current===entry)entry.update?.(result);}catch{if(current===entry){current=null;entry.close(true);}}
  finally{checking=false;}
});
