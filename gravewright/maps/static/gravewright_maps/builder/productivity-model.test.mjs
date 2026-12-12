import test from 'node:test';
import assert from 'node:assert/strict';
import { newDocument, decorationCorners } from './model.js';
import { organizeSelection, groupSelection, selectionBundle, placeBundle, objectBrushSamples, scatterObject, createObjectSpray } from './productivity-model.js';
import { playerWalls, areaEvents, playerDocument } from './player-test-model.js';
import { applyBuilderLimits } from './limits.js';

function fixture(){const document=newDocument();document.decorations=[1,4,8].map((x,index)=>({id:crypto.randomUUID(),layerId:document.layers[0].id,assetId:null,empty:true,lever:{state:'off'},name:'Object '+index,x,y:index+1,width:1,height:1,rotation:0}));return document;}
const refs=document=>document.decorations.map(item=>({kind:'decorations',id:item.id}));

test('preset placement enforces current object and asset caps without changing either source',()=>{
    try {
        const source=fixture(),preset=selectionBundle(source,refs(source));
        preset.assets=[{assetId:'new-art',role:'decoration'}];
        for(const maximum of [4000,2000,500]) {
            applyBuilderLimits({maxObjects:maximum,maxAssets:512});
            const target=fixture();target.decorations=Array.from({length:Math.min(2000,maximum)-2},(_,index)=>({...target.decorations[0],id:`existing-${index}`}));
            const before=structuredClone(target),original=structuredClone(preset);
            const result=placeBundle(target,preset,{x:3,y:3},target.layers[0].id);
            assert.equal(Boolean(result),maximum===4000);
            assert.deepEqual(target,before);assert.deepEqual(preset,original);
        }
        for(const maximum of [512,256,64]) {
            applyBuilderLimits({maxAssets:maximum});
            const target=fixture();target.assets=Array.from({length:Math.min(256,maximum)},(_,index)=>({assetId:`art-${index}`,role:'decoration'}));
            const before=structuredClone(target),original=structuredClone(preset);
            assert.equal(Boolean(placeBundle(target,preset,{x:3,y:3},target.layers[0].id)),maximum===512);
            for(const invalid of [NaN,Infinity,0,-1,2001,'2000'])assert.equal(placeBundle(target,preset,{x:3,y:3},target.layers[0].id,invalid),null);
            assert.deepEqual(target,before);assert.deepEqual(preset,original);
        }
    } finally {applyBuilderLimits();}
});

test('grouping uses configured layer limits and leaves rejected selections unchanged',()=>{
    try {
        for(const maximum of [64,32,8]) {
            applyBuilderLimits({maxLayers:maximum});
            const doc=fixture();doc.layers.push(...Array.from({length:Math.min(32,maximum)-1},(_,index)=>({id:`layer-${index}`,name:'Layer',visible:true,locked:false})));
            const before=structuredClone(doc),result=groupSelection(doc,refs(doc),'Group');
            assert.equal(Boolean(result),maximum===64);assert.deepEqual(doc,before);
        }
    } finally {applyBuilderLimits();}
});
test('align and distribute are atomic and respect locked selections',()=>{
    const doc=fixture(),before=structuredClone(doc);
    assert.deepEqual(organizeSelection(doc,refs(doc),'top').decorations.map(item=>item.y),[1,1,1]);
    assert.deepEqual(organizeSelection(doc,refs(doc),'distribute-x').decorations.map(item=>item.x),[1,4.5,8]);
    assert.deepEqual(doc,before);
    doc.layers[0].locked=true;assert.equal(organizeSelection(doc,refs(doc),'top'),null);
});
test('grouping moves selected objects while preserving identities and history input',()=>{
    const doc=fixture(),result=groupSelection(doc,refs(doc),'Danger room');
    assert.equal(result.document.layers.length,2);assert.equal(doc.layers.length,1);
    assert.deepEqual(result.document.decorations.map(item=>item.id),doc.decorations.map(item=>item.id));
    assert.ok(result.document.decorations.every(item=>item.layerId===result.layerId));
});
test('saved bundles preserve presence, remap internal targets and reject out of bounds atomically',()=>{
    const doc=fixture();doc.decorations[0].presenceRadius=2;
    doc.decorations[0].blueprint={graphs:{interact:{nodes:[{type:'reference',targetId:doc.decorations[1].id}]}}};
    const target=newDocument(),bundle=selectionBundle(doc,refs(doc));
    const placed=placeBundle(target,bundle,{x:3,y:3},target.layers[0].id);
    assert.equal(placed.document.decorations[0].presenceRadius,2);
    assert.notEqual(placed.document.decorations[0].id,doc.decorations[0].id);
    assert.equal(placed.document.decorations[0].blueprint.graphs.interact.nodes[0].targetId,placed.document.decorations[1].id);
    assert.equal(target.decorations.length,0);
    assert.equal(placeBundle(target,bundle,{x:39,y:29},target.layers[0].id),null);
});
test('object brush samples a whole path and clamps artwork size at source limits',()=>{
    const first=objectBrushSamples({x:0,y:0},{x:2.5,y:0},1);
    assert.deepEqual(first.samples,[{x:1,y:0},{x:2,y:0}]);assert.equal(first.carry,.5);
    assert.deepEqual(objectBrushSamples({x:2.5,y:0},{x:4,y:0},1,first.carry).samples,[{x:3,y:0},{x:4,y:0}]);
    const doc=fixture();const item=scatterObject(doc,{x:10,y:10},{assetId:crypto.randomUUID(),layerId:doc.layers[0].id,width:2,height:2,scaleVariation:.5,rotationVariation:90},()=>1);
    assert.equal(item.width,3);assert.equal(item.rotation,90);
});
function sprayRandom(seed=1234567){return ()=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed/4294967296;};}
function sprayOptions(doc,overrides={}){return {assetIds:['tree','bush'],layerId:doc.layers[0].id,width:.3,height:.4,quantity:20,spacing:1,...overrides};}
function center(item){return {x:item.x+item.width/2,y:item.y+item.height/2};}
function assertSpacing(items,spacing){
    for(let i=0;i<items.length;i++)for(let j=i+1;j<items.length;j++){
        const a=center(items[i]),b=center(items[j]);
        assert.ok(Math.hypot(a.x-b.x,a.y-b.y)>=spacing-1e-9,'centers overlap the minimum spacing');
    }
}
test('spray places full click clusters and reserves minimum center spacing across the whole stroke',()=>{
    const doc=newDocument(),options=sprayOptions(doc),spray=createObjectSpray(doc,options,sprayRandom());
    const first=spray.dab({x:12,y:12});assert.equal(first.items.length,20);assert.equal(first.reason,null);
    doc.decorations.push(...first.items);
    const second=spray.dab({x:15,y:12});assert.equal(second.items.length,20);
    assertSpacing([...first.items,...second.items],1);
    assert.deepEqual(new Set(first.items.map(item=>item.assetId)),new Set(options.assetIds));
    assert.ok(first.items.every(item=>item.layerId===options.layerId));
    // Returned items are the caller's transaction; the model itself never appends them.
    assert.equal(doc.decorations.length,20);
    assert.deepEqual(objectBrushSamples({x:5,y:5},{x:5,y:5},spray.step,.2),{samples:[],carry:.2});
});
test('spray respects snapped centers, existing objects on the chosen layer and rotated footprints',()=>{
    const doc=newDocument();doc.columns=12;doc.rows=12;
    const existing={id:'existing',layerId:doc.layers[0].id,x:1,y:1,width:1,height:1,rotation:0};
    doc.decorations.push(existing,{...existing,id:'other-layer',layerId:'other'});
    const spray=createObjectSpray(doc,sprayOptions(doc,{quantity:50,spacing:.6,width:1.7,height:.7,rotation:45,rotationVariation:180,scaleVariation:.3,snap:true,snapStep:.5}),sprayRandom());
    const result=spray.dab({x:1.2,y:1.2});assert.ok(result.items.length>0);assert.equal(result.reason,'space');
    assertSpacing([existing,...result.items],.6);
    for(const item of result.items){
        const point=center(item);assert.equal(point.x%.5,0);assert.equal(point.y%.5,0);
        for(const corner of decorationCorners(item))assert.ok(corner.x>=0&&corner.y>=0&&corner.x<=12&&corner.y<=12);
    }
    assert.equal(scatterObject(doc,{x:.8,y:.8},{assetId:'tree',width:1.5,height:1.5,rotation:45},sprayRandom()),null);
});
test('one-object spray uses only the pointed center and rejects outside points without edge clamping',()=>{
    const doc=newDocument(),spray=createObjectSpray(doc,sprayOptions(doc,{quantity:1,snap:true,snapStep:1}),sprayRandom());
    assert.equal(spray.radius,0);
    assert.deepEqual(center(spray.dab({x:4.2,y:5.1}).items[0]),{x:4,y:5});
    assert.equal(spray.dab({x:4.2,y:5.1}).items.length,0);
    for(const point of [{x:-.01,y:10},{x:40.01,y:10},{x:NaN,y:1}]){
        const result=spray.dab(point);assert.equal(result.reason,'outside');assert.equal(result.attempts,0);
    }
    doc.decorations.push({id:'different',layerId:'other',x:5.85,y:5.8,width:.3,height:.4});
    const other=createObjectSpray(doc,sprayOptions(doc,{quantity:1}),sprayRandom());
    assert.equal(other.dab({x:6,y:6}).items.length,1);
});
test('dense spray requests are bounded and refuse disabled layers, missing art and invalid settings',()=>{
    const doc=newDocument(),options=sprayOptions(doc,{quantity:100,spacing:.1,snap:true,snapStep:20});
    const result=createObjectSpray(doc,options,()=>.5).dab({x:20,y:20});
    assert.equal(result.items.length,1);assert.equal(result.reason,'space');assert.ok(result.attempts<=3200);
    for(const overrides of [{quantity:0},{quantity:101},{quantity:1.5},{spacing:0},{spacing:21},{spacing:NaN},{snapStep:0}]){
        assert.equal(createObjectSpray(doc,{...options,...overrides}).dab({x:5,y:5}).reason,'invalid');
    }
    assert.equal(createObjectSpray(doc,{...options,assetIds:[]}).dab({x:5,y:5}).reason,'asset');
    doc.layers[0].locked=true;assert.equal(createObjectSpray(doc,options).dab({x:5,y:5}).reason,'layer');
    doc.layers[0].locked=false;doc.layers[0].visible=false;
    assert.equal(createObjectSpray(doc,options).dab({x:5,y:5}).reason,'layer');
});
test('spray on large maps honors all object kinds and the configured limit across dabs',()=>{
    try {
        applyBuilderLimits({maxObjects:500});
        const doc=newDocument();doc.columns=400;doc.rows=400;
        doc.walls=Array.from({length:497},(_,index)=>({id:`wall-${index}`,x1:0,y1:0,x2:1,y2:1}));
        const spray=createObjectSpray(doc,sprayOptions(doc,{quantity:100,spacing:20}),sprayRandom());
        const result=spray.dab({x:200,y:200});assert.equal(result.items.length,3);assert.equal(result.reason,'limit');
        assert.equal(spray.dab({x:250,y:250}).items.length,0);
        assert.equal(objectBrushSamples({x:0,y:0},{x:400,y:400},.1,0,32).samples.length,32);
    } finally {applyBuilderLimits();}
});
test('player walls leave door openings and honor pass channels and hidden layers',()=>{
    const doc=fixture(),layerId=doc.layers[0].id;
    doc.walls=[{id:crypto.randomUUID(),layerId,x1:5,y1:0,x2:5,y2:10,thickness:.2}];
    doc.doors=[{id:crypto.randomUUID(),layerId,x1:5,y1:3,x2:5,y2:4,state:'open',thickness:.2}];
    const walls=playerWalls(doc);assert.equal(walls.length,3);assert.equal(walls[2].door_state,'open');
    doc.layers[0].visible=false;assert.equal(playerWalls(doc).length,0);assert.equal(playerDocument(doc).decorations.length,0);
});
test('area rehearsal detects enter and exit during a crossing without editing the source',()=>{
    const doc=fixture();doc.decorations[0].presenceRadius=1;
    const before=structuredClone(doc),events=areaEvents(doc,{x:0,y:1.5},{x:5,y:1.5});
    assert.deepEqual(events.map(event=>event.event),['presence:enter','presence:exit']);assert.deepEqual(doc,before);
    doc.decorations[0].presenceRadius=.05;
    assert.deepEqual(areaEvents(doc,{x:0,y:1.5},{x:200,y:1.5}).map(event=>event.event),['presence:enter','presence:exit']);
    const actor=crypto.randomUUID();
    doc.decorations=[];doc.regions=[{id:crypto.randomUUID(),layerId:doc.layers[0].id,x:1,y:1,width:1,height:1,enabled:true,filters:{actorIds:[actor]}}];
    assert.equal(areaEvents(doc,{x:0,y:1.5},{x:4,y:1.5},{actorId:crypto.randomUUID()}).length,0);
    assert.equal(areaEvents(doc,{x:0,y:1.5},{x:4,y:1.5},{actorId:actor}).length,2);
});
