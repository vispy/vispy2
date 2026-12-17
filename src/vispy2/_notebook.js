// One request at a time. Preserve button transitions, coalesce motion, and
// always request lossless pixels after a gesture or a decoder failure.
export default {
  render({ model, el }) {
    const host = document.createElement("div");
    el.append(host);
    const root = host.attachShadow({ mode: "open" });
    root.innerHTML = `<style>
      main{background:#121a2c;max-width:800px;border-radius:14px;overflow:hidden;font:14px system-ui;color:#edfafc}
      header,footer{display:flex;align-items:center;justify-content:space-between;padding:10px 16px;gap:12px;flex-wrap:wrap}
      header{background:#1b263d}output{color:#7ef4cc;font:12px monospace}canvas{width:100%;display:block;cursor:grab;touch-action:none}canvas:active{cursor:grabbing}
      button{background:#2b3c58;color:white;border:0;border-radius:8px;padding:8px 14px;cursor:pointer}
      button:hover{background:#385374}footer span{flex:1}
    </style><main><header><b>VisPy2</b><output>Connecting…</output></header>
    <canvas aria-label="Interactive VisPy2 plot" tabindex="0"></canvas>
    <footer><span>Drag to explore · Scroll to zoom</span><button>Reset</button><button>Close</button></footer></main>`;
    const [reset, close] = root.querySelectorAll("button");
    const canvas = root.querySelector("canvas"),
      out = root.querySelector("output"),
      ctx = canvas.getContext("2d");
    let video = Boolean(window.VideoDecoder),
      dec,
      seq = 0,
      busy = false,
      closed = false,
      timer,
      drag,
      ack,
      pending;
    let queue = [],
      dirty = false,
      moving = false;
    function request(event, active) {
      if (closed) return;
      if (event) {
        const prev = queue.at(-1);
        if (event.kind === "move" && prev?.kind === "move") queue.pop();
        if (event.kind === "zoom" && prev?.kind === "zoom") {
          event.steps = Math.max(-8, Math.min(8, prev.steps + event.steps));
          queue.pop();
        }
        if (event.kind === "reset" || queue.length >= 32) queue = [];
        queue.push(event);
      }
      moving = active;
      dirty = true;
      send();
    }
    function send() {
      if (!dirty || busy || closed) return;
      busy = true;
      dirty = false;
      const msg = { events: queue, video: moving && video, seq: ++seq };
      queue = [];
      ack = setTimeout(() => {
        if (closed) return;
        out.value = "Kernel timeout · Reset to retry";
        busy = false;
        seq++;
        queue = [];
        video = false;
      }, 6000);
      model.send(msg);
    }
    function finish() {
      clearTimeout(timer);
      request(null, false);
    }
    function decode(buf, kind) {
      if (kind === "png" || kind === "fallback")
        return createImageBitmap(new Blob([buf], { type: "image/png" }));
      return new Promise((ok, no) => {
        if (!dec || dec.state === "closed") {
          dec = new VideoDecoder({
            output: (f) => {
              if (pending) pending.ok(f);
              else f.close();
            },
            error: (e) => pending?.no(e),
          });
          dec.configure({ codec: "avc1.42E028", optimizeForLatency: true });
        }
        const id = setTimeout(() => no(Error("Decode timeout")), 1200);
        pending = {
          ok: (f) => {
            clearTimeout(id);
            ok(f);
          },
          no: (e) => {
            clearTimeout(id);
            no(e);
          },
        };
        dec.decode(
          new EncodedVideoChunk({
            type: kind,
            timestamp: seq * 33333,
            data: buf,
          }),
        );
      }).finally(() => {
        pending = null;
      });
    }
    async function receive(msg, buffers) {
      if (closed || msg.seq !== seq) return;
      clearTimeout(ack);
      try {
        if (msg.error) {
          out.value = "Render failed · " + msg.error;
          return;
        }
        const buf = buffers[0];
        if (msg.kind === "fallback") video = false;
        const frame = await decode(buf, msg.kind);
        try {
          if (closed) return;
          const w = frame.displayWidth || frame.width,
            h = frame.displayHeight || frame.height;
          if (canvas.width !== w || canvas.height !== h) {
            canvas.width = w;
            canvas.height = h;
          }
          ctx.drawImage(frame, 0, 0);
          const mode = ["key", "delta"].includes(msg.kind) ? "H.264" : "PNG";
          out.value = mode + " · " + (buf.byteLength / 1000).toFixed(1) + " kB";
        } finally {
          frame.close();
        }
      } catch (e) {
        if (video) {
          video = false;
          finish();
        } else out.value = "Decode failed · Reset to retry";
      } finally {
        busy = false;
        send();
      }
    }
    function cleanup() {
      if (closed) return;
      closed = true;
      clearTimeout(timer);
      clearTimeout(ack);
      model.off("msg:custom", receive);
      if (dec && dec.state !== "closed") dec.close();
      host.remove();
    }
    function point(e, kind) {
      const r = canvas.getBoundingClientRect();
      return {
        kind,
        x: (e.clientX - r.left) / r.width,
        y: (e.clientY - r.top) / r.height,
      };
    }
    function home() {
      clearTimeout(timer);
      drag = null;
      request({ kind: "reset" }, false);
    }
    model.on("msg:custom", receive);
    canvas.onpointerdown = (e) => {
      if (drag || ![0, 2].includes(e.button)) return;
      clearTimeout(timer);
      canvas.setPointerCapture(e.pointerId);
      drag = { ...point(e, "press"), right: e.button === 2, id: e.pointerId };
      request(drag, true);
    };
    canvas.onpointermove = (e) => {
      if (drag?.id !== e.pointerId) return;
      drag = { ...point(e, "move"), id: e.pointerId };
      request(drag, true);
    };
    canvas.onlostpointercapture = (e) => {
      if (drag?.id !== e.pointerId) return;
      request({ ...drag, kind: "release" }, false);
      drag = null;
    };
    canvas.oncontextmenu = (e) => e.preventDefault();
    canvas.addEventListener(
      "wheel",
      (e) => {
        e.preventDefault();
        clearTimeout(timer);
        request(
          {
            ...point(e, "zoom"),
            steps: Math.max(
              -4,
              Math.min(4, -e.deltaY / (e.deltaMode ? 3 : 100)),
            ),
          },
          true,
        );
        timer = setTimeout(finish, 180);
      },
      { passive: false },
    );
    canvas.ondblclick = reset.onclick = home;
    canvas.onkeydown = (e) => {
      if (e.key === "Home") home();
      if (["+", "=", "-"].includes(e.key))
        request({ kind: "zoom", steps: e.key === "-" ? -1 : 1 }, false);
    };
    close.onclick = () => {
      model.send({ close: true });
      cleanup();
    };
    request(null, false);
    return cleanup;
  },
};
