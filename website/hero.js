import { project, turn } from './arcball.js';
// A small independent cover illustration. A twisted ribbon samples the Frenet-like
// normal planes of a trefoil. It starts without loading the Python environment.
export function orbit(canvas, toggle) {
  const gl = canvas.getContext('webgl2', {
    alpha: true,
    antialias: true,
    premultipliedAlpha: true,
  });
  if (!gl) {
    canvas.parentElement.classList.add('still');
    // Keep an illustration and the same aspect ratio without a WebGL context.
    const ctx = canvas.getContext('2d');
    if (!ctx) return () => {};
    canvas.width = 1000;
    canvas.height = 1000;
    const gradient = ctx.createLinearGradient(90, 180, 850, 860);
    for (const [offset, color] of [
      [0, '#cc5df4'],
      [0.38, '#698dff'],
      [0.7, '#24ced9'],
      [1, '#29e6aa'],
    ])
      gradient.addColorStop(offset, color);
    ctx.strokeStyle = gradient;
    ctx.globalAlpha = 0.55;
    ctx.lineWidth = 1.6;
    for (let i = 0; i < 80; i++) {
      ctx.beginPath();
      for (let j = 0; j <= 640; j++) {
        const t = (Math.PI * j) / 320,
          u = 0.07854 * i + 3 * t;
        const x = Math.sin(t) + 2 * Math.sin(2 * t),
          y = Math.cos(t) - 2 * Math.cos(2 * t);
        ctx.lineTo(500 + 132 * x + 76 * Math.sin(u), 545 + 132 * y + 76 * Math.cos(u));
      }
      ctx.stroke();
    }
    return () => {};
  }
  const program = gl.createProgram();
  function shader(type, source) {
    const s = gl.createShader(type);
    gl.shaderSource(s, '#version 300 es\nprecision highp float;\n' + source);
    gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(s));
    gl.attachShader(program, s);
    gl.deleteShader(s);
  }
  shader(
    gl.VERTEX_SHADER,
    `
  uniform vec2 size;
  uniform vec3 spin;
  uniform vec4 view;
  uniform float zoom;
  out vec4 tint;
  vec3 curve(float t){return vec3(sin(t)+2.*sin(2.*t),cos(t)-2.*cos(2.*t),-sin(3.*t));}
  float rand(float x) {return fract(sin(x*42.13)*43758.5);}
  mat2 rot(float a){return mat2(cos(a),sin(a),-sin(a),cos(a));}
  void main(){
    float i=float(gl_VertexID), strand=floor(i/1250.), q=rand(strand);
    float t=6.2831853*(mod(i,1250.)+q)/1250.;
    float u=6.2831853*strand/80.+3.*t+spin.z*.45;
    vec3 T=normalize(curve(t+.002)-curve(t-.002));
    vec3 N=normalize(cross(T,vec3(0,0,1)));
    vec3 B=cross(T,N);
    float radius=.47+.12*cos(5.*t+spin.z)+.065*sin(t*9.+u*4.);
    float spread=rand(i);
    if (strand>72.) radius+=spread*spread*.68;
    vec3 p=curve(t)+radius*(cos(u)*N+sin(u)*B);
    p.yz=rot(spin.x)*p.yz;
    p.xz=rot(spin.y)*p.xz;
    p.xy=rot(.29)*p.xy;
    p+=2.*cross(view.xyz,cross(view.xyz,p)+view.w*p);
    float depth=clamp(.53+.17*p.z,.0,1.);
    float amp=pow(.5+.5*cos(t*4.-spin.z*1.6+q*.5),5.);
    vec3 c=mix(vec3(.16,.42,1.),vec3(.18,1.,.79),smoothstep(-2.,1.4,p.x+p.y*.55));
    c=mix(c,vec3(.79,.34,1.),smoothstep(0.,2.85,-p.x+p.y*.52));
    c=mix(c,vec3(1.,.60,.32),smoothstep(.76,1.,cos(t*3.-.7))*.83);
    c=mix(c,vec3(.93,1.,1.),amp*.46);
    float a=(.24+.32*depth+.4*amp)*(.5+q*.65);
    if (strand>72.) a*=.68;
    tint=vec4(c,a);
    float w=zoom*min(size.x/8.2,size.y/7.85);
    gl_Position=vec4((p.xy+vec2(0.,.20))*w*2./size,0.,1.);
    gl_PointSize=clamp(w*(.015+.01*depth+.013*amp+.005*rand(i)),1.,7.);
  }`,
  );
  shader(
    gl.FRAGMENT_SHADER,
    `
  in vec4 tint;
  uniform float light;
  out vec4 pixel;
  void main(){
    float d=distance(gl_PointCoord,vec2(.5));
    float a=tint.a*(1.-smoothstep(.19,.5,d));
    pixel=vec4(mix(tint.rgb,tint.rgb*vec3(.43,.58,.72),light)*a,a);
  }`,
  );
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw Error(gl.getProgramInfoLog(program));
  gl.useProgram(program);
  gl.enable(gl.BLEND);
  const size = gl.getUniformLocation(program, 'size'),
    view = gl.getUniformLocation(program, 'view'),
    zoom = gl.getUniformLocation(program, 'zoom'),
    spin = gl.getUniformLocation(program, 'spin'),
    light = gl.getUniformLocation(program, 'light');
  let paused = matchMedia('(prefers-reduced-motion: reduce)').matches,
    visible = true;
  let time = 0,
    drift = 0,
    rotation = [0, 0, 0, 1],
    magnification = 1,
    drag,
    resume = 0,
    raf,
    last = 0;
  function paint(now) {
    const dark = document.documentElement.dataset.theme === 'dark';
    const scale = Math.min(2, devicePixelRatio);
    const w = Math.round(canvas.clientWidth * scale),
      h = Math.round(canvas.clientHeight * scale);
    if (!w || !h) return;
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w;
      canvas.height = h;
      gl.viewport(0, 0, w, h);
    }
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.blendFunc(gl.ONE, dark ? gl.ONE : gl.ONE_MINUS_SRC_ALPHA);
    if (!paused && visible) {
      const dt = Math.min(0.045, Math.max(0, (now - last) / 1000));
      time += dt;
      if (!drag) drift += dt * Math.min(1, Math.max(0, (now - resume) / 1200));
    }
    gl.uniform4fv(view, rotation);
    gl.uniform1f(zoom, magnification);
    gl.uniform2f(size, w, h);
    gl.uniform1f(light, dark ? 0 : 1);
    gl.uniform3f(
      spin,
      -0.36 + 0.13 * Math.cos(drift * 0.28),
      -0.22 + Math.sin(drift * 0.23) * 0.38,
      time * 0.7,
    );
    gl.drawArrays(gl.POINTS, 0, 100000);
    last = now;
  }
  function frame(now) {
    if (now - last > 32) paint(now);
    if (!paused && visible) raf = requestAnimationFrame(frame);
  }
  function refresh() {
    cancelAnimationFrame(raf);
    paint(performance.now());
    if (!paused && visible) raf = requestAnimationFrame(frame);
    toggle.setAttribute('aria-label', paused ? 'Play animation' : 'Pause animation');
    toggle.querySelector('.play').hidden = !paused;
    toggle.querySelector('.pause').hidden = paused;
  }
  const resize = new ResizeObserver(refresh);
  resize.observe(canvas);
  const observer = new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    refresh();
  });
  observer.observe(canvas);
  const theme = new MutationObserver(refresh);
  theme.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
  function point(e) {
    const r = canvas.getBoundingClientRect();
    const radius = Math.min(r.width, r.height) * 0.43;
    return project(
      (e.clientX - r.left - r.width / 2) / radius,
      (r.top + r.height / 2 - e.clientY) / radius,
    );
  }
  canvas.onpointerdown = (e) => {
    if (!e.isPrimary || ![0, 2].includes(e.button)) return;
    const zooming = e.button === 2 || e.shiftKey;
    if (zooming) {
      e.preventDefault();
      e.stopPropagation();
    }
    canvas.setPointerCapture(e.pointerId);
    drag = { from: point(e), rotation, zooming, y: e.clientY, magnification };
  };
  canvas.onpointermove = (e) => {
    if (!drag || !canvas.hasPointerCapture(e.pointerId)) return;
    if (drag.zooming) {
      magnification = Math.max(
        0.56,
        Math.min(2.2, drag.magnification * Math.exp((drag.y - e.clientY) / 190)),
      );
    } else rotation = turn(drag.from, point(e), drag.rotation);
    paint(performance.now());
  };
  canvas.onlostpointercapture = () => {
    drag = null;
    resume = performance.now() + 800;
  };
  canvas.oncontextmenu = (e) => {
    e.preventDefault();
    e.stopPropagation();
  };
  canvas.onwheel = (e) => {
    if (e.ctrlKey || e.metaKey) return;
    const value = Math.max(
      0.56,
      Math.min(2.2, magnification * Math.exp(-e.deltaY * (e.deltaMode ? 0.04 : 0.001))),
    );
    if (value === magnification) return;
    e.preventDefault();
    magnification = value;
    paint(performance.now());
  };
  canvas.ondblclick = () => {
    rotation = [0, 0, 0, 1];
    magnification = 1;
    drift = 0;
    refresh();
  };
  toggle.onclick = () => {
    paused = !paused;
    refresh();
  };
  refresh();
  return () => {
    visible = false;
    cancelAnimationFrame(raf);
    observer.disconnect();
    resize.disconnect();
    theme.disconnect();
    gl.deleteProgram(program);
  };
}
