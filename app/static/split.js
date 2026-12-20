/* Resizable boxes: every list-and-detail split (.hgsplit) gets a vertical bar to drag between its two boxes and a bar under it
   to drag its height. Sizes are remembered per screen in this browser; double-click a bar to go back to the default. */
(function(){
  function store(k, v){ try { if (v === undefined) return JSON.parse(localStorage.getItem('hgSplit:' + k)); if (v === null) localStorage.removeItem('hgSplit:' + k); else localStorage.setItem('hgSplit:' + k, JSON.stringify(v)); } catch (x) { return null; } }
  function keyOf(sp){
    var scr = sp.closest('[data-screen]'), all = scr ? [].slice.call(scr.querySelectorAll('.hgsplit')) : [];
    return (scr ? scr.dataset.screen : 'x') + ':' + all.indexOf(sp);
  }
  function cols(sp, pct){ sp.style.gridTemplateColumns = 'minmax(220px,' + pct + 'fr) 8px minmax(260px,' + (100 - pct) + 'fr)'; }
  function drag(e, move, done){
    e.preventDefault(); document.body.classList.add('hgdragging');
    function mm(ev){ move(ev); }
    function mu(){ document.removeEventListener('mousemove', mm); document.removeEventListener('mouseup', mu); document.body.classList.remove('hgdragging'); done && done(); }
    document.addEventListener('mousemove', mm); document.addEventListener('mouseup', mu);
  }
  function enhance(sp){
    if (sp.dataset.split || sp.children.length !== 2) return;
    sp.dataset.split = '1';
    var k = keyOf(sp), saved = store(k) || {};
    var def = sp.dataset.cols || 'minmax(0,3fr) 8px minmax(400px,1fr)';   /* a screen may set its own default with data-cols */
    var g = document.createElement('div'); g.className = 'hggut'; g.title = 'Drag to resize the boxes; double-click to reset';
    sp.insertBefore(g, sp.children[1]);
    if (saved.pct) cols(sp, saved.pct); else sp.style.gridTemplateColumns = def;
    g.addEventListener('mousedown', function(e){
      var r = sp.getBoundingClientRect();
      drag(e, function(ev){ var p = Math.max(20, Math.min(85, Math.round((ev.clientX - r.left) / r.width * 100))); saved.pct = p; cols(sp, p); },
           function(){ store(k, saved); });
    });
    g.addEventListener('dblclick', function(){ delete saved.pct; store(k, saved); sp.style.gridTemplateColumns = def; });
    var h = document.createElement('div'); h.className = 'hghgut'; h.title = 'Drag to change the height; double-click to reset';
    sp.parentNode.insertBefore(h, sp.nextSibling);
    function setH(px){ sp.style.height = px + 'px'; sp.style.flex = 'none'; }
    if (saved.h) setH(saved.h);
    h.addEventListener('mousedown', function(e){
      var top = sp.getBoundingClientRect().top;
      drag(e, function(ev){ saved.h = Math.max(160, Math.round(ev.clientY - top)); setH(saved.h); }, function(){ store(k, saved); });
    });
    h.addEventListener('dblclick', function(){ delete saved.h; store(k, saved); sp.style.height = ''; sp.style.flex = ''; });
  }
  function scan(){ document.querySelectorAll('#main .hgsplit').forEach(enhance); }
  var t = null;
  new MutationObserver(function(){ clearTimeout(t); t = setTimeout(scan, 50); }).observe(document.getElementById('main'), {childList: true, subtree: true});
  scan();
})();
