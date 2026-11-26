"use strict";
(() => {
  const $ = id => document.getElementById(id);
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  let data = null;
  let index = 0;
  let saving = false;
  let phase = 1;
  let active = false;
  const drafts = new Map();
  const message = (text, error=false) => { $('native-review-status').textContent=text; $('native-review-status').className=error?'review-error':''; };
  async function request(body) {
    const response=await fetch('/api/documents/native-review',body ? {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)} : undefined);
    const result=await response.json();
    if(!response.ok) throw new Error(result.error || 'Controllo non disponibile.');
    return result;
  }
  function close() {
    $('native-review-panel').hidden=true;
    $('open-native-review').setAttribute('aria-expanded','false');
  }
  function overlays(page) {
    if (page.rotation || !page.render_url) return '';
    const [x,y,right,bottom]=page.page_bbox;
    return page.tables.map((t,i)=>`<span class="review-region" style="left:${100*(t.bbox[0]-x)/(right-x)}%;top:${100*(t.bbox[1]-y)/(bottom-y)}%;width:${100*(t.bbox[2]-t.bbox[0])/(right-x)}%;height:${100*(t.bbox[3]-t.bbox[1])/(bottom-y)}%"><span>${i+1}</span></span>`).join('');
  }
  function render() {
    if(!data) return;
    $('native-review-page').innerHTML=data.cases.map((p,i)=>`<option value="${i}" ${i===index?'selected':''}>${esc(p.title)} · Pagina ${p.page_number}${p.reviewed?' · Controllo confermato':''}</option>`).join('');
    $('native-review-page').disabled=saving || !data.cases.length;
    if(!data.cases.length) { $('native-review-content').innerHTML='<p>Nessun candidato o ordine ambiguo da controllare nei risultati della fase 3.</p>'; return; }
    const original=data.cases[index], draft=drafts.get(original.key);
    const page=draft?{...original,...draft}:original;
    const tables=page.tables.map((table,i)=>`<fieldset class="review-candidate" data-candidate="${esc(table.candidate_id)}"><legend>Zona ${i+1}</legend><details><summary>Testo individuato nella zona</summary><pre>${esc(table.text || 'Confronta direttamente la pagina sorgente.')}</pre></details><label for="review-table-${i}">La zona contiene una tabella?</label><select id="review-table-${i}" class="review-classification" required><option value="">Scegli una decisione</option><option value="table" ${table.classification==='table'?'selected':''}>Conferma tabella</option><option value="not_table" ${table.classification==='not_table'?'selected':''}>Non è una tabella · falso positivo</option></select><label for="review-reason-${i}">Motivo della decisione</label><textarea id="review-reason-${i}" class="review-table-reason" rows="2" maxlength="1000" required>${esc(table.reason)}</textarea></fieldset>`).join('');
    const lines=page.order_review ? `<fieldset class="review-order"><legend>Ordine di lettura</legend><p>Confronta le righe con la pagina e spostale con i pulsanti. Ogni riga deve comparire una sola volta.</p><ol id="review-lines">${page.lines.map((line,i)=>`<li data-line="${esc(line.id)}"><span>${esc(line.text)}</span><div><button type="button" class="lab-button secondary small" data-move="-1" aria-label="Sposta in alto la riga ${i+1}">↑</button><button type="button" class="lab-button secondary small" data-move="1" aria-label="Sposta in basso la riga ${i+1}">↓</button></div></li>`).join('')}</ol></fieldset>` : '';
    const segments=page.segments.length ? `<details><summary>Struttura già annotata</summary><p>${page.segments.map(s=>esc({text:'Paragrafo',heading:'Titolo',list:'Elenco'}[s.element_type] || s.element_type)).join(' · ')}</p></details>` : '';
    $('native-review-content').innerHTML=`<p class="review-progress">${data.reviewed_count}/${data.cases.length} pagine con controllo confermato. ${page.reviewed?'Questa pagina ha già un controllo registrato.':'Le decisioni precompilate sono un riferimento: conferma il tuo confronto con la fonte.'}</p><div class="review-layout"><div><h5>Pagina sorgente · ${page.page_number}</h5><div class="review-source" tabindex="0" aria-label="Pagina sorgente, scorrevole"><div class="review-paper">${page.render_url?`<img src="${esc(page.render_url)}" alt="Pagina ${page.page_number} di ${esc(page.title)}">${overlays(page)}`:`<iframe title="Pagina sorgente" src="${esc(page.pdf_url)}"></iframe>`}</div></div><button type="button" id="review-zoom" class="lab-button secondary small">Ingrandisci fonte</button></div><form id="native-review-form"><h5>Decisioni del controllo</h5>${tables}${lines}${segments}<label for="review-page-reason">Nota del controllo</label><textarea id="review-page-reason" rows="2" maxlength="1000" required>${esc(page.reason)}</textarea><label class="review-confirm"><input id="review-confirmed" type="checkbox" required>Ho confrontato le decisioni con la pagina sorgente.</label><button type="submit" id="save-native-review" class="lab-button">Salva controllo</button><p class="review-save-help">Il salvataggio registra il controllo e aggiorna le annotazioni se le hai corrette. Dopo una modifica, riesegui la fase 3 per aggiornare il risultato.</p></form></div>`;
    $('native-review-form').querySelectorAll('input,button,textarea,select').forEach(control=>control.disabled=saving);
    $('review-confirmed').checked=Boolean(draft?.confirmed);
    $('save-native-review').textContent=saving?'Salvataggio…':'Salva controllo';
  }
  $('open-native-review').addEventListener('click',async()=>{
    if(active) return;
    $('native-review-panel').hidden=false;
    $('open-native-review').setAttribute('aria-expanded','true');
    message('Caricamento delle pagine da controllare…');
    $('native-review-content').innerHTML='';
    try {
      const loaded=await request();
      if(phase!==3 || active) return;
      drafts.clear();data=loaded; index=0;render();
      message(data.needs_rerun?'Annotazioni aggiornate: riesegui la fase 3 per aggiornare i risultati.':'Controlla la fonte, conferma o correggi le decisioni e salva.');
      $('native-review-page').focus({preventScroll:true});
    } catch(error) {message(error.message,true);}
  });
  $('close-native-review').addEventListener('click',()=>{close();$('open-native-review').focus({preventScroll:true});});
  $('native-review-page').addEventListener('change',event=>{
    const page=data.cases[index], form=$('native-review-form');
    const tables=[...form.querySelectorAll('[data-candidate]')].map(field=>({candidate_id:field.dataset.candidate,classification:field.querySelector('select').value,reason:field.querySelector('textarea').value}));
    const lines=page.order_review?[...$('review-lines').children].map(row=>page.lines.find(line=>line.id===row.dataset.line)):page.lines;
    drafts.set(page.key,{tables:page.tables.map(table=>({...table,...tables.find(t=>t.candidate_id===table.candidate_id)})),lines,reason:$('review-page-reason').value,confirmed:$('review-confirmed').checked});
    index=Number(event.target.value);render();message('Le modifiche alle pagine restano in bozza mentre passi da una pagina all’altra. Premi «Salva controllo» su ogni pagina per registrarle.');
  });
  $('native-review-content').addEventListener('change',event=>{
    if(event.target.matches('.review-classification')) event.target.closest('fieldset').querySelector('.review-table-reason').value='';
    if(event.target.id!=='review-confirmed' && $('review-confirmed')) $('review-confirmed').checked=false;
  });
  $('native-review-content').addEventListener('click',event=>{
    if(event.target.id==='review-zoom') {
      const paper=$('native-review-content').querySelector('.review-paper');
      const zoomed=paper.classList.toggle('zoomed');
      event.target.textContent=zoomed?'Riduci fonte':'Ingrandisci fonte';
    }
    const button=event.target.closest('[data-move]');if(!button)return;
    const row=button.closest('li'), sibling=Number(button.dataset.move)<0?row.previousElementSibling:row.nextElementSibling;
    if(sibling) { if(Number(button.dataset.move)<0) sibling.before(row); else sibling.after(row); $('review-confirmed').checked=false;button.focus({preventScroll:true}); }
  });
  $('native-review-content').addEventListener('submit',async event=>{
    event.preventDefault();if(saving || active || phase!==3)return;
    const form=event.target;
    if(!form.reportValidity())return;
    const page=data.cases[index];
    const payload={revision:data.revision,page_key:page.key,confirmed:$('review-confirmed').checked,reason:$('review-page-reason').value,line_order:page.order_review?[...$('review-lines').children].map(line=>line.dataset.line):null,tables:[...form.querySelectorAll('[data-candidate]')].map(field=>({candidate_id:field.dataset.candidate,classification:field.querySelector('select').value,reason:field.querySelector('textarea').value}))};
    saving=true;form.querySelectorAll('input,button,textarea,select').forEach(control=>control.disabled=true);$('native-review-page').disabled=true;$('save-native-review').textContent='Salvataggio…';
    try {
      const saved=await request(payload);
      drafts.delete(saved.saved_page);data=saved;index=Math.max(0,data.cases.findIndex(p=>p.key===saved.saved_page));saving=false;
      if(phase===3 && !active) render();
      message(saved.changed?'Controllo e correzioni salvati. Riesegui la fase 3 per aggiornare i risultati.':'Controllo confermato e salvato. Le annotazioni erano già corrette.');
    } catch(error) {
      saving=false;form.querySelectorAll('input,button,textarea,select').forEach(control=>control.disabled=false);$('native-review-page').disabled=false;$('save-native-review').textContent='Salva controllo';message(error.message,true);
    }
  });
  document.addEventListener('documentphasechange',event=>{phase=event.detail.phase;active=event.detail.active;if(phase!==3 || active)close();});
})();
