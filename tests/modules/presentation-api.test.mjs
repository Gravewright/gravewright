import test from 'node:test';
import assert from 'node:assert/strict';
import {presentationCall} from '../../gravewright/modules/static/gravewright_modules/presentation-api.js';

test('presentation reads only its bound actor or independent token snapshot',async()=>{
  const view={id:'actor',canEdit:false},calls=[];
  const api=presentationCall(async(...args)=>{calls.push(args);return {kind:'actor',view,tokenId:'token'};},'ticket');
  assert.equal(await api('actors','sheet',{id:'actor',tokenId:'token'}),view);
  assert.deepEqual(calls[0].slice(0,3),['table','presentation',{ticket:'ticket'}]);
  await assert.rejects(api('actors','sheet',{id:'actor'}),{code:'not_found'});
  await assert.rejects(api('actors','sheet',{id:'different',tokenId:'token'}),{code:'not_found'});
});
test('presentation item reads expose only the presented document and reject mutations',async()=>{
  const view={id:'item',canEdit:false};let calls=0;
  const api=presentationCall(async()=>{calls++;return {kind:'item',view};},'ticket');
  assert.deepEqual((await api('items','state',{})).items,[view]);
  for(const [domain,method] of [['items','update'],['actors','saveSheet'],['dice','roll'],['table','present'],['system','call']]){
    await assert.rejects(api(domain,method,{}),{code:'permission_denied'});
  }
  assert.equal(calls,1);
});
