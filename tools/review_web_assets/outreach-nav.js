'use strict';
// Shows the Outreach entry only when this server has an outreach plan configured.
(() => {
  const entry = document.getElementById('outreach-entry');
  if (!entry) return;
  fetch(new URL('./api/outreach', document.baseURI), {cache: 'no-store'})
    .then(response => (response.ok ? response.json() : null))
    .then(value => { if (value && value.status === 'available') entry.hidden = false; })
    .catch(() => {});
})();
