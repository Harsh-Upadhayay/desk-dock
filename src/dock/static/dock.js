// Tapping a tile on the tablet (kiosk) starts a work session for it, which pushes its link to
// every device subscribed to the dock's ntfy topic. On a laptop or phone the tile opens the link
// right there as well. The grid is re-rendered by the server every 30 seconds.
(function () {
  var kiosk = document.body.classList.contains('kiosk');
  var root = document.getElementById('root');

  function toast(text) {
    var t = document.getElementById('toast');
    t.textContent = text; t.hidden = false;
    clearTimeout(toast.timer); toast.timer = setTimeout(function () { t.hidden = true; }, 3500);
  }

  function refresh() {
    fetch('/fragment' + (kiosk ? '?kiosk=1' : ''), {cache: 'no-store'})
      .then(function (r) { return r.ok ? r.text() : Promise.reject(r.status); })
      .then(function (html) { root.innerHTML = html; })
      .catch(function () {});
  }

  root.addEventListener('click', function (ev) {
    if (ev.target.closest('[data-stop]')) {
      fetch('/api/session/stop', {method: 'POST'}).then(refresh);
      return;
    }
    var tile = ev.target.closest('.tile');
    if (!tile) return;
    var link = tile.dataset.link, track = tile.dataset.track;
    if (track) {
      fetch('/api/session/start?track=' + encodeURIComponent(track) + '&tile=' + encodeURIComponent(tile.dataset.id),
            {method: 'POST'})
        .then(function (r) { return r.json(); })
        .then(function (d) { toast(d.pushed ? 'Started · sent to your devices' : 'Started'); refresh(); });
    }
    if (link && !kiosk) window.open(link, '_blank', 'noopener');
    else if (!track && link) {
      fetch('/api/open?tile=' + encodeURIComponent(tile.dataset.id), {method: 'POST'})
        .then(function (r) { return r.json(); })
        .then(function (d) { toast(d.pushed ? 'Sent to your devices' : 'Nothing to send'); });
    }
  });

  setInterval(refresh, 30000);
})();
