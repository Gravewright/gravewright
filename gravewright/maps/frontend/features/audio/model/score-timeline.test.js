import {test} from 'node:test';
import assert from 'node:assert/strict';
import {nextScoreRead} from './score-timeline.js';

const row=(startedAt,extra={})=>({state:'playing',loop:false,startedAt,duration:60,fadeOut:2,...extra});
const score=(playbacks,extra={})=>({state:'playing',serverTime:1000,playbacks,...extra});

test('the next track is read just inside the window in which the server announces it',()=>{
 // It starts at 990+60-2=1048 and is announced from 1043 on.
 assert.equal(nextScoreRead(score([row(990)])),1043.5);
});

test('an already announced track moves the read to the one after it',()=>{
 assert.equal(nextScoreRead(score([row(945),row(1003)])),1056.5);
});

test('an answer that covers its own read time does not repeat it: the playlist ended',()=>{
 assert.equal(nextScoreRead(score([row(945)])),null);
});

test('presets, paused or stopped scores and outgoing fades announce nothing',()=>{
 assert.equal(nextScoreRead(score([row(990,{loop:true,fadeOut:0})])),null);
 assert.equal(nextScoreRead(score([row(990,{fade:{direction:'out'}})])),null);
 assert.equal(nextScoreRead(score([row(990)],{state:'paused'})),null);
 assert.equal(nextScoreRead({state:'stopped',serverTime:1,playbacks:[]}),null);
 assert.equal(nextScoreRead(undefined),null);
});

test('short tracks always leave a future read, so the timeline never stalls',()=>{
 // One-second tracks: the server announces every start up to five seconds ahead.
 const rows=Array.from({length:6},(_,i)=>row(1000+i,{duration:1,fadeOut:0}));
 assert.equal(nextScoreRead(score(rows)),1001.5);
});
