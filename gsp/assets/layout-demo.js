(() => {
function init() {
 document.querySelectorAll('[data-layout-demo]').forEach(root => {
 if(root.dataset.ready) return; root.dataset.ready='true';
 const find=s=>root.querySelector(s), width=find('[data-width]'), split=find('[data-split]'), guides=find('[data-guides]');
 function update(){
 const n=Number(width.value),u=Number(split.value)/1000,q=Math.min(n,Math.max(0,Math.floor(u*n+.5))),reserve=24;
 find('[data-width-label]').textContent=n+' px';find('[data-split-label]').textContent=u.toFixed(3);
 find('[data-canvas]').setAttribute('viewBox',`0 0 ${n} 400`);find('[data-canvas]').setAttribute('aria-label',`Two panels share the quantized edge x equals ${q} in a ${n} by 400 logical target`);
 const attrs=(s,a)=>Object.entries(a).forEach(([k,v])=>find(s).setAttribute(k,String(v)));
 attrs('[data-left]',{width:q});attrs('[data-right]',{x:q,width:n-q});attrs('[data-edge]',{d:`M${q} 0V400`});
 attrs('[data-plot-left]',{x:Math.min(reserve,q/4),width:Math.max(1,q-2*Math.min(reserve,q/4)),visibility:guides.checked?'visible':'hidden'});
 attrs('[data-plot-right]',{x:q+Math.min(reserve,(n-q)/4),width:Math.max(1,n-q-2*Math.min(reserve,(n-q)/4)),visibility:guides.checked?'visible':'hidden'});
 attrs('[data-left-label]',{x:q/2,'font-size':Math.min(30,q/5)});attrs('[data-right-label]',{x:q+(n-q)/2,'font-size':Math.min(30,(n-q)/5)});find('[data-left-label]').textContent=q+' px';find('[data-right-label]').textContent=(n-q)+' px';
 find('[data-result]').textContent=`Shared edge x = ${q}`;
 find('[data-formula]').textContent=`Q(${u.toFixed(3)}, ${n}) = floor(${(u*n).toFixed(3)} + 0.5) = ${q}`;
 find('[data-extents]').textContent=`Left: (0, 0, ${q}, 400) · Right: (${q}, 0, ${n-q}, 400)`;
 }
 [width,split,guides].forEach(e=>e.addEventListener('input',update));
 root.querySelectorAll('[data-preset]').forEach(e=>e.addEventListener('click',()=>{width.value=e.dataset.preset;split.value=500;update();}));update();
 });
}
if(typeof document$!=='undefined') document$.subscribe(init);else if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);else init();
})();

(() => {
  function bootMixed() {
    document.querySelectorAll('[data-mixed-demo]').forEach(root => {
      if (root.dataset.ready) return;
      root.dataset.ready = 'true';
      const get = name => root.querySelector('[data-' + name + ']');
      const pan = get('pan'), zoom = get('zoom');
      function draw() {
        const start = Number(pan.value), gain = Number(zoom.value);
        const x = t => Math.round(60 * (t - start));
        const left = x(4), right = x(6);
        get('band').setAttribute('x', 20 + left);
        get('edges').setAttribute('d', 'M'+(20+left)+' 12V212M'+(20+right)+' 12V212');
        const wave = [];
        for(let i=0;i<=600;i++){
          const t = start + i/60;
          const signal = 16*Math.sin(5*t) + 10*Math.cos(10*t) +
              48*Math.exp(-2*(t-5)**2)*Math.cos(15*t);
          wave.push((i?'L':'M') + (20+i) + ' ' + (112-gain*signal).toFixed(2));
        }
        get('signal').setAttribute('d', wave.join(' '));
        get('ticks').replaceChildren();
        for(let t = 2*Math.ceil(start/2); t<=start+10; t+=2){
          const tick=document.createElementNS('http://www.w3.org/2000/svg','text');
          tick.setAttribute('x',20+x(t));tick.setAttribute('y',242);
          tick.setAttribute('text-anchor','middle');tick.textContent=t+'s';
          get('ticks').append(tick);
        }
        get('readout').textContent='Band in plot pixels · x = '+left+'–'+right+' · height = 200 px';
        pan.setAttribute('aria-valuetext',start+' to '+(start+10).toFixed(1)+' seconds');
        zoom.setAttribute('aria-valuetext',gain+' times');
      }
      get('reset').onclick = () => {pan.value=0;zoom.value=1;draw()};
      [pan,zoom].forEach(input=>input.oninput=draw);
      draw();
    });
  }
  if(typeof document$!=='undefined') document$.subscribe(bootMixed); else bootMixed();
})();
