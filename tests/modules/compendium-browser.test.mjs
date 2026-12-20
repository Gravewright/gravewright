import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {registerHooks} from 'node:module';
import {compendiumDocument,renderCompendiumContent} from '../../gravewright/table/static/gravewright_table/compendium-preview.js';

const api={i18n:{locale:'en',t:(key,params)=>key.replace(/\{(\w+)\}/g,(match,name)=>params?.[name]??match)}};
globalThis.compendiumTestAPI=api;
const stub=source=>'data:text/javascript,'+encodeURIComponent(source);
const hooks=registerHooks({resolve(specifier,context,next){
  if(specifier==='/static/gravewright_modules/frontend-api.js')return {url:stub('export const gravewright=globalThis.compendiumTestAPI;'),shortCircuit:true};
  if(context.parentURL?.endsWith('/compendiums.js')){
    if(specifier==='./modal.js')return {url:stub('export const mountModal=modal=>globalThis.compendiumTestModal(modal);'),shortCircuit:true};
    if(specifier==='./form-modal.js')return {url:stub('export const openFormModal=()=>{};'),shortCircuit:true};
    if(specifier==='./permissions.js')return {url:stub('export const openPermissions=()=>{};'),shortCircuit:true};
  }
  return next(specifier,context);
}});
const {mountCompendiums}=await import('../../gravewright/table/static/gravewright_table/compendiums.js');hooks.deregister();

const all=node=>[node,...node.children.flatMap(all)];
class Element extends EventTarget{
  constructor(doc,tag){super();this.ownerDocument=doc;this.tagName=tag;this.children=[];this.dataset={};this.attributes={};this.className='';this._text='';this.value='';this.classList={contains:name=>this.className.split(' ').includes(name),add:name=>{this.className+=' '+name;},remove:name=>{this.className=this.className.split(' ').filter(value=>value!==name).join(' ');}};}
  append(...children){for(const child of children){child.remove();child.parent=this;this.children.push(child);}}
  add(child){this.append(child);}
  replaceChildren(...children){for(const child of this.children)child.parent=null;this.children=[];this._text='';this.append(...children);}
  get textContent(){return this._text+this.children.map(child=>child.textContent).join('');}
  set textContent(value){this.replaceChildren();this._text=String(value);}
  get firstChild(){return this.children[0];}
  get childElementCount(){return this.children.length;}
  get isConnected(){return this===this.ownerDocument.body||!!this.parent?.isConnected;}
  setAttribute(name,value){this.attributes[name]=String(value);}
  toggleAttribute(name,on){if(on)this.setAttribute(name,'');else delete this.attributes[name];if(name==='disabled')this.disabled=on;}
  remove(){if(this.parent){this.parent.children=this.parent.children.filter(child=>child!==this);this.parent=null;}}
  focus(){this.ownerDocument.activeElement=this;}
  matches(selector){if(selector.startsWith('.'))return this.classList.contains(selector.slice(1));if(selector.startsWith('[')){const [,key,value]=selector.match(/^\[([^=]+)=([^\]]+)\]$/)||[];return this.attributes[key]===value;}return this.tagName===selector;}
  querySelectorAll(selector){return all(this).slice(1).filter(node=>node.matches(selector));}
  querySelector(selector){return this.querySelectorAll(selector)[0]||null;}
}
function document(){const doc=new EventTarget();doc.createElement=tag=>new Element(doc,tag);doc.body=doc.createElement('body');return doc;}
const rich=(text,attrs={})=>({type:'paragraph',attrs,content:[{type:'text',text}]});
const tick=()=>new Promise(resolve=>setImmediate(resolve));
const entry=(id,kind='item')=>({id,name:'Entry '+id,kind,version:1});

test('native and table snapshots preserve sections while excluding technical metadata and GM sections',()=>{
  const document={type:'item',name:'Authored',data:{description:'Readable',quantity:3,source:'Authored source',privateSource:{text:'DO NOT DISPLAY'},provenance:{text:'DO NOT DISPLAY'},sections:[{title:'Visible',content:{doc:{type:'doc',content:[rich('Section')]}}},{title:'Secret',audience:'gm',content:'SECRET'}]}};
  const native=compendiumDocument(document),snapshot=compendiumDocument({kind:'item',data:document});
  assert.deepEqual(native,snapshot);assert.equal(native.sections.length,2);assert.equal(compendiumDocument(document,{gm:true}).sections.length,3);
  assert.deepEqual(native.facts,[{label:'Quantity',value:'3'},{label:'Source',value:'Authored source'}]);assert(!JSON.stringify(native).includes('DO NOT DISPLAY'));
});

test('rich preview retains headings lists tables and marks without active HTML, URLs or hidden blocks',()=>{
  const doc=document(),content={format:'richtext',doc:{type:'doc',content:[
    {type:'heading',attrs:{level:1},content:[{type:'text',text:'Heading'}]},
    {type:'bulletList',content:[{type:'listItem',content:[rich('Point')]}]},
    {type:'table',content:[{type:'tableRow',content:[{type:'tableHeader',content:[rich('Header')]},{type:'tableCell',content:[rich('Cell')]}]}]},
    {type:'paragraph',content:[{type:'text',text:'<img src=x onerror=alert(1)>',marks:[{type:'bold'},{type:'link',attrs:{href:'javascript:alert(1)'}}]}]},
    rich('SECRET',{visibility:'gm'}),{type:'gwCallout',content:[rich('SECRET CALLOUT')]},
    {type:'unsupported',text:'METADATA',content:[rich('METADATA CHILD')]}
  ]}};
  const rendered=renderCompendiumContent(doc,content),tags=all(rendered).map(node=>node.tagName);
  for(const tag of ['h2','ul','li','table','th','td','strong'])assert(tags.includes(tag),tag);
  assert(rendered.textContent.includes('<img src=x onerror=alert(1)>'));assert(!tags.includes('img'));assert(!tags.includes('a'));assert(!rendered.textContent.includes('SECRET'));assert(!rendered.textContent.includes('METADATA'));
  assert(renderCompendiumContent(doc,content,{gm:true}).textContent.includes('SECRET'));
});

test('plain Markdown becomes readable structure and rendering limits bound hostile input',()=>{
  const doc=document(),rendered=renderCompendiumContent(doc,'# Heading\n\nParagraph with **bold** and `code`.\n\n1. First\n2. Second\n\n- Bullet');
  for(const tag of ['h2','p','strong','code','ol','ul','li'])assert(all(rendered).some(node=>node.tagName===tag));
  const long=renderCompendiumContent(doc,'X'.repeat(500),{budget:40});assert.equal(long.textContent.length,40);assert.equal(long.dataset.truncated,'true');
  const many=renderCompendiumContent(doc,{type:'doc',content:Array.from({length:10000},()=>rich('row'))},{maxNodes:80});assert(all(many).length<=81);assert.equal(many.dataset.truncated,'true');
  const cyclic={type:'doc'};cyclic.content=[cyclic];assert.equal(renderCompendiumContent(doc,cyclic).dataset.truncated,'true');
});

function mount({role='gm',count=103}={}){
  const doc=document(),workspace=doc.createElement('workspace');workspace.dataset={tableId:'table-id',role};doc.getElementById=id=>id==='table-workspace'?workspace:null;
  globalThis.document=doc;globalThis.window=new EventTarget();globalThis.Option=function(text,value){const option=doc.createElement('option');option.textContent=text;option.value=value;return option;};
  const modals=[],reads=[],imports=[];globalThis.compendiumTestModal=modal=>{doc.body.append(modal);modal.close=()=>{modal.remove();modal.dispatchEvent(new Event('close'));};modals.push(modal);return modal;};
  api.compendiums={read:async(payload,options)=>{reads.push({payload,options});return {id:payload.id,type:'gear',data:{description:'# Preview\n\nReadable content'}};},import:async payload=>imports.push(payload)};
  const root=doc.createElement('section');doc.body.append(root);
  const state={packs:[{id:'native:fixture',name:'Synthetic pack',entries:Array.from({length:count},(_,i)=>entry(String(i).padStart(3,'0'),i===0?'actor':'item'))}]};
  const controller=mountCompendiums(root,state);
  return {doc,root,controller,state,modals,reads,imports,rows:()=>root.querySelectorAll('.gw-compendiums__entry')};
}

test('native directory keeps the complete index scrollable and reads only a selected preview',async()=>{
  const ui=mount();try{
    assert.equal(ui.rows().length,103);assert.equal(ui.reads.length,0);
    assert.equal(ui.rows().at(-1).dataset.compendiumEntry,'102');
    assert.equal(ui.root.querySelector('.gw-compendiums__pagination'),null);
    const search=all(ui.root).find(node=>node.type==='search');search.value='Entry 001';search.oninput();assert.equal(ui.rows().length,1);assert.equal(ui.rows()[0].dataset.compendiumEntry,'001');
    search.value='';search.oninput();assert.equal(ui.rows().length,103);assert.equal(ui.reads.length,0);
    ui.rows()[1].querySelector('.gw-compendiums__name').onclick();await tick();assert.equal(ui.reads.length,1);assert(ui.modals[0].textContent.includes('Readable content'));assert(ui.modals[0].querySelector('h2'));
    ui.controller.update({packs:[]});assert.equal(ui.modals[0].isConnected,false);assert.equal(ui.reads[0].options.signal.aborted,true);
  }finally{ui.controller.dispose();}
});

test('native drag payloads preserve same-table scope and restrict player documents',()=>{
  for(const role of ['gm','player']){
    const ui=mount({role,count:2});try{
      const [actor,item]=ui.rows();assert.equal(actor.draggable,role==='gm');assert.equal(item.draggable,true);
      const payloads=new Map(),event={dataTransfer:{setData:(key,value)=>payloads.set(key,value)},preventDefault(){this.prevented=true;}};
      item.ondragstart(event);assert.deepEqual(JSON.parse(payloads.get('application/x-gravewright-compendium')),{campaign:'table-id',packId:'native:fixture',id:'001',kind:'item'});assert.equal(event.dataTransfer.effectAllowed,'copy');
      if(role==='player'){actor.ondragstart(event);assert.equal(event.prevented,true);}
    }finally{ui.controller.dispose();}
  }
});

test('closing a preview aborts its read and late resolution never repopulates detached content',async()=>{
  const ui=mount({count:1});let resolve,signal;api.compendiums.read=(_,options)=>{signal=options.signal;return new Promise(done=>{resolve=done;});};
  try{
    ui.rows()[0].querySelector('.gw-compendiums__name').onclick();await tick();const modal=ui.modals[0];modal.close();assert.equal(signal.aborted,true);
    resolve({data:{description:'LATE BODY'}});await tick();assert(!modal.textContent.includes('LATE BODY'));
  }finally{ui.controller.dispose();}
});

test('a multi-section preview shares one rendering budget across the whole document',async()=>{
  const ui=mount({count:1});api.compendiums.read=async()=>({data:{sections:Array.from({length:64},(_,i)=>({title:'Section '+i,content:{doc:{type:'doc',content:Array.from({length:100},()=>rich('Synthetic content'))}}}))}});
  try{
    ui.rows()[0].querySelector('.gw-compendiums__name').onclick();await tick();
    const modal=ui.modals[0];assert(all(modal).length<2600);assert(modal.textContent.includes('Preview shortened.'));
  }finally{ui.controller.dispose();}
});

test('compendium source messages have reviewed translations with identical placeholders',()=>{
  const keys=['Contents','Source','Cost','Preview shortened.'];
  for(const language of ['pt-BR','es']){
    const messages=JSON.parse(readFileSync(new URL(`../../gravewright/modules/locale_overrides/${language}.json`,import.meta.url),'utf8'));
    for(const key of keys){assert.equal(typeof messages[key],'string',language+': '+key);assert.deepEqual([...messages[key].matchAll(/\{\w+\}/g)].map(m=>m[0]).sort(),[...key.matchAll(/\{\w+\}/g)].map(m=>m[0]).sort());}
  }
});
