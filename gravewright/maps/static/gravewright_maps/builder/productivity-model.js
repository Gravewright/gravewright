/** Atomic editing helpers; scene state and authored identities remain untouched on failure. */
import { hexGrid, snapToHex } from './hex-tiles.js';
import { clone, objectKinds, selectionBounds, translateSelection, rotateSelection, fitsBounds, doorFits, documentBounds, decorationCorners, sampleAssetId } from './model.js';
import { expandTorchSelection, torchOwner } from './torch-model.js';
import { moveSelectionToLayer } from './layer-model.js';
import { builderLimits } from './limits.js';

export function organizeSelection(document, refs, action, angle = 90) {
    const next = clone(document);
    const parents = new Set(refs.filter(ref => ref.kind === 'decorations').map(ref => ref.id));
    const roots = refs.filter(ref => !parents.has(torchOwner(next, ref.kind, ref.id)?.id));
    const bounds = selectionBounds(next, roots);
    if (!bounds || !roots.length) return null;
    if (action === 'rotate') return rotateSelection(next, roots, angle) ? next : null;
    if (roots.length < 2) return null;
    const vertical = ['top', 'middle', 'bottom', 'distribute-y'].includes(action);
    const axis = vertical ? 'y' : 'x', dimension = vertical ? 'height' : 'width';
    const entries = roots.map(ref => ({ref, box:selectionBounds(next, [ref])})).sort((a,b) => a.box[axis]-b.box[axis]);
    const distribute = action.startsWith('distribute-');
    if (distribute && entries.length < 3) return null;
    if (!['left','center','right','top','middle','bottom','distribute-x','distribute-y'].includes(action)) return null;
    const gap = distribute ? (bounds[dimension] - entries.reduce((sum,entry) => sum+entry.box[dimension],0))/(entries.length-1) : 0;
    let cursor = bounds[axis], changed = false;
    for (const {ref,box} of entries) {
        const target = distribute ? cursor : bounds[axis] + (['center','middle'].includes(action)
            ? (bounds[dimension]-box[dimension])/2 : ['right','bottom'].includes(action) ? bounds[dimension]-box[dimension] : 0);
        cursor += box[dimension]+gap;
        const delta = target-box[axis];
        if (Math.abs(delta) < .000001) continue;
        if (!translateSelection(next,[ref],vertical?0:delta,vertical?delta:0)) return null;
        changed = true;
    }
    return changed ? next : null;
}

export function groupSelection(document, refs, name) {
    if (!refs.length || document.layers.length >= builderLimits.maxLayers || !name.trim() || name.trim().length > 80) return null;
    const next = clone(document), layer = {id:crypto.randomUUID(),name:name.trim(),visible:true,locked:false};
    next.layers.push(layer);
    return moveSelectionToLayer(next,refs,layer.id) ? {document:next,layerId:layer.id} : null;
}

export function selectionBundle(document, refs) {
    const ids = new Set(expandTorchSelection(document,refs).map(ref=>ref.id));
    if (!ids.size || ids.size > 100) throw new Error('Select up to 100 objects.');
    const bundle = clone(document);
    delete bundle.backgroundImage; delete bundle.sceneGeometry;
    for (const kind of objectKinds) bundle[kind]=(bundle[kind]||[]).filter(item=>ids.has(item.id));
    const available=new Set(bundle.assets.map(asset=>asset.assetId)),used=new Set();
    const collect=value=>{if(typeof value==='string'&&available.has(value))used.add(value);
        else if(value&&typeof value==='object')for(const child of Object.values(value))collect(child);};
    for(const kind of objectKinds)collect(bundle[kind]);
    bundle.assets=bundle.assets.filter(asset=>used.has(asset.assetId));
    const layers = new Set(objectKinds.flatMap(kind=>bundle[kind].map(item=>item.layerId)));
    bundle.layers = bundle.layers.filter(layer=>layers.has(layer.id)).map(layer=>({...layer,visible:true,locked:false}));
    return bundle;
}

export function placeBundle(document, bundle, point, layerId, maxObjects = builderLimits.maxObjects) {
    if (!Number.isSafeInteger(maxObjects) || maxObjects < 1 || maxObjects > builderLimits.maxObjects) return null;
    const layer = document.layers.find(layer=>layer.id===layerId);
    const refs = objectKinds.flatMap(kind=>(bundle[kind]||[]).map(item=>({kind,id:item.id})));
    const bounds = selectionBounds(bundle,refs);
    if (!bounds || !layer?.visible || layer.locked || objectKinds.reduce((n,kind)=>n+(document[kind]?.length||0),0)+refs.length>maxObjects) return null;
    const next = clone(document), mapping = new Map(refs.map(ref=>[ref.id,crypto.randomUUID()])), copies=[];
    const dx=point.x-bounds.x, dy=point.y-bounds.y;
    for (const kind of objectKinds) for (const source of bundle[kind]||[]) {
        const item=clone(source);item.id=mapping.get(source.id);item.layerId=layerId;
        if (kind==='walls'||kind==='doors') {item.x1+=dx;item.x2+=dx;item.y1+=dy;item.y2+=dy;}
        else {item.x+=dx;item.y+=dy;}
        if(item.torch) for(const field of ['lightId','particleId','shaderId']) if(mapping.has(item.torch[field]))item.torch[field]=mapping.get(item.torch[field]);
        for(const graph of Object.values(item.blueprint?.graphs||{}))for(const node of graph.nodes){
            if(mapping.has(node.targetId))node.targetId=mapping.get(node.targetId);
            if(node.targetIds)node.targetIds=node.targetIds.map(id=>mapping.get(id)||id);
        }
        (next[kind]||=[]).push(item);copies.push({kind,id:item.id});
    }
    const assets = new Set(next.assets.map(asset=>asset.assetId));
    for(const asset of bundle.assets){
        if(next.assets.some(existing=>existing.assetId===asset.assetId&&existing.role!==asset.role))return null;
        if(!assets.has(asset.assetId)){next.assets.push(clone(asset));assets.add(asset.assetId);}
    }
    if(next.assets.length>builderLimits.maxAssets || next.regions.length>128 || !fitsBounds(next) || !next.doors.every(item=>doorFits(next,item)))return null;
    return {document:next,refs:copies};
}

/** Spacing samples follow the whole stroke, including sparse pointer events. */
export function objectBrushSamples(previous, point, spacing, carry = 0, maximum = 2000) {
    const distance=Math.hypot(point.x-previous.x,point.y-previous.y), samples=[];
    if(!Number.isFinite(spacing)||spacing<.1||!Number.isFinite(distance)||!distance)return {samples,carry};
    if(!Number.isFinite(carry)||carry<0||carry>=spacing)carry=0;
    for(let length=spacing-carry;length<=distance && samples.length<Math.min(2000,maximum);length+=spacing){
        samples.push({x:previous.x+(point.x-previous.x)*length/distance,y:previous.y+(point.y-previous.y)*length/distance});
    }
    return {samples,carry:(carry+distance)%spacing};
}

export function scatterObject(document, point, {assetId,width=1,height=1,rotation=0,scaleVariation=0,rotationVariation=0,layerId}, random=Math.random) {
    if(!assetId||![point.x,point.y,width,height,rotation,scaleVariation,rotationVariation].every(Number.isFinite)||width<=0||height<=0)return null;
    const factor=1+(random()*2-1)*Math.max(0,Math.min(.9,scaleVariation)), size=documentBounds(document);
    const w=Math.max(.05,Math.min(100,width*factor)),h=Math.max(.05,Math.min(100,height*factor));
    const item={id:crypto.randomUUID(),assetId,layerId,x:point.x-w/2,y:point.y-h/2,width:w,height:h,rotation:(rotation+(random()*2-1)*rotationVariation+720)%360};
    if(item.x<0||item.y<0||item.x+w>size.width||item.y+h>size.height)return null;
    return decorationCorners(item).every(corner=>corner.x>=0&&corner.y>=0&&corner.x<=size.width&&corner.y<=size.height)?item:null;
}

export function objectSprayRadius({quantity=5,spacing=1}) {
    return quantity > 1 ? spacing * Math.sqrt(quantity) : 0;
}

/** A stroke keeps one spatial index; accepted items are reserved before callers append them. */
export function createObjectSpray(document, options, random=Math.random) {
    const {quantity=5,spacing=1,layerId,snap=false,snapStep=.5}=options;
    const assets=(options.assetIds||[]).filter(Boolean), bounds=documentBounds(document);
    const valid=Number.isInteger(quantity)&&quantity>=1&&quantity<=100&&Number.isFinite(spacing)&&spacing>=.1&&spacing<=20&&(!snap||(Number.isFinite(snapStep)&&snapStep>0));
    const radius=valid?objectSprayRadius({quantity,spacing}):0, bins=new Map();
    const maximum=Math.min(builderLimits.maxObjects,options.maxObjects??builderLimits.maxObjects);
    let remaining=Number.isSafeInteger(maximum)&&maximum>=0?Math.max(0,maximum-objectKinds.reduce((sum,kind)=>sum+(document[kind]?.length||0),0)):0;
    const key=(x,y)=>`${x},${y}`;
    function reserve(point) {
        const cell=key(Math.floor(point.x/spacing),Math.floor(point.y/spacing));
        if(!bins.has(cell))bins.set(cell,[]);
        bins.get(cell).push(point);
    }
    if(valid)for(const item of document.decorations||[])if(item.layerId===layerId)reserve({x:item.x+item.width/2,y:item.y+item.height/2});
    const contains=point=>Number.isFinite(point?.x)&&Number.isFinite(point?.y)&&point.x>=0&&point.y>=0&&point.x<=bounds.width&&point.y<=bounds.height;
    function dab(point) {
        const items=[],result=reason=>({items,requested:quantity,reason,attempts});
        let attempts=0,checks=0;
        const layer=document.layers.find(layer=>layer.id===layerId);
        if(!valid)return result('invalid');
        if(!layer?.visible||layer.locked)return result('layer');
        if(!assets.length)return result('asset');
        if(!contains(point))return result('outside');
        if(!remaining)return result('limit');
        const attemptLimit=quantity===1?1:quantity*32;
        while(items.length<quantity&&attempts<attemptLimit&&remaining&&checks<200000) {
            const angle=random()*Math.PI*2,distance=attempts?Math.sqrt(random())*radius:0;
            let center={x:point.x+Math.cos(angle)*distance,y:point.y+Math.sin(angle)*distance};
            attempts++;
            if(snap&&hexGrid(document))center=snapToHex(document,center,'center');
            else if(snap)center={x:Math.round(center.x/snapStep)*snapStep,y:Math.round(center.y/snapStep)*snapStep};
            if(!contains(center))continue;
            const bx=Math.floor(center.x/spacing),by=Math.floor(center.y/spacing);
            let clear=true;
            for(let x=bx-1;x<=bx+1&&clear;x++)for(let y=by-1;y<=by+1&&clear;y++)for(const other of bins.get(key(x,y))||[]) {
                checks++;
                if(Math.hypot(center.x-other.x,center.y-other.y)<spacing-1e-9||checks>=200000){clear=false;break;}
            }
            if(!clear)continue;
            const assetId=sampleAssetId(assets,random);
            const item=scatterObject(document,center,{...options,...options.dimensionsByAsset?.[assetId],assetId},random);
            if(!item)continue;
            reserve(center);items.push(item);remaining--;
        }
        return result(items.length===quantity?null:remaining?'space':'limit');
    }
    return {dab,radius,contains,step:Math.max(spacing,radius)};
}
