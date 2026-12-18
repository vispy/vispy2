import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';

// Execute the real browser event handlers with a deterministic RAF clock.
// Keep Python responses and GPU completion under independent control.
function harness(bytes = [0,0,0,255]) {
  const calls = [], steps = [], raf = new Map(), frames = [], listeners = {};
  let worker, sequence = 0, held, rendering = false;
  const canvas = {
    isConnected: false, style: {setProperty() {}},
    getBoundingClientRect: () => ({left:0,top:0,width:400,height:300}),
    addEventListener: (key, fn) => { listeners[key] = fn; },
  };
  class Worker {
    constructor() { worker = this; }
    postMessage(m) { calls.push(m); }
    terminate() {}
  }
  async function draw(type) {
    assert.equal(rendering, false, 'GPU submissions overlap');
    rendering = true;
    frames.push(type);
    if (held) await held;
    rendering = false;
  }
  const context = {
    window: {}, navigator: {}, performance, Worker, URL, clearTimeout,
    matchMedia: () => ({matches:false}),
    requestAnimationFrame: fn => { raf.set(++sequence, fn); return sequence; },
    cancelAnimationFrame: id => raf.delete(id),
    orbitParticles: () => ({step: t => steps.push(t),setLightScale() {},destroy() {}}),
    acquireWebGPU: async () => ({
      device:{lost:new Promise(()=>{}),addEventListener(){},destroy(){}},
      context:{configure(){},unconfigure(){}}
    }),
    Drp2WebGpuRuntime: class {
      executePacketSet() {return draw('packet');}
      renderFrame() {return draw('animation');}
      async captureRgba() {await draw('capture');return {width:1,height:1,data:bytes};}
      destroy() {}
    },
    OffscreenCanvas: class {
      getContext() {return {putImageData(){}};}
      convertToBlob() {return 'PNG';}
    },
    ImageData: class {},
  };
  const src = readFileSync(new URL('../examples/browser/runtime.js', import.meta.url),'utf8')
    .replace(/^import .*$/gm,'').replaceAll('export function','function')
    .replaceAll('import.meta.url',"'http://localhost/runtime.js'");
  const start = runInNewContext(src+'\nstart;',context);
  const api = start({canvas,onFrame(){canvas.isConnected=true;},onStatus(){},onBusy(){},
    onOutput(error){assert.fail(String(error));}});
  const flush = () => new Promise(resolve=>setImmediate(resolve));
  return {api,steps,calls,frames,canvas,raf,
    async tick(t){const callbacks=[...raf.values()];raf.clear();for(const f of callbacks) f(t);await flush();},
    reply(){return worker.onmessage({data:{frame:{packets:{}, motion:{},kind:'input'}}});},
    wheel(){listeners.wheel({deltaY:-5,clientX:10,clientY:20,preventDefault(){}});},
    hold(){let resume;held=new Promise(resolve=>{resume=resolve;});return ()=>{held=null;resume();};},
  };
}

test('motion continues with worker outstanding and on every navigation frame', async()=>{
  const h=harness();
  await h.api.run('example');await h.reply();await h.tick(0);
  h.wheel();await h.tick(16);await h.tick(32);
  assert.equal(h.steps.length,3);
  for(let i=3;i<=62;i++) {
    h.wheel(); h.wheel();
    const response=h.reply();await h.tick(i*16);await response;
  }
  assert.equal(h.steps.length,63);
  assert(Math.abs(h.steps.at(-1)-0.992)<1e-6);
  assert.equal(h.frames.length,64);
  assert.equal(h.calls.at(-1).events.length,1);
  h.api.play(false);
  const response=h.reply();await h.tick(1200);await response;
  assert.equal(h.steps.length,63);
  h.api.play(true);await h.tick(5000);
  assert.equal(h.steps.at(-1),h.steps.at(-2));
  h.api.stop();await h.tick(5016);assert.equal(h.steps.length,64);
});

test('capture serializes a slow draw, pending input, reset and rerun', async()=>{
  const h=harness();
  await h.api.run('a');await h.reply();
  const resume=h.hold();await h.tick(0);
  const capture=h.api.capture();h.wheel();await h.tick(20);
  assert.equal(h.calls.length,1);
  resume();assert.equal(await capture,'PNG');
  assert.equal(h.calls.at(-1).kind,'input');
  const response=h.reply();await h.tick(50);await response;
  h.api.resetView();assert.equal(h.calls.at(-1).events[0].kind,'reset');
  const reset=h.reply();await h.tick(70);await reset;
  await h.api.run('b');await h.reply();await h.tick(100);
  assert.equal(h.steps.at(-1),0);
  const end=h.frames.length;
  h.wheel();const stale=h.reply();h.api.stop();await stale;await h.tick(120);
  assert.equal(h.frames.length,end);
});

test('bad readbacks never produce a PNG and release the frame lock', async()=>{
  for (const bytes of [[], [0,0,0,0]]) {
    const h=harness(bytes);
    await h.api.run('a');await h.reply();await h.tick(0);
    await assert.rejects(h.api.capture(), /Invalid capture|Empty GPU/);
    await h.tick(16);
    assert.equal(h.steps.length,2);
  }
});

test('reattachment wakes the animation, with the desktop cap on long frames', async()=>{
  const h=harness();
  await h.api.run('a');await h.reply();await h.tick(0);
  h.canvas.isConnected=false;
  await h.tick(20);await h.tick(300);
  assert.equal(h.steps.length,1);
  h.canvas.isConnected=true;
  await h.tick(700);
  assert.equal(h.steps.at(-1),0);
  for(let i=1;i<=10;i++) await h.tick(700+200*i);
  assert(Math.abs(h.steps.at(-1)-1)<1e-6);
  h.canvas.isConnected=false;h.api.play(false);
  await h.tick(2800);assert.equal(h.raf.size,0);
  h.api.play(true);await h.tick(2900);h.api.stop();
  assert.equal(h.raf.size,0);
});

test('reject retiring readback and guard scene changes during GPU work', async()=>{
  const h=harness();
  await h.api.run('a');await h.reply();await h.tick(0);
  h.wheel();h.wheel();
  const release=h.hold(), frame=h.reply();await h.tick(16);
  await h.api.run('b');await h.api.select(2);
  assert.equal(h.calls.at(-1).kind,'input');
  release();await frame;
  const queued=h.reply();await h.tick(32);await queued;
  const unlock=h.hold(), png=h.api.capture();
  await h.api.run('c');await h.api.select(1);
  assert.equal(h.calls.at(-1).kind,'input');
  h.api.stop();unlock();await assert.rejects(png,/Scene closed/);
  await h.api.run('d');await h.reply();await h.tick(100);
  assert.equal(h.steps.at(-1),0);
});
