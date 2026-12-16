import test from 'node:test';
import assert from 'node:assert/strict';
import {bindRollResult, rollResultContext, setRollResultVisible} from '../../gravewright/modules/static/gravewright_modules/roll-results.js';
import {SurfaceRegistry} from '../../gravewright/modules/static/gravewright_modules/surface-registry.js';
import {createDomainApi} from '../../gravewright/modules/static/gravewright_modules/domain-api.js';

class Element {
  children = []; hidden = false; className = '';
  ownerDocument = {createElement: () => new Element()};
  classList = {contains: name => this.className.split(' ').includes(name)};
  append(child) { child.parent = this; this.children.push(child); }
  remove() { if (this.parent) this.parent.children = this.parent.children.filter(child => child !== this); }
  querySelector() { return {textContent:'Attack'}; }
}
const tick = () => new Promise(resolve => setImmediate(resolve));
const message = () => ({id:'7', sceneId:null, from:{id:'u',name:'Player'}, visibility:'gm', at:123,
  text:'Attack', roll:{expression:'2d6', result:{value:{value:8},rolls:[]}}, html:'private HTML', audience:['u']});

test('roll surfaces receive isolated snapshots, with no recipient list or rendered HTML', () => {
  const element = new Element(), source = message();
  bindRollResult(element, source);
  source.roll.result.value.value = 999;
  const first = rollResultContext(element);
  assert.equal(first.roll.result.value.value,8);
  assert.equal(first.visibility,'gm');
  assert.equal(first.displayLabel,'Attack');
  assert.equal(first.html,undefined);
  assert.equal(first.audience,undefined);
  first.roll.result.value.value = -1;
  assert.equal(rollResultContext(element).roll.result.value.value,8);
  assert.equal(rollResultContext(new Element()),undefined);
  assert.ok(createDomainApi(()=>{}).capabilities().surfaces.includes('dice.result'));
});

test('late result replacements cover existing and future cards with frozen data and per-card cleanup', async () => {
  const registry = new SurfaceRegistry(()=>({})), element = new Element(), native = new Element();
  element.append(native);bindRollResult(element,message());
  const releaseCard = registry.attach(element,'dice.result',rollResultContext(element));
  const blocks=[],disposed=[];
  const unregister = registry.register('dice.result',{mode:'replace',mount(block){
    blocks.push(block);block.onDispose(()=>disposed.push(block.context.messageId));
    assert.throws(()=>{block.context.roll.result.value.value=99},TypeError);
  }});
  registry.attach(new Element(),'dice.result',{...rollResultContext(element),messageId:'8'});
  await tick();
  assert.equal(blocks.length,2);assert.equal(native.hidden,true);
  releaseCard();assert.equal(blocks[0].signal.aborted,true);assert.equal(native.hidden,false);
  assert.deepEqual(disposed,['7']);
  unregister();assert.equal(blocks[1].signal.aborted,true);assert.deepEqual(disposed,['7','8']);
  registry.close();
});

test('failed result renderer restores the native card and a disposed async mount cannot hide it later', async () => {
  const errors=[],registry=new SurfaceRegistry(()=>({}),e=>errors.push(e));
  const element=new Element(),native=new Element();element.append(native);
  registry.attach(element,'dice.result',{});
  const release=registry.register('dice.result',{mode:'replace',mount(){throw Error('renderer failure')}});
  await tick();assert.equal(native.hidden,false);assert.equal(errors.length,1);release();
  let finish,signal;
  const remove=registry.register('dice.result',{mode:'replace',mount(block){signal=block.signal;return new Promise(r=>finish=r)}});
  remove();assert.equal(signal.aborted,true);assert.equal(native.hidden,false);
  finish();await tick();assert.equal(native.hidden,false);assert.equal(element.children.length,1);
  registry.close();
});

test('independent replacements preserve the default visibility until the last owner leaves', () => {
  for (const publicFirst of [false, true]) {
    const element = new Element(), native = new Element(), hidden = new Element();
    hidden.hidden = true;
    element.append(native); element.append(hidden); bindRollResult(element, message());
    const registry = new SurfaceRegistry(() => ({})), moduleOwner = {};
    registry.attach(element, 'dice.result', rollResultContext(element));
    setRollResultVisible(element, moduleOwner, false);
    const unregister = registry.register('dice.result', {mode:'replace', mount(){}});
    if (publicFirst) unregister();
    else setRollResultVisible(element, moduleOwner, true);
    assert.equal(native.hidden, true);
    if (publicFirst) setRollResultVisible(element, moduleOwner, true);
    else unregister();
    assert.equal(native.hidden, false);
    assert.equal(hidden.hidden, true);
    registry.close();
  }
});
