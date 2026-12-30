import test from 'node:test';
import assert from 'node:assert/strict';
import {defaultBlueprint, eventGraph, validateBlueprint, upgradeBlueprint, simulateGraph, blueprintEventsFor,
    blueprintEventMetadata, connectNodes} from './blueprint-model.js';

test('materialized subgraphs retain version pins through native editing and simulation', () => {
    const blueprint = defaultBlueprint(), graph = blueprint.graphs.interact = eventGraph('interact');
    graph.nodes.push({id:'sg_native',type:'setVariable',scope:'element',name:'Count',valueType:'number',value:7,x:100,y:20});
    connectNodes(graph, 'event', 'next', 'sg_native');
    blueprint.instances = [{event:'interact',id:'call',templateId:'00000000-0000-4000-8000-000000000001',templateVersion:3,nodeIds:['sg_native']}];
    const loaded = upgradeBlueprint(blueprint);
    loaded.graphs.interact.nodes[1].value = 11;
    validateBlueprint(loaded);
    assert.deepEqual(loaded.instances, blueprint.instances);
    assert.equal(simulateGraph(loaded, 'interact', 'closed').actions[0].value, 11);
    assert.equal(blueprint.graphs.interact.nodes[1].value, 7);
    const unknown = structuredClone(loaded);
    unknown.instances[0].executor = 'arbitrary';
    assert.throws(() => validateBlueprint(unknown), /Invalid blueprint subgraph/);
});

test('native events roundtrip and use the same ports, controls and memory as other graphs', () => {
    for (const kind of ['door','lever','torch','region']) for (const event of ['scene:activate','token:configure']) {
        const blueprint = defaultBlueprint(kind), graph = blueprint.graphs[event] = eventGraph(event);
        graph.nodes.push({id:'once',type:'once',x:100,y:20},{id:'action',type:'reveal',x:200,y:20});
        connectNodes(graph,'event','next','once'); connectNodes(graph,'once','true','action');
        assert.ok(blueprintEventsFor(kind).includes(event));
        assert.ok(blueprintEventMetadata(event,kind).label);
        assert.deepEqual(upgradeBlueprint(blueprint),blueprint);
        validateBlueprint(blueprint);
        const current = kind === 'door' ? 'closed' : kind === 'region' ? 'empty' : 'off';
        const first = simulateGraph(blueprint,event,current,current,{}, {memory:{}});
        assert.equal(first.actions.length,1);
        assert.equal(simulateGraph(blueprint,event,current,current,{}, {memory:first.memory}).actions.length,0);
    }
});
