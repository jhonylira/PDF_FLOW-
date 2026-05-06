const API = 'http://localhost:8000';

// ── UTILS ──────────────────────────────────────────────────────────────────
const fmt = b => b < 1048576 ? (b/1024).toFixed(1)+' KB' : (b/1048576).toFixed(1)+' MB';

const svgCheck = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><path d="M20 6L9 17l-5-5"/></svg>`;
const svgX     = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><path d="M18 6L6 18M6 6l12 12"/></svg>`;
const svgInfo  = `<svg viewBox="0 0 24 24" fill="currentColor"><path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm1 15h-2v-6h2v6zm0-8h-2V7h2v2z"/></svg>`;
const svgFile  = `<svg viewBox="0 0 24 24" fill="currentColor"><path d="M14 2H6c-1.1 0-2 .9-2 2v16c0 1.1.9 2 2 2h12c1.1 0 2-.9 2-2V8l-6-6zm4 18H6V4h7v5h5v11z"/></svg>`;
const svgUpload = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15v4a2 2 0 01-2 2H5a2 2 0 01-2-2v-4M17 8l-5-5-5 5M12 3v12"/></svg>`;

function toast(msg, type = 'info') {
  const icons = { success: svgCheck, error: svgX, info: svgInfo };
  const el = document.createElement('div');
  el.className = `toast ${type}`;
  el.innerHTML = `<div class="toast-icon">${icons[type]||svgInfo}</div><div class="toast-body">${msg}</div>`;
  document.getElementById('toastContainer').appendChild(el);
  setTimeout(() => {
    el.style.animation = 'toastOut .25s ease forwards';
    el.addEventListener('animationend', () => el.remove());
  }, 4000);
}

// Add toastOut keyframe dynamically
const style = document.createElement('style');
style.textContent = `@keyframes toastOut { to { opacity:0; transform:translateX(16px) scale(.96); } }`;
document.head.appendChild(style);

function openModal(html) {
  document.getElementById('modalContent').innerHTML = html;
  document.getElementById('modalOverlay').classList.add('open');
  document.body.style.overflow = 'hidden';
}
function closeModal() {
  const overlay = document.getElementById('modalOverlay');
  overlay.classList.remove('open');
  document.body.style.overflow = '';
  setTimeout(() => { document.getElementById('modalContent').innerHTML = ''; }, 250);
}

function setProgress(wrap, pct, label = '') {
  wrap.classList.add('visible');
  wrap.querySelector('.progress-fill').style.width = pct + '%';
  wrap.querySelector('.progress-pct').textContent = pct + '%';
  if (label) wrap.querySelector('.progress-text').textContent = label;
}

function setLoading(btn, loading) {
  btn.disabled = loading;
  btn.classList.toggle('loading', loading);
}

// ── DROP ZONE BUILDER ──────────────────────────────────────────────────────
function makeDropZone(id, opts = {}) {
  const zone = document.getElementById(id);
  const input = zone.querySelector('input[type=file]');
  const listEl = opts.list ? document.getElementById(opts.list) : null;
  let files = [];

  function addFiles(newFiles) {
    const arr = Array.from(newFiles);
    if (opts.single) files = arr.slice(0, 1);
    else files = opts.replace ? arr : [...files, ...arr];
    renderList();
    if (opts.onChange) opts.onChange(files);
  }

  function renderList() {
    if (!listEl) return;
    listEl.innerHTML = files.map((f, i) => `
      <li>
        <div class="file-icon">${svgFile}</div>
        <span class="file-name">${f.name}</span>
        <span class="file-size">${fmt(f.size)}</span>
        <button class="remove-file" data-i="${i}" title="Remover">${svgX}</button>
      </li>`).join('');
    listEl.querySelectorAll('.remove-file').forEach(btn => {
      btn.onclick = () => {
        files.splice(+btn.dataset.i, 1);
        renderList();
        if (opts.onChange) opts.onChange(files);
      };
    });
  }

  zone.addEventListener('click', () => input.click());
  zone.addEventListener('dragover', e => { e.preventDefault(); zone.classList.add('drag-over'); });
  zone.addEventListener('dragleave', e => { if (!zone.contains(e.relatedTarget)) zone.classList.remove('drag-over'); });
  zone.addEventListener('drop', e => { e.preventDefault(); zone.classList.remove('drag-over'); addFiles(e.dataTransfer.files); });
  input.addEventListener('change', () => { addFiles(input.files); input.value = ''; });

  return { getFiles: () => files };
}

// ── MODAL HEADER BUILDER ───────────────────────────────────────────────────
function modalHeader(title, desc, iconClass, iconSvg) {
  return `
    <div class="modal-header">
      <div class="modal-icon-row">
        <div class="modal-tool-icon ${iconClass}">${iconSvg}</div>
        <h2>${title}</h2>
      </div>
      <p>${desc}</p>
    </div>
    <div class="modal-divider"></div>`;
}

function dropZoneHTML(id, listId, multiple = false, hint = 'PDF') {
  return `
    <div class="drop-zone" id="${id}">
      <div class="drop-zone-icon">${svgUpload}</div>
      <h3>Arraste ${multiple ? 'os arquivos' : 'o arquivo'} aqui</h3>
      <p>ou <span class="drop-link">clique para selecionar</span> — ${hint}</p>
      <input type="file" accept="application/pdf" ${multiple ? 'multiple' : ''}>
    </div>
    <ul class="file-list" id="${listId}"></ul>`;
}

function progressHTML(id) {
  return `
    <div class="progress-wrap" id="${id}">
      <div class="progress-top">
        <span class="progress-text">Processando...</span>
        <span class="progress-pct">0%</span>
      </div>
      <div class="progress-bar"><div class="progress-fill"></div></div>
    </div>`;
}

function submitBtn(id, label) {
  return `<button class="btn btn-primary" id="${id}" disabled>
    <div class="btn-spinner"></div><span class="btn-label">${label}</span>
  </button>`;
}

// ── XHR UPLOAD WITH BLOB RESPONSE ─────────────────────────────────────────
function xhrUpload(endpoint, formData, progressWrap, filename) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', API + endpoint);
    xhr.responseType = 'blob';
    xhr.upload.onprogress = e => {
      if (e.lengthComputable && progressWrap) {
        setProgress(progressWrap, Math.round(e.loaded / e.total * 78), 'Enviando arquivo...');
      }
    };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        if (progressWrap) setProgress(progressWrap, 100, 'Concluído!');
        const url = URL.createObjectURL(xhr.response);
        const a = document.createElement('a'); a.href = url; a.download = filename;
        document.body.appendChild(a); a.click(); a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
        resolve(xhr);
      } else {
        const reader = new FileReader();
        reader.onload = () => {
          let msg = 'Erro no servidor';
          try { msg = JSON.parse(reader.result).detail || msg; } catch {}
          reject(new Error(msg));
        };
        reader.readAsText(xhr.response);
      }
    };
    xhr.onerror = () => reject(new Error('Falha na conexão com o servidor'));
    xhr.send(formData);
  });
}

// ── GENERIC ACTION ─────────────────────────────────────────────────────────
function simpleAction(dzId, listId, btnId, pwId, endpoint, filename, buildFd, successMsg) {
  const dz = makeDropZone(dzId, { list: listId, single: true, onChange: fs => {
    document.getElementById(btnId).disabled = fs.length === 0;
  }});

  document.getElementById(btnId).onclick = async () => {
    const files = dz.getFiles();
    if (!files.length) return;
    const fd = new FormData();
    fd.append('file', files[0]);
    if (buildFd(fd) === false) return;

    const btn = document.getElementById(btnId);
    const pw = document.getElementById(pwId);
    setLoading(btn, true);
    setProgress(pw, 5, 'Iniciando...');

    try {
      await xhrUpload(endpoint, fd, pw, filename);
      toast(successMsg, 'success');
      closeModal();
    } catch (e) {
      toast(e.message, 'error');
      setLoading(btn, false);
      pw.classList.remove('visible');
    }
  };
}

// ── TOOLS ──────────────────────────────────────────────────────────────────

function toolMerge() {
  openModal(`
    ${modalHeader('Juntar PDF', 'Combine múltiplos PDFs em um único arquivo',
      'bg-red', `<svg viewBox="0 0 24 24" fill="white"><path d="M4 6h7v2H6v10h12v-4h2v6H4V6zm9-4l5 5-5 5V9h-3V7h3V2z"/></svg>`)}
    ${dropZoneHTML('dz', 'fl', true, 'Selecione 2 ou mais PDFs')}
    ${progressHTML('pw')}
    ${submitBtn('btnGo', 'Juntar PDFs')}
  `);

  const dz = makeDropZone('dz', { list: 'fl', onChange: fs => {
    const btn = document.getElementById('btnGo');
    btn.disabled = fs.length < 2;
    btn.querySelector('.btn-label').textContent = fs.length < 2
      ? 'Selecione ao menos 2 arquivos'
      : `Juntar ${fs.length} PDFs`;
  }});

  document.getElementById('btnGo').onclick = async () => {
    const files = dz.getFiles();
    if (files.length < 2) return;
    const fd = new FormData();
    files.forEach(f => fd.append('files', f));
    const btn = document.getElementById('btnGo');
    const pw = document.getElementById('pw');
    setLoading(btn, true);
    setProgress(pw, 5, 'Preparando arquivos...');
    try {
      await xhrUpload('/api/merge', fd, pw, 'merged.pdf');
      toast('PDFs juntados com sucesso!', 'success');
      closeModal();
    } catch (e) {
      toast(e.message, 'error');
      setLoading(btn, false);
      pw.classList.remove('visible');
    }
  };
}

function toolSplit() {
  openModal(`
    ${modalHeader('Dividir PDF', 'Separe o documento em partes menores',
      'bg-orange', `<svg viewBox="0 0 24 24" fill="white"><path d="M14 4l2.29 2.29-2.88 2.88 1.42 1.42 2.88-2.88L20 10V4h-6zm-4 0H4v6l2.29-2.29 4.71 4.7V20h2v-8.41l-5-5.01L14 4z"/></svg>`)}
    ${dropZoneHTML('dz', 'fl', false, 'Máx. 300 MB')}
    <div class="form-group">
      <label>Modo de divisão</label>
      <div class="split-modes" id="splitModes">
        <button class="split-mode-btn active" data-val="ranges">
          <div class="split-mode-icon">✂️</div>
          <div class="split-mode-text">
            <strong>Por intervalos personalizados</strong>
            <span>Ex: 1-3, 4-7, 8-10</span>
          </div>
          <div class="split-mode-check"></div>
        </button>
        <button class="split-mode-btn" data-val="every:1">
          <div class="split-mode-icon">📄</div>
          <div class="split-mode-text">
            <strong>Uma página por arquivo</strong>
            <span>Cada página vira um PDF separado</span>
          </div>
          <div class="split-mode-check"></div>
        </button>
        <button class="split-mode-btn" data-val="every:5">
          <div class="split-mode-icon">📦</div>
          <div class="split-mode-text">
            <strong>A cada 5 páginas</strong>
            <span>Grupos de 5 páginas por arquivo</span>
          </div>
          <div class="split-mode-check"></div>
        </button>
        <button class="split-mode-btn" data-val="every:10">
          <div class="split-mode-icon">🗂️</div>
          <div class="split-mode-text">
            <strong>A cada 10 páginas</strong>
            <span>Grupos de 10 páginas por arquivo</span>
          </div>
          <div class="split-mode-check"></div>
        </button>
      </div>
    </div>
    <div class="form-group" id="rangesGroup">
      <label>Intervalos de páginas</label>
      <input type="text" id="rangesInput" placeholder="Ex: 1-3, 4-7, 8">
      <div class="hint">Separe os intervalos por vírgula</div>
    </div>
    ${progressHTML('pw')}
    ${submitBtn('btnGo', 'Dividir PDF')}
  `);

  const dz = makeDropZone('dz', { list: 'fl', single: true, onChange: fs => {
    document.getElementById('btnGo').disabled = fs.length === 0;
  }});

  let splitVal = 'ranges';
  document.querySelectorAll('.split-mode-btn').forEach(btn => {
    btn.onclick = () => {
      document.querySelectorAll('.split-mode-btn').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      splitVal = btn.dataset.val;
      document.getElementById('rangesGroup').style.display =
        splitVal === 'ranges' ? 'block' : 'none';
    };
  });

  document.getElementById('btnGo').onclick = async () => {
    const files = dz.getFiles();
    if (!files.length) return;
    let ranges = splitVal;
    if (splitVal === 'ranges') {
      ranges = document.getElementById('rangesInput').value.trim();
      if (!ranges) { toast('Informe os intervalos de páginas', 'error'); return; }
    }
    const fd = new FormData();
    fd.append('file', files[0]);
    fd.append('ranges', ranges);
    const btn = document.getElementById('btnGo');
    const pw = document.getElementById('pw');
    setLoading(btn, true);
    setProgress(pw, 5, 'Iniciando divisão...');
    try {
      await xhrUpload('/api/split', fd, pw, 'dividido.zip');
      toast('PDF dividido! Arquivo ZIP baixado.', 'success');
      closeModal();
    } catch(e) {
      toast(e.message, 'error');
      setLoading(btn, false);
      pw.classList.remove('visible');
    }
  };
}

function toolRemove() {
  openModal(`
    ${modalHeader('Remover páginas', 'Delete páginas específicas do documento',
      'bg-rose', `<svg viewBox="0 0 24 24" fill="white"><path d="M6 19c0 1.1.9 2 2 2h8c1.1 0 2-.9 2-2V7H6v12zM19 4h-3.5l-1-1h-5l-1 1H5v2h14V4z"/></svg>`)}
    ${dropZoneHTML('dz', 'fl', false, 'Máx. 300 MB')}
    <div class="form-group">
      <label>Páginas a remover</label>
      <input type="text" id="pagesInput" placeholder="Ex: 1, 3, 5-8, 12">
      <div class="hint">Use vírgula para separar e hífen para intervalos</div>
    </div>
    ${progressHTML('pw')}
    ${submitBtn('btnGo', 'Remover páginas')}
  `);
  simpleAction('dz', 'fl', 'btnGo', 'pw', '/api/remove-pages', 'sem_paginas.pdf', fd => {
    const p = document.getElementById('pagesInput').value.trim();
    if (!p) { toast('Informe as páginas a remover', 'error'); return false; }
    fd.append('pages', p);
  }, 'Páginas removidas com sucesso!');
}

function toolExtract() {
  openModal(`
    ${modalHeader('Extrair páginas', 'Salve páginas selecionadas como um novo PDF',
      'bg-blue', `<svg viewBox="0 0 24 24" fill="white"><path d="M19 9h-4V3H9v6H5l7 7 7-7zM5 18v2h14v-2H5z"/></svg>`)}
    ${dropZoneHTML('dz', 'fl', false, 'Máx. 300 MB')}
    <div class="form-group">
      <label>Páginas a extrair</label>
      <input type="text" id="pagesInput" placeholder="Ex: 1, 3, 5-8, 12">
      <div class="hint">Use vírgula para separar e hífen para intervalos</div>
    </div>
    ${progressHTML('pw')}
    ${submitBtn('btnGo', 'Extrair páginas')}
  `);
  simpleAction('dz', 'fl', 'btnGo', 'pw', '/api/extract-pages', 'extraidas.pdf', fd => {
    const p = document.getElementById('pagesInput').value.trim();
    if (!p) { toast('Informe as páginas a extrair', 'error'); return false; }
    fd.append('pages', p);
  }, 'Páginas extraídas com sucesso!');
}

function toolOrganize() {
  openModal(`
    ${modalHeader('Organizar PDF', 'Reordene as páginas arrastando os cartões',
      'bg-violet', `<svg viewBox="0 0 24 24" fill="white"><path d="M3 18h18v-2H3v2zm0-5h18v-2H3v2zm0-7v2h18V6H3z"/></svg>`)}
    ${dropZoneHTML('dz', 'fl', false, 'Máx. 300 MB')}
    <div id="thumbArea"></div>
    ${progressHTML('pw')}
    ${submitBtn('btnGo', 'Salvar nova ordem')}
  `);

  let pageOrder = [];

  const dz = makeDropZone('dz', { list: 'fl', single: true, onChange: async files => {
    if (!files.length) return;
    const btn = document.getElementById('btnGo');
    const thumbArea = document.getElementById('thumbArea');
    thumbArea.innerHTML = `<p style="text-align:center;color:var(--muted);font-size:.82rem;padding:12px 0">Lendo documento...</p>`;
    const fd = new FormData();
    fd.append('file', files[0]);
    try {
      const r = await fetch(API + '/api/info', { method: 'POST', body: fd });
      const info = await r.json();
      pageOrder = Array.from({ length: info.pages }, (_, i) => i + 1);
      renderThumbs(thumbArea);
      btn.disabled = false;
    } catch {
      thumbArea.innerHTML = '';
      toast('Erro ao ler o PDF', 'error');
    }
  }});

  function renderThumbs(area) {
    area.innerHTML = `
      <p style="font-size:.78rem;color:var(--muted);margin-bottom:8px">${pageOrder.length} páginas — arraste para reordenar</p>
      <div class="page-thumbs" id="thumbGrid">
        ${pageOrder.map(n => `
          <div class="page-thumb" draggable="true" data-page="${n}">
            <div class="thumb-placeholder">
              <svg viewBox="0 0 24 24" fill="currentColor"><path d="M14 2H6c-1.1 0-2 .9-2 2v16c0 1.1.9 2 2 2h12c1.1 0 2-.9 2-2V8l-6-6zm4 18H6V4h7v5h5v11z"/></svg>
            </div>
            <span>Pág. ${n}</span>
          </div>`).join('')}
      </div>`;
    setupDrag();
  }

  function setupDrag() {
    const grid = document.getElementById('thumbGrid');
    if (!grid) return;
    let dragged = null;
    grid.querySelectorAll('.page-thumb').forEach(el => {
      el.ondragstart = () => { dragged = el; setTimeout(() => el.classList.add('drag-source'), 0); };
      el.ondragend = () => { el.classList.remove('drag-source'); grid.querySelectorAll('.page-thumb').forEach(e => e.classList.remove('drag-over-target')); };
      el.ondragover = e => { e.preventDefault(); el.classList.add('drag-over-target'); };
      el.ondragleave = () => el.classList.remove('drag-over-target');
      el.ondrop = e => {
        e.preventDefault();
        if (!dragged || dragged === el) return;
        const all = [...grid.querySelectorAll('.page-thumb')];
        const from = all.indexOf(dragged), to = all.indexOf(el);
        if (from !== to) {
          pageOrder.splice(to, 0, pageOrder.splice(from, 1)[0]);
          renderThumbs(document.getElementById('thumbArea'));
        }
      };
    });
  }

  document.getElementById('btnGo').onclick = async () => {
    const files = dz.getFiles();
    if (!files.length || !pageOrder.length) return;
    const fd = new FormData();
    fd.append('file', files[0]);
    fd.append('order', pageOrder.join(','));
    const btn = document.getElementById('btnGo');
    const pw = document.getElementById('pw');
    setLoading(btn, true);
    setProgress(pw, 5, 'Reorganizando páginas...');
    try {
      await xhrUpload('/api/organize', fd, pw, 'organizado.pdf');
      toast('PDF organizado com sucesso!', 'success');
      closeModal();
    } catch(e) {
      toast(e.message, 'error');
      setLoading(btn, false);
      pw.classList.remove('visible');
    }
  };
}

function toolCompress() {
  openModal(`
    ${modalHeader('Comprimir PDF', 'Reduza o tamanho do arquivo mantendo qualidade',
      'bg-green', `<svg viewBox="0 0 24 24" fill="white"><path d="M19 9h-4V3H9v6H5l7 7 7-7zm0 8H5v2h14v-2z"/></svg>`)}
    ${dropZoneHTML('dz', 'fl', false, 'Máx. 300 MB')}
    <div class="form-group">
      <label>Nível de compressão</label>
      <div class="compress-levels">
        <button class="level-btn" data-level="low">
          <span class="level-emoji">🟢</span>Baixo<small>Melhor qualidade</small>
        </button>
        <button class="level-btn active" data-level="medium">
          <span class="level-emoji">🟡</span>Médio<small>Equilibrado</small>
        </button>
        <button class="level-btn" data-level="high">
          <span class="level-emoji">🔴</span>Alto<small>Menor tamanho</small>
        </button>
      </div>
    </div>
    ${progressHTML('pw')}
    ${submitBtn('btnGo', 'Comprimir PDF')}
  `);

  let level = 'medium';
  document.querySelectorAll('.level-btn').forEach(btn => {
    btn.onclick = () => {
      document.querySelectorAll('.level-btn').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      level = btn.dataset.level;
    };
  });

  simpleAction('dz', 'fl', 'btnGo', 'pw', '/api/compress', 'comprimido.pdf',
    fd => { fd.append('level', level); },
    'PDF comprimido com sucesso!');
}

function toolRepair() {
  openModal(`
    ${modalHeader('Reparar PDF', 'Corrija arquivos corrompidos ou com erros estruturais',
      'bg-teal', `<svg viewBox="0 0 24 24" fill="white"><path d="M22.7 19l-9.1-9.1c.9-2.3.4-5-1.5-6.9-2-2-5-2.4-7.4-1.3L9 6 6 9 1.6 4.7C.4 7.1.9 10.1 2.9 12.1c1.9 1.9 4.6 2.4 6.9 1.5l9.1 9.1c.4.4 1 .4 1.4 0l2.3-2.3c.5-.4.5-1.1.1-1.4z"/></svg>`)}
    ${dropZoneHTML('dz', 'fl', false, 'Arraste o PDF corrompido')}
    <div style="background:var(--surface2);border:1px solid var(--border2);border-radius:var(--radius-sm);padding:12px 14px;margin-bottom:16px;font-size:.78rem;color:var(--muted);line-height:1.5">
      <strong style="color:var(--text2)">Como funciona:</strong> O documento é reconstruído eliminando referências inválidas e corrigindo a estrutura interna do PDF.
    </div>
    ${progressHTML('pw')}
    ${submitBtn('btnGo', 'Reparar PDF')}
  `);
  simpleAction('dz', 'fl', 'btnGo', 'pw', '/api/repair', 'reparado.pdf',
    () => {}, 'PDF reparado com sucesso!');
}

function toolOcr() {
  openModal(`
    ${modalHeader('OCR PDF', 'Torne documentos escaneados pesquisáveis',
      'bg-amber', `<svg viewBox="0 0 24 24" fill="white"><path d="M9.5 6.5v3h-3v-3h3M11 5H5v6h6V5zm-1.5 9.5v3h-3v-3h3M11 13H5v6h6v-6zm6.5-6.5v3h-3v-3h3M19 5h-6v6h6V5zm-6 8h1.5v1.5H13V13zm1.5 1.5H16V16h-1.5v-1.5zM16 13h1.5v1.5H16V13zm-3 3h1.5v1.5H13V16zm1.5 1.5H16V19h-1.5v-1.5zM16 16h1.5v1.5H16V16zm1.5-1.5H19V16h-1.5v-1.5zm0 3H19V19h-1.5v-1.5zM22 7h-2V4h-3V2h5v5zm0 15v-5h-2v3h-3v2h5zM2 22h5v-2H4v-3H2v5zM2 2v5h2V4h3V2H2z"/></svg>`)}
    ${dropZoneHTML('dz', 'fl', false, 'PDF escaneado — Máx. 300 MB')}
    <div class="form-group">
      <label>Idioma do documento</label>
      <select id="langSel">
        <option value="por">🇧🇷 Português</option>
        <option value="eng">🇺🇸 Inglês</option>
        <option value="por+eng">🌎 Português + Inglês</option>
        <option value="spa">🇪🇸 Espanhol</option>
      </select>
    </div>
    ${progressHTML('pw')}
    ${submitBtn('btnGo', 'Aplicar OCR')}
  `);
  simpleAction('dz', 'fl', 'btnGo', 'pw', '/api/ocr', 'ocr.pdf',
    fd => { fd.append('lang', document.getElementById('langSel').value); },
    'OCR aplicado com sucesso!');
}

function toolSplitSize() {
  openModal(`
    ${modalHeader('Dividir por Tamanho', 'Separe o PDF em partes com limite de tamanho em MB',
      'bg-cyan', `<svg viewBox="0 0 24 24" fill="white"><path d="M2 20h20v-4H2v4zm2-3h2v2H4v-2zM2 4v4h20V4H2zm4 3H4V5h2v2zm-4 7h20v-4H2v4zm2-3h2v2H4v-2z"/></svg>`)}
    ${dropZoneHTML('dz', 'fl', false, 'Máx. 300 MB')}
    <div class="form-group">
      <label>Tamanho máximo por parte</label>
      <div class="size-levels" id="sizeLevels">
        <button class="size-btn" data-mb="10">
          <span class="size-value">10</span>MB<small>E-mail</small>
        </button>
        <button class="size-btn active" data-mb="20">
          <span class="size-value">20</span>MB<small>Padrão</small>
        </button>
        <button class="size-btn" data-mb="25">
          <span class="size-value">25</span>MB<small>Gmail</small>
        </button>
        <button class="size-btn" data-mb="30">
          <span class="size-value">30</span>MB<small>SEI / Gov</small>
        </button>
      </div>
    </div>
    <div class="form-group">
      <label>Ou defina um valor personalizado</label>
      <input type="number" id="customMb" placeholder="Ex: 15" min="1" max="300" step="1">
      <div class="hint">Valor em MB — sobrescreve a seleção acima se preenchido</div>
    </div>
    <div style="background:var(--surface2);border:1px solid var(--border2);border-radius:var(--radius-sm);padding:12px 14px;margin-bottom:16px;font-size:.78rem;color:var(--muted);line-height:1.5">
      <strong style="color:var(--text2)">Como funciona:</strong> O PDF é dividido em partes onde cada arquivo gerado não ultrapassa o limite escolhido. Ideal para envio por e-mail ou upload em sistemas com restrição de tamanho.
    </div>
    ${progressHTML('pw')}
    ${submitBtn('btnGo', 'Dividir por tamanho')}
  `);

  let selectedMb = 20;
  document.querySelectorAll('.size-btn').forEach(btn => {
    btn.onclick = () => {
      document.querySelectorAll('.size-btn').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      selectedMb = parseFloat(btn.dataset.mb);
      document.getElementById('customMb').value = '';
    };
  });

  const dz = makeDropZone('dz', { list: 'fl', single: true, onChange: fs => {
    document.getElementById('btnGo').disabled = fs.length === 0;
  }});

  document.getElementById('btnGo').onclick = async () => {
    const files = dz.getFiles();
    if (!files.length) return;

    const customVal = document.getElementById('customMb').value.trim();
    const mb = customVal ? parseFloat(customVal) : selectedMb;
    if (!mb || mb <= 0) { toast('Informe um tamanho válido', 'error'); return; }
    if (mb > 300)       { toast('Máximo permitido: 300 MB', 'error'); return; }

    const fd = new FormData();
    fd.append('file', files[0]);
    fd.append('max_mb', mb.toString());

    const btn = document.getElementById('btnGo');
    const pw = document.getElementById('pw');
    setLoading(btn, true);
    setProgress(pw, 5, 'Analisando tamanho das páginas...');

    try {
      await xhrUpload('/api/split-by-size', fd, pw, `dividido_max${Math.round(mb)}mb.zip`);
      toast(`PDF dividido em partes de até ${mb} MB!`, 'success');
      closeModal();
    } catch(e) {
      toast(e.message, 'error');
      setLoading(btn, false);
      pw.classList.remove('visible');
    }
  };
}

// ── ROUTER ─────────────────────────────────────────────────────────────────
const TOOLS = {
  merge: toolMerge, split: toolSplit, splitsize: toolSplitSize,
  remove: toolRemove, extract: toolExtract, organize: toolOrganize,
  compress: toolCompress, repair: toolRepair, ocr: toolOcr,
};

document.querySelectorAll('.tool-card').forEach(card => {
  card.onclick = () => { const fn = TOOLS[card.dataset.tool]; if (fn) fn(); };
});

document.getElementById('modalClose').onclick = closeModal;
document.getElementById('modalOverlay').onclick = e => {
  if (e.target === document.getElementById('modalOverlay')) closeModal();
};
document.addEventListener('keydown', e => { if (e.key === 'Escape') closeModal(); });

// ── SERVER STATUS ──────────────────────────────────────────────────────────
(async () => {
  try {
    const ctrl = new AbortController();
    setTimeout(() => ctrl.abort(), 3000);
    const r = await fetch(API + '/health', { signal: ctrl.signal });
    if (!r.ok) throw new Error();
    // Server online — dot already green
  } catch {
    const dot = document.querySelector('.badge-dot');
    if (dot) { dot.style.background = '#ef4444'; dot.style.boxShadow = '0 0 6px #ef4444'; }
    const badge = document.querySelector('.header-badge');
    if (badge) badge.innerHTML = `<span class="badge-dot" style="background:#ef4444;box-shadow:0 0 6px #ef4444"></span> Servidor offline`;
    setTimeout(() => toast('Execute start.bat para iniciar o servidor', 'error'), 800);
  }
})();
