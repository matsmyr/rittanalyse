// Fullskjerm for kartet i Segmentsøk. Bruk: fullskjerm(map, ['.filtkort'])
// Elementene i listen flyttes inn i et sammenleggbart panel «Filtre og forklaring» oppå kartet,
// og flyttes tilbake når fullskjerm lukkes. Esc lukker.
function fullskjerm(map, flytt){
  const UT='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><path d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5"/></svg>',
        INN='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><path d="M9 4v5H4M20 9h-5V4M15 20v-5h5M4 15h5v5"/></svg>';
  const panel=document.createElement('div');panel.id='kartpanel';
  panel.innerHTML='<button type="button" aria-expanded="false">Filtre og forklaring</button><div class="innhold"></div>';
  document.body.appendChild(panel);
  const knapp=panel.firstChild,innhold=panel.lastChild;
  knapp.addEventListener('click',()=>{const a=panel.classList.toggle('apen');knapp.setAttribute('aria-expanded',a)});
  // på PC er panelet åpent fra start, på mobil lukket så kartet synes
  const plass=[];let b;
  function sett(on){
    document.body.classList.toggle('fullkart',on);
    if(on){flytt.forEach(s=>document.querySelectorAll(s).forEach(el=>{const m=document.createComment('kartpanel');el.before(m);plass.push([el,m]);innhold.appendChild(el)}));
      const a=innerWidth>900;panel.classList.toggle('apen',a);knapp.setAttribute('aria-expanded',a)}
    else{plass.splice(0).forEach(([el,m])=>{m.replaceWith(el)})}
    b.innerHTML=on?INN:UT;b.setAttribute('aria-label',on?'Lukk fullskjerm':'Vis kartet i fullskjerm');b.title=on?'Lukk fullskjerm (Esc)':'Fullskjerm';
    map.invalidateSize();
  }
  map.addControl(new (L.Control.extend({options:{position:'topleft'},onAdd(){b=L.DomUtil.create('button','fullknapp');b.type='button';b.innerHTML=UT;b.setAttribute('aria-label','Vis kartet i fullskjerm');b.title='Fullskjerm';L.DomEvent.disableClickPropagation(b);b.addEventListener('click',()=>sett(!document.body.classList.contains('fullkart')));return b}}))());
  document.addEventListener('keydown',e=>{if(e.key==='Escape'&&document.body.classList.contains('fullkart'))sett(false)});
  return sett;
}
