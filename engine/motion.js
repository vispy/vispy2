// Browser lab only. Animate one existing Datoviz point buffer without resending the cloud.
const shader = `
@group(0) @binding(0) var<storage, read> initial: array<f32>;
@group(0) @binding(1) var<storage, read> axes: array<f32>;
@group(0) @binding(2) var<storage, read_write> next: array<f32>;
@group(0) @binding(3) var<uniform> time: f32;

@compute @workgroup_size(128)
fn main(@builtin(global_invocation_id) id: vec3u) {
    let i = id.x * 3u;
    if (i >= arrayLength(&initial)) { return; }
    let j = (i * 2u) % arrayLength(&axes);
    let pivot = vec3f(axes[j], axes[j+1u], axes[j+2u]);
    let omega = vec3f(axes[j+3u], axes[j+4u], axes[j+5u]);
    let p = vec3f(initial[i], initial[i+1u], initial[i+2u]) - pivot;
    let speed = length(omega);
    let axis = omega / max(speed, 1e-12);
    let a = speed * time;
    let q = pivot + p*cos(a) + cross(axis,p)*sin(a) + axis*dot(axis,p)*(1.-cos(a));
    next[i] = q.x;
    next[i+1u] = q.y;
    next[i+2u] = q.z;
}`;

const waveShader = `override pointScale: f32 = 1.0;
@group(0) @binding(4) var<storage, read> pulses: array<vec4f>;
@group(0) @binding(5) var<storage, read_write> colors: array<u32>;
@group(0) @binding(6) var<storage, read_write> diameters: array<f32>;

@group(0) @binding(0) var<storage, read> initial: array<f32>;
@group(0) @binding(1) var<storage, read> axes: array<f32>;
@group(0) @binding(2) var<storage, read_write> next: array<f32>;
@group(0) @binding(3) var<uniform> time: f32;

@compute @workgroup_size(128)
fn main(@builtin(global_invocation_id) id: vec3u) {
    let i = id.x * 3u;
    if (i >= arrayLength(&initial)) { return; }
    let j = (i * 2u) % arrayLength(&axes);
    let pivot = vec3f(axes[j], axes[j+1u], axes[j+2u]);
    let omega = vec3f(axes[j+3u], axes[j+4u], axes[j+5u]);
    let p = vec3f(initial[i], initial[i+1u], initial[i+2u]) - pivot;
    let speed = length(omega);
    let axis = omega / max(speed, 1e-12);
    let a = speed * time;
    // Synchronized radial waves. Subtract the initial contribution because the
    // authored positions already contain it. Never feed last frame back in.
    let k = id.x;
    let seed = pulses[2u*k];
    let base = pulses[2u*k+1u];
    let clock = time * 0.7;
    let dr = .12*(cos(seed.x + clock)-cos(seed.x))
           + .065*(sin(seed.y + 1.8*clock)-sin(seed.y));
    let offset = p*cos(a) + cross(axis,p)*sin(a) + axis*dot(axis,p)*(1.-cos(a));
    let q = pivot + offset*(1.+dr/max(length(p),1e-6));
    let light = pow(clamp(.5+.5*cos(seed.z - 1.6*clock),0.,1.),5.);
    let rgb = mix(base.rgb,vec3f(.93,1.,1.),light*.46);
    let alpha = (.24+.32*clamp(.53+.17*q.z,0.,1.)+.4*light)*base.a;
    colors[k] = pack4x8unorm(vec4f(rgb, alpha));
    diameters[k] = (seed.w + .95*light)*pointScale;
    next[i] = q.x;
    next[i+1u] = q.y;
    next[i+2u] = q.z;
}`;

export function orbitParticles(device, runtime, motion) {
  // Require a unique packed xyz stream with the authored count and endpoint positions.
  const size = motion.count * 12;
  const ids = new Set(runtime.frameCommands
    .filter(c => c.cmd === 'SetVertexBuffer' && c.slot === 0 && !c.offset)
    .map(c => c.buffer_id));
  const sources = runtime.stream.commands.filter(c =>
    c.cmd === 'WriteBuffer' && ids.has(c.buffer_id) && !c.offset && c.size === size &&
    motion.ends.every((v, i) => c.data[i < 12 ? i : size - 24 + i] === v));
  if (sources.length !== 1) throw Error('Animation requires one matching 3D position buffer.');
  const source = sources[0];
  const target = runtime.state.buffers.get(source.buffer_id);
  // Only an explicitly opted-in additive cloud may adjust its own RGBA stream.
  let rgba, adjusted, colorTarget, gain = 1;
  if (motion.colorEnds) {
    const colors = new Set(runtime.frameCommands
      .filter(c => c.cmd === 'SetVertexBuffer' && c.slot === 1 && !c.offset)
      .map(c => c.buffer_id));
    const matches = runtime.stream.commands.filter(c =>
      c.cmd === 'WriteBuffer' && colors.has(c.buffer_id) && !c.offset && c.size === motion.count * 4 &&
      motion.colorEnds.every((v, i) => c.data[i < 4 ? i : c.size - 8 + i] === v));
    if (matches.length !== 1) throw Error('Expected one matching particle color buffer.');
    rgba = matches[0].data;
    adjusted = new Uint8Array(rgba);
    colorTarget = runtime.state.buffers.get(matches[0].buffer_id);
  }
  const waves = motion.waves;
  let diameterTarget;
  if (waves) {
    const ids = new Set(runtime.frameCommands.filter(c => c.cmd === 'SetVertexBuffer'
      && c.slot === 2 && !c.offset).map(c => c.buffer_id));
    const sizes = runtime.stream.commands.filter(c => c.cmd === 'WriteBuffer'
      && ids.has(c.buffer_id) && !c.offset && c.size === motion.count*4);
    if (!colorTarget || sizes.length !== 1 || waves.byteLength !== motion.count*32)
      throw Error('Strand waves require one diameter stream and one color stream.');
    diameterTarget = runtime.state.buffers.get(sizes[0].buffer_id);
  }
  const pipeline = device.createComputePipeline({
    layout: 'auto', compute: { module: device.createShaderModule({ code: waves ? waveShader : shader }), entryPoint: 'main', constants: waves ? {pointScale:motion.pointScale ?? (window.devicePixelRatio ? Math.min(2,window.devicePixelRatio) : 1)} : {} },
  });
  const { STORAGE, COPY_DST, COPY_SRC, UNIFORM } = GPUBufferUsage;
  const buffers = [
    device.createBuffer({size, usage: STORAGE | COPY_DST}),
    device.createBuffer({size:motion.axes.byteLength, usage: STORAGE | COPY_DST}),
    device.createBuffer({size, usage: STORAGE | COPY_SRC}),
    device.createBuffer({size:4, usage: UNIFORM | COPY_DST}),
  ];
  device.queue.writeBuffer(buffers[0],0,source.data);
  device.queue.writeBuffer(buffers[1],0,motion.axes);
  if (waves) {
    buffers.push(device.createBuffer({size:waves.byteLength, usage: STORAGE | COPY_DST}));
    for (let i=0; i<2; ++i) buffers.push(device.createBuffer({size:motion.count*4,usage: STORAGE | COPY_SRC}));
    device.queue.writeBuffer(buffers[4],0,waves);
  }
  const group = device.createBindGroup({
    layout:pipeline.getBindGroupLayout(0),
    entries:buffers.map((buffer,binding)=>({binding,resource:{buffer}})),
  });
  const time = new Float32Array(1);
  return {
    setLightScale(scale) {
      if (!rgba || gain === scale) return false;
      gain = scale;
      // Use the original alphas at every zoom. Deterministic rounding preserves
      // light from faint stars even when the expected alpha falls below one.
      for (let i = 3; i < rgba.length; i += 4) {
        const dither = (Math.imul(i, 0x9e3779b1) >>> 0) / 4294967296;
        adjusted[i] = Math.floor(rgba[i] * gain + dither);
      }
      device.queue.writeBuffer(colorTarget, 0, adjusted);
      return true;
    },
    step(seconds) {
      time[0] = seconds;
      device.queue.writeBuffer(buffers[3], 0, time);
      const cmd = device.createCommandEncoder();
      const pass = cmd.beginComputePass();
      pass.setPipeline(pipeline);
      pass.setBindGroup(0,group);
      pass.dispatchWorkgroups(Math.ceil(motion.count/128));
      pass.end();
      cmd.copyBufferToBuffer(buffers[2],0,target,0,size);
      if (waves) {
        cmd.copyBufferToBuffer(buffers[5],0,colorTarget,0,motion.count*4);
        cmd.copyBufferToBuffer(buffers[6],0,diameterTarget,0,motion.count*4);
      }
      device.queue.submit([cmd.finish()]);
    },
    destroy() { for (const b of buffers) b.destroy(); },
  };
}
