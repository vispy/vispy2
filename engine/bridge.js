addEventListener('message', event => {
  if (self === parent || event.source !== parent || event.data !== 'start' ||
      event.origin !== new URL(location.href).origin || self.origin !== 'null') return;
  const port = event.ports[0];
  const entry = new URL('worker.js',location.href);
  const loader = URL.createObjectURL(new Blob([
    'self.onmessage = async e => {const port=e.ports[0];try {const module=await import('+ JSON.stringify(entry.href)+'); module.connect(port)}catch(err){port.postMessage({error:String(err)})}}'
  ],{type:'text/javascript'}));
  try {
    const worker = new Worker(loader);
    worker.onerror = () => parent.postMessage("python-start-failed",event.origin);
    worker.postMessage(null,[port]);
  } finally { URL.revokeObjectURL(loader); }
}, {once:true});
