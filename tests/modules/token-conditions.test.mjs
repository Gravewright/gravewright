import test from 'node:test';
import assert from 'node:assert/strict';
import {projectTokenConditionsContext,attachTokenConditionsSurfaces,tokenConditionsContext} from '../../gravewright/tokens/static/gravewright_tokens/conditions-surface.js';

const token=()=>({id:'token',mapId:'scene',actorId:'actor',actorType:'character',systemId:'example.system',version:4,
  name:'',linkMode:'snapshot',canControl:false,canOpenSheet:false,
  data:{private:'Do not expose'},snapshot:{private:'Do not expose'},bars:{private:99},conditions:[{description:'Private'}],permissions:{default:'none'}});

test('token conditions projection keeps only visible identity and capabilities, preserving hidden names and snapshot identity',()=>{
  const value=token(),context=projectTokenConditionsContext(value,'scene');
  assert.deepEqual(context,{sceneId:'scene',tokenId:'token',actorId:'actor',actorType:'character',systemId:'example.system',canEdit:false,
    token:{id:'token',actorId:'actor',actorType:'character',name:'',linkMode:'snapshot',version:4,canControl:false,canOpenSheet:false}});
  assert.equal(JSON.stringify(context).includes('private'),false);
  value.name='Changed';assert.equal(context.token.name,'');
  assert.throws(()=>{context.token.canControl=true;},TypeError);
  assert.equal(projectTokenConditionsContext(value,'another-scene'),null);
  const masked=projectTokenConditionsContext({...value,actorId:null},'scene');
  assert.equal(masked.actorId,null);assert.equal(masked.token.actorId,null);assert.equal(masked.tokenId,'token');
  const controlled=projectTokenConditionsContext({...token(),canControl:true,canOpenSheet:true,linkMode:'linked'},'scene');
  assert.equal(controlled.canEdit,true);assert.equal(controlled.token.linkMode,'linked');
});

class Element extends EventTarget {
  constructor(doc){super();this.ownerDocument=doc;this.dataset={};this.children=[];this.isConnected=true;}
  insertBefore(node,before){const index=this.children.indexOf(before);this.children.splice(index<0?this.children.length:index,0,node);}
  querySelector(){return this.form;}
  remove(){this.isConnected=false;}
}
test('conditions extend the existing editor per token and dispose without altering native controls',()=>{
  const doc={};doc.createElement=()=>new Element(doc);
  const editor=new Element(doc),form=new Element(doc);editor.form=form;editor.children.push(form);
  const roots=attachTokenConditionsSurfaces(editor,[token(),{...token(),id:'second'}, {...token(),mapId:'other'}],'scene');
  assert.equal(roots.length,2);assert.equal(editor.children.at(-1),form);
  assert.equal(tokenConditionsContext(roots[0]).tokenId,'token');
  assert.equal(tokenConditionsContext(roots[1]).tokenId,'second');
  let closes=0;for(const root of roots)root.addEventListener('gravewright:surface-close',()=>closes++);
  editor.remove();assert.equal(closes,2);assert.equal(tokenConditionsContext(roots[0]),null);
  editor.remove();assert.equal(closes,2);
});
