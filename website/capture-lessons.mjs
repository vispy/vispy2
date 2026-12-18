import {resolve} from 'node:path';
import {chromium} from 'playwright-core';
import {readFileSync,writeFileSync,mkdirSync} from 'node:fs';
import assert from 'node:assert/strict';
const [output, url, ...args] = process.argv.slice(2);
assert(output && url, 'Usage: node capture-lessons.mjs OUTPUT LOOPBACK_URL [Chrome flags]');
const origin = new URL(url);
assert(['127.0.0.1', 'localhost'].includes(origin.hostname), 'Use a loopback preview');
const root = resolve(output) + '/';
const source = readFileSync('lessons.js', 'utf8');
// Match each template independently so preceding ordinary blocks cannot be captured.
const examples = [];
for (const match of source.matchAll(/\$\{py\(`(.*?)`(?:, \{ id: '([^']+)', mode: '([^']+)' \})?\)\}/gs)) {
  if (match[2]) examples.push({id: match[2], mode: match[3], code: match[1].trim()});
}
assert(examples.length >= 7, 'Expected progressive 2D and 3D lessons');
assert.equal(new Set(examples.map(row => row.id)).size, examples.length);
mkdirSync(root+'lessons',{recursive:true});
const browser=await chromium.launch({executablePath:process.env.CHROME,headless:false,args});
try {
 const page=await browser.newPage({viewport:{width:1440,height:1000}});
 await page.route('**/*',r=>r.request().url().startsWith(origin.origin + '/')?r.continue():r.abort());
 await page.goto(origin.origin + '/#guide/start');
 await page.evaluate(async()=>{
  const {start}=await import('./engine/runtime.js');
  const canvas=document.createElement('canvas');canvas.width=720;canvas.height=480;document.body.appendChild(canvas);
  let done,frame,output='';
  const engine=start({canvas,onFrame:f=>frame=f,onOutput:t=>output+=t+'\n',onStatus:()=>{},onBusy:b=>{if(!b)queueMicrotask(()=>done?.());}});
  window.captureLesson=(code,mode)=>new Promise(resolve=>{
   frame=null;output='';const timeout=setTimeout(()=>{done=null;engine.stop();resolve({error:'timeout',output})},90000);
   done=async()=>{done=null;clearTimeout(timeout);try{const blob=await engine.capture();
    const image=await createImageBitmap(blob);
    const ctx=new OffscreenCanvas(160,120).getContext('2d', { willReadFrequently: true });
    ctx.drawImage(image,0,0,160,120);
    image.close();
    const pixels=ctx.getImageData(0,0,160,120).data;
    if(!pixels.some((v,i)=>i%4!==3 && Math.abs(v-pixels[i%4])>30))throw Error('Blank capture');
    resolve({frame,output,bytes:Array.from(new Uint8Array(await blob.arrayBuffer()))});}catch(e){resolve({frame,output,error:String(e)})}};
   engine.run(code,{mode});
  });
 });
 const results=[];
 for(const row of examples){
  const result=await page.evaluate(([code,mode])=>window.captureLesson(code,mode),[row.code,row.mode]);
  assert(result.frame && !result.error,JSON.stringify({id:row.id,...result}));
  writeFileSync(root+'lessons/'+row.id+'.png',Buffer.from(result.bytes));
  delete result.bytes;results.push({id:row.id,source:row.code,...result});
 }
 writeFileSync(root+'webgpu-results.json',JSON.stringify(results,null,2));
} finally {await browser.close()}
