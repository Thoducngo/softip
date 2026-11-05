/* Task feedback for the existing document APIs. Backend requests remain synchronous. */
(() => {
  const messages = document.querySelector('.focus-editor .focus-messages');
  if (!messages || !document.body.matches('.softip-module.glass-desk')) return;

  const operations = {
    '/api/parse': 'parse',
    '/api/focus-preview': 'preview',
    '/api/generate': 'export',
    '/api/open-folder': 'folder',
  };
  const working = {
    parse: 'Đang trích xuất dữ liệu từ PDF…',
    preview: 'Đang chuẩn bị bản xem PDF…',
    export: 'Đang tạo và lưu tệp Word…',
    folder: 'Đang mở thư mục…',
  };
  const feedback = document.createElement('div');
  feedback.className = 'softip-task-feedback';
  feedback.dataset.taskState = 'idle';
  feedback.innerHTML = '<div class="task-live" role="status" aria-atomic="true"></div>' +
    '<div class="task-live task-alert" role="alert" aria-atomic="true"></div>' +
    '<div class="task-notice" hidden><span class="task-indicator" aria-hidden="true"></span>' +
    '<div><span class="task-text" aria-hidden="true"></span><small class="task-code" hidden></small></div>' +
    '<button type="button" class="task-dismiss" aria-label="Đóng thông báo" title="Đóng thông báo">×</button></div>';
  messages.before(feedback);
  const notice = feedback.querySelector('.task-notice');
  const text = feedback.querySelector('.task-text');
  const code = feedback.querySelector('.task-code');
  const dismiss = feedback.querySelector('.task-dismiss');
  const polite = feedback.querySelector('.task-live');
  const alert = feedback.querySelector('.task-alert');
  const active = new Map();
  const tasks = {};
  const legacyErrors = new WeakMap();
  const moduleKey = new URLSearchParams(location.search).get('softip_kind') || 'standalone';
  const holdKey = 'softip:export-unconfirmed:' + moduleKey;
  let documentVersion = 0, displayed = null, hideTimer, lastError, resultInfo, resultObserver;
  let exportUnconfirmed = false;
  try { exportUnconfirmed = sessionStorage.getItem(holdKey) !== null; } catch (_) {}

  function show(task, state, message, severity, id) {
    if (active.has('export') && task !== 'export' && severity !== 'error') return;
    if (displayed?.severity === 'error' && severity !== 'error' &&
        displayed.task !== task && (state !== 'running' || task === 'preview')) return;
    if (displayed?.message === message && displayed.state === state) return;
    clearTimeout(hideTimer);
    displayed = {task, state, message, severity};
    feedback.dataset.taskState = state;
    notice.dataset.severity = severity;
    notice.hidden = false;
    text.textContent = message;
    code.textContent = id ? 'Mã xử lý ' + id : '';
    code.hidden = !id;
    dismiss.hidden = state === 'running' || state === 'validating';
    const live = severity === 'error' ? alert : polite;
    (live === alert ? polite : alert).textContent = '';
    live.textContent = id ? message + ' Mã xử lý ' + id : message;
    if (!dismiss.hidden && severity !== 'error' && severity !== 'warning') {
      hideTimer = setTimeout(() => {
        if (!notice.matches(':focus-within')) {
          notice.hidden = true;
          displayed = null;
        }
      }, 6000);
    }
  }
  dismiss.onclick = () => {
    const task = displayed?.task;
    notice.hidden = true;
    displayed = null;
    polite.textContent = alert.textContent = '';
    const trigger = task === 'export' ? '#generate' : task === 'folder' ?
      '.task-output button, #openFolder' : '.focus-viewer .focus-pdf-canvas';
    document.querySelector(trigger)?.focus();
  };

  function start(kind) {
    const id = (crypto.randomUUID?.() || Math.random().toString(36).slice(2)).slice(0, 8);
    const task = {kind, id, documentVersion, state:'validating'};
    tasks[kind] = task;
    return task;
  }
  const current = task => tasks[task.kind] === task && task.documentVersion === documentVersion;
  function diagnostic(task, category, status) {
    const record = {task:task.id, operation:task.kind, category, status:status || null, at:new Date().toISOString()};
    console.warn('SoftIP task:', record);
    try {
      const entries = JSON.parse(sessionStorage.getItem('softip:task-diagnostics') || '[]');
      sessionStorage.setItem('softip:task-diagnostics', JSON.stringify([...entries.slice(-24),record]));
    } catch (_) {}
  }
  function explain(kind, raw, status) {
    const sourcePath = kind === 'parse' && /Errno\s*2\b/i.test(raw) ?
      raw.match(/['"]([A-Za-z]:[\\/][^'"]+\.pdf)['"]/i)?.[1] : null;
    if (sourcePath?.replaceAll('\\\\','\\').length >= 260)
      return ['source_path_length','Không mở được đường dẫn tạm của PDF. Anh rút ngắn tên tệp rồi chọn lại.'];
    if (/WinError\s*206\b|file name too long|path too long/i.test(raw))
      return ['path_length','Đường dẫn quá dài. Anh rút ngắn tên tệp hoặc chọn thư mục gần ổ đĩa hơn.'];
    if (/hỏng hoặc.{0,35}mật khẩu/i.test(raw))
      return ['pdf', 'Không mở được PDF. Anh kiểm tra tệp có bị hỏng hoặc được bảo vệ bằng mật khẩu.'];
    if (/password|mật khẩu|encrypt|security handler/i.test(raw))
      return ['password', 'PDF được bảo vệ bằng mật khẩu. Anh chọn bản PDF đã mở khóa.'];
    if (/winerror\s*32|0x80070020|sharing violation|đang (mở|bị khóa)|in use|file.{0,24}locked/i.test(raw))
      return ['locked', 'Tệp Word có thể đang mở hoặc bị khóa. Anh đóng tệp trong Word rồi kiểm tra thư mục trước khi xuất lại.'];
    if (/permission|access.denied|từ chối truy cập|không có quyền|winerror\s*5\b|0x80070005/i.test(raw))
      return ['permission', kind === 'export' ?
        'Không ghi được tệp Word. Anh đóng tệp nếu đang mở và kiểm tra quyền ghi của thư mục.' :
        'Không có quyền truy cập thư mục. Anh kiểm tra quyền ghi hoặc chọn thư mục khác.'];
    if (status === 409 && kind === 'export')
      return ['exists', 'Đã có tệp cùng tên. Anh kiểm tra tệp hiện có trước khi xác nhận ghi đè.'];
    if (['folder','export'].includes(kind) &&
        /not a directory|directory name is invalid|winerror\s*(267|3|183)\b|cannot find the path|không tìm thấy đường dẫn/i.test(raw))
      return ['folder_path', 'Đường dẫn thư mục chưa dùng được. Anh chọn một thư mục kết quả hợp lệ.'];
    if (kind === 'export' && /hình minh họa|ảnh minh họa/i.test(raw))
      return ['figure', 'Chưa lấy được hình minh họa từ PDF. Anh chọn ảnh PNG/JPG tại mục Ảnh minh họa tiếng Anh rồi xuất lại.'];
    if (kind === 'export' && /thiếu|bắt buộc|cần nhập|chưa nhập|chưa điền|required|missing/i.test(raw))
      return ['required', 'Còn thiếu dữ liệu bắt buộc. Anh kiểm tra các trường trong hồ sơ rồi xuất lại.'];
    if (kind === 'parse' || kind === 'preview') {
      if (/không hợp lệ|invalid|format|corrupt|không đúng|file pdf|tệp pdf|^pdf\b/i.test(raw))
        return ['pdf', 'Không đọc được tệp PDF này. Anh kiểm tra tệp có mở được và đúng loại hồ sơ.'];
      return ['read', 'Không trích xuất được dữ liệu PDF. Anh kiểm tra chất lượng bản scan và chọn lại tệp nếu cần.'];
    }
    if (kind === 'folder')
      return ['folder', 'Không mở được thư mục. Anh kiểm tra thư mục có tồn tại và có quyền truy cập.'];
    return ['export', 'Chưa xuất được Word. Dữ liệu nhập được giữ lại. Anh kiểm tra thư mục và các trường bắt buộc.'];
  }
  function fail(task, category, message, status) {
    if (!current(task)) return;
    task.state = 'error';
    if (task.kind === 'preview' && tasks.parse?.state === 'error') return;
    if (task.kind === 'parse' || task.kind === 'preview') {
      const badge = document.querySelector('.glass-pdf-badge');
      if (badge) {
        badge.textContent = task.kind === 'parse' ? 'Không đọc được PDF' : 'Chưa có bản xem PDF';
        badge.classList.remove('loaded');
      }
    }
    diagnostic(task, category, status);
    lastError = {message, until:Date.now()+1000};
    show(task.kind, 'error', message, 'error', task.id);
  }
  const uncertain = 'Mất phản hồi khi xuất Word. Anh kiểm tra thư mục kết quả trước khi mở lại SoftIP và thử xuất.';
  function holdExport() {
    exportUnconfirmed = true;
    document.getElementById('generate')?.setAttribute('aria-disabled','true');
    try { sessionStorage.setItem(holdKey, '1'); } catch (_) {}
  }
  function noteExport(state) {
    try {
      if (state) sessionStorage.setItem(holdKey,state);
      else sessionStorage.removeItem(holdKey);
    } catch (_) {}
  }
  function canReplaceSource() {
    if (!active.has('export')) return true;
    show('export', 'running', 'Đang tạo và lưu Word. Anh chờ xong trước khi đổi PDF.', 'information');
    return false;
  }
  window.softipCanReplaceSource = canReplaceSource;
  function newSource() {
    documentVersion++;
    active.delete('parse');
    active.delete('preview');
    resultObserver?.disconnect();
    resultInfo?.remove();
    const task = start('parse');
    show(task.kind, 'validating', 'Đang kiểm tra tệp PDF…', 'information');
  }
  function beginExport(event) {
    if (active.has('export') || active.has('parse') || exportUnconfirmed) {
      event.preventDefault();
      event.stopImmediatePropagation();
      if (exportUnconfirmed) show('export','error',uncertain,'error',tasks.export?.id);
      return;
    }
    const task = start('export');
    show(task.kind,'validating','Đang kiểm tra dữ liệu hồ sơ…','information');
    queueMicrotask(() => {
      if (current(task) && task.state === 'validating') {
        task.state = 'idle';
        if (displayed?.task === task.kind && displayed.state === 'validating') {
          notice.hidden = true;
          feedback.dataset.taskState = 'idle';
        }
      }
    });
  }
  window.addEventListener('click', event => {
    if (!(event.target instanceof Element)) return;
    if (event.target.closest('#generate')) beginExport(event);
    if (event.target.closest('.focus-pick-button,.glass-clear-file,#reset') && !canReplaceSource()) {
      event.preventDefault();
      event.stopImmediatePropagation();
    }
  }, true);
  window.addEventListener('keydown', event => {
    if (event.ctrlKey && event.key === 'Enter' && document.getElementById('prepared_by')) {
      if (event.repeat) {event.preventDefault();event.stopImmediatePropagation();return}
      beginExport(event);
    }
  }, true);
  function sourceEvent(event) {
    const file = event.type === 'drop' ? event.dataTransfer?.files[0] : event.target.files?.[0];
    if (!file) return;
    if (!canReplaceSource()) {event.preventDefault();event.stopImmediatePropagation();return}
    newSource();
  }
  window.addEventListener('change', event => {
    if (['pdfInput','pdfFile'].includes(event.target.id)) sourceEvent(event);
  }, true);
  window.addEventListener('drop', event => {
    if (event.target instanceof Element && event.target.closest('#drop')) sourceEvent(event);
  }, true);

  function attachResult(task, payload) {
    const files = payload.files;
    const paths = files.map(file => typeof file.path === 'string' ?
      file.path.slice(0,Math.max(file.path.lastIndexOf('/'),file.path.lastIndexOf('\\'))+1) : '');
    const directory = payload.output_dir || (paths[0] && paths.every(path => path === paths[0]) ? paths[0] : '');
    const results = document.getElementById('results');
    if (!results) return;
    const render = () => {
      if (!current(task)) { resultObserver.disconnect(); return; }
      const links = [...results.querySelectorAll('a[href]')].filter(link => !task.previousLinks.has(link));
      if (!links.length) return;
      resultObserver.disconnect();
      resultInfo?.remove();
      resultInfo = document.createElement('div');
      resultInfo.className = 'task-output';
      for (const link of links) {
        const address = new URL(link.href);
        if (address.origin === location.origin && ['/api/download','/download'].includes(address.pathname)) {
          link.title = 'Tải tệp Word để mở trong Microsoft Word';
          if (link.textContent === 'Tải file') link.textContent = 'Tải Word để mở';
        }
      }
      if (!directory || typeof directory !== 'string') return;
      if (![...results.querySelectorAll('p')].some(p => p.textContent.includes(directory))) {
        const pathLabel = document.createElement('p');
        pathLabel.textContent = 'Thư mục kết quả: ' + directory;
        resultInfo.append(pathLabel);
      }
      const hasFolder = document.body.matches('.design-focus,.design-filing-module,.invitation-module') ||
        document.querySelector('.focus-folder-slot button:not(:disabled)');
      if (hasFolder) {
        if (resultInfo.childElementCount) results.append(resultInfo);
        return;
      }
      const button = document.createElement('button');
      button.type = 'button';
      button.textContent = 'Mở thư mục kết quả';
      button.onclick = async () => {
        if (active.has('folder')) return;
        button.disabled = true;
        try {
          await fetch('/api/open-folder', {method:'POST',headers:{'Content-Type':'application/json'},
            body:JSON.stringify({output_dir:directory})});
        } catch (_) { /* The shared request already reports the failure. */ }
        finally { button.disabled = false; }
      };
      resultInfo.append(button);
      results.append(resultInfo);
    };
    resultObserver = new MutationObserver(render);
    resultObserver.observe(results,{childList:true,subtree:true});
    render();
  }

  const originalFetch = window.fetch.bind(window);
  window.fetch = async function (resource, options) {
    const response = () => originalFetch(resource, options);
    if (typeof resource !== 'string' || options?.method?.toUpperCase() !== 'POST') return response();
    const url = new URL(resource, location.href);
    const kind = url.origin === location.origin ? operations[url.pathname] : null;
    if (!kind) return response();
    if (kind === 'export' && exportUnconfirmed) throw Error(uncertain);
    if (active.has(kind)) throw Error('Tác vụ này đang xử lý. Anh chờ kết quả.');
    const pending = tasks[kind];
    const task = pending?.state === 'validating' && current(pending) ? pending : start(kind);
    task.state = 'running';
    active.set(kind, task);
    if (kind === 'export') {
      noteExport('pending');
      resultObserver?.disconnect();
      resultInfo?.remove();
      task.previousLinks = new Set(document.querySelectorAll('#results a[href]'));
      document.getElementById('generate')?.setAttribute('aria-busy','true');
    }
    if (kind !== 'preview' || !active.has('parse')) show(kind,'running',working[kind],'information');
    const slowTimer = setTimeout(() => {
      if (current(task) && displayed?.task === kind && displayed.state === 'running')
        show(kind,'running',working[kind]+' Tác vụ vẫn đang chờ phản hồi.','information');
    }, 12000);
    try {
      let result, payload;
      try {
        result = await response();
        payload = await result.clone().json();
      } catch (_) {
        const message = kind === 'export' ? uncertain :
          'Không nhận được phản hồi từ SoftIP. Anh kiểm tra app còn mở rồi thực hiện lại.';
        if (kind === 'export') holdExport();
        fail(task, result ? 'invalid_response' : 'connection', message, result?.status);
        throw Error(message);
      }
      if (!result.ok || !payload || typeof payload !== 'object' ||
          (kind === 'export' && (!Array.isArray(payload.files) || !payload.files.length ||
            !payload.files.every(file => typeof file?.name === 'string' && file.name)))) {
        if (result.ok && kind === 'export') {
          holdExport();
          fail(task,'unconfirmed',uncertain,result.status);
          throw Error(uncertain);
        }
        if (kind === 'export') noteExport(null);
        const [category,message] = kind === 'preview' && tasks.parse?.state === 'error' ?
          ['preview','Không hiển thị được bản xem PDF.'] :
          explain(kind, String(payload?.error || ''), result.status);
        if (category === 'exists' && current(task)) {
          task.state = 'error';
          diagnostic(task,category,result.status);
          show(kind,'error',message,'warning');
        } else fail(task,category,message,result.status);
        if (result.ok) throw Error(message);
        const headers = new Headers(result.headers);
        headers.delete('Content-Length');
        return new Response(JSON.stringify({...payload,error:message}),{status:result.status,headers});
      }
      if (kind === 'export') noteExport(null);
      if (!current(task)) return result;
      task.state = 'success';
      if (kind === 'export') {
        show(kind,'success','Đã lưu '+payload.files.length+' tệp Word. Anh có thể mở thư mục để kiểm tra.','success');
        attachResult(task,payload);
      } else if (kind === 'folder') {
        show(kind,'success','Đã mở thư mục.','success');
      } else if (kind === 'parse') {
        const reportedKind = payload.route_kind ||
          (document.body.classList.contains('invitation-module') ? payload.data?.application_kind : '');
        const routed = reportedKind && (!payload.data || (moduleKey !== 'standalone' && reportedKind !== moduleKey));
        const review = payload.data?.warnings?.length || payload.data?.conflicts?.length;
        if (routed) show(kind,'success','Đã nhận diện loại hồ sơ. Đang chuyển sang màn hình phù hợp.','information');
        else if (review) show(kind,'success','Đã đọc PDF. Anh đối chiếu các mục được cảnh báo.','warning');
        else show(kind,'success','Đã đọc PDF và trích xuất dữ liệu.','success');
      } else if (displayed?.task === kind && displayed.state === 'running') {
        if (tasks.parse?.state === 'success') {
          show(kind,'success','Đã chuẩn bị bản xem PDF.','information');
        } else {
          notice.hidden = true;
          feedback.dataset.taskState = 'idle';
        }
      }
      return result;
    } finally {
      clearTimeout(slowTimer);
      if (active.get(kind) === task) active.delete(kind);
      if (kind === 'export') document.getElementById('generate')?.removeAttribute('aria-busy');
    }
  };

  // Reuse local validation messages that occur before any HTTP request.
  for (const node of document.querySelectorAll('#toast,#alerts,#status,#warnings')) {
    new MutationObserver(() => {
      const raw = node.textContent.trim();
      const duplicate = lastError?.message === raw && lastError.until > Date.now();
      if (duplicate) { node.setAttribute('data-task-duplicate',''); return; }
      node.removeAttribute('data-task-duplicate');
      const isError = node.classList.contains('error') && !!raw;
      if (!isError) {
        legacyErrors.delete(node);
        if (node.id === 'toast' && node.classList.contains('show') && raw &&
            !/nhận dạng dữ liệu (từ PDF|cấp bằng)|đã tạo xong|đã mở thư mục|^hoàn tất\.?$/i.test(raw)) {
          show('notice','success',raw,'information');
        }
        return;
      }
      if (legacyErrors.get(node) === raw) return;
      const source = tasks.parse?.state === 'validating' && current(tasks.parse);
      const technical = /Traceback|Exception|WinError|HRESULT|Failed to fetch|NetworkError|(?:[A-Z]:\\|file:\/\/)/i.test(raw);
      const safeText = technical || raw.length > 300 ?
        'SoftIP chưa thực hiện được thao tác này. Anh kiểm tra dữ liệu rồi thử lại.' : raw;
      if (technical) node.textContent = safeText;
      const safe = /^(Cần nhập (tên|tóm tắt) tiếng Anh|Vui lòng chọn đúng file PDF|PDF lớn hơn 100 MB|Anh chọn PDF trước|Mỗi dòng ưu tiên cần)/i.test(raw);
      const task = source ? tasks.parse : start('validation');
      legacyErrors.set(node,node.textContent.trim());
      if (source) fail(task,'validation',safe ? raw : explain('parse',raw)[1]);
      else if (safe) show(task.kind,'error',raw,'warning');
      else if (!displayed || displayed.state !== 'error') fail(task,'validation',safeText);
    }).observe(node,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:['class']});
  }
  document.body.classList.add('softip-task-ready');
  if (exportUnconfirmed) {
    holdExport();
    show('export','error',uncertain,'error');
  }
})();
