"use strict";
(() => {
  const $ = id => document.getElementById(id);
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const labels = {pending:'Da eseguire',ok:'Verificato',passed:'Superato',failed:'Fallito',blocked:'Bloccato',needs_review:'Da revisionare',partial:'Parziale',missing:'Assente',mismatch:'Non corrisponde',running:'In esecuzione',completed:'Completato',not_run:'Non eseguito',not_applicable:'Non applicabile'};
  let state = null;
  let selected = 1;
  let run = null;
  let timer = null;
  let loading = false;
  let firstLoad = true;
  const formatDate = value => value ? new Intl.DateTimeFormat('it-IT', {dateStyle:'short',timeStyle:'short',timeZone:'Europe/Rome'}).format(new Date(value)) : '';
  const status = (message, kind='') => { $('documents-status').textContent = message; $('documents-status').className = `lab-status ${kind}`; };
  async function request(url, options) {
    const response = await fetch(url, options);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'Il server non ha completato la richiesta.');
    return data;
  }
  function preview(url, title, fresh=false) {
    if (!url) return;
    $('result-viewer').hidden = false;
    $('viewer-title').textContent = title;
    $('result-frame').src = url + (fresh ? `?run=${encodeURIComponent(run?.id || Date.now())}` : '');
  }
  function render(showResult=false) {
    if (!state) return;
    const focusedPhase = document.activeElement?.dataset.phase;
    const phase = state.phases[selected-1];
    const active = run?.status === 'running';
    $('corpus-info').textContent = `${state.documents ?? '—'} PDF · ${state.pages ?? '—'} pagine · ${state.corpus.startsWith('latentia') ? 'Corpus Latentia per gli studenti' : state.corpus}`;
    $('phase-navigation').innerHTML = state.phases.map(p => `<li><button class="phase-choice" type="button" data-phase="${p.number}" ${p.number===selected?'aria-current="step"':''} aria-label="Fase ${p.number}: ${esc(p.title)}, ${esc(labels[p.status] || p.status)}"><span class="number" aria-hidden="true">${p.number}</span><span class="phase-name">${esc(p.title)}</span><span class="phase-state ${esc(p.status)}" aria-hidden="true"></span></button></li>`).join('');
    const selectedButton = $('phase-navigation').querySelector('[aria-current=step]');
    if (focusedPhase) $('phase-navigation').querySelector(`[data-phase="${focusedPhase}"]`)?.focus({preventScroll:true});
    if (matchMedia('(max-width:650px)').matches) {
      const parent = selectedButton.closest('.phase-navigation');
      parent.scrollLeft += selectedButton.getBoundingClientRect().left - parent.getBoundingClientRect().left - (parent.clientWidth-selectedButton.offsetWidth)/2;
    }
    $('phase-position').textContent = `Fase ${selected} di 10 · ${labels[phase.status] || phase.status}${phase.checked_at ? ` · Risultato salvato ${formatDate(phase.checked_at)}` : ''}`;
    $('selected-phase-title').textContent = phase.title;
    $('phase-description').textContent = phase.description;
    $('run-phase').disabled = active || loading;
    $('run-phase').textContent = active && run.phase===selected ? 'Elaborazione in corso…' : selected===10 ? 'Esegui pipeline ed export' : 'Esegui fase';
    $('manual-review-entry').hidden = selected!==3;
    $('open-native-review').disabled = active || loading;
    document.dispatchEvent(new CustomEvent('documentphasechange', {detail:{phase:selected,active}}));
    $('run-progress').hidden = !active;
    $('run-progress-text').textContent = active ? `Fase ${run.phase} in esecuzione. Il risultato apparirà qui al termine.` : '';
    $('phase-metrics').innerHTML = phase.metrics.map(m=>`<dl><dt>${esc(m.label)}</dt><dd>${esc(m.value)}</dd></dl>`).join('');
    $('phase-issues').innerHTML = phase.issues.length ? `<div class="phase-issue"><strong>Controlli da completare</strong><ul>${phase.issues.map(i=>`<li>${esc(i)}</li>`).join('')}</ul></div>` : '';
    const rows = phase.rows || [];
    $('inline-result').innerHTML = rows.length ? `<div class="result-table-wrap"><table class="result-table"><caption>${selected===1?'Documenti del corpus':'Controlli di qualità'}</caption><thead><tr><th scope="col">${selected===1?'Documento':'Controllo'}</th>${selected===1?'<th scope="col">Pagine</th>':''}<th scope="col">Esito</th>${selected===1?'<th scope="col">Fonte</th>':''}</tr></thead><tbody>${rows.map(r=>`<tr><td>${esc(r.title)}</td>${selected===1?`<td>${esc(r.pages ?? '—')}</td>`:''}<td class="status-cell"><span class="result-state ${esc(r.status)}">${esc(labels[r.status] || r.status)}</span></td>${selected===1?`<td>${r.url?`<button type="button" class="lab-button secondary small" data-preview="${esc(r.url)}" data-title="${esc(r.title)}">Vedi PDF</button>`:''}</td>`:''}</tr>`).join('')}</tbody></table></div>` : !phase.result_url && !phase.files.length ? '<p class="empty-result">Premi «Esegui fase» per elaborare i documenti e vedere qui il risultato.</p>' : '';
    $('artifact-buttons').innerHTML = `${phase.result_url?`<button type="button" class="lab-button secondary small" data-preview="${esc(phase.result_url)}" data-title="${esc(phase.title)}">Vedi il risultato</button>`:''}${phase.files.map(f=>`<button type="button" class="lab-button secondary small" data-preview="${esc(f.url)}" data-title="${esc(f.name)}">${esc(f.name)}</button>`).join('')}`;
    const resultUrl = phase.result_url || (selected===10 ? phase.files.find(f=>f.name==='quality.txt')?.url : null);
    if (showResult && resultUrl) preview(resultUrl, phase.title, true);
    $('run-log-panel').hidden = !run;
    if (run) $('run-log').textContent = run.log;
  }
  async function refresh(showResult=false) {
    state = await request('/api/documents');
    if (state.active_run) { run=state.active_run; poll(); }
    render(showResult);
  }
  function poll() {
    clearTimeout(timer);
    if (run?.status!=='running') return;
    timer=setTimeout(async()=>{
      try {
        run=await request(`/api/documents/runs/${run.id}`);
        if (run.status==='running') { render(); poll(); return; }
        selected=run.phase;
        await refresh(true);
        status(run.status==='completed' ? `Fase ${run.phase} completata. Il risultato è disponibile nella pagina.` : `La fase ${run.phase} richiede un controllo. Consulta il risultato e il log.`, run.status==='completed'?'success':'error');
        if (run.status!=='completed') $('run-log-panel').open=true;
      } catch (error) { run=null;render();status(error.message, 'error'); }
    },1000);
  }
  $('run-phase').addEventListener('click', async()=>{
    if (loading || run?.status==='running') return;
    loading=true;
    document.dispatchEvent(new CustomEvent('documentphasechange', {detail:{phase:selected,active:true}}));
    $('run-phase').disabled=true;
    try {
      run=await request('/api/documents/runs', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({phase:selected})});
      $('result-viewer').hidden=true;
      status(`Avviata la fase ${selected}. Puoi seguire l'esecuzione e consultare gli altri risultati.`);
      loading=false;render();poll();
    } catch(error) { loading=false;status(error.message,'error');render(); }
  });
  $('phase-navigation').addEventListener('click', event=>{
    const button=event.target.closest('[data-phase]');if(!button)return;
    selected=Number(button.dataset.phase);
    $('result-viewer').hidden=true;
    render(true);
  });
  $('artifact-buttons').addEventListener('click', event=>{const button=event.target.closest('[data-preview]');if(button)preview(button.dataset.preview,button.dataset.title);});
  $('inline-result').addEventListener('click', event=>{const button=event.target.closest('[data-preview]');if(button)preview(button.dataset.preview,button.dataset.title);});
  $('close-viewer').addEventListener('click',()=>{$('result-viewer').hidden=true;$('result-frame').removeAttribute('src');});
  $('reload-documents').addEventListener('click', async()=>{try{await refresh(true);status('Risultati aggiornati.');}catch(error){status(error.message,'error');}});
  async function activate(number) {
    if (number!==5 || !firstLoad) return;
    firstLoad=false;
    try {await refresh();status('Scegli una fase e premi «Esegui fase». I risultati si aprono qui.');}
    catch(error){firstLoad=true;status(error.message,'error');}
  }
  document.addEventListener('workshopchange', event=>activate(event.detail));
  activate(location.hash==='#workshop-5'?5:4);
})();
