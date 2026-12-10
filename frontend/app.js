// Usa o mesmo endereço de onde a página foi carregada (ex.: http://127.0.0.1:8000).
// Evita falhas quando "localhost" resolve para IPv6 (::1) e o servidor só escuta IPv4.
const API = location.protocol.startsWith('http') ? location.origin : 'http://127.0.0.1:8000';

// ── UTILS ──────────────────────────────────────────────────────────────────
const fmt = b => b < 1048576 ? (b/1024).toFixed(1)+' KB' : (b/1048576).toFixed(1)+' MB';
const pct = (a, b) => b > 0 ? Math.round((1 - b/a) * 100) : 0;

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
  }, 5000);
}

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
  // Gancho opcional: ferramentas podem registrar limpeza ao fechar (ex.: Assinar)
  if (typeof window.__onModalClose === 'function') {
    try { window.__onModalClose(); } catch {}
    window.__onModalClose = null;
  }
  setTimeout(() => {
    document.getElementById('modalContent').innerHTML = '';
    document.getElementById('modal').classList.remove('modal-wide');
  }, 250);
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

// ── HISTORY ────────────────────────────────────────────────────────────────
const HISTORY_KEY = 'pdfflow_history';

function historyAdd(name, tool, size) {
  const history = historyGet();
  history.unshift({ name, tool, size: fmt(size), date: new Date().toLocaleString('pt-BR') });
  if (history.length > 20) history.pop();
  localStorage.setItem(HISTORY_KEY, JSON.stringify(history));
}

function historyGet() {
  try { return JSON.parse(localStorage.getItem(HISTORY_KEY)) || []; } catch { return []; }
}

function historyRender() {
  const list = document.getElementById('historyList');
  const items = historyGet();
  if (!items.length) {
    list.innerHTML = `<div class="history-empty">
      <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z"/></svg>
      <p>Nenhum arquivo processado ainda</p>
    </div>`;
    return;
  }
  list.innerHTML = items.map(it => `
    <div class="history-item">
      <div class="history-item-icon">${svgFile}</div>
      <div class="history-item-info">
        <span class="history-item-name">${it.name}</span>
        <span class="history-item-meta">${it.tool} · ${it.size} · ${it.date}</span>
      </div>
    </div>`).join('');
}

function openHistory() {
  historyRender();
  document.getElementById('historyOverlay').classList.add('open');
}
function closeHistory() {
  document.getElementById('historyOverlay').classList.remove('open');
}

document.getElementById('historyBtn').onclick = openHistory;
document.getElementById('historyClose').onclick = closeHistory;
document.getElementById('historyOverlay').onclick = e => {
  if (e.target === document.getElementById('historyOverlay')) closeHistory();
};
document.getElementById('historyClear').onclick = () => {
  localStorage.removeItem(HISTORY_KEY);
  historyRender();
};

// ── DARK MODE ──────────────────────────────────────────────────────────────
const THEME_KEY = 'pdfflow_theme';

function applyTheme(theme) {
  document.documentElement.setAttribute('data-theme', theme);
  localStorage.setItem(THEME_KEY, theme);
}

(function initTheme() {
  const saved = localStorage.getItem(THEME_KEY);
  const preferred = window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  applyTheme(saved || preferred);
})();

document.getElementById('themeToggle').onclick = () => {
  const current = document.documentElement.getAttribute('data-theme');
  applyTheme(current === 'dark' ? 'light' : 'dark');
};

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
        const origSize = xhr.getResponseHeader('X-Original-Size');
        const compSize = xhr.getResponseHeader('X-Compressed-Size');
        const engine = xhr.getResponseHeader('X-Compression-Engine');
        const url = URL.createObjectURL(xhr.response);
        const a = document.createElement('a'); a.href = url; a.download = filename;
        document.body.appendChild(a); a.click(); a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
        resolve({ xhr, origSize, compSize, engine });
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
function simpleAction(dzId, listId, btnId, pwId, endpoint, filename, buildFd, successMsg, toolLabel) {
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
      const { origSize, compSize } = await xhrUpload(endpoint, fd, pw, filename);
      historyAdd(files[0].name, toolLabel || endpoint, files[0].size);
      if (origSize && compSize) {
        const saved = pct(+origSize, +compSize);
        toast(`${successMsg} · ${fmt(+origSize)} → ${fmt(+compSize)} (${saved}% menor)`, 'success');
      } else {
        toast(successMsg, 'success');
      }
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
      historyAdd(files[0].name, 'Juntar PDF', files.reduce((s, f) => s + f.size, 0));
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
      historyAdd(files[0].name, 'Dividir PDF', files[0].size);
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
  }, 'Páginas removidas com sucesso!', 'Remover páginas');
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
  }, 'Páginas extraídas com sucesso!', 'Extrair páginas');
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
      historyAdd(files[0].name, 'Organizar PDF', files[0].size);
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
    ${modalHeader('Comprimir PDF', 'Reduza o tamanho do arquivo com controle profissional',
      'bg-green', `<svg viewBox="0 0 24 24" fill="white"><path d="M19 9h-4V3H9v6H5l7 7 7-7zm0 8H5v2h14v-2z"/></svg>`)}
    <div class="engine-badge" id="engineBadge"></div>
    ${dropZoneHTML('dz', 'fl', false, 'Máx. 300 MB')}
    <div class="analyze-card" id="analyzeCard" style="display:none">
      <div class="analyze-row"><span class="analyze-label">Páginas</span><span class="analyze-val" id="anPages">—</span></div>
      <div class="analyze-row"><span class="analyze-label">Imagens</span><span class="analyze-val" id="anImgs">—</span></div>
      <div class="analyze-row"><span class="analyze-label">Tamanho atual</span><span class="analyze-val" id="anSize">—</span></div>
      <div class="analyze-row"><span class="analyze-label">DPI máximo</span><span class="analyze-val" id="anDpi">—</span></div>
    </div>

    <div class="mode-tabs">
      <button class="mode-tab active" data-mode="level">⚙️ Por nível</button>
      <button class="mode-tab" data-mode="target">🎯 Por tamanho-alvo</button>
    </div>

    <!-- MODO: POR NÍVEL -->
    <div class="mode-panel" id="modeLevel">
      <div class="form-group">
        <label>Nível de compressão <span style="color:var(--muted);font-weight:400;font-size:.74rem">(estimativa após upload)</span></label>
        <div class="compress-levels compress-levels-4">
          <button class="level-btn" data-level="low"><span class="level-emoji">🟢</span>Baixo<small class="level-est" data-est="low">Melhor qualidade</small></button>
          <button class="level-btn active" data-level="medium"><span class="level-emoji">🟡</span>Médio<small class="level-est" data-est="medium">Equilibrado</small></button>
          <button class="level-btn" data-level="high"><span class="level-emoji">🟠</span>Alto<small class="level-est" data-est="high">Menor tamanho</small></button>
          <button class="level-btn" data-level="extreme"><span class="level-emoji">🔴</span>Extremo<small class="level-est" data-est="extreme">Máxima redução</small></button>
        </div>
      </div>
      <div class="form-group">
        <label class="checkbox-row">
          <input type="checkbox" id="grayscaleChk">
          <span>Converter para escala de cinza <small style="color:var(--muted)">(reduz mais, perde cor)</small></span>
        </label>
      </div>
    </div>

    <!-- MODO: POR TAMANHO-ALVO -->
    <div class="mode-panel" id="modeTarget" style="display:none">
      <div class="form-group">
        <label>Tamanho-alvo do arquivo final</label>
        <div class="target-quick" id="targetQuick">
          <button class="target-q-btn" data-mb="5">5 MB</button>
          <button class="target-q-btn" data-mb="10">10 MB</button>
          <button class="target-q-btn active" data-mb="20">20 MB</button>
          <button class="target-q-btn" data-mb="30">30 MB</button>
          <button class="target-q-btn" data-mb="50">50 MB</button>
        </div>
        <input type="number" id="targetMb" placeholder="Ou digite um valor personalizado em MB" min="0.5" max="300" step="0.5" value="20">
        <div class="hint">O app tentará vários níveis até atingir esse tamanho ou abaixo</div>
      </div>
      <div class="form-group">
        <label>Estratégia de compressão</label>
        <div class="priority-grid" id="priorityGrid">
          <button class="priority-btn active" data-priority="text">
            <span class="priority-emoji">📝</span>
            <strong>Preservar texto</strong>
            <small>Texto intacto, comprime só imagens. Pode não bater o alvo</small>
          </button>
          <button class="priority-btn" data-priority="balanced">
            <span class="priority-emoji">⚖️</span>
            <strong>Equilibrado</strong>
            <small>Texto preservado, escala de cinza se necessário</small>
          </button>
          <button class="priority-btn" data-priority="minimum">
            <span class="priority-emoji">📦</span>
            <strong>Tamanho mínimo</strong>
            <small>Pode rasterizar páginas (perde busca de texto)</small>
          </button>
        </div>
        <div class="warn-box" id="rasterWarn" style="display:none">
          <strong>⚠️ Atenção:</strong> a estratégia "Tamanho mínimo" pode converter páginas em imagem para atingir o alvo — o texto deixa de ser pesquisável e copiável.
        </div>
      </div>
    </div>

    ${progressHTML('pw')}
    ${submitBtn('btnGo', 'Comprimir PDF')}
  `);

  let level = 'medium';
  let mode = 'level';
  let priority = 'text';
  let estimates = null;

  // Tabs
  document.querySelectorAll('.mode-tab').forEach(t => {
    t.onclick = () => {
      document.querySelectorAll('.mode-tab').forEach(b => b.classList.remove('active'));
      t.classList.add('active');
      mode = t.dataset.mode;
      document.getElementById('modeLevel').style.display  = mode === 'level'  ? 'block' : 'none';
      document.getElementById('modeTarget').style.display = mode === 'target' ? 'block' : 'none';
    };
  });

  // Levels
  document.querySelectorAll('.level-btn').forEach(btn => {
    btn.onclick = () => {
      document.querySelectorAll('.level-btn').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      level = btn.dataset.level;
    };
  });

  // Quick target buttons
  document.querySelectorAll('.target-q-btn').forEach(btn => {
    btn.onclick = () => {
      document.querySelectorAll('.target-q-btn').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      document.getElementById('targetMb').value = btn.dataset.mb;
    };
  });
  document.getElementById('targetMb').oninput = () => {
    document.querySelectorAll('.target-q-btn').forEach(b => b.classList.remove('active'));
  };

  // Priority
  document.querySelectorAll('.priority-btn').forEach(btn => {
    btn.onclick = () => {
      document.querySelectorAll('.priority-btn').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      priority = btn.dataset.priority;
      document.getElementById('rasterWarn').style.display = priority === 'minimum' ? 'block' : 'none';
    };
  });

  // Engine badge
  (async () => {
    const badge = document.getElementById('engineBadge');
    try {
      const r = await fetch(API + '/api/gs-status');
      const s = await r.json();
      if (s.available) {
        badge.className = 'engine-badge engine-pro';
        badge.innerHTML = `<span class="engine-icon">🚀</span><span class="engine-text"><strong>Motor profissional ativo</strong> — Ghostscript ${s.version || ''}</span>`;
      } else {
        badge.className = 'engine-badge engine-default';
        badge.innerHTML = `<span class="engine-icon">⚙️</span><span class="engine-text"><strong>Motor padrão (PyMuPDF)</strong> — instale o <a href="https://www.ghostscript.com/releases/gsdnld.html" target="_blank" rel="noopener">Ghostscript</a> para resultados ainda melhores em fotos</span>`;
      }
    } catch { badge.style.display = 'none'; }
  })();

  function paintEstimates(an) {
    document.getElementById('anPages').textContent = an.pages;
    document.getElementById('anImgs').textContent = `${an.image_count} (${fmt(an.image_bytes)})`;
    document.getElementById('anSize').textContent = fmt(an.total_bytes);
    document.getElementById('anDpi').textContent = an.max_dpi ? `${an.max_dpi} DPI` : '—';
    document.getElementById('analyzeCard').style.display = 'block';
    document.querySelectorAll('.level-est').forEach(el => {
      const lvl = el.dataset.est;
      const e = an.estimates[lvl];
      if (e) el.textContent = `≈ ${fmt(e.bytes)} (${e.saved_pct}%↓)`;
    });
  }

  const dz = makeDropZone('dz', { list: 'fl', single: true, onChange: async fs => {
    const btn = document.getElementById('btnGo');
    if (fs.length === 0) { btn.disabled = true; document.getElementById('analyzeCard').style.display = 'none'; return; }
    btn.disabled = false;
    const fd = new FormData(); fd.append('file', fs[0]);
    try {
      const r = await fetch(API + '/api/analyze', { method: 'POST', body: fd });
      if (r.ok) { estimates = await r.json(); paintEstimates(estimates); }
    } catch {}
  }});

  document.getElementById('btnGo').onclick = async () => {
    const files = dz.getFiles();
    if (!files.length) return;

    if (mode === 'target') {
      const mb = parseFloat(document.getElementById('targetMb').value);
      if (!mb || mb <= 0) { toast('Informe um tamanho-alvo válido', 'error'); return; }
      if (mb > 300)       { toast('Máximo permitido: 300 MB', 'error'); return; }
      await runTargetStream(files[0], mb, priority);
      return;
    }

    // Mode: by level (legacy fluxo)
    const fd = new FormData();
    fd.append('file', files[0]);
    fd.append('level', level);
    fd.append('grayscale', document.getElementById('grayscaleChk').checked ? 'true' : 'false');

    const btn = document.getElementById('btnGo');
    const pw = document.getElementById('pw');
    setLoading(btn, true);
    setProgress(pw, 5, 'Comprimindo...');
    try {
      const { xhr, origSize, compSize, engine } = await xhrUpload('/api/compress', fd, pw, 'comprimido.pdf');
      historyAdd(files[0].name, 'Comprimir PDF', files[0].size);
      if (origSize && compSize) {
        const saved = pct(+origSize, +compSize);
        const eng = engine === 'ghostscript' ? ' · 🚀 Ghostscript' : '';
        toast(`PDF: ${fmt(+origSize)} → ${fmt(+compSize)} (${saved}% menor)${eng}`, 'success');
      } else {
        toast('PDF comprimido com sucesso!', 'success');
      }
      closeModal();
    } catch(e) {
      toast(e.message, 'error');
      setLoading(btn, false);
      pw.classList.remove('visible');
    }
  };

  // ── STREAMING: target_mb com progresso em tempo real ──────────────
  async function runTargetStream(file, targetMb, priority) {
    const btn = document.getElementById('btnGo');
    const pw = document.getElementById('pw');
    setLoading(btn, true);
    setProgress(pw, 3, `Iniciando — alvo ≤ ${targetMb} MB...`);

    const fd = new FormData();
    fd.append('file', file);
    fd.append('target_mb', targetMb.toString());
    fd.append('priority', priority);

    let resultId = null;
    let lastSize = null;
    let attempts = 0;
    let targetMet = false;
    let rasterized = false;

    try {
      const resp = await fetch(API + '/api/compress/stream', { method: 'POST', body: fd });
      if (!resp.ok || !resp.body) {
        let msg = `Erro ${resp.status}`;
        try { const j = await resp.json(); msg = j.detail || msg; } catch {}
        throw new Error(msg);
      }

      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop();
        for (const line of lines) {
          if (!line.trim()) continue;
          let ev;
          try { ev = JSON.parse(line); } catch { continue; }
          handleStreamEvent(ev);
        }
      }
      // Process any remaining buffered line
      if (buffer.trim()) {
        try { handleStreamEvent(JSON.parse(buffer)); } catch {}
      }

      function handleStreamEvent(ev) {
        switch (ev.event) {
          case 'start':
            setProgress(pw, 5, `Analisando — alvo ${fmt(ev.target_bytes)} (${ev.priority})`);
            break;
          case 'attempt': {
            const pctVal = 5 + Math.round((ev.n - 1) / ev.total * 90);
            setProgress(pw, pctVal, `${ev.label}`);
            break;
          }
          case 'result': {
            const pctVal = 10 + Math.round(ev.n / 12 * 90);
            const flag = ev.target_met ? '✓' : '↓';
            setProgress(pw, Math.min(pctVal, 95),
              `Tentativa ${ev.n}: ${fmt(ev.size)} (${ev.saved_pct}%↓) ${flag}`);
            break;
          }
          case 'done':
            attempts = ev.attempts;
            lastSize = ev.compressed_size;
            targetMet = ev.target_met;
            rasterized = ev.rasterized;
            resultId = ev.result_id;
            setProgress(pw, 100, 'Concluído!');
            break;
          case 'error':
            throw new Error(ev.message || 'Erro no processamento');
          case 'attempt-error':
            // não-fatal, próxima tentativa segue
            break;
        }
      }

      if (!resultId) throw new Error('Compressão falhou — nenhum resultado gerado');

      // Baixa o arquivo final
      const dlResp = await fetch(API + '/api/results/' + resultId);
      if (!dlResp.ok) throw new Error('Falha ao baixar resultado');
      const blob = await dlResp.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url; a.download = 'comprimido.pdf';
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);

      historyAdd(file.name, 'Comprimir PDF (alvo)', file.size);
      const saved = pct(file.size, lastSize);
      let msg = `PDF: ${fmt(file.size)} → ${fmt(lastSize)} (${saved}% menor) · ${attempts} tentativa${attempts > 1 ? 's' : ''}`;
      if (!targetMet) msg += ' (alvo não atingido — melhor esforço)';
      if (rasterized)  msg += ' · páginas rasterizadas';
      toast(msg, targetMet ? 'success' : 'info');
      closeModal();

    } catch (e) {
      toast(e.message, 'error');
      setLoading(btn, false);
      pw.classList.remove('visible');
    }
  }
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
    () => {}, 'PDF reparado com sucesso!', 'Reparar PDF');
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
    'OCR aplicado com sucesso!', 'OCR PDF');
}

function toolSplitSize() {
  openModal(`
    ${modalHeader('Dividir por Tamanho', 'Separe o PDF em partes com limite de tamanho em MB',
      'bg-cyan', `<svg viewBox="0 0 24 24" fill="white"><path d="M2 20h20v-4H2v4zm2-3h2v2H4v-2zM2 4v4h20V4H2zm4 3H4V5h2v2zm-4 7h20v-4H2v4zm2-3h2v2H4v-2z"/></svg>`)}
    ${dropZoneHTML('dz', 'fl', false, 'Máx. 300 MB')}
    <div class="form-group">
      <label>Tamanho máximo por parte</label>
      <div class="size-levels" id="sizeLevels">
        <button class="size-btn" data-mb="10"><span class="size-value">10</span>MB<small>E-mail</small></button>
        <button class="size-btn active" data-mb="20"><span class="size-value">20</span>MB<small>Padrão</small></button>
        <button class="size-btn" data-mb="25"><span class="size-value">25</span>MB<small>Gmail</small></button>
        <button class="size-btn" data-mb="30"><span class="size-value">30</span>MB<small>SEI / Gov</small></button>
      </div>
    </div>
    <div class="form-group">
      <label>Ou defina um valor personalizado</label>
      <input type="number" id="customMb" placeholder="Ex: 15" min="1" max="300" step="1">
      <div class="hint">Valor em MB — sobrescreve a seleção acima se preenchido</div>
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
      historyAdd(files[0].name, 'Dividir por tamanho', files[0].size);
      toast(`PDF dividido em partes de até ${mb} MB!`, 'success');
      closeModal();
    } catch(e) {
      toast(e.message, 'error');
      setLoading(btn, false);
      pw.classList.remove('visible');
    }
  };
}

function toolRotate() {
  openModal(`
    ${modalHeader('Girar páginas', 'Rotacione páginas específicas ou o documento inteiro',
      'bg-indigo', `<svg viewBox="0 0 24 24" fill="white"><path d="M12 6v3l4-4-4-4v3c-4.42 0-8 3.58-8 8 0 1.57.46 3.03 1.24 4.26L6.7 14.8A5.87 5.87 0 016 12c0-3.31 2.69-6 6-6zm6.76 1.74L17.3 9.2A5.87 5.87 0 0118 12c0 3.31-2.69 6-6 6v-3l-4 4 4 4v-3c4.42 0 8-3.58 8-8 0-1.57-.46-3.03-1.24-4.26z"/></svg>`)}
    ${dropZoneHTML('dz', 'fl', false, 'Máx. 300 MB')}
    <div class="form-group">
      <label>Ângulo de rotação</label>
      <div class="compress-levels">
        <button class="level-btn" data-angle="90">↻ 90°<small>Horário</small></button>
        <button class="level-btn active" data-angle="180">↕ 180°<small>Invertido</small></button>
        <button class="level-btn" data-angle="270">↺ 270°<small>Anti-horário</small></button>
      </div>
    </div>
    <div class="form-group">
      <label>Páginas a girar</label>
      <input type="text" id="rotatePages" placeholder="Deixe vazio para girar todas" value="">
      <div class="hint">Ex: 1, 3, 5-8 — ou deixe vazio para todas as páginas</div>
    </div>
    ${progressHTML('pw')}
    ${submitBtn('btnGo', 'Girar páginas')}
  `);

  let angle = 180;
  document.querySelectorAll('[data-angle]').forEach(btn => {
    btn.onclick = () => {
      document.querySelectorAll('[data-angle]').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      angle = +btn.dataset.angle;
    };
  });

  simpleAction('dz', 'fl', 'btnGo', 'pw', '/api/rotate', 'rotacionado.pdf', fd => {
    const p = document.getElementById('rotatePages').value.trim() || 'all';
    fd.append('pages', p);
    fd.append('angle', angle.toString());
  }, 'Páginas giradas com sucesso!', 'Girar páginas');
}

function toolToImages() {
  openModal(`
    ${modalHeader('PDF → Imagens', 'Converta cada página em imagem de alta qualidade',
      'bg-pink', `<svg viewBox="0 0 24 24" fill="white"><path d="M21 19V5c0-1.1-.9-2-2-2H5c-1.1 0-2 .9-2 2v14c0 1.1.9 2 2 2h14c1.1 0 2-.9 2-2zM8.5 13.5l2.5 3.01L14.5 12l4.5 6H5l3.5-4.5z"/></svg>`)}
    ${dropZoneHTML('dz', 'fl', false, 'Máx. 300 MB')}
    <div class="form-group">
      <label>Formato de imagem</label>
      <div class="compress-levels">
        <button class="level-btn active" data-fmt="jpg">JPG<small>Menor tamanho</small></button>
        <button class="level-btn" data-fmt="png">PNG<small>Sem perdas</small></button>
      </div>
    </div>
    <div class="form-group">
      <label>Resolução (DPI)</label>
      <div class="compress-levels">
        <button class="level-btn" data-dpi="72">72 DPI<small>Tela</small></button>
        <button class="level-btn active" data-dpi="150">150 DPI<small>Padrão</small></button>
        <button class="level-btn" data-dpi="300">300 DPI<small>Alta qualidade</small></button>
      </div>
    </div>
    ${progressHTML('pw')}
    ${submitBtn('btnGo', 'Converter para imagens')}
  `);

  let fmt2 = 'jpg', dpi = 150;

  document.querySelectorAll('[data-fmt]').forEach(btn => {
    btn.onclick = () => {
      document.querySelectorAll('[data-fmt]').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      fmt2 = btn.dataset.fmt;
    };
  });
  document.querySelectorAll('[data-dpi]').forEach(btn => {
    btn.onclick = () => {
      document.querySelectorAll('[data-dpi]').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      dpi = +btn.dataset.dpi;
    };
  });

  simpleAction('dz', 'fl', 'btnGo', 'pw', '/api/to-images', 'imagens.zip', fd => {
    fd.append('fmt', fmt2);
    fd.append('dpi', dpi.toString());
  }, 'Imagens geradas! ZIP baixado.', 'PDF → Imagens');
}

function toolToWord() {
  openModal(`
    ${modalHeader('PDF → Word', 'Converta para documento Word editável',
      'bg-sky', `<svg viewBox="0 0 24 24" fill="white"><path d="M14 2H6c-1.1 0-2 .9-2 2v16c0 1.1.9 2 2 2h12c1.1 0 2-.9 2-2V8l-6-6zm-1 7V3.5L18.5 9H13zM8 16h8v1H8v-1zm0-3h8v1H8v-1zm0-3h5v1H8v-1z"/></svg>`)}
    ${dropZoneHTML('dz', 'fl', false, 'Máx. 300 MB')}
    <div style="background:var(--surface2);border:1px solid var(--border2);border-radius:var(--radius-sm);padding:12px 14px;margin-bottom:16px;font-size:.78rem;color:var(--muted);line-height:1.5">
      <strong style="color:var(--text2)">Nota:</strong> A conversão preserva o layout mas pode variar conforme a complexidade do PDF. PDFs baseados em texto têm melhor resultado que PDFs escaneados.
    </div>
    ${progressHTML('pw')}
    ${submitBtn('btnGo', 'Converter para Word')}
  `);
  simpleAction('dz', 'fl', 'btnGo', 'pw', '/api/to-word', 'convertido.docx',
    () => {}, 'Documento Word gerado com sucesso!', 'PDF → Word');
}

function toolProtect() {
  openModal(`
    ${modalHeader('Adicionar senha', 'Proteja seu PDF com senha de acesso',
      'bg-emerald', `<svg viewBox="0 0 24 24" fill="white"><path d="M18 8h-1V6c0-2.76-2.24-5-5-5S7 3.24 7 6v2H6c-1.1 0-2 .9-2 2v10c0 1.1.9 2 2 2h12c1.1 0 2-.9 2-2V10c0-1.1-.9-2-2-2zm-6 9c-1.1 0-2-.9-2-2s.9-2 2-2 2 .9 2 2-.9 2-2 2zm3.1-9H8.9V6c0-1.71 1.39-3.1 3.1-3.1 1.71 0 3.1 1.39 3.1 3.1v2z"/></svg>`)}
    ${dropZoneHTML('dz', 'fl', false, 'Máx. 300 MB')}
    <div class="form-group">
      <label>Senha de abertura</label>
      <input type="password" id="passInput" placeholder="Senha para abrir o PDF" autocomplete="new-password">
    </div>
    <div class="form-group">
      <label>Senha do proprietário <span style="color:var(--muted);font-weight:400">(opcional)</span></label>
      <input type="password" id="ownerInput" placeholder="Deixe vazio para usar a mesma senha" autocomplete="new-password">
      <div class="hint">A senha do proprietário controla permissões de edição e impressão</div>
    </div>
    ${progressHTML('pw')}
    ${submitBtn('btnGo', 'Proteger PDF')}
  `);
  simpleAction('dz', 'fl', 'btnGo', 'pw', '/api/protect', 'protegido.pdf', fd => {
    const pass = document.getElementById('passInput').value;
    if (!pass) { toast('Informe uma senha', 'error'); return false; }
    fd.append('password', pass);
    fd.append('owner_password', document.getElementById('ownerInput').value);
  }, 'PDF protegido com senha!', 'Adicionar senha');
}

function toolUnlock() {
  openModal(`
    ${modalHeader('Remover senha', 'Desbloqueie um PDF protegido por senha',
      'bg-orange', `<svg viewBox="0 0 24 24" fill="white"><path d="M12 1C8.676 1 6 3.676 6 7v1H4v15h16V8h-2V7c0-3.324-2.676-6-6-6zm0 2c2.276 0 4 1.724 4 4v1H8V7c0-2.276 1.724-4 4-4zm0 9c1.1 0 2 .9 2 2s-.9 2-2 2-2-.9-2-2 .9-2 2-2z"/></svg>`)}
    ${dropZoneHTML('dz', 'fl', false, 'PDF protegido por senha')}
    <div class="form-group">
      <label>Senha atual</label>
      <input type="password" id="passInput" placeholder="Informe a senha do PDF" autocomplete="current-password">
    </div>
    ${progressHTML('pw')}
    ${submitBtn('btnGo', 'Remover senha')}
  `);
  simpleAction('dz', 'fl', 'btnGo', 'pw', '/api/unlock', 'desbloqueado.pdf', fd => {
    const pass = document.getElementById('passInput').value;
    if (!pass) { toast('Informe a senha do PDF', 'error'); return false; }
    fd.append('password', pass);
  }, 'Senha removida com sucesso!', 'Remover senha');
}

function toolWatermark() {
  openModal(`
    ${modalHeader('Marca d\'água', 'Adicione texto de marca d\'água em todas as páginas',
      'bg-violet', `<svg viewBox="0 0 24 24" fill="white"><path d="M20 6h-2.18c.07-.44.18-.88.18-1.38C18 2.06 15.94 0 13.38 0c-1.3 0-2.48.56-3.38 1.44C9.1.56 7.92 0 6.62 0 4.06 0 2 2.06 2 4.62c0 .5.11.94.18 1.38H0v2h4.73L1 22h22l-3.73-14H20V6zm-6.62-4c1.28 0 2.38 1.13 2.38 2.62S14.66 7 13.38 7H11V4.62C11 3.13 12.1 2 13.38 2zM6.62 2C7.9 2 9 3.13 9 4.62V7H6.62C5.34 7 4.24 5.87 4.24 4.38S5.34 2 6.62 2z"/></svg>`)}
    ${dropZoneHTML('dz', 'fl', false, 'Máx. 300 MB')}
    <div class="form-group">
      <label>Texto da marca d'água</label>
      <input type="text" id="wmText" placeholder="Ex: CONFIDENCIAL, RASCUNHO, CÓPIA">
    </div>
    <div class="form-group">
      <label>Cor</label>
      <div class="compress-levels">
        <button class="level-btn active" data-color="gray">⬜ Cinza<small>Discreto</small></button>
        <button class="level-btn" data-color="red">🟥 Vermelho<small>Urgente</small></button>
        <button class="level-btn" data-color="blue">🟦 Azul<small>Formal</small></button>
      </div>
    </div>
    <div class="form-group">
      <label>Opacidade: <span id="opacityVal">15%</span></label>
      <input type="range" id="opacityRange" min="5" max="60" value="15" style="width:100%">
    </div>
    <div class="form-group">
      <label>Ângulo</label>
      <div class="compress-levels">
        <button class="level-btn" data-ang="0">— Horizontal</button>
        <button class="level-btn active" data-ang="45">↗ Diagonal</button>
      </div>
    </div>
    ${progressHTML('pw')}
    ${submitBtn('btnGo', 'Aplicar marca d\'água')}
  `);

  let wmColor = 'gray', wmAngle = 45;

  document.getElementById('opacityRange').oninput = function() {
    document.getElementById('opacityVal').textContent = this.value + '%';
  };
  document.querySelectorAll('[data-color]').forEach(btn => {
    btn.onclick = () => {
      document.querySelectorAll('[data-color]').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      wmColor = btn.dataset.color;
    };
  });
  document.querySelectorAll('[data-ang]').forEach(btn => {
    btn.onclick = () => {
      document.querySelectorAll('[data-ang]').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      wmAngle = +btn.dataset.ang;
    };
  });

  simpleAction('dz', 'fl', 'btnGo', 'pw', '/api/watermark', 'marca_dagua.pdf', fd => {
    const text = document.getElementById('wmText').value.trim();
    if (!text) { toast('Informe o texto da marca d\'água', 'error'); return false; }
    const opacity = (+document.getElementById('opacityRange').value) / 100;
    fd.append('text', text);
    fd.append('opacity', opacity.toString());
    fd.append('angle', wmAngle.toString());
    fd.append('color', wmColor);
  }, "Marca d'água aplicada com sucesso!", "Marca d'água");
}

// ── ASSINATURA DIGITAL ─────────────────────────────────────────────────────
// Fluxo: 1) envia o PDF uma vez (/api/sign/prepare) → recebe doc_id
//        2) pré-visualiza páginas (/api/sign/preview) e o usuário posiciona o retângulo
//        3) escolhe o certificado .pfx + senha (/api/cert-info confere o titular)
//        4) /api/sign aplica a assinatura PAdES e devolve o PDF assinado
function toolSign() {
  const esc = s => String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const iconSign = `<svg viewBox="0 0 24 24" fill="white"><path d="M3 17.25V21h3.75L17.81 9.94l-3.75-3.75L3 17.25zM20.71 7.04a1 1 0 000-1.41l-2.34-2.34a1 1 0 00-1.41 0l-1.83 1.83 3.75 3.75 1.83-1.83zM14 21h7v-2h-7v2z"/></svg>`;

  openModal(`
    ${modalHeader('Assinar digitalmente', 'Assinatura com certificado digital (ICP-Brasil A1 ou outro .pfx/.p12) no padrão PAdES — reconhecida pelo Adobe Acrobat/Reader',
      'bg-indigo', iconSign)}
    <div class="sign-layout">
      <div class="sign-col-preview">
        <div id="signStep1">
          ${dropZoneHTML('dz', 'fl', false, 'PDF a ser assinado')}
        </div>
        <div id="signPreviewWrap" class="sign-preview-wrap" hidden>
          <div class="sign-pager">
            <button type="button" class="sign-pg-btn" id="pgPrev" title="Página anterior">‹</button>
            <span id="pgLabel">Página 1 de 1</span>
            <button type="button" class="sign-pg-btn" id="pgNext" title="Próxima página">›</button>
            <div class="sign-zoom-bar">
              <button type="button" class="sign-pg-btn" id="zmOut" title="Diminuir zoom" disabled>−</button>
              <button type="button" class="sign-pg-btn sign-zm-pct" id="zmReset" title="Voltar para 100% (ajustar à tela)">100%</button>
              <button type="button" class="sign-pg-btn" id="zmIn" title="Aumentar zoom">+</button>
              <button type="button" class="sign-pg-btn sign-pan-btn" id="zmPan" title="Modo mover página (ou segure Espaço / botão do meio do mouse)">🖐</button>
            </div>
            <button type="button" class="sign-pg-btn sign-change" id="pgChange" title="Trocar PDF">Trocar PDF</button>
          </div>
          <div class="sign-viewport" id="signViewport">
            <div class="sign-stage" id="signStage">
              <img id="signImg" alt="Pré-visualização da página" draggable="false">
              <div class="sign-box" id="signBox">
                <div class="sign-box-badge" id="signBoxBadge" hidden></div>
                <div class="sign-box-clip">
                  <div class="sign-box-preview" id="signBoxPreview"></div>
                </div>
                <div class="sign-box-handle handle-nw" data-dir="nw" title="Redimensionar"></div>
                <div class="sign-box-handle handle-ne" data-dir="ne" title="Redimensionar"></div>
                <div class="sign-box-handle handle-sw" data-dir="sw" title="Redimensionar"></div>
                <div class="sign-box-handle handle-se" data-dir="se" title="Redimensionar"></div>
              </div>
              <div class="sign-loading" id="signLoading">Carregando página...</div>
            </div>
          </div>
          <div class="hint"><span>Role o scroll do mouse sobre a página para dar <strong>zoom</strong> no carimbo da prancha; segure <strong>Espaço</strong> (ou o botão do meio / 🖐) e arraste para mover a folha. Puxe qualquer um dos 4 cantos para ajustar o tamanho exato.</span></div>
        </div>
      </div>

      <div class="sign-col-form">
        <div class="form-group">
          <label>Certificado digital</label>
          <div class="cert-tabs">
            <button class="cert-tab active" data-mode="win">🪟 Instalados no Windows</button>
            <button class="cert-tab" data-mode="pfx">📄 Arquivo .pfx</button>
          </div>
        </div>

        <div id="modeWin">
          <div class="win-cert-list" id="winCertList"><div class="cert-card cert-loading">Procurando certificados instalados...</div></div>
          <div class="hint">A chave privada não sai do Windows. Se for token/cartão A3, o Windows pedirá o PIN.</div>
        </div>

        <div id="modePfx" hidden>
          <div class="form-group">
            <div class="drop-zone drop-zone-sm" id="dzCert">
              <div class="drop-zone-icon">${svgUpload}</div>
              <p><span class="drop-link">Selecionar arquivo .pfx / .p12</span></p>
              <input type="file" accept=".pfx,.p12,application/x-pkcs12">
            </div>
            <ul class="file-list" id="flCert"></ul>
          </div>
          <div class="form-group">
            <label>Senha do certificado</label>
            <input type="password" id="certPass" placeholder="Senha do arquivo .pfx" autocomplete="off">
          </div>
          <div id="certCard"></div>
        </div>

        <div class="form-group">
          <label class="checkbox-row"><input type="checkbox" id="signVisible" checked> Assinatura visível na página</label>
        </div>
        <div class="form-group" id="signPagesGroup">
          <label>Páginas com o carimbo visual</label>
          <div class="cert-tabs" id="signScopeTabs">
            <button type="button" class="cert-tab active" data-scope="current">📄 Página atual</button>
            <button type="button" class="cert-tab" data-scope="all" id="tabAllPages">📑 Todas as páginas</button>
          </div>
          <div class="hint" id="signScopeHint">O carimbo aparecerá apenas na página exibida ao lado (a assinatura digital protege o PDF inteiro).</div>
        </div>
        <div class="form-group">
          <label>Motivo <span style="color:var(--muted);font-weight:400">(opcional)</span></label>
          <input type="text" id="signReason" list="reasonList" placeholder="Ex: Aprovo este documento">
          <datalist id="reasonList">
            <option value="Aprovo este documento">
            <option value="Sou o autor deste documento">
            <option value="Revisei este documento">
            <option value="Concordo com os termos">
            <option value="Ciente">
          </datalist>
        </div>
        <div class="form-group">
          <label>Local <span style="color:var(--muted);font-weight:400">(opcional)</span></label>
          <input type="text" id="signLocation" placeholder="Ex: São Paulo/SP">
        </div>
        <div class="form-group">
          <label class="checkbox-row"><input type="checkbox" id="signTsa"> Carimbo do tempo (TSA) — requer internet</label>
          <input type="text" id="signTsaUrl" value="http://timestamp.digicert.com" hidden style="margin-top:8px">
          <div class="hint">O carimbo do tempo prova, por uma autoridade externa, a data/hora exata da assinatura.</div>
        </div>

        ${progressHTML('pw')}
        ${submitBtn('btnGo', 'Assinar PDF')}
      </div>
    </div>
  `);
  document.getElementById('modal').classList.add('modal-wide');

  // ── Estado ──
  const st = {
    docId: null, pages: [], page: 1, fileName: 'documento.pdf',
    // retângulo em frações (0..1) da página visível, origem canto sup. esquerdo
    box: { x: 0.55, y: 0.82, w: 0.38, h: 0.1 },
    cert: null, certOk: false, allPages: false,
    zoom: 1, panMode: false, hqLoadedPage: 0,
    winSubject: '', pfxSubject: '',
  };
  const $ = id => document.getElementById(id);

  let spaceDown = false;
  const onKeyDown = e => {
    if (e.code === 'Space' && !['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement?.tagName)) {
      e.preventDefault();
      spaceDown = true;
      $('signViewport')?.classList.add('is-panning');
    }
  };
  const onKeyUp = e => {
    if (e.code === 'Space') {
      spaceDown = false;
      if (!st.panMode) $('signViewport')?.classList.remove('is-panning');
    }
  };
  window.addEventListener('keydown', onKeyDown);
  window.addEventListener('keyup', onKeyUp);

  window.__onModalClose = () => {
    window.removeEventListener('keydown', onKeyDown);
    window.removeEventListener('keyup', onKeyUp);
    window.removeEventListener('resize', applyStageSize);
    window.removeEventListener('pointermove', onPointerMove);
    window.removeEventListener('pointerup', endDrag);
    window.removeEventListener('pointercancel', endDrag);
    if (st.docId) fetch(`${API}/api/sign/${st.docId}`, { method: 'DELETE' }).catch(() => {});
  };

  function currentSignerLabel() {
    if (st.mode === 'win' && st.winSubject) return st.winSubject;
    if (st.mode === 'pfx' && st.pfxSubject) return st.pfxSubject;
    return 'NOME DO TITULAR DO CERTIFICADO';
  }

  function fitPreviewText() {
    const pv = $('signBoxPreview'), boxEl = $('signBox');
    if (!pv || !boxEl || !$('signVisible')?.checked) return;
    const lines = [
      'Assinado digitalmente por:',
      currentSignerLabel(),
      'Data: ' + new Date().toLocaleString('pt-BR'),
    ];
    const r = $('signReason')?.value.trim();
    const l = $('signLocation')?.value.trim();
    if (r) lines.push('Motivo: ' + r);
    if (l) lines.push('Local: ' + l);
    pv.textContent = lines.join('\n');
    pv.style.transform = 'scale(1)';
    const bw = boxEl.clientWidth || 1, bh = boxEl.clientHeight || 1;
    const nw = pv.offsetWidth || 1, nh = pv.offsetHeight || 1;
    const sc = Math.min(bw / nw, bh / nh) * 0.96;
    pv.style.transform = `scale(${Math.max(sc, 0.04).toFixed(4)})`;
  }

  function updateScopeUI() {
    const n = st.pages.length;
    const allTab = $('tabAllPages');
    if (allTab) allTab.textContent = n > 1 ? `📑 Todas as páginas (${n})` : '📑 Todas as páginas';
    const badge = $('signBoxBadge');
    if (badge) {
      const showBadge = st.allPages && n > 1;
      badge.hidden = !showBadge;
      if (showBadge) badge.textContent = `Todas as ${n} páginas`;
    }
    const hint = $('signScopeHint');
    if (hint) {
      hint.textContent = st.allPages
        ? 'O carimbo será aplicado nesta mesma posição em todas as páginas do PDF.'
        : 'O carimbo aparecerá apenas na página exibida ao lado (a assinatura digital protege o PDF inteiro).';
    }
    const btnLbl = document.querySelector('#btnGo .btn-label');
    if (btnLbl) {
      btnLbl.textContent = ($('signVisible').checked && st.allPages && n > 1)
        ? `Assinar todas as páginas (${n})`
        : 'Assinar PDF';
    }
    fitPreviewText();
  }

  function updateBtn() {
    const certReady = st.mode === 'win' ? !!st.winThumb : !!(st.cert && $('certPass').value);
    $('btnGo').disabled = !(st.docId && certReady);
    updateScopeUI();
  }

  // ── 1) PDF → prepare ──
  // Envio com XMLHttpRequest para mostrar progresso real (PDFs grandes demoram)
  function uploadPrepare(file, pw) {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open('POST', `${API}/api/sign/prepare`);
      xhr.upload.onprogress = e => {
        if (e.lengthComputable) setProgress(pw, Math.max(3, Math.round(e.loaded / e.total * 90)), `Enviando PDF... ${fmt(e.loaded)} de ${fmt(e.total)}`);
      };
      xhr.upload.onload = () => setProgress(pw, 95, 'Abrindo PDF...');
      xhr.onload = () => {
        let j = {};
        try { j = JSON.parse(xhr.responseText); } catch {}
        if (xhr.status >= 200 && xhr.status < 300 && j.doc_id) resolve(j);
        else if (xhr.status === 404 || xhr.status === 405) reject(new Error('O servidor em execução é uma versão antiga. Feche o PDF Flow pela bandeja e abra novamente.'));
        else reject(new Error(j.detail || `Erro ao abrir PDF (HTTP ${xhr.status})`));
      };
      xhr.onerror = () => reject(new Error('Falha na conexão com o servidor do PDF Flow'));
      const fd = new FormData(); fd.append('file', file);
      xhr.send(fd);
    });
  }

  makeDropZone('dz', { list: 'fl', single: true, onChange: async fs => {
    if (!fs.length) return;
    const f = fs[0];
    if (!/\.pdf$/i.test(f.name) && f.type !== 'application/pdf') {
      toast('Selecione um arquivo PDF', 'error'); return;
    }
    st.fileName = f.name;
    const pw = $('pw');
    setProgress(pw, 3, 'Enviando PDF...');
    try {
      const j = await uploadPrepare(f, pw);
      if (st.docId) fetch(`${API}/api/sign/${st.docId}`, { method: 'DELETE' }).catch(() => {});
      st.docId = j.doc_id; st.pages = j.pages; st.page = st.pages.length; // última página (padrão Adobe/contratos)
      pw.classList.remove('visible');
      $('signStep1').hidden = true;
      $('signPreviewWrap').hidden = false;
      loadPage();
      updateBtn();
    } catch (e) {
      pw.classList.remove('visible');
      toast(e.message, 'error');
    }
  }});

  // ── 2) Pré-visualização, Zoom/Pan e Paginação ──
  const clamp = (v, a, b) => Math.min(Math.max(v, a), b);
  const vp = $('signViewport');
  const stage = $('signStage');

  function baseStageDims() {
    const [pw, ph] = st.pages[st.page - 1] || [595, 842];
    const colW = ($('signPreviewWrap')?.clientWidth || vp.clientWidth || 560) - 18;
    const availW = Math.max(240, colW);
    const maxH = Math.max(280, Math.round(window.innerHeight * 0.64));
    const fitW = Math.min(availW, Math.round(maxH * (pw / ph)));
    const fitH = Math.round(fitW * (ph / pw));
    return [fitW, fitH];
  }

  function applyStageSize() {
    if (!st.pages.length || !$('signViewport')) return;
    const [fitW, fitH] = baseStageDims();
    // Fixa a altura do viewport exatamente na altura 100% da folha: zero espaço morto e zero deriva no zoom!
    vp.style.height = (fitH + 18) + 'px';
    stage.style.width  = Math.round(fitW * st.zoom) + 'px';
    stage.style.height = Math.round(fitH * st.zoom) + 'px';
    renderBox();
  }
  window.addEventListener('resize', applyStageSize);

  function maybeUpgradeHQ() {
    if (!st.docId || st.zoom <= 1.4 || st.hqLoadedPage === st.page) return;
    st.hqLoadedPage = st.page;
    const hqImg = new Image();
    const targetPage = st.page;
    hqImg.onload = () => {
      if (st.page === targetPage && $('signImg')) $('signImg').src = hqImg.src;
    };
    hqImg.src = `${API}/api/sign/preview/${st.docId}/${st.page}?hq=1`;
  }

  function setPanMode(on) {
    st.panMode = !!on;
    $('zmPan').classList.toggle('active', st.panMode);
    vp.classList.toggle('is-panning', st.panMode || spaceDown);
  }

  function setZoom(newZoom, clientX, clientY) {
    if (!st.pages.length) return;
    const z = clamp(Math.round(newZoom * 100) / 100, 1, 8);
    const srBefore = stage.getBoundingClientRect();
    let fx, fy;
    if (clientX !== undefined && clientY !== undefined && srBefore.width > 0 && srBefore.height > 0) {
      fx = clamp((clientX - srBefore.left) / srBefore.width, 0, 1);
      fy = clamp((clientY - srBefore.top)  / srBefore.height, 0, 1);
    } else {
      // Botões + / −: centraliza o zoom direto sobre o retângulo de assinatura!
      fx = clamp(st.box.x + st.box.w / 2, 0, 1);
      fy = clamp(st.box.y + st.box.h / 2, 0, 1);
    }

    st.zoom = z;
    applyStageSize();

    const srAfter = stage.getBoundingClientRect();
    const vrAfter = vp.getBoundingClientRect();
    const targetX = clientX !== undefined ? clientX : (vrAfter.left + vp.clientWidth  / 2);
    const targetY = clientY !== undefined ? clientY : (vrAfter.top  + vp.clientHeight / 2);
    vp.scrollLeft = Math.max(0, vp.scrollLeft + (srAfter.left + fx * srAfter.width)  - targetX);
    vp.scrollTop  = Math.max(0, vp.scrollTop  + (srAfter.top  + fy * srAfter.height) - targetY);

    $('zmReset').textContent = Math.round(z * 100) + '%';
    $('zmOut').disabled = z <= 1;
    $('zmIn').disabled = z >= 8;
    if (z <= 1 && st.panMode) setPanMode(false);
    maybeUpgradeHQ();
  }

  $('zmIn').onclick    = () => setZoom(st.zoom < 2 ? st.zoom + 0.5 : st.zoom + 1);
  $('zmOut').onclick   = () => setZoom(st.zoom <= 2 ? st.zoom - 0.5 : st.zoom - 1);
  $('zmReset').onclick = () => { setZoom(1); vp.scrollLeft = 0; vp.scrollTop = 0; };
  $('zmPan').onclick   = () => setPanMode(!st.panMode);

  vp.addEventListener('wheel', e => {
    if (!st.pages.length) return;
    e.preventDefault();
    const factor = e.deltaY < 0 ? 1.22 : (1 / 1.22);
    setZoom(st.zoom * factor, e.clientX, e.clientY);
  }, { passive: false });

  vp.addEventListener('contextmenu', e => { if (st.zoom > 1) e.preventDefault(); });

  function loadPage() {
    st.hqLoadedPage = 0;
    $('pgLabel').textContent = `Página ${st.page} de ${st.pages.length}`;
    $('pgPrev').disabled = st.page <= 1;
    $('pgNext').disabled = st.page >= st.pages.length;
    $('signLoading').style.display = 'flex';
    $('signImg').onload = () => {
      $('signLoading').style.display = 'none';
      if (st.zoom > 1.4) maybeUpgradeHQ();
    };
    $('signImg').onerror = () => { $('signLoading').textContent = 'Não foi possível exibir esta página'; };
    $('signLoading').textContent = 'Carregando página...';
    $('signImg').src = `${API}/api/sign/preview/${st.docId}/${st.page}`;
    requestAnimationFrame(() => applyStageSize());
  }
  $('pgPrev').onclick = () => { if (st.page > 1) { st.page--; loadPage(); } };
  $('pgNext').onclick = () => { if (st.page < st.pages.length) { st.page++; loadPage(); } };
  $('pgChange').onclick = () => {
    setZoom(1);
    $('signStep1').hidden = false; $('signPreviewWrap').hidden = true;
    $('dz').querySelector('input[type=file]').click();
  };

  function renderBox() {
    const b = st.box, el = $('signBox');
    const vis = $('signVisible').checked;
    el.style.left = (b.x * 100) + '%';  el.style.top = (b.y * 100) + '%';
    el.style.width = (b.w * 100) + '%'; el.style.height = (b.h * 100) + '%';
    el.style.display = vis ? '' : 'none';
    if ($('signPagesGroup')) $('signPagesGroup').hidden = !vis;
    updateScopeUI();
  }
  $('signVisible').onchange = renderBox;
  $('signReason').oninput = fitPreviewText;
  $('signLocation').oninput = fitPreviewText;

  document.querySelectorAll('#signScopeTabs .cert-tab').forEach(tab => {
    tab.onclick = () => {
      document.querySelectorAll('#signScopeTabs .cert-tab').forEach(t => t.classList.toggle('active', t === tab));
      st.allPages = tab.dataset.scope === 'all';
      updateScopeUI();
    };
  });

  // ── Arrastar / redimensionar (4 cantos) / desenhar / pan (Pointer Events) ──
  const MIN_W = 0.006, MIN_H = 0.005;
  let drag = null;
  function rel(e) {
    const r = stage.getBoundingClientRect();
    return { x: clamp((e.clientX - r.left) / r.width, 0, 1), y: clamp((e.clientY - r.top) / r.height, 0, 1) };
  }
  vp.addEventListener('pointerdown', e => {
    const wantPan = st.panMode || spaceDown || e.button === 1 || (e.button === 2 && st.zoom > 1);
    if (wantPan) {
      e.preventDefault();
      drag = { mode: 'pan', cx0: e.clientX, cy0: e.clientY, sl0: vp.scrollLeft, st0: vp.scrollTop, target: vp };
      vp.classList.add('is-grabbing');
      vp.setPointerCapture(e.pointerId);
      return;
    }
    if (e.button !== 0 || !$('signVisible').checked) return;
    if (!stage.contains(e.target)) return;
    e.preventDefault();
    const p = rel(e);
    const handle = e.target.closest('.sign-box-handle');
    if (handle) {
      drag = { mode: 'resize', dir: handle.dataset.dir || 'se', p0: p, b0: { ...st.box }, target: stage };
    } else if (e.target.closest('#signBox')) {
      drag = { mode: 'move', p0: p, b0: { ...st.box }, target: stage };
    } else {
      drag = { mode: 'draw', p0: p, b0: { ...st.box }, cx0: e.clientX, cy0: e.clientY, moved: false, target: stage };
    }
    stage.setPointerCapture(e.pointerId);
  });
  const onPointerMove = e => {
    if (!drag) return;
    if (drag.mode === 'pan') {
      vp.scrollLeft = drag.sl0 - (e.clientX - drag.cx0);
      vp.scrollTop  = drag.st0 - (e.clientY - drag.cy0);
      return;
    }
    const p = rel(e), b = st.box;
    if (drag.mode === 'move') {
      b.x = clamp(drag.b0.x + p.x - drag.p0.x, 0, 1 - b.w);
      b.y = clamp(drag.b0.y + p.y - drag.p0.y, 0, 1 - b.h);
    } else if (drag.mode === 'resize') {
      const x0 = drag.b0.x, y0 = drag.b0.y, x1 = x0 + drag.b0.w, y1 = y0 + drag.b0.h;
      const dx = p.x - drag.p0.x, dy = p.y - drag.p0.y;
      const nx0 = drag.dir.includes('w') ? clamp(x0 + dx, 0, x1 - MIN_W) : x0;
      const nx1 = drag.dir.includes('e') ? clamp(x1 + dx, x0 + MIN_W, 1) : x1;
      const ny0 = drag.dir.includes('n') ? clamp(y0 + dy, 0, y1 - MIN_H) : y0;
      const ny1 = drag.dir.includes('s') ? clamp(y1 + dy, y0 + MIN_H, 1) : y1;
      b.x = nx0; b.y = ny0; b.w = nx1 - nx0; b.h = ny1 - ny0;
    } else if (drag.mode === 'draw') {
      if (!drag.moved && Math.hypot(e.clientX - drag.cx0, e.clientY - drag.cy0) < 5) return;
      drag.moved = true;
      const x0 = Math.min(drag.p0.x, p.x), y0 = Math.min(drag.p0.y, p.y);
      b.x = clamp(x0, 0, 1 - MIN_W);
      b.y = clamp(y0, 0, 1 - MIN_H);
      b.w = clamp(Math.abs(p.x - drag.p0.x), MIN_W, 1 - b.x);
      b.h = clamp(Math.abs(p.y - drag.p0.y), MIN_H, 1 - b.y);
    }
    renderBox();
  };
  window.addEventListener('pointermove', onPointerMove);
  const endDrag = () => {
    if (!drag) return;
    if (drag.mode === 'pan') {
      vp.classList.remove('is-grabbing');
    } else if (drag.mode === 'draw' && !drag.moved) {
      // Clique simples sem arrastar: move o retângulo atual mantendo o tamanho já ajustado pelo usuário
      const w = drag.b0.w, h = drag.b0.h;
      st.box = { x: clamp(drag.p0.x - w / 2, 0, 1 - w), y: clamp(drag.p0.y - h / 2, 0, 1 - h), w, h };
      renderBox();
    }
    drag = null;
  };
  window.addEventListener('pointerup', endDrag);
  window.addEventListener('pointercancel', endDrag);

  // ── 3) Certificado ──
  // Modo "win": certificados instalados no Windows (como o Adobe)
  // Modo "pfx": arquivo .pfx/.p12 + senha
  st.mode = 'win'; st.winThumb = null;

  document.querySelectorAll('.cert-tab[data-mode]').forEach(tab => {
    tab.onclick = () => {
      document.querySelectorAll('.cert-tab[data-mode]').forEach(t => t.classList.toggle('active', t === tab));
      st.mode = tab.dataset.mode;
      $('modeWin').hidden = st.mode !== 'win';
      $('modePfx').hidden = st.mode !== 'pfx';
      updateBtn();
    };
  });

  async function loadWinCerts() {
    const box = $('winCertList');
    try {
      const r = await fetch(`${API}/api/win-certs`);
      const j = await r.json();
      if (!j.available || !j.certs.length) {
        box.innerHTML = `<div class="cert-card">Nenhum certificado com chave privada foi encontrado no Windows.
          Se usa token A3, conecte-o e clique em <a href="#" id="winReload">procurar novamente</a>, ou use a aba <strong>Arquivo .pfx</strong>.</div>`;
        $('winReload') && ($('winReload').onclick = e => { e.preventDefault(); loadWinCerts(); });
        return;
      }
      box.innerHTML = j.certs.map((c, i) => {
        const bad = c.expired || c.not_yet_valid;
        const status = c.expired ? '<span class="cert-bad">Expirado</span>'
                     : c.not_yet_valid ? '<span class="cert-bad">Ainda não válido</span>'
                     : '<span class="cert-good">Válido</span>';
        return `
        <label class="win-cert ${bad ? 'is-disabled' : ''}">
          <input type="radio" name="winCert" value="${c.thumbprint}" data-subject="${esc(c.subject)}" ${bad ? 'disabled' : ''}>
          <div class="win-cert-body">
            <strong>${esc(c.subject)}</strong>
            <span>${esc(c.issuer)}${c.icp_brasil ? ' · ICP-Brasil' : ''}</span>
            <span>Válido até ${c.valid_to} · ${status}</span>
          </div>
        </label>`;
      }).join('') + `<a href="#" class="win-reload" id="winReload">↻ Procurar novamente</a>`;
      box.querySelectorAll('input[name=winCert]').forEach(rb => {
        rb.onchange = () => { st.winThumb = rb.value; st.winSubject = rb.dataset.subject || ''; updateBtn(); };
      });
      // pré-seleciona o primeiro válido (lista já vem ordenada pelo servidor)
      const first = box.querySelector('input[name=winCert]:not(:disabled)');
      if (first) { first.checked = true; st.winThumb = first.value; st.winSubject = first.dataset.subject || ''; }
      $('winReload').onclick = e => { e.preventDefault(); loadWinCerts(); };
      updateBtn();
    } catch (e) {
      box.innerHTML = `<div class="cert-card is-bad">Não foi possível listar os certificados: ${esc(e.message)}</div>`;
    }
  }
  loadWinCerts();

  makeDropZone('dzCert', { list: 'flCert', single: true, onChange: fs => {
    st.cert = fs[0] || null; st.certOk = false; st.pfxSubject = ''; $('certCard').innerHTML = '';
    updateBtn();
    if (st.cert && $('certPass').value) checkCert();
    else if (st.cert) $('certPass').focus();
  }});
  let certTimer;
  $('certPass').oninput = () => {
    updateBtn(); st.certOk = false;
    clearTimeout(certTimer);
    certTimer = setTimeout(() => { if (st.cert && $('certPass').value) checkCert(); }, 600);
  };

  async function checkCert() {
    const card = $('certCard');
    card.innerHTML = `<div class="cert-card cert-loading">Verificando certificado...</div>`;
    try {
      const fd = new FormData();
      fd.append('certificate', st.cert);
      fd.append('cert_password', $('certPass').value);
      const r = await fetch(`${API}/api/cert-info`, { method: 'POST', body: fd });
      const j = await r.json();
      if (!r.ok) throw new Error(j.detail || 'Certificado inválido');
      st.certOk = !j.expired;
      st.pfxSubject = j.subject || '';
      fitPreviewText();
      const status = j.expired ? `<span class="cert-bad">Expirado</span>`
                   : j.not_yet_valid ? `<span class="cert-bad">Ainda não válido</span>`
                   : `<span class="cert-good">Válido</span>`;
      card.innerHTML = `
        <div class="cert-card ${j.expired ? 'is-bad' : 'is-good'}">
          <div class="cert-row"><span>Titular</span><strong>${esc(j.subject)}</strong></div>
          <div class="cert-row"><span>Emissor</span><strong>${esc(j.issuer)}</strong></div>
          <div class="cert-row"><span>Validade</span><strong>${j.valid_from} – ${j.valid_to} · ${status}</strong></div>
        </div>`;
    } catch (e) {
      card.innerHTML = `<div class="cert-card is-bad">${esc(e.message)}</div>`;
    }
  }

  $('signTsa').onchange = () => { $('signTsaUrl').hidden = !$('signTsa').checked; };

  // ── 4) Assinar ──
  $('btnGo').onclick = async () => {
    if (!st.docId) return;
    if (st.mode === 'win' && !st.winThumb) return;
    if (st.mode === 'pfx' && !st.cert) return;
    const btn = $('btnGo'), pw = $('pw');
    const fd = new FormData();
    fd.append('doc_id', st.docId);
    if (st.mode === 'win') {
      fd.append('win_thumbprint', st.winThumb);
    } else {
      fd.append('certificate', st.cert);
      fd.append('cert_password', $('certPass').value);
    }
    fd.append('visible', $('signVisible').checked ? 'true' : 'false');
    fd.append('all_pages', ($('signVisible').checked && st.allPages) ? 'true' : 'false');
    fd.append('page', st.page);
    ['x', 'y', 'w', 'h'].forEach(k => fd.append(k, st.box[k].toFixed(5)));
    fd.append('reason', $('signReason').value.trim());
    fd.append('location', $('signLocation').value.trim());
    fd.append('tsa_url', $('signTsa').checked ? $('signTsaUrl').value.trim() : '');

    const outName = st.fileName.replace(/\.pdf$/i, '') + '_assinado.pdf';
    setLoading(btn, true);
    setProgress(pw, 5, st.mode === 'win' ? 'Assinando... (se usar token, digite o PIN na janela do Windows)' : 'Assinando...');
    try {
      await xhrUpload('/api/sign', fd, pw, outName);
      historyAdd(st.fileName, 'Assinar digitalmente', 0);
      st.docId = null; // servidor já apagou o temporário
      toast('PDF assinado digitalmente com sucesso!', 'success');
      closeModal();
    } catch (e) {
      toast(e.message, 'error');
      setLoading(btn, false);
      pw.classList.remove('visible');
    }
  };
}

// ── LEGAL / DOCS MODALS ────────────────────────────────────────────────────
function docModalHeader(title, subtitle, iconClass, iconSvg) {
  return modalHeader(title, subtitle, iconClass, iconSvg);
}

function showAutor() {
  openModal(`
    ${docModalHeader('Sobre o autor', 'Arquiteto e desenvolvedor do PDF Flow',
      'bg-violet', `<svg viewBox="0 0 24 24" fill="white"><path d="M12 12c2.21 0 4-1.79 4-4s-1.79-4-4-4-4 1.79-4 4 1.79 4 4 4zm0 2c-2.67 0-8 1.34-8 4v2h16v-2c0-2.66-5.33-4-8-4z"/></svg>`)}
    <div class="doc-card">
      <div class="doc-author-name">Arquiteto J.M.C.L</div>
      <p class="doc-author-role">Arquiteto de Software · Desenvolvedor Full-Stack</p>
    </div>
    <div class="doc-section">
      <h3>Sobre o projeto</h3>
      <p>O <strong>PDF Flow</strong> nasceu da necessidade de uma alternativa <strong>profissional, segura e 100% local</strong> aos serviços online de edição de PDF. Em ambientes corporativos, jurídicos e governamentais, enviar documentos sensíveis para servidores de terceiros é inaceitável — tanto por questões de sigilo quanto pela conformidade com a LGPD.</p>
      <p>Esta aplicação foi projetada com três princípios:</p>
      <ul>
        <li><strong>Privacidade absoluta</strong> — nenhum byte sai da sua máquina</li>
        <li><strong>Performance industrial</strong> — arquivos de até 300 MB sem travar</li>
        <li><strong>Profissionalismo na experiência</strong> — interface moderna e ferramentas completas</li>
      </ul>
    </div>
    <div class="doc-section">
      <h3>Filosofia técnica</h3>
      <p>Stack baseada em FastAPI (Python) com bibliotecas maduras (PyMuPDF, pikepdf, Pillow, Tesseract) e frontend em HTML/CSS/JS puros — sem dependências de framework, garantindo longevidade do código e zero supply-chain risk.</p>
    </div>
    <div class="doc-section doc-contact">
      <h3>Contato</h3>
      <p>Sugestões, parcerias e licenciamento corporativo: entre em contato pelo canal acordado com o seu fornecedor da licença.</p>
    </div>
  `);
}

function showFAQ() {
  openModal(`
    ${docModalHeader('Perguntas frequentes', 'Tudo o que você precisa saber sobre o PDF Flow',
      'bg-blue', `<svg viewBox="0 0 24 24" fill="white"><path d="M11.07 12.85c.77-1.39 2.25-2.21 3.11-3.44.91-1.29.4-3.7-2.18-3.7-1.69 0-2.52 1.28-2.87 2.34L6.54 6.96C7.25 4.83 9.18 3 11.99 3c2.35 0 3.96 1.07 4.78 2.41.7 1.15 1.11 3.3.03 4.9-1.2 1.77-2.35 2.31-2.97 3.45-.25.46-.35.76-.35 2.24h-2.89c-.01-.78-.13-2.05.48-3.15zM14 20c0 1.1-.9 2-2 2s-2-.9-2-2 .9-2 2-2 2 .9 2 2z"/></svg>`)}

    <div class="doc-faq">

      <details class="doc-q" open>
        <summary>Os arquivos são enviados para a nuvem?</summary>
        <div class="doc-q-body">
          <p><strong>Não.</strong> O PDF Flow processa todos os arquivos localmente, no seu próprio computador. O servidor é executado em <code>localhost:8000</code> — um endereço acessível apenas pela sua máquina. Nenhum byte trafega pela internet.</p>
        </div>
      </details>

      <details class="doc-q">
        <summary>Funciona sem internet?</summary>
        <div class="doc-q-body">
          <p>Sim. Após instalado, o PDF Flow funciona <strong>completamente offline</strong>. Você pode até desligar o Wi-Fi durante o uso.</p>
        </div>
      </details>

      <details class="doc-q">
        <summary>Posso usar para documentos confidenciais (jurídicos, médicos, financeiros)?</summary>
        <div class="doc-q-body">
          <p>Sim, e é exatamente para esse cenário que o PDF Flow foi desenhado. Como o processamento é 100% local, seus documentos sigilosos <strong>nunca saem do seu controle</strong>. Recomendado para escritórios de advocacia, contabilidade, RH, saúde e órgãos públicos.</p>
        </div>
      </details>

      <details class="doc-q">
        <summary>Os arquivos ficam armazenados em algum lugar depois do processamento?</summary>
        <div class="doc-q-body">
          <p>Os arquivos enviados são salvos em uma pasta <strong>temporária do sistema</strong> apenas durante o processamento e <strong>removidos automaticamente</strong> ao final via background tasks. Os arquivos baixados ficam onde você escolher salvá-los.</p>
        </div>
      </details>

      <details class="doc-q">
        <summary>O programa coleta dados pessoais ou estatísticas de uso?</summary>
        <div class="doc-q-body">
          <p><strong>Não.</strong> Zero telemetria, zero analytics, zero cookies de terceiros. O histórico recente é armazenado apenas no seu navegador (localStorage) e pode ser limpo a qualquer momento.</p>
        </div>
      </details>

      <details class="doc-q">
        <summary>Posso usar comercialmente?</summary>
        <div class="doc-q-body">
          <p>Sim, mediante licença válida. Para uso corporativo em múltiplas estações ou redistribuição interna, consulte os termos comerciais com o fornecedor da licença.</p>
        </div>
      </details>

      <details class="doc-q">
        <summary>O OCR funciona em quais idiomas?</summary>
        <div class="doc-q-body">
          <p>Português, Inglês, Espanhol e a combinação Português+Inglês. O motor utilizado é o Tesseract (open-source, do Google), que precisa estar instalado separadamente — basta executar <code>choco install tesseract</code> ou baixar do site oficial.</p>
        </div>
      </details>

      <details class="doc-q">
        <summary>Como remover senha de um PDF se eu não souber a senha?</summary>
        <div class="doc-q-body">
          <p><strong>Não é possível, e isso é proposital.</strong> O PDF Flow só remove senhas quando você fornece a senha correta — caso contrário, seria uma ferramenta de quebra de criptografia, o que viola direitos autorais e pode configurar crime de invasão (Art. 154-A do Código Penal).</p>
        </div>
      </details>

      <details class="doc-q">
        <summary>Por que a divisão por tamanho não fica exata no MB escolhido?</summary>
        <div class="doc-q-body">
          <p>Porque cada arquivo gerado tem uma estrutura PDF mínima (cabeçalhos, fontes, metadados). O algoritmo garante que <strong>nenhum arquivo ultrapasse</strong> o limite, mas pode ficar abaixo dependendo das páginas do grupo.</p>
        </div>
      </details>

      <details class="doc-q">
        <summary>Como obter suporte técnico?</summary>
        <div class="doc-q-body">
          <p>Entre em contato pelo canal acordado com seu fornecedor da licença. Inclua sempre: versão do PDF Flow, versão do Windows, descrição do problema e (se aplicável) um PDF de exemplo que reproduza o erro.</p>
        </div>
      </details>

    </div>
  `);
}

function showLGPD() {
  openModal(`
    ${docModalHeader('Política de privacidade & LGPD', 'Lei nº 13.709/2018 — Lei Geral de Proteção de Dados',
      'bg-green', `<svg viewBox="0 0 24 24" fill="white"><path d="M12 1L3 5v6c0 5.55 3.84 10.74 9 12 5.16-1.26 9-6.45 9-12V5l-9-4zm-2 16l-4-4 1.41-1.41L10 14.17l6.59-6.59L18 9l-8 8z"/></svg>`)}

    <div class="doc-highlight doc-highlight-green">
      <strong>Resumo executivo:</strong> O PDF Flow é uma aplicação de processamento <strong>100% local</strong>. Não coletamos, transmitimos, armazenamos ou processamos dados pessoais em servidores externos. Em conformidade plena com a Lei Geral de Proteção de Dados (Lei nº 13.709/2018).
    </div>

    <div class="doc-section">
      <h3>1. Natureza do tratamento</h3>
      <p>O PDF Flow é um software <strong>desktop/local</strong>. Todo o processamento de arquivos PDF ocorre exclusivamente na máquina do usuário, através de um servidor local (<code>http://localhost:8000</code>) que não é acessível pela internet pública.</p>
    </div>

    <div class="doc-section">
      <h3>2. Dados que NÃO são coletados</h3>
      <ul>
        <li>Conteúdo dos arquivos PDF processados</li>
        <li>Nomes, e-mails, CPF, telefone ou qualquer identificador pessoal</li>
        <li>Endereço IP, geolocalização, fingerprint do dispositivo</li>
        <li>Estatísticas de uso, telemetria ou analytics</li>
        <li>Cookies de rastreamento ou tecnologias similares</li>
      </ul>
    </div>

    <div class="doc-section">
      <h3>3. Dados temporários</h3>
      <p>Durante o processamento, os arquivos são gravados em uma pasta temporária do sistema operacional (<code>%TEMP%/pdfflow/</code>). Esses arquivos são <strong>automaticamente removidos</strong> ao final de cada operação via tarefas de limpeza em background. Em caso de falha do programa, basta limpar a pasta temporária do Windows.</p>
    </div>

    <div class="doc-section">
      <h3>4. Dados armazenados localmente</h3>
      <p>O navegador armazena <strong>apenas localmente</strong> (no seu próprio computador, via <em>localStorage</em>):</p>
      <ul>
        <li><strong>Histórico de arquivos recentes</strong> — apenas o nome dos arquivos processados (sem o conteúdo)</li>
        <li><strong>Preferência de tema</strong> — claro ou escuro</li>
      </ul>
      <p>Esses dados podem ser apagados a qualquer momento pelo botão <em>"Limpar"</em> no painel de histórico ou nas configurações do navegador.</p>
    </div>

    <div class="doc-section">
      <h3>5. Direitos do titular (Art. 18 da LGPD)</h3>
      <p>Como o PDF Flow não realiza tratamento de dados pessoais, os direitos previstos no Art. 18 da LGPD <strong>já estão garantidos por design</strong>:</p>
      <ul>
        <li><strong>Confirmação e acesso:</strong> não há dados em servidor para confirmar ou acessar</li>
        <li><strong>Correção:</strong> os arquivos são editados pelo próprio usuário</li>
        <li><strong>Anonimização ou eliminação:</strong> dados temporários já são eliminados após o processamento</li>
        <li><strong>Portabilidade:</strong> não aplicável (não há dados retidos)</li>
        <li><strong>Revogação de consentimento:</strong> não aplicável (não há consentimento solicitado)</li>
      </ul>
    </div>

    <div class="doc-section">
      <h3>6. Segurança da informação</h3>
      <ul>
        <li><strong>Criptografia AES-256</strong> nas funções de proteção por senha (via pikepdf)</li>
        <li><strong>Servidor isolado</strong> em <code>localhost</code> — não exposto à rede</li>
        <li><strong>Bibliotecas auditáveis</strong> de código aberto (PyMuPDF, pikepdf, Pillow)</li>
      </ul>
    </div>

    <div class="doc-section">
      <h3>7. Encarregado de dados (DPO)</h3>
      <p>Como o software não realiza tratamento de dados pessoais, não há obrigatoriedade legal de DPO. Para questões sobre privacidade, contate o fornecedor da licença.</p>
    </div>

    <div class="doc-section">
      <h3>8. Atualizações desta política</h3>
      <p>Esta política pode ser atualizada conforme novas funcionalidades sejam adicionadas. A versão vigente estará sempre disponível no rodapé da aplicação.</p>
      <p class="doc-footnote">Última atualização: maio de 2026 — versão 1.1.0</p>
    </div>
  `);
}

function showTermos() {
  openModal(`
    ${docModalHeader('Termos de uso', 'Condições para utilização do PDF Flow',
      'bg-amber', `<svg viewBox="0 0 24 24" fill="white"><path d="M14 2H6c-1.1 0-1.99.9-1.99 2L4 20c0 1.1.89 2 1.99 2H18c1.1 0 2-.9 2-2V8l-6-6zM7 18v-2h7v2H7zm0-4v-2h10v2H7zm6-7V3.5L18.5 9H13z"/></svg>`)}

    <div class="doc-highlight doc-highlight-amber">
      Ao utilizar o PDF Flow você declara ter lido, compreendido e concordado com estes termos. Caso discorde de qualquer cláusula, não utilize o software.
    </div>

    <div class="doc-section">
      <h3>1. Licença de uso</h3>
      <p>O PDF Flow é fornecido sob licença <strong>proprietária</strong>. A aquisição da licença concede ao usuário o direito de uso pessoal ou corporativo, <strong>não-transferível</strong> e <strong>não-exclusivo</strong>, conforme os termos comerciais acordados.</p>
      <p>É <strong>vedado</strong>: revender, distribuir, modificar, descompilar ou fazer engenharia reversa do software sem autorização expressa por escrito do autor.</p>
    </div>

    <div class="doc-section">
      <h3>2. Uso responsável</h3>
      <p>O usuário é o único responsável pelos arquivos processados e pelas operações realizadas. É <strong>vedado</strong> utilizar o software para:</p>
      <ul>
        <li>Quebrar criptografia de PDFs sem a senha legítima</li>
        <li>Processar conteúdo ilícito (Art. 241 do ECA, Lei nº 12.737/2012)</li>
        <li>Violar direitos autorais de terceiros (Lei nº 9.610/98)</li>
        <li>Falsificar documentos (Art. 297-299 do Código Penal)</li>
      </ul>
    </div>

    <div class="doc-section">
      <h3>3. Garantias e responsabilidades</h3>
      <p>O software é fornecido <strong>"NO ESTADO EM QUE SE ENCONTRA"</strong> (<em>"as is"</em>), sem garantias expressas ou implícitas de adequação a fins específicos, ininterruptibilidade ou ausência total de erros.</p>
      <p>O autor <strong>não se responsabiliza</strong> por:</p>
      <ul>
        <li>Perda, corrupção ou danos a arquivos durante o processamento</li>
        <li>Lucros cessantes, dados perdidos ou prejuízos indiretos</li>
        <li>Incompatibilidades com versões de Windows/Python não suportadas</li>
        <li>Falhas decorrentes de uso indevido ou hardware inadequado</li>
      </ul>
      <p><strong>Recomendação imprescindível:</strong> mantenha sempre <strong>backup dos arquivos originais</strong> antes de qualquer operação.</p>
    </div>

    <div class="doc-section">
      <h3>4. Propriedade intelectual</h3>
      <p>Todos os direitos sobre o código-fonte, identidade visual, marca <em>"PDF Flow"</em> e materiais associados pertencem ao <strong>Arquiteto J.M.C.L</strong>. Bibliotecas de terceiros utilizadas mantêm suas respectivas licenças (PyMuPDF/AGPL, pikepdf/MPL, Pillow/HPND, FastAPI/MIT, Tesseract/Apache 2.0).</p>
    </div>

    <div class="doc-section">
      <h3>5. Limitação de uso comercial</h3>
      <p>O uso em ambiente corporativo, em servidores compartilhados ou para prestação de serviços a terceiros requer <strong>licença comercial específica</strong>. Consulte o fornecedor para condições.</p>
    </div>

    <div class="doc-section">
      <h3>6. Foro e legislação aplicável</h3>
      <p>Estes termos são regidos pelas leis da <strong>República Federativa do Brasil</strong>. Eventuais litígios serão dirimidos no foro da comarca do estabelecimento do autor, com renúncia a qualquer outro, por mais privilegiado que seja.</p>
    </div>

    <div class="doc-section">
      <h3>7. Vigência e rescisão</h3>
      <p>Estes termos vigoram pelo prazo da licença adquirida. O descumprimento de qualquer cláusula resulta em rescisão automática, com obrigação de remoção do software de todas as estações onde estiver instalado.</p>
      <p class="doc-footnote">Versão dos termos: 1.1.0 — vigente desde maio de 2026</p>
    </div>
  `);
}

const DOCS = { autor: showAutor, faq: showFAQ, lgpd: showLGPD, termos: showTermos };

document.querySelectorAll('[data-doc]').forEach(el => {
  el.addEventListener('click', e => {
    e.preventDefault();
    const fn = DOCS[el.dataset.doc];
    if (fn) fn();
  });
});

// Footer year
const yearEl = document.getElementById('footerYear');
if (yearEl) yearEl.textContent = new Date().getFullYear();

// ── ROUTER ─────────────────────────────────────────────────────────────────
const TOOLS = {
  merge: toolMerge, split: toolSplit, splitsize: toolSplitSize,
  remove: toolRemove, extract: toolExtract, organize: toolOrganize,
  compress: toolCompress, repair: toolRepair, ocr: toolOcr,
  rotate: toolRotate, toimages: toolToImages, toword: toolToWord,
  protect: toolProtect, unlock: toolUnlock, watermark: toolWatermark,
  sign: toolSign,
};

document.querySelectorAll('.tool-card').forEach(card => {
  card.onclick = () => { const fn = TOOLS[card.dataset.tool]; if (fn) fn(); };
});

document.getElementById('modalClose').onclick = closeModal;
let _overlayDown = false;
document.getElementById('modalOverlay').addEventListener('pointerdown', e => {
  _overlayDown = (e.target === document.getElementById('modalOverlay'));
});
document.getElementById('modalOverlay').onclick = e => {
  if (_overlayDown && e.target === document.getElementById('modalOverlay')) closeModal();
  _overlayDown = false;
};
document.addEventListener('keydown', e => { if (e.key === 'Escape') { closeModal(); closeHistory(); } });

// ── SERVER STATUS ──────────────────────────────────────────────────────────
(async () => {
  try {
    const ctrl = new AbortController();
    setTimeout(() => ctrl.abort(), 3000);
    const r = await fetch(API + '/health', { signal: ctrl.signal });
    if (!r.ok) throw new Error();
  } catch {
    const dot = document.querySelector('.badge-dot');
    if (dot) { dot.style.background = '#ef4444'; dot.style.boxShadow = '0 0 6px #ef4444'; }
    const badge = document.querySelector('.header-badge');
    if (badge) badge.innerHTML = `<span class="badge-dot" style="background:#ef4444;box-shadow:0 0 6px #ef4444"></span> Servidor offline`;
    setTimeout(() => toast('Execute start.bat para iniciar o servidor', 'error'), 800);
  }
})();
