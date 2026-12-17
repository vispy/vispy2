// Initial estimates in milliseconds. Learn completed stages for this page session only.
const phases = [
  'Starting WebGPU',
  'Loading Python',
  'Loading NumPy',
  'Preparing Datoviz',
  'Running Python',
  'Rendering',
];
const cold = [130, 1300, 2450, 1600, 1650, 300];
const warm = [40, 0, 0, 0, 240, 120];

export function plotProgress(bar) {
  let index = -1,
    began,
    previous,
    frame,
    value = 0;
  let estimates = cold;
  const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const sum = (end) => estimates.slice(0, end).reduce((a, b) => a + b, 0);
  function record(now) {
    if (index < 0) return;
    const old = estimates[index];
    const duration = Math.min(4 * old, Math.max(old / 4, now - began));
    estimates[index] = 0.7 * old + 0.3 * duration;
  }
  function paint(now) {
    if (!bar.isConnected) return;
    const elapsed = Math.max(0, now - began);
    const fraction = reduced ? 0 : 1 - Math.exp(-elapsed / estimates[index]);
    // Stay inside the current stage, even when execution takes arbitrarily long.
    const target = Math.min(
      98,
      (100 * (sum(index) + estimates[index] * fraction)) / sum(phases.length),
    );
    const smoothing = reduced ? 1 : 1 - Math.exp(-Math.max(0, now - previous) / 115);
    value += Math.max(0, target - value) * smoothing;
    bar.value = value;
    previous = now;
    if (!reduced) frame = requestAnimationFrame(paint);
  }
  return {
    status(message) {
      const next = phases.findIndex((prefix) => message.startsWith(prefix));
      if (next < 0 || next === index) return;
      const now = performance.now();
      if (next >= 4 && index <= 0) estimates = warm;
      record(now);
      index = next;
      began = now;
      previous ??= now;
      bar.setAttribute('aria-valuetext', message);
      cancelAnimationFrame(frame);
      paint(now);
    },
    stop(done = false) {
      cancelAnimationFrame(frame);
      if (done) {
        record(performance.now());
        bar.value = 100;
      }
    },
  };
}
