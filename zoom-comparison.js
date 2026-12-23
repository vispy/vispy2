// A single video keeps the two desktop captures synchronized.
class ZoomComparison extends HTMLElement {
  connectedCallback() {
    this.innerHTML = `
      <div class="zc-head">
        <h2>Zoom into 100,000 brain cells</h2>
        <p class="zc-description">Watch the same 4× zoom play back in real time. Each dot is one cell from the Allen Brain Cell Atlas, colored by cell class.</p>
        <div class="zc-actions">
          <button type="button" aria-label="Play comparison"><span aria-hidden="true"></span>Play</button>
          <button type="button" class="zc-toggle" aria-expanded="false" aria-controls="zc-method">How we measured</button>
        </div>
      </div>
      <div class="zc-screen">
        <div class="zc-stats">
          <div>Matplotlib <strong>3.6 <small>FPS</small></strong></div>
          <div>Matplotlib + VisPy2 <strong>56.7 <small>FPS</small></strong></div>
        </div>
        <video width="1240" height="448" poster="./atlas-zoom.webp" muted playsinline loop preload="none"
          aria-label="Real-time desktop recordings of the same zoom. Matplotlib advances in steps on the left. VisPy2 moves smoothly on the right."></video>
      </div>
      <div class="zc-foot" id="zc-method" hidden>
          <p>Both recordings use the same Matplotlib plotting code. To try the GPU version, add these two lines before importing <code>matplotlib.pyplot</code>.</p>
          <pre><code>import vispy2 as vp
vp.enable_matplotlib()</code></pre>
          <p>We recorded the same scripted pan and 4× zoom twice on Linux with Xvfb. The recording script selects QtAgg on the left and VisPy2 on the right. After changing the axis limits, it calls <code>draw()</code> for QtAgg and <code>draw_idle()</code> for VisPy2, then processes window events in both runs.</p>
          <p>Both recordings play at their original speed. FPS counts changes detected in a sample of the window during the middle 4.5 seconds, averaged per second. The million-point benchmark above uses a different dataset.</p>
          <p>Data from the <a href="https://alleninstitute.github.io/abc_atlas_access/descriptions/WMB-neighborhoods.html">Allen Brain Cell Atlas</a>, Allen Institute · <a href="https://doi.org/10.1038/s41586-023-06812-z">Yao et al. (2023)</a> · Subsampled and recolored under <a href="https://creativecommons.org/licenses/by-nc/4.0/">CC BY-NC 4.0</a>.</p>
      </div>`;
    const video = this.querySelector('video');
    const button = this.querySelector('.zc-actions button');
    const toggle = this.querySelector('.zc-toggle');
    const method = this.querySelector('.zc-foot');
    const motion = matchMedia('(prefers-reduced-motion: reduce)');
    this.controller = new AbortController();
    const options = { signal: this.controller.signal };
    toggle.addEventListener('click', () => {
      method.hidden = !method.hidden;
      toggle.setAttribute('aria-expanded', String(!method.hidden));
    }, options);
    let enabled = !motion.matches && !navigator.connection?.saveData;
    let visible = false;
    const label = () => {
      const action = video.paused ? 'Play' : 'Pause';
      button.lastChild.textContent = action;
      button.setAttribute('aria-label', action + ' comparison');
      button.classList.toggle('playing', !video.paused);
    };
    const sync = () => {
      if (!enabled || !visible || document.hidden) return video.pause();
      if (!video.src) video.src = './atlas-zoom.mp4';
      video.play().catch(label);
    };
    video.addEventListener('play', label, options);
    video.addEventListener('pause', label, options);
    button.addEventListener('click', () => {
      enabled = video.paused;
      visible = true;
      sync();
    }, options);
    motion.addEventListener('change', () => {
      if (motion.matches) { enabled = false; sync(); }
    }, options);
    document.addEventListener('visibilitychange', sync, options);
    this.observer = new IntersectionObserver(([entry]) => {
      visible = entry.intersectionRatio >= 0.25;
      sync();
    }, { threshold: 0.25 });
    this.observer.observe(video);
  }

  disconnectedCallback() {
    this.observer.disconnect();
    this.controller.abort();
    this.querySelector('video').pause();
  }
}
customElements.define('zoom-comparison', ZoomComparison);

function mount() {
  const section = document.querySelector('#speed .frame-summary, .perf .native-study');
  if (!section || document.querySelector('zoom-comparison')) return;
  section.after(document.createElement('zoom-comparison'));
}
// The router replaces the direct children of main on navigation.
new MutationObserver(mount).observe(document.querySelector('#content'), {childList: true});
mount();
