/* 芯典 · data-sheet reading desk (no framework, no external assets) */
(() => {
  'use strict';

  const SVG_NS = 'http://www.w3.org/2000/svg';
  const PHASE_ORDER = ['retrieve', 'generate', 'verify'];
  const STATE_ICON = {
    answered: 'check',
    no_hits: 'search',
    insufficient: 'shield',
    citations_rejected: 'shield-alert',
    parse_error: 'alert',
  };
  const SUGGESTION_ICON = {
    simple: 'chat',
    multi_hop: 'branch',
    table_timing: 'grid',
    unanswerable: 'shield-alert',
  };
  const VIEW_META = {
    ask: { title: '问答', sub: '检索 · 生成 · 引用校验' },
    eval: { title: '评测', sub: '120 题冻结评测 · 预注册实验 H1–H6' },
    settings: { title: '设置', sub: '本地模型连接与运行环境' },
  };

  const DRAFT_KEY = 'xindian-draft';
  const FOLLOW_THRESHOLD_PX = 80;
  const RAIL_OVERLAY_QUERY = '(max-width: 1360px)';

  const state = {
    meta: null,
    history: [],
    activeHistoryId: null,
    view: 'ask',
    turns: [],
    loading: false,
    abortController: null,
    activeTurnId: null,
    stickToBottom: true,
    historyQuery: '',
    historyEditing: null,
    enhance: { open: false, loading: false, original: '', enhanced: '', notes: [], model: '', latency_ms: null },
    enhanceAbort: null,
    enhanceUndo: null,
    rail: { open: false, mode: null, result: null, citation: null, citationKey: null, pageData: null, pageLoading: false, pageError: null, kicker: '引文核对' },
    railReturnFocus: null,
    railClearTimer: null,
    evalData: null,
    settings: null,
    settingsDraft: null,
    settingsSnapshot: null,
    settingsErrors: {},
    settingsStatus: null,
    timer: null,
  };

  // ---------------------------------------------------------------- helpers

  function $(sel, root = document) {
    return root.querySelector(sel);
  }

  function $$(sel, root = document) {
    return Array.from(root.querySelectorAll(sel));
  }

  function h(tag, props, ...children) {
    const el = document.createElement(tag);
    if (props) {
      for (const [key, value] of Object.entries(props)) {
        if (value === null || value === undefined || value === false) continue;
        if (key === 'class') el.setAttribute('class', value);
        else if (key === 'text') el.textContent = value;
        else if (key === 'value') el.value = value;
        else if (key.startsWith('on') && typeof value === 'function') {
          el.addEventListener(key.slice(2).toLowerCase(), value);
        } else if (value === true) el.setAttribute(key, '');
        else el.setAttribute(key, String(value));
      }
    }
    for (const child of children.flat()) {
      if (child === null || child === undefined || child === false) continue;
      el.append(child instanceof Node ? child : document.createTextNode(String(child)));
    }
    return el;
  }

  function icon(name, extra = '') {
    const svg = document.createElementNS(SVG_NS, 'svg');
    svg.setAttribute('class', `icon ${extra}`.trim());
    svg.setAttribute('aria-hidden', 'true');
    const use = document.createElementNS(SVG_NS, 'use');
    use.setAttribute('href', `#i-${name}`);
    svg.append(use);
    return svg;
  }

  async function api(path, opts = {}) {
    const { method = 'GET', body, signal, headers = {} } = opts;
    const init = { method, headers: { ...headers }, signal };
    if (body !== undefined) {
      init.headers['Content-Type'] = 'application/json';
      init.body = typeof body === 'string' ? body : JSON.stringify(body);
    }
    const res = await fetch(path, init);
    let data = null;
    const text = await res.text();
    if (text) {
      try { data = JSON.parse(text); } catch { data = { detail: text }; }
    }
    if (!res.ok) {
      let message = data && (data.detail || data.message);
      if (typeof message !== 'string') message = `请求失败（HTTP ${res.status}）`;
      throw new Error(message);
    }
    return data;
  }

  let toastTimer = null;
  function toast(text) {
    const node = $('#toast');
    node.textContent = text;
    node.classList.add('is-show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => node.classList.remove('is-show'), 2400);
  }

  const CJK_CHAR = /[\u3000-\u303f\u3400-\u9fff\uff00-\uffef]/;

  function flowText(text) {
    let out = '';
    for (const raw of String(text || '').split(/\r?\n/)) {
      const line = raw.trim().replace(/\s+/g, ' ');
      if (!line) continue;
      if (out && !(CJK_CHAR.test(out[out.length - 1]) || CJK_CHAR.test(line[0]))) out += ' ';
      out += line;
    }
    return out;
  }

  function shortModel(model) {
    const text = String(model || '');
    const parts = text.split('/');
    return parts.length > 1 ? parts[parts.length - 1] : text || '—';
  }

  function fmtMs(value) {
    if (typeof value !== 'number' || !isFinite(value)) return '—';
    return value >= 1000 ? `${(value / 1000).toFixed(2)} s` : `${Math.round(value)} ms`;
  }

  function fmtPct(value, digits = 1) {
    if (typeof value !== 'number' || !isFinite(value)) return '—';
    return `${(value * 100).toFixed(digits)}%`;
  }

  function fmtCost(value) {
    if (typeof value !== 'number' || !isFinite(value) || value <= 0) return '—';
    return `$${value.toFixed(5)}`;
  }

  function timeAgo(iso) {
    const at = Date.parse(iso || '');
    if (!Number.isFinite(at)) return '';
    const diff = Math.max(0, Date.now() - at);
    const min = Math.floor(diff / 60000);
    if (min < 1) return '刚刚';
    if (min < 60) return `${min} 分钟前`;
    const hours = Math.floor(min / 60);
    if (hours < 24) return `${hours} 小时前`;
    const days = Math.floor(hours / 24);
    if (days < 7) return `${days} 天前`;
    const d = new Date(at);
    return `${d.getMonth() + 1} 月 ${d.getDate()} 日`;
  }

  function rejectionExplanation(reason) {
    const low = String(reason || '').toLowerCase();
    if (low.includes('not a substring') || low.includes('not found')) {
      return '模型给出的引文未能在所引页原文中逐字定位（可能改写了原句、拼接了表格，或页码有误）。';
    }
    if (low.includes('source') && (low.includes('unknown') || low.includes('invalid'))) {
      return '引用了不存在的片段编号。';
    }
    if (low.includes('empty') || low.includes('short') || low.includes('long')) {
      return '引文为空、过短或过长，未达到校验要求。';
    }
    return '引文未通过原文匹配校验。';
  }

  // ------------------------------------------------------------------ theme

  function initTheme() {
    const saved = localStorage.getItem('xindian-theme');
    const systemDark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
    document.documentElement.dataset.theme = saved || (systemDark ? 'dark' : 'light');
  }

  function toggleTheme() {
    const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
    const apply = () => {
      document.documentElement.dataset.theme = next;
      localStorage.setItem('xindian-theme', next);
    };
    const reduceMotion =
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (typeof document.startViewTransition === 'function' && !reduceMotion) {
      try {
        document.startViewTransition(apply);
        return;
      } catch { /* fall through to the instant switch */ }
    }
    apply();
  }

  // ------------------------------------------------------------- shell / nav

  function setView(view) {
    if (state.view === 'settings' && view !== 'settings' && settingsDirty()) {
      if (!window.confirm('设置有未保存的修改，确定离开并放弃修改吗？')) return;
    }
    state.view = view;
    $$('.nav-item').forEach((btn) => btn.classList.toggle('is-active', btn.dataset.view === view));
    $$('.mobile-nav-btn').forEach((btn) => btn.classList.toggle('is-active', btn.dataset.view === view));
    $$('.view').forEach((el) => el.classList.toggle('is-active', el.id === `view-${view}`));
    $('#view-title').textContent = VIEW_META[view].title;
    $('#view-sub').textContent = VIEW_META[view].sub;
    try {
      const next = view === 'ask' ? location.pathname + location.search : `#${view}`;
      if (location.hash !== (view === 'ask' ? '' : `#${view}`)) window.history.replaceState(null, '', next);
    } catch { /* file:// or sandboxed contexts */ }
    if (view === 'eval') loadEval();
    if (view === 'settings') loadSettings();
    if (view === 'ask') setTimeout(() => $('#question-input').focus(), 0);
  }

  function renderSidebarStatus() {
    const dot = $('#gw-dot');
    const label = $('#gw-label');
    const chip = $('#model-chip');
    const meta = state.meta;
    if (!meta) {
      dot.className = 'dot';
      label.textContent = '无法连接本地服务';
      chip.textContent = '—';
      return;
    }
    if (!meta.config_ok) {
      dot.className = 'dot is-bad';
      label.textContent = '模型未配置';
    } else if (!meta.index_ready) {
      dot.className = 'dot is-warn';
      label.textContent = '索引未构建';
    } else {
      dot.className = 'dot is-ok';
      label.textContent = '就绪 · 本地索引';
    }
    chip.textContent = meta.model || '未配置模型';
    chip.title = meta.model || '';
  }

  function renderSetupBanner() {
    const banner = $('#setup-banner');
    const meta = state.meta;
    banner.replaceChildren();
    if (!meta || (meta.config_ok && meta.index_ready)) {
      banner.hidden = true;
      return;
    }
    banner.hidden = false;
    const messages = [];
    if (!meta.config_ok) messages.push('尚未配置模型连接。');
    if (!meta.index_ready) messages.push(`本地索引尚未构建（${meta.index_path_hint}）。`);
    banner.append(icon('alert'), h('span', { text: messages.join(' ') }));
    if (!meta.config_ok) {
      banner.append(h('button', { type: 'button', text: '前往设置', onClick: () => setView('settings') }));
    }
  }

  async function refreshMeta() {
    try {
      state.meta = await api('/api/meta');
    } catch {
      /* keep the previous meta; status line stays as-is */
    }
    renderSidebarStatus();
    renderSuggestions();
    renderSetupBanner();
  }

  // -------------------------------------------------------------- suggestions

  function renderSuggestions() {
    const root = $('#suggestions');
    root.replaceChildren();
    const examples = (state.meta && state.meta.examples) || [];
    for (const ex of examples.slice(0, 4)) {
      const card = h(
        'button',
        {
          class: 'suggestion',
          type: 'button',
          title: '点击直接提问',
          onClick: () => {
            if (state.loading) return;
            setView('ask');
            $('#question-input').value = ex.question;
            autosize();
            submitQuestion(ex.question);
          },
        },
        h('span', { class: 'suggestion-tag' }, icon(SUGGESTION_ICON[ex.type] || 'chat'), h('span', { text: ex.type_label })),
        h('span', { class: 'suggestion-q', text: ex.question }),
        h('span', { class: 'suggestion-go' }, icon('arrow-right')),
      );
      root.append(card);
    }
  }

  // ----------------------------------------------------------------- history

  async function loadHistory() {
    try {
      const data = await api('/api/history');
      state.history = data.items || [];
    } catch {
      /* keep what we have */
    }
    renderHistory();
  }

  function applyHistoryItem(updated) {
    const idx = state.history.findIndex((entry) => entry.id === updated.id);
    if (idx >= 0) state.history[idx] = { ...state.history[idx], ...updated };
  }

  async function patchHistory(itemId, payload) {
    try {
      const res = await api(`/api/history/${encodeURIComponent(itemId)}`, {
        method: 'PATCH',
        body: JSON.stringify(payload),
      });
      return res.item || null;
    } catch (err) {
      toast(err.message || '更新失败');
      return null;
    }
  }

  async function togglePinHistory(item) {
    const updated = await patchHistory(item.id, { pinned: !item.pinned });
    if (!updated) return;
    applyHistoryItem(updated);
    renderHistory();
    toast(updated.pinned ? '已置顶' : '已取消置顶');
  }

  async function saveHistoryTitle(item, rawTitle) {
    if (state.historyEditing !== item.id) return;
    state.historyEditing = null;
    const updated = await patchHistory(item.id, {
      title: String(rawTitle || '').trim().slice(0, 80),
    });
    if (updated) applyHistoryItem(updated);
    renderHistory();
  }

  function startRenameHistory(item) {
    state.historyEditing = item.id;
    renderHistory();
    const input = $('#history-list .history-rename-input');
    if (input) {
      input.focus();
      input.select();
    }
  }

  function renderHistory() {
    const list = $('#history-list');
    list.replaceChildren();
    const empty = $('#history-empty');
    const clearBtn = $('#clear-history');
    const query = String(state.historyQuery || '').trim().toLowerCase();
    const visible = state.history
      .filter((item) => {
        if (!query) return true;
        return `${item.title || ''}\n${item.question || ''}`.toLowerCase().includes(query);
      })
      .slice()
      .sort((a, b) => (b.pinned ? 1 : 0) - (a.pinned ? 1 : 0));
    empty.hidden = visible.length > 0;
    empty.textContent = query ? '没有匹配的记录' : '还没有提问记录';
    clearBtn.hidden = state.history.length === 0;
    for (const item of visible) {
      const result = item.result || {};
      const label = item.title || item.question;
      if (state.historyEditing === item.id) {
        const input = h('input', {
          class: 'history-rename-input',
          type: 'text',
          value: String(item.title || item.question || '').slice(0, 80),
          placeholder: '输入标题…',
          maxlength: '80',
          'aria-label': '重命名这条记录',
        });
        input.addEventListener('click', (ev) => ev.stopPropagation());
        input.addEventListener('keydown', (ev) => {
          if (ev.key === 'Enter') {
            ev.preventDefault();
            saveHistoryTitle(item, input.value);
          } else if (ev.key === 'Escape') {
            ev.preventDefault();
            ev.stopPropagation();
            state.historyEditing = null;
            renderHistory();
          }
        });
        input.addEventListener('blur', () => {
          if (state.historyEditing === item.id) saveHistoryTitle(item, input.value);
        });
        list.append(h('div', { class: 'history-wrap' }, input));
        continue;
      }
      const openBtn = h(
        'button',
        {
          class: `history-item${item.id === state.activeHistoryId ? ' is-active' : ''}${item.pinned ? ' is-pinned' : ''}`,
          type: 'button',
          title: item.question,
          onClick: () => openHistory(item),
        },
        h('span', { class: 'history-q', text: label }),
        h(
          'span',
          { class: 'history-meta' },
          h('span', { class: `history-dot tone-${result.state_tone || 'muted'}` }),
          h('span', { text: result.state_label || '记录' }),
          h('span', { text: '·' }),
          h('span', { text: timeAgo(item.saved_at) }),
        ),
      );
      const pinBtn = h(
        'button',
        {
          class: `history-tool${item.pinned ? ' is-pinned' : ''}`,
          type: 'button',
          title: item.pinned ? '取消置顶' : '置顶这条记录',
          'aria-label': item.pinned ? '取消置顶' : '置顶这条记录',
          'aria-pressed': item.pinned ? 'true' : 'false',
          onClick: (ev) => {
            ev.stopPropagation();
            togglePinHistory(item);
          },
        },
        icon('pin'),
      );
      const renameBtn = h(
        'button',
        {
          class: 'history-tool',
          type: 'button',
          title: '重命名这条记录',
          'aria-label': '重命名这条记录',
          onClick: (ev) => {
            ev.stopPropagation();
            startRenameHistory(item);
          },
        },
        icon('edit'),
      );
      const delBtn = h(
        'button',
        {
          class: 'history-tool is-delete',
          type: 'button',
          title: '删除这条记录',
          'aria-label': '删除这条记录',
          onClick: (ev) => {
            ev.stopPropagation();
            deleteHistory(item.id);
          },
        },
        icon('trash'),
      );
      list.append(
        h(
          'div',
          { class: `history-wrap${item.pinned ? ' is-pinned' : ''}` },
          openBtn,
          h('span', { class: 'history-tools' }, pinBtn, renameBtn, delBtn),
        ),
      );
    }
  }

  function openHistory(item) {
    if (state.loading) {
      toast('请等待当前回答完成，或先点击停止。');
      return;
    }
    state.activeHistoryId = item.id;
    state.turns = [
      {
        question: item.question,
        result: item.result,
        loading: false,
        error: null,
        cancelled: false,
        fromHistory: true,
      },
    ];
    state.enhanceUndo = null;
    closeRail();
    renderHistory();
    renderThread();
    setView('ask');
    try { window.history.replaceState(null, '', `#history=${encodeURIComponent(item.id)}`); } catch { /* ignore */ }
    const thread = $('#thread');
    state.stickToBottom = false;
    requestAnimationFrame(() => { thread.scrollTop = 0; });
  }

  async function deleteHistory(id) {
    try {
      await api(`/api/history/${encodeURIComponent(id)}`, { method: 'DELETE' });
    } catch (err) {
      toast(err.message || '删除失败');
      return;
    }
    if (state.activeHistoryId === id) {
      state.activeHistoryId = null;
      state.turns = [];
      renderThread();
    }
    await loadHistory();
    toast('已删除这条记录');
  }

  async function clearHistory() {
    if (!state.history.length) return;
    if (!window.confirm('清空所有最近问答记录？此操作不可恢复。')) return;
    try {
      await api('/api/history', { method: 'DELETE' });
    } catch (err) {
      toast(err.message || '清空失败');
      return;
    }
    state.history = [];
    if (state.activeHistoryId) {
      state.activeHistoryId = null;
      state.turns = [];
      renderThread();
    }
    renderHistory();
    toast('已清空最近问答');
  }

  function newChat() {
    if (state.loading) {
      toast('当前仍在生成回答，先停止或等待完成。');
      return;
    }
    state.activeHistoryId = null;
    state.historyEditing = null;
    state.turns = [];
    state.enhanceUndo = null;
    try {
      if (location.hash) window.history.replaceState(null, '', location.pathname + location.search);
    } catch { /* ignore */ }
    closeEnhance();
    closeRail();
    renderEnhance();
    renderHistory();
    renderThread();
    setView('ask');
    $('#question-input').value = '';
    saveDraft('');
    autosize();
    updateComposer();
    $('#question-input').focus();
  }

  // ------------------------------------------------------------------ thread

  function threadNearBottom(thread) {
    return thread.scrollHeight - thread.scrollTop - thread.clientHeight <= FOLLOW_THRESHOLD_PX;
  }

  function scrollThread(force = false) {
    const thread = $('#thread');
    if (force === true) {
      state.stickToBottom = true;
      requestAnimationFrame(() => { thread.scrollTop = thread.scrollHeight; });
      return;
    }
    if (!state.stickToBottom) return;
    requestAnimationFrame(() => {
      if (state.stickToBottom) thread.scrollTop = thread.scrollHeight;
    });
  }

  function flashLatestUserMessage() {
    const target = $('#messages .turn:last-child .msg-user');
    if (!target) return;
    target.classList.add('is-flash');
    target.addEventListener('animationend', () => target.classList.remove('is-flash'), { once: true });
  }

  function renderThread(options = {}) {
    const hero = $('#hero');
    const messages = $('#messages');
    const animateLast = Boolean(options && options.animateLast);
    messages.replaceChildren();
    hero.hidden = state.turns.length > 0;
    state.turns.forEach((turn, index) => {
      messages.append(renderTurn(turn, { animate: animateLast && index === state.turns.length - 1 }));
    });
    updateCitationActive();
  }

  function renderTurn(turn, options = {}) {
    turn._loadingHost = null;
    const wrap = h('div', { class: `turn${options.animate ? ' is-entering' : ''}` });
    wrap.append(h('div', { class: 'msg-user', text: turn.question }));
    const assistant = h('div', { class: 'msg-assistant' });
    assistant.append(h('div', { class: 'assistant-mark' }, icon('burst')));
    const content = h('div', { class: 'assistant-content' });
    if (turn.loading) {
      const host = h('div', { class: 'loading-host' });
      host.append(renderLoading(turn));
      turn._loadingHost = host;
      content.append(host);
    } else if (turn.error) content.append(renderError(turn));
    else if (turn.cancelled) content.append(renderCancelled(turn));
    else if (turn.result) content.append(renderAnswer(turn.question, turn.result));
    else content.append(renderCancelled(turn));
    assistant.append(content);
    wrap.append(assistant);
    return wrap;
  }

  function updateLoadingTurn(turn) {
    const host = turn._loadingHost;
    if (!turn.loading || !host || !host.isConnected) return false;
    host.replaceChildren(renderLoading(turn));
    return true;
  }

  function phaseLabel(key) {
    const phases = (state.meta && state.meta.phases) || [];
    const found = phases.find((p) => p.key === key);
    return found ? found.label : { retrieve: '检索', generate: '生成', verify: '校验', done: '完成' }[key] || key;
  }

  function renderLoading(turn) {
    const frag = document.createDocumentFragment();
    frag.append(
      h(
        'div',
        { class: 'answer-head' },
        h('span', { class: 'answer-who', text: '芯典' }),
        h('span', { class: 'answer-model', text: '检索 · 生成 · 校验' }),
      ),
    );
    const card = h('div', { class: 'loading-card' });
    const list = h('div', { class: 'phase-list' });
    const currentIdx = turn.phase === 'done' ? PHASE_ORDER.length : Math.max(0, PHASE_ORDER.indexOf(turn.phase));
    for (let i = 0; i < PHASE_ORDER.length; i += 1) {
      const key = PHASE_ORDER[i];
      const status = i < currentIdx ? 'is-done' : i === currentIdx ? 'is-active' : '';
      const glyph = h('span', { class: 'phase-glyph' });
      if (i < currentIdx) glyph.append(icon('check'));
      else if (i === currentIdx) glyph.append(h('span', { class: 'phase-spinner' }));
      list.append(h('span', { class: `phase-step ${status}`.trim() }, glyph, h('span', { text: phaseLabel(key) })));
    }
    card.append(list);
    const busy = (state.meta && state.meta.phase_busy) || {};
    const detail = turn.detail || busy[turn.phase] || '正在处理…';
    card.append(h('div', { class: 'phase-detail', text: detail }));
    card.append(
      h(
        'div',
        { class: 'phase-meta' },
        '已用时 ',
        h('span', { 'data-elapsed-start': String(turn.started) }, '0.0s'),
        ' · 引用会在返回后逐条核对原文',
      ),
    );
    frag.append(card);
    return frag;
  }

  function renderError(turn) {
    const frag = document.createDocumentFragment();
    frag.append(
      h(
        'div',
        { class: 'answer-head' },
        h('span', { class: 'answer-who', text: '芯典' }),
        h('span', { class: 'state-badge tone-error' }, icon('alert'), h('span', { text: '未完成' })),
      ),
    );
    const card = h('div', { class: 'error-card' });
    card.append(h('div', { class: 'error-title' }, icon('alert'), h('span', { text: '请求未完成' })));
    card.append(h('div', { class: 'error-msg', text: turn.error.message || '请求失败，请重试。' }));
    if (turn.error.detail && turn.error.detail !== turn.error.message) {
      card.append(h('div', { class: 'error-detail', text: turn.error.detail }));
    }
    card.append(
      h(
        'div',
        { class: 'error-actions' },
        h(
          'button',
          { class: 'btn btn-primary', type: 'button', onClick: () => submitQuestion(turn.question) },
          icon('refresh'),
          '重试',
        ),
        h(
          'button',
          { class: 'btn btn-ghost', type: 'button', onClick: () => setView('settings') },
          icon('settings'),
          '检查设置',
        ),
      ),
    );
    frag.append(card);
    return frag;
  }

  function renderCancelled(turn) {
    const frag = document.createDocumentFragment();
    frag.append(
      h(
        'div',
        { class: 'answer-head' },
        h('span', { class: 'answer-who', text: '芯典' }),
        h('span', { class: 'answer-model', text: '已停止' }),
      ),
    );
    const card = h('div', { class: 'cancelled-card' });
    card.append(
      h(
        'div',
        { class: 'row' },
        h('span', { text: '已停止等待本次回答。' }),
        h(
          'button',
          { class: 'btn btn-ghost', type: 'button', onClick: () => submitQuestion(turn.question) },
          icon('refresh'),
          '重新提问',
        ),
      ),
    );
    card.append(h('div', { class: 'answer-note', text: '本次回答已取消，不会保存到「最近问答」。' }));
    frag.append(card);
    return frag;
  }

  function citationKey(result, citation, idx) {
    const base = result.history_id || result.saved_at || result.question || 'r';
    return `${base}|${citation.source_id || ''}|${citation.page ?? ''}|${idx}`;
  }

  function makeCiteAnchor(result, cit, idx, label) {
    const key = citationKey(result, cit, idx);
    const page = cit.page !== undefined && cit.page !== null ? `第 ${cit.page} 页` : '页码未知';
    return h(
      'button',
      {
        class: 'cite-anchor',
        type: 'button',
        'data-cite-key': key,
        'data-cite-source': cit.source_id || label,
        'aria-label': `查看引用 ${cit.source_id || label}：${cit.doc || '未知文档'} ${page}`,
        title: `查看原文：${cit.doc || '未知文档'} · ${page}`,
        onClick: (ev) => openCitation(result, cit, idx, { trigger: ev.currentTarget }),
      },
      label,
    );
  }

  function renderAnswerText(text, result) {
    const citations = Array.isArray(result.citations) ? result.citations : [];
    const indexed = [];
    const bySource = new Map();
    citations.forEach((cit, idx) => {
      if (!cit || !cit.source_id) return;
      indexed.push({ cit, idx });
      if (!bySource.has(cit.source_id)) bySource.set(cit.source_id, { citation: cit, index: idx });
    });
    if (!indexed.length) return h('div', { class: 'answer-text', text });
    const nodes = [];
    const anchored = new Set();
    const re = /\[(S\d+)\]/g;
    let last = 0;
    let match;
    while ((match = re.exec(text))) {
      const found = bySource.get(match[1]);
      if (!found) continue;
      if (match.index > last) nodes.push(document.createTextNode(text.slice(last, match.index)));
      nodes.push(makeCiteAnchor(result, found.citation, found.index, match[0]));
      anchored.add(match[1]);
      last = match.index + match[0].length;
    }
    if (anchored.size) {
      if (last < text.length) nodes.push(document.createTextNode(text.slice(last)));
      return h('div', { class: 'answer-text' }, nodes);
    }
    // The model's JSON keeps citations separate from the prose, so attach the
    // verified source chips at the end of the answer text (never invent a
    // per-sentence mapping that the data does not support).
    const trailing = [document.createTextNode(text)];
    indexed.forEach(({ cit, idx }) => {
      trailing.push(document.createTextNode(' '));
      trailing.push(makeCiteAnchor(result, cit, idx, `[${cit.source_id}]`));
    });
    return h('div', { class: 'answer-text' }, trailing);
  }

  function collapseBlock(options) {
    const { label, content, className = '', iconName = null } = options || {};
    const wrap = h('div', { class: `collapse ${className}`.trim() });
    const toggle = h(
      'button',
      { class: 'collapse-toggle', type: 'button', 'aria-expanded': 'false' },
      iconName ? icon(iconName) : null,
      h('span', { text: label || '' }),
      h('span', { class: 'collapse-caret' }, icon('chevron-right')),
    );
    const inner = h('div', { class: 'collapse-inner' });
    if (content) inner.append(content);
    const body = h('div', { class: 'collapse-body' }, inner);
    toggle.addEventListener('click', () => {
      const open = toggle.getAttribute('aria-expanded') !== 'true';
      toggle.setAttribute('aria-expanded', String(open));
      wrap.classList.toggle('is-open', open);
    });
    wrap.append(toggle, body);
    return wrap;
  }

  function renderTraceFold(result) {
    const hits = Array.isArray(result.hits) ? result.hits : [];
    const citations = Array.isArray(result.citations) ? result.citations : [];
    const rejected = Array.isArray(result.rejected_citations) ? result.rejected_citations : [];
    const summaryParts = [
      `检索命中 ${hits.length}`,
      `校验 ${citations.length} 通过${rejected.length ? ` / ${rejected.length} 被拒` : ''}`,
    ];
    if (typeof result.latency_ms === 'number') {
      summaryParts.push(`耗时 ${(result.latency_ms / 1000).toFixed(1)} s`);
    }
    const content = h('div', { class: 'trace-content' });
    const row = h('div', { class: 'trace-row' });
    const addMetric = (label, value) => row.append(h('span', null, `${label} `, h('b', { text: value })));
    addMetric('总耗时', typeof result.latency_ms === 'number' ? `${(result.latency_ms / 1000).toFixed(1)} s` : '—');
    addMetric('检索', typeof result.retrieval_ms === 'number' ? `${result.retrieval_ms.toFixed(1)} ms` : '—');
    addMetric('生成', typeof result.llm_ms === 'number' ? `${(result.llm_ms / 1000).toFixed(1)} s` : '—');
    addMetric('Tokens', `${Number(result.prompt_tokens || 0)} / ${Number(result.completion_tokens || 0)}`);
    addMetric('成本', `$${Number(result.cost_usd || 0).toFixed(4)}`);
    content.append(row);
    if (hits.length) {
      content.append(h('div', { class: 'trace-empty', text: '检索命中' }));
      const list = h('ol', { class: 'trace-list' });
      hits.forEach((hit) => {
        const score = typeof hit.score === 'number' ? hit.score.toFixed(2) : '—';
        list.append(
          h('li', { text: `${hit.doc || '未知文档'} · 第 ${hit.page ?? '?'} 页 · score ${score}` }),
        );
      });
      content.append(list);
    }
    if (rejected.length) {
      content.append(h('div', { class: 'trace-empty', text: '被拒引用' }));
      const list = h('ul', { class: 'trace-list' });
      rejected.forEach((rej) => {
        list.append(
          h(
            'li',
            { text: `${rej.source_id || '引用'} · ${rej.doc || '未知文档'} 第 ${rej.page ?? '?'} 页 · ${rej.reason || '未通过校验'}` },
          ),
        );
      });
      content.append(list);
    }
    if (result.raw_answer) {
      content.append(h('pre', { class: 'trace-pre', text: String(result.raw_answer) }));
    }
    return collapseBlock({
      label: `过程 · ${summaryParts.join(' · ')}`,
      content,
      className: 'trace-fold',
      iconName: 'clock',
    });
  }

  function renderAnswer(question, result) {
    const frag = document.createDocumentFragment();
    const tone = result.state_tone || 'success';
    const stateKey = result.state || 'answered';
    frag.append(
      h(
        'div',
        { class: 'answer-head' },
        h('span', { class: 'answer-who', text: '芯典' }),
        h(
          'span',
          { class: `state-badge tone-${tone}` },
          icon(STATE_ICON[stateKey] || 'check'),
          h('span', { text: result.state_label || '' }),
        ),
        result.model ? h('span', { class: 'answer-model', text: result.model, title: `模型：${result.model}` }) : null,
        typeof result.latency_ms === 'number'
          ? h('span', { class: 'answer-model', text: `${(result.latency_ms / 1000).toFixed(1)}s` })
          : null,
      ),
    );

    const answerText = result.display_answer || '';
    if (stateKey === 'answered') {
      frag.append(renderAnswerText(answerText, result));
    } else {
      const card = h('div', { class: `answer-card tone-${tone}` });
      card.append(
        h(
          'div',
          { class: 'answer-title' },
          icon(STATE_ICON[stateKey] || 'shield'),
          h('span', { text: result.state_head || result.state_label || '未作答' }),
        ),
      );
      card.append(h('div', { class: 'answer-text', text: answerText }));
      const missing = Array.isArray(result.missing) ? result.missing : [];
      if (missing.length) {
        card.append(
          h(
            'div',
            { class: 'missing-list' },
            missing.map((m) => h('span', { class: 'missing-chip', text: String(m) })),
          ),
        );
      }
      frag.append(card);
    }

    const citations = Array.isArray(result.citations) ? result.citations : [];
    if (citations.length) {
      frag.append(
        h('div', { class: 'block-label' }, icon('book'), h('span', { text: `原文依据 · ${citations.length} 条` })),
      );
      const list = h('div', { class: 'citations' });
      citations.forEach((cit, idx) => {
        const key = citationKey(result, cit, idx);
        const doc = cit.doc || '未知文档';
        const page = cit.page !== undefined && cit.page !== null ? `第 ${cit.page} 页` : '页码未知';
        const btn = h(
          'button',
          {
            class: 'citation',
            type: 'button',
            'data-key': key,
            title: '查看原文与页内上下文',
            onClick: (ev) => openCitation(result, cit, idx, { trigger: ev.currentTarget }),
          },
          h('span', { class: 'citation-badge', text: cit.source_id || `S${idx + 1}` }),
          h(
            'span',
            { class: 'citation-main' },
            h('span', { class: 'citation-src' }, h('span', { text: doc }), ' ', h('span', { class: 'page', text: `· ${page}` })),
            h('span', { class: 'citation-quote', text: flowText(cit.quote || '') }),
          ),
          h('span', { class: 'chevron' }, icon('chevron-right')),
        );
        list.append(btn);
      });
      frag.append(list);
    }

    const rejected = Array.isArray(result.rejected_citations) ? result.rejected_citations : [];
    const proposed = citations.length + rejected.length;
    if (proposed > 0) {
      const ok = citations.length > 0 && rejected.length === 0;
      const verify = h(
        'div',
        { class: `verify-row ${ok ? 'is-ok' : 'is-warn'}`, title: result.validation_scope || '' },
        icon('shield-check'),
        h('span', { text: `引用校验通过 ${citations.length}/${proposed}` }),
      );
      if (rejected.length) {
        verify.append(
          h(
            'button',
            { class: 'btn-quiet', type: 'button', onClick: (ev) => openDiagnostics(result, ev.currentTarget) },
            icon('shield-alert'),
            h('span', { text: `查看被拒引用（${rejected.length}）` }),
          ),
        );
      }
      verify.append(h('span', { class: 'spacer' }));
      verify.append(
        h(
          'button',
          { class: 'btn-quiet', type: 'button', title: '查看检索、耗时与原始输出', onClick: (ev) => openDiagnostics(result, ev.currentTarget) },
          icon('panel'),
          h('span', { text: '运行诊断' }),
        ),
      );
      frag.append(verify);
    }

    frag.append(renderTraceFold(result));

    const actions = h('div', { class: 'answer-actions' });
    actions.append(
      h(
        'button',
        { class: 'btn-quiet', type: 'button', onClick: () => copyText(answerText, '已复制回答') },
        icon('copy'),
        '复制',
      ),
      h(
        'button',
        { class: 'btn-quiet', type: 'button', onClick: () => downloadMarkdown(result) },
        icon('download'),
        '导出 Markdown',
      ),
      h(
        'button',
        { class: 'btn-quiet', type: 'button', onClick: (ev) => openDiagnostics(result, ev.currentTarget) },
        icon('panel'),
        '诊断',
      ),
    );
    frag.append(actions);
    return frag;
  }

  async function copyText(text, okMessage) {
    try {
      await navigator.clipboard.writeText(String(text || ''));
      toast(okMessage);
    } catch {
      const area = h('textarea', { style: 'position:fixed;left:-9999px;top:0' });
      area.value = String(text || '');
      document.body.append(area);
      area.select();
      try { document.execCommand('copy'); toast(okMessage); } catch { toast('复制失败，请手动选择文本'); }
      area.remove();
    }
  }

  function downloadMarkdown(result) {
    const content = result.export_markdown || '';
    const blob = new Blob([content], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = h('a', { href: url, download: `datasheet-qa-${result.history_id || Date.now()}.md` });
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    toast('已导出 Markdown');
  }

  // -------------------------------------------------------------------- rail

  function isRailOverlay() {
    return typeof window.matchMedia === 'function' && window.matchMedia(RAIL_OVERLAY_QUERY).matches;
  }

  function railFocusables() {
    const rail = $('#rail');
    return $$('button, a[href], input, select, textarea, [tabindex]:not([tabindex="-1"])', rail).filter(
      (el) => !el.disabled && el.tabIndex >= 0 && el.offsetParent !== null,
    );
  }

  function syncRailModal() {
    const rail = $('#rail');
    const overlay = state.rail.open && isRailOverlay();
    const main = $('.main');
    const sidebar = $('.sidebar');
    const backdrop = $('#rail-backdrop');
    if (overlay) {
      rail.setAttribute('role', 'dialog');
      rail.setAttribute('aria-modal', 'true');
      rail.setAttribute('aria-label', state.rail.mode === 'diagnostics' ? '运行诊断' : '证据与诊断');
      backdrop.hidden = false;
      if (main) main.inert = true;
      if (sidebar) sidebar.inert = true;
    } else {
      rail.removeAttribute('role');
      rail.removeAttribute('aria-modal');
      rail.setAttribute('aria-label', '证据与诊断');
      backdrop.hidden = true;
      if (main) main.inert = false;
      if (sidebar) sidebar.inert = false;
    }
  }

  function restoreRailFocus() {
    const rail = $('#rail');
    const focusable = railFocusables();
    (focusable[0] || rail).focus({ preventScroll: true });
  }

  function focusRail() {
    if (!state.rail.open || !isRailOverlay()) return;
    restoreRailFocus();
  }

  function openRail(trigger) {
    if (state.railClearTimer) {
      clearTimeout(state.railClearTimer);
      state.railClearTimer = null;
    }
    if (trigger) state.railReturnFocus = trigger;
    state.rail.open = true;
    $('#app').classList.add('rail-open');
    $('#rail').setAttribute('aria-hidden', 'false');
    syncRailModal();
  }

  function closeRail() {
    if (!state.rail.open) return;
    state.rail.open = false;
    state.rail.mode = null;
    state.rail.result = null;
    state.rail.citation = null;
    state.rail.citationKey = null;
    state.rail.pageData = null;
    state.rail.pageLoading = false;
    state.rail.pageError = null;
    $('#app').classList.remove('rail-open');
    syncRailModal();
    const rail = $('#rail');
    const target = state.railReturnFocus;
    state.railReturnFocus = null;
    if (target && typeof target.focus === 'function' && target.isConnected) {
      target.focus({ preventScroll: true });
    }
    if (rail.contains(document.activeElement) && typeof document.activeElement.blur === 'function') {
      document.activeElement.blur();
    }
    rail.setAttribute('aria-hidden', 'true');
    if (state.railClearTimer) clearTimeout(state.railClearTimer);
    if (isRailOverlay()) {
      state.railClearTimer = setTimeout(() => {
        if (!state.rail.open) rail.replaceChildren();
        state.railClearTimer = null;
      }, 320);
    } else {
      rail.replaceChildren();
    }
    updateCitationActive();
  }

  function openCitation(result, citation, idx, options = {}) {
    const key = citationKey(result, citation, idx || 0);
    state.rail = {
      ...state.rail,
      open: true,
      mode: 'citation',
      result,
      citation,
      citationKey: key,
      kicker: options.kicker || '引文核对',
      pageData: null,
      pageLoading: true,
      pageError: null,
    };
    openRail(options.trigger);
    renderRail();
    updateCitationActive();
    focusRail();
    const params = new URLSearchParams({
      doc: citation.doc || '',
      page: String(citation.page ?? 0),
      quote: citation.quote || '',
    });
    api(`/api/page?${params.toString()}`)
      .then((data) => {
        if (state.rail.citationKey !== key) return;
        state.rail.pageData = data;
        state.rail.pageLoading = false;
        renderRail();
      })
      .catch((err) => {
        if (state.rail.citationKey !== key) return;
        state.rail.pageError = err.message || '无法读取原文页';
        state.rail.pageLoading = false;
        renderRail();
      });
  }

  function openDiagnostics(result, trigger) {
    state.rail = {
      ...state.rail,
      open: true,
      mode: 'diagnostics',
      result,
      citationKey: null,
      citation: null,
      pageData: null,
      pageLoading: false,
      pageError: null,
    };
    openRail(trigger);
    renderRail();
    updateCitationActive();
    focusRail();
  }

  function updateCitationActive() {
    $$('.citation, .cite-anchor').forEach((btn) => {
      const key = btn.dataset.key || btn.dataset.citeKey;
      const active = state.rail.open && state.rail.mode === 'citation' && key === state.rail.citationKey;
      btn.classList.toggle('is-active', active);
    });
  }

  function renderRail() {
    const rail = $('#rail');
    if (!state.rail.open) {
      rail.replaceChildren();
      return;
    }
    const hadFocus = rail.contains(document.activeElement);
    rail.replaceChildren();
    const isDiag = state.rail.mode === 'diagnostics';
    const head = h(
      'div',
      { class: 'rail-head' },
      h(
        'div',
        { class: 'rail-title' },
        icon(isDiag ? 'panel' : 'book'),
        h('span', { text: isDiag ? '运行诊断' : '证据来源' }),
      ),
      h(
        'button',
        { class: 'rail-close', type: 'button', 'aria-label': '关闭侧栏', title: '关闭 (Esc)', onClick: closeRail },
        icon('x'),
      ),
    );
    rail.append(head);
    const body = h('div', { class: 'rail-body' });
    if (state.rail.mode === 'citation') renderRailCitation(body);
    else renderRailDiagnostics(body);
    rail.append(body);
    if (hadFocus) restoreRailFocus();
  }

  function renderRailCitation(body) {
    const c = state.rail.citation || {};
    const result = state.rail.result || {};
    const hasQuote = Boolean(String(c.quote || '').trim());
    body.append(h('div', { class: 'rail-kicker', text: state.rail.kicker || '引文核对' }));
    body.append(h('div', { class: 'rail-doc', text: c.doc || '未知文档' }));
    const sub = h('div', { class: 'rail-sub' });
    sub.append(h('span', { class: 'citation-badge', text: c.source_id || '摘录' }));
    sub.append(h('span', { text: c.page !== undefined && c.page !== null ? `第 ${c.page} 页` : '页码未知' }));
    sub.append(h('span', { text: '·' }));
    sub.append(h('span', { text: hasQuote ? '逐字校验通过' : '未附引文' }));
    body.append(sub);

    if (hasQuote) {
      const sec = h('div', { class: 'rail-section' });
      sec.append(h('div', { class: 'rail-section-title' }, icon('shield-check'), h('span', { text: '被校验的引文' })));
      sec.append(h('div', { class: 'quote-block', text: flowText(c.quote) }));
      body.append(sec);
    }

    const ctx = h('div', { class: 'rail-section' });
    ctx.append(h('div', { class: 'rail-section-title' }, icon('book'), h('span', { text: hasQuote ? '页内上下文' : '整页文本' })));
    if (state.rail.pageLoading) {
      const box = h('div', { class: 'page-context' });
      box.append(
        h('div', { class: 'skeleton skel-line w85' }),
        h('div', { class: 'skeleton skel-line' }),
        h('div', { class: 'skeleton skel-line w60' }),
      );
      ctx.append(box);
    } else if (state.rail.pageError) {
      ctx.append(h('div', { class: 'rail-empty', text: `无法读取原文页：${state.rail.pageError}` }));
    } else if (state.rail.pageData) {
      const data = state.rail.pageData;
      const box = h('div', { class: 'page-context' });
      if (data.found) {
        if (data.truncated_before) box.append('… ');
        box.append(data.before || '');
        box.append(h('mark', { text: data.match || '' }));
        box.append(data.after || '');
        if (data.truncated_after) box.append(' …');
        ctx.append(box);
        ctx.append(h('div', { class: 'context-note', text: '已截取引文附近的页内文本；高亮部分是校验命中的原文。' }));
      } else {
        box.append(data.after || '');
        if (data.truncated_after) box.append(' …');
        ctx.append(box);
        ctx.append(
          h('div', {
            class: 'context-note',
            text: hasQuote ? '引文未能在该页直接定位，以下为页首文本，请以原文为准。' : '以下为页面起始文本（未附引文）。',
          }),
        );
      }
    }
    body.append(ctx);

    const foot = h('div', { class: 'rail-foot' });
    if (hasQuote) {
      foot.append(
        h(
          'button',
          { class: 'btn', type: 'button', onClick: () => copyText(flowText(c.quote), '已复制引文') },
          icon('copy'),
          '复制引文',
        ),
      );
    }
    if (result && result.display_answer) {
      foot.append(
        h(
          'button',
          { class: 'btn btn-ghost', type: 'button', onClick: () => openDiagnostics(result) },
          icon('panel'),
          '查看本次诊断',
        ),
      );
    }
    body.append(foot);

    const scope = result.validation_scope || (state.meta && state.meta.validation_scope) || '';
    if (scope) {
      const sec = h('div', { class: 'rail-section' });
      sec.append(h('div', { class: 'rail-section-title' }, icon('shield'), h('span', { text: '校验口径' })));
      sec.append(h('div', { class: 'rail-empty', text: scope }));
      body.append(sec);
    }
  }

  function renderRailDiagnostics(body) {
    const result = state.rail.result || {};
    const kvs = h('div', { class: 'kv-grid' });
    const addKv = (k, v, mono = false) => {
      kvs.append(h('div', { class: 'kv' }, h('div', { class: 'k', text: k }), h('div', { class: `v${mono ? ' mono' : ''}`, text: String(v ?? '—') })));
    };
    addKv('状态', result.state_label || '—');
    addKv('模型', shortModel(result.model), true);
    addKv('总耗时', fmtMs(result.latency_ms));
    addKv('检索耗时', fmtMs(result.retrieval_ms));
    addKv('生成耗时', fmtMs(result.llm_ms));
    addKv('Tokens（入 / 出）', `${result.prompt_tokens ?? '—'} / ${result.completion_tokens ?? '—'}`);
    addKv('估算成本', fmtCost(result.cost_usd));
    addKv('历史编号', result.history_id || (state.rail.result && result.history_id) || '—', true);
    body.append(kvs);

    const hits = Array.isArray(result.hits) ? result.hits : [];
    const secHits = h('div', { class: 'rail-section' });
    secHits.append(h('div', { class: 'rail-section-title' }, icon('search'), h('span', { text: `检索命中（${hits.length}）` })));
    if (!hits.length) {
      secHits.append(h('div', { class: 'rail-empty', text: '本轮没有命中任何片段。' }));
    } else {
      const list = h('div', { class: 'diag-list' });
      hits.forEach((hit, idx) => {
        const sid = `S${idx + 1}`;
        const item = h('div', { class: 'diag-item' });
        item.append(
          h(
            'div',
            { class: 'diag-top' },
            h('span', { class: 'citation-badge', text: sid }),
            h('span', { text: `${hit.doc || '—'} · 第 ${hit.page ?? '—'} 页` }),
            h('span', { class: 'answer-model', text: `score ${typeof hit.score === 'number' ? hit.score.toFixed(3) : '—'}` }),
          ),
        );
        item.append(h('div', { class: 'diag-quote', text: `chunk ${hit.chunk_id || '—'} · ${hit.citation || ''}` }));
        item.append(
          h(
            'button',
            {
              class: 'btn-quiet',
              type: 'button',
              onClick: () => openCitation(result, { doc: hit.doc, page: hit.page, quote: '' }, idx, { kicker: `检索命中页 · ${sid}` }),
            },
            icon('book'),
            '查看页首文本',
          ),
        );
        list.append(item);
      });
      secHits.append(list);
    }
    body.append(secHits);

    const citations = Array.isArray(result.citations) ? result.citations : [];
    const secCits = h('div', { class: 'rail-section' });
    secCits.append(h('div', { class: 'rail-section-title' }, icon('shield-check'), h('span', { text: `通过校验的引用（${citations.length}）` })));
    if (!citations.length) {
      secCits.append(h('div', { class: 'rail-empty', text: '没有通过校验的引用。' }));
    } else {
      const list = h('div', { class: 'diag-list' });
      citations.forEach((cit, idx) => {
        const item = h('div', { class: 'diag-item', style: 'cursor:pointer', onClick: () => openCitation(result, cit, idx) });
        item.append(
          h(
            'div',
            { class: 'diag-top' },
            h('span', { class: 'citation-badge', text: cit.source_id || `S${idx + 1}` }),
            h('span', { text: `${cit.doc || '—'} · 第 ${cit.page ?? '—'} 页` }),
            h('span', { class: 'answer-model', text: '已通过原文校验' }),
          ),
        );
        item.append(h('div', { class: 'diag-quote', text: flowText(cit.quote || '') }));
        list.append(item);
      });
      secCits.append(list);
    }
    body.append(secCits);

    const rejected = Array.isArray(result.rejected_citations) ? result.rejected_citations : [];
    if (rejected.length) {
      const secRej = h('div', { class: 'rail-section' });
      secRej.append(h('div', { class: 'rail-section-title' }, icon('shield-alert'), h('span', { text: `被拒引用（${rejected.length}）` })));
      const list = h('div', { class: 'diag-list' });
      rejected.forEach((rej, idx) => {
        const item = h('div', { class: 'diag-item is-rejected' });
        item.append(
          h(
            'div',
            { class: 'diag-top' },
            h('span', { class: 'citation-badge', text: rej.source_id || `R${idx + 1}` }),
            h('span', { text: rej.doc ? `${rej.doc} · 第 ${rej.page ?? '—'} 页` : '未知来源' }),
          ),
        );
        item.append(h('div', { class: 'diag-quote', text: rejectionExplanation(rej.reason) }));
        if (rej.reason) item.append(h('div', { class: 'diag-quote', text: `原始原因：${rej.reason}` }));
        if (rej.quote) item.append(h('div', { class: 'diag-quote', text: `模型引用：${flowText(rej.quote)}` }));
        list.append(item);
      });
      secRej.append(list);
      body.append(secRej);
    }

    const missing = Array.isArray(result.missing) ? result.missing : [];
    const errors = Array.isArray(result.errors) ? result.errors : [];
    if (missing.length || errors.length) {
      const sec = h('div', { class: 'rail-section' });
      sec.append(h('div', { class: 'rail-section-title' }, icon('alert'), h('span', { text: '缺失与告警' })));
      if (missing.length) {
        sec.append(
          h(
            'div',
            { class: 'missing-list' },
            missing.map((m) => h('span', { class: 'missing-chip', text: String(m) })),
          ),
        );
      }
      if (errors.length) {
        const list = h('div', { class: 'diag-list', style: 'margin-top:6px' });
        errors.forEach((e) => list.append(h('div', { class: 'diag-item', text: String(e) })));
        sec.append(list);
      }
      body.append(sec);
    }

    const rawSec = h('div', { class: 'rail-section' });
    rawSec.append(h('div', { class: 'rail-section-title' }, icon('chat'), h('span', { text: '模型原始输出' })));
    rawSec.append(
      collapseBlock({
        label: '展开 raw_answer',
        content: h('pre', { text: result.raw_answer || '（无）' }),
        className: 'raw-details',
      }),
    );
    if (result.validation_scope) {
      rawSec.append(h('div', { class: 'context-note', text: result.validation_scope }));
    }
    body.append(rawSec);
  }

  // ---------------------------------------------------------------- enhance

  function renderEnhance() {
    const panel = $('#enhance-panel');
    const e = state.enhance;
    if (!e.open) {
      panel.hidden = true;
      panel.replaceChildren();
      return;
    }
    panel.hidden = false;
    panel.replaceChildren();
    const head = h(
      'div',
      { class: 'enhance-head' },
      icon('sparkles'),
      h('span', { text: '提示词增强 · 预览' }),
      e.model ? h('span', { class: 'enhance-model', text: e.model }) : null,
    );
    panel.append(head);
    panel.append(h('div', { class: 'enhance-orig' }, h('b', { text: '原问题：' }), e.original));
    if (e.loading) {
      panel.append(h('div', { class: 'enhance-loading' }, h('span', { class: 'phase-spinner' }), h('span', { text: '正在优化提示词…' })));
      const actions = h('div', { class: 'enhance-actions' });
      actions.append(
        h(
          'button',
          {
            class: 'btn btn-ghost',
            type: 'button',
            onClick: () => {
              if (state.enhanceAbort) state.enhanceAbort.abort();
              closeEnhance();
            },
          },
          '取消',
        ),
      );
      panel.append(actions);
      return;
    }
    const area = h('textarea', { rows: '3', 'aria-label': '增强后的问题' });
    area.value = e.enhanced;
    area.addEventListener('input', () => { e.enhanced = area.value; });
    panel.append(area);
    if (e.notes && e.notes.length) {
      const notes = h('div', { class: 'enhance-notes' });
      e.notes.forEach((note) => notes.append(h('span', { class: 'note-chip', text: note })));
      panel.append(notes);
    }
    const actions = h('div', { class: 'enhance-actions' });
    actions.append(
      h('button', { class: 'btn btn-primary', type: 'button', onClick: adoptEnhance }, icon('check'), '采用增强'),
      h(
        'button',
        { class: 'btn', type: 'button', onClick: () => requestEnhance(state.enhance.original) },
        icon('refresh'),
        '重新增强',
      ),
      h('button', { class: 'btn btn-ghost', type: 'button', onClick: () => closeEnhance() }, '放弃'),
    );
    panel.append(actions);
  }

  function closeEnhance(silent = false) {
    if (state.enhanceAbort) {
      try { state.enhanceAbort.abort(); } catch { /* ignore */ }
      state.enhanceAbort = null;
    }
    if (!state.enhance.open) return;
    state.enhance = { open: false, loading: false, original: '', enhanced: '', notes: [], model: '', latency_ms: null };
    if (!silent) renderEnhance();
    updateComposer();
  }

  async function requestEnhance(useText) {
    if (state.enhance.loading || state.loading) return;
    const input = $('#question-input');
    const draft = String(useText !== undefined ? useText : input.value).trim();
    if (!draft) {
      toast('先输入一个问题，再使用提示词增强');
      input.focus();
      return;
    }
    if (state.meta && !state.meta.config_ok) {
      toast('尚未配置模型连接，请先到设置页填写');
      setView('settings');
      return;
    }
    const controller = new AbortController();
    state.enhanceAbort = controller;
    state.enhance = { open: true, loading: true, original: draft, enhanced: '', notes: [], model: '', latency_ms: null };
    renderEnhance();
    updateComposer();
    try {
      const res = await api('/api/enhance', { method: 'POST', body: JSON.stringify({ draft }), signal: controller.signal });
      if (state.enhanceAbort !== controller) return;
      state.enhance = {
        open: true,
        loading: false,
        original: draft,
        enhanced: res.enhanced || draft,
        notes: res.notes || [],
        model: res.model || '',
        latency_ms: res.latency_ms,
      };
    } catch (err) {
      if (err && err.name === 'AbortError') return;
      state.enhance = { open: false, loading: false, original: '', enhanced: '', notes: [], model: '', latency_ms: null };
      toast(err.message || '提示词增强失败');
    } finally {
      if (state.enhanceAbort === controller) state.enhanceAbort = null;
      renderEnhance();
      updateComposer();
    }
  }

  function adoptEnhance() {
    const value = String(state.enhance.enhanced || '').trim();
    if (!value) return;
    const input = $('#question-input');
    state.enhanceUndo = { previous: input.value, applied: value };
    input.value = value;
    saveDraft(value);
    autosize();
    updateCharCount();
    state.enhance = { open: false, loading: false, original: '', enhanced: '', notes: [], model: '', latency_ms: null };
    renderEnhance();
    updateComposer();
    input.focus();
    toast('已应用增强，可点击「撤销增强」恢复');
  }

  function undoEnhance() {
    if (!state.enhanceUndo) return;
    const restored = state.enhanceUndo.previous || '';
    $('#question-input').value = restored;
    saveDraft(restored);
    state.enhanceUndo = null;
    autosize();
    updateCharCount();
    updateComposer();
    $('#question-input').focus();
    toast('已恢复增强前的问题');
  }

  // ---------------------------------------------------------------- composer

  function autosize() {
    const input = $('#question-input');
    if (!input) return;
    input.style.height = 'auto';
    input.style.height = `${Math.min(input.scrollHeight || 26, 200)}px`;
  }

  function updateCharCount() {
    const input = $('#question-input');
    const max = (state.meta && state.meta.max_question_chars) || 4000;
    $('#char-count').textContent = `${input.value.length} / ${max}`;
  }

  function updateComposer() {
    const input = $('#question-input');
    if (!input) return;
    const send = $('#send-btn');
    const enhanceBtn = $('#enhance-btn');
    const undo = $('#undo-enhance');
    const hasText = input.value.trim().length > 0;
    send.disabled = state.loading ? false : !hasText;
    send.title = state.loading ? '停止等待' : '发送（Enter）';
    send.setAttribute('aria-label', state.loading ? '停止等待' : '发送问题');
    $('#composer').classList.toggle('is-loading', state.loading);
    enhanceBtn.disabled = state.loading || state.enhance.loading;
    undo.hidden = !state.enhanceUndo || state.loading;
    updateCharCount();
  }

  function startTimer() {
    if (state.timer) return;
    state.timer = setInterval(() => {
      const nodes = $$('[data-elapsed-start]');
      if (!nodes.length) return;
      for (const node of nodes) {
        const started = Number(node.dataset.elapsedStart);
        if (Number.isFinite(started)) node.textContent = `${((performance.now() - started) / 1000).toFixed(1)}s`;
      }
    }, 100);
  }

  function saveDraft(value) {
    try {
      const text = String(value === undefined || value === null ? '' : value);
      if (text) localStorage.setItem(DRAFT_KEY, text);
      else localStorage.removeItem(DRAFT_KEY);
    } catch { /* storage may be unavailable */ }
  }

  function restoreDraft() {
    try {
      const text = localStorage.getItem(DRAFT_KEY);
      if (!text) return;
      const input = $('#question-input');
      const max = (state.meta && state.meta.max_question_chars) || 4000;
      input.value = text.slice(0, max);
    } catch { /* ignore */ }
  }

  function stopRequest() {
    const turnId = state.activeTurnId;
    if (turnId) {
      fetch(`/api/ask/${encodeURIComponent(turnId)}/cancel`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        keepalive: true,
      }).catch(() => {});
    }
    if (state.abortController) state.abortController.abort();
  }

  async function consumeSSE(response, onEvent) {
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    const flush = (block) => {
      for (const line of block.split('\n')) {
        if (!line.startsWith('data:')) continue;
        const payload = line.slice(5).trim();
        if (!payload) continue;
        try { onEvent(JSON.parse(payload)); } catch { /* ignore malformed event */ }
      }
    };
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let idx = buffer.indexOf('\n\n');
      while (idx >= 0) {
        flush(buffer.slice(0, idx));
        buffer = buffer.slice(idx + 2);
        idx = buffer.indexOf('\n\n');
      }
    }
    buffer += decoder.decode();
    if (buffer.trim()) flush(buffer);
  }

  async function submitQuestion(raw) {
    const question = String(raw !== undefined ? raw : $('#question-input').value).trim();
    if (!question || state.loading) return;
    if (state.meta && !state.meta.config_ok) {
      toast('尚未配置模型连接，请先到设置页填写');
      setView('settings');
      return;
    }
    if (state.activeHistoryId) {
      state.activeHistoryId = null;
      state.turns = [];
      renderHistory();
    }
    const turn = {
      question,
      loading: true,
      phase: 'retrieve',
      detail: '',
      started: performance.now(),
      result: null,
      error: null,
      cancelled: false,
    };
    state.turns.push(turn);
    const input = $('#question-input');
    input.value = '';
    saveDraft('');
    autosize();
    state.enhanceUndo = null;
    closeEnhance(true);
    state.loading = true;
    state.activeTurnId = null;
    state.abortController = new AbortController();
    renderSuggestions();
    renderThread({ animateLast: true });
    startTimer();
    updateComposer();
    scrollThread(true);

    try {
      const response = await fetch('/api/ask', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question }),
        signal: state.abortController.signal,
      });
      if (!response.ok) {
        let detail = `请求失败（HTTP ${response.status}）`;
        try {
          const data = await response.json();
          if (typeof data.detail === 'string') detail = data.detail;
        } catch { /* ignore */ }
        throw new Error(detail);
      }
      await consumeSSE(response, (event) => {
        if (event.turn_id) state.activeTurnId = event.turn_id;
        if (event.type === 'phase') {
          turn.phase = event.phase;
          turn.detail = event.detail || '';
          if (!updateLoadingTurn(turn)) renderThread();
          scrollThread();
        } else if (event.type === 'result') {
          turn.loading = false;
          turn.result = event.result;
        } else if (event.type === 'cancelled') {
          turn.loading = false;
          turn.cancelled = true;
        } else if (event.type === 'error') {
          turn.loading = false;
          turn.error = { message: event.message || '请求失败', detail: event.detail || '' };
        }
      });
      if (turn.loading) {
        turn.loading = false;
        turn.error = { message: '连接意外中断，请重试。', detail: '' };
      }
    } catch (err) {
      if (err && err.name === 'AbortError') {
        turn.loading = false;
        turn.cancelled = true;
      } else {
        turn.loading = false;
        turn.error = { message: (err && err.message) || '请求失败，请重试。', detail: '' };
      }
    } finally {
      const wasAway = !state.stickToBottom && Boolean(turn.result);
      state.loading = false;
      state.abortController = null;
      state.activeTurnId = null;
      renderThread({ animateLast: Boolean(turn.result) });
      if (wasAway) flashLatestUserMessage();
      updateCitationActive();
      updateComposer();
      scrollThread();
      if (turn.result) loadHistory();
      input.focus();
    }
  }

  // -------------------------------------------------------------------- eval

  function renderLoadingBlock(text) {
    return h(
      'div',
      { class: 'panel' },
      h('div', { class: 'eval-empty' }, h('span', { class: 'phase-spinner', style: 'display:inline-block;vertical-align:-2px;margin-right:8px;color:var(--accent)' }), text),
    );
  }

  async function loadEval() {
    const root = $('#eval-root');
    if (!state.evalData) root.replaceChildren(renderLoadingBlock('正在读取评测摘要…'));
    try {
      state.evalData = await api('/api/eval');
    } catch (err) {
      root.replaceChildren(
        h(
          'div',
          { class: 'panel' },
          h('div', { class: 'eval-empty', text: `无法读取评测摘要：${err.message || '请求失败'}` }),
        ),
      );
      return;
    }
    renderEval();
  }

  function deltaPp(before, after, lowerIsBetter = false) {
    if (typeof before !== 'number' || typeof after !== 'number' || !isFinite(before) || !isFinite(after)) return null;
    const d = (after - before) * 100;
    if (Math.abs(d) < 0.05) return { text: '持平', cls: 'flat' };
    const good = lowerIsBetter ? d < 0 : d > 0;
    return { text: `${d > 0 ? '+' : ''}${d.toFixed(1)} pp`, cls: good ? 'good' : 'bad' };
  }

  function statCard(label, value, ratioText, delta, deltaLabel) {
    const sub = h('div', { class: 'stat-sub' });
    if (ratioText) sub.append(h('span', { text: ratioText }));
    if (delta) sub.append(h('span', { class: `delta ${delta.cls}`, text: `${deltaLabel} ${delta.text}` }));
    return h(
      'div',
      { class: 'stat-card' },
      h('div', { class: 'stat-label', text: label }),
      h('div', { class: 'stat-value', text: value }),
      sub,
    );
  }

  function renderEval() {
    const root = $('#eval-root');
    root.replaceChildren();
    const data = state.evalData || {};
    const history = data.history || [];
    if (!history.length) {
      root.append(
        h('div', { class: 'page-head' }, h('h1', { text: '评测' }), h('p', { text: '还没有可读取的评测摘要。' })),
        h('div', { class: 'panel' }, h('div', { class: 'eval-empty', text: '请运行评测脚本生成 eval_summary.json。' })),
      );
      return;
    }
    const current = data.current || history[history.length - 1];
    const baseline = history[0];
    const all = current.all || {};
    const baseAll = baseline.all || {};

    root.append(
      h(
        'div',
        { class: 'page-head' },
        h('h1', { text: '评测结果' }),
        h('p', {
          text: '120 题冻结题库（50 单跳 / 20 多跳 / 20 表格时序 / 30 不可答）上的可复现评测；数字来自仓库内已提交的实验摘要，不是实时测量。',
        }),
      ),
    );

    const stats = h('div', { class: 'stat-grid' });
    stats.append(
      statCard(
        '答案准确率',
        fmtPct(all.answer_accuracy),
        `${all.answer_correct ?? '—'}/${all.n_answerable ?? '—'} 可答题`,
        deltaPp(baseAll.answer_accuracy, all.answer_accuracy),
        '较基线',
      ),
      statCard(
        '过度拒答率',
        fmtPct(all.over_refusal_rate),
        `${all.over_refusal_count ?? '—'}/${all.n_answerable ?? '—'} 可答题`,
        deltaPp(baseAll.over_refusal_rate, all.over_refusal_rate, true),
        '较基线',
      ),
      statCard(
        '引用校验通过率',
        fmtPct(all.citation_valid_rate),
        `${all.citation_valid_citations ?? '—'}/${all.citation_proposed ?? '—'} 条引用`,
        deltaPp(baseAll.citation_valid_rate, all.citation_valid_rate),
        '较基线',
      ),
      statCard(
        '不可答拒答率',
        fmtPct(all.refusal_accuracy),
        `${all.refusal_correct ?? '—'}/${all.n_unanswerable ?? '—'} 不可答题`,
        deltaPp(baseAll.refusal_accuracy, all.refusal_accuracy),
        '较基线',
      ),
    );
    root.append(stats);

    // experiment comparison table
    const panelTable = h('div', { class: 'panel' });
    panelTable.append(
      h(
        'div',
        { class: 'panel-head' },
        h('h2', { text: '预注册实验对比' }),
        h('span', { class: 'panel-meta', text: `当前展示：${current.label}` }),
      ),
    );
    const wrap = h('div', { class: 'table-wrap' });
    const table = h('table', { class: 'data' });
    const thead = h('thead');
    thead.append(
      h(
        'tr',
        null,
        h('th', { text: '实验' }),
        h('th', { text: '模型' }),
        h('th', { text: '答案准确率' }),
        h('th', { text: '过度拒答率' }),
        h('th', { text: '引用校验' }),
        h('th', { text: '不可答拒答率' }),
      ),
    );
    table.append(thead);
    const tbody = h('tbody');
    for (const item of history) {
      const a = item.all || {};
      const isCurrent = item === current;
      const row = h('tr', { class: isCurrent ? 'is-current' : '' });
      row.append(
        h('td', { class: 'label-cell', text: item.label }),
        h('td', { class: 'model-cell', title: item.model || '', text: shortModel(item.model) }),
        h('td', { text: fmtPct(a.answer_accuracy) }),
        h('td', { text: fmtPct(a.over_refusal_rate) }),
        h('td', { text: fmtPct(a.citation_valid_rate) }),
        h('td', { text: fmtPct(a.refusal_accuracy) }),
      );
      tbody.append(row);
    }
    table.append(tbody);
    wrap.append(table);
    panelTable.append(wrap);
    panelTable.append(
      h('div', {
        class: 'footnote',
        text: '准确率、过度拒答率按 90 道可答题计；引用校验通过率按模型提出的引用条数计；不可答拒答率按 30 道不可答题计。',
      }),
    );
    root.append(panelTable);

    // by-type bars for the current summary
    const panelTypes = h('div', { class: 'panel' });
    panelTypes.append(
      h(
        'div',
        { class: 'panel-head' },
        h('h2', { text: '题目类型表现' }),
        h('span', { class: 'panel-meta', text: current.label }),
      ),
    );
    const bars = h('div', { class: 'bars' });
    for (const type of data.types || []) {
      const metric = (current.by_type && current.by_type[type.key]) || {};
      const isUnanswerable = type.key === 'unanswerable';
      const rate = isUnanswerable ? metric.refusal_accuracy : metric.answer_accuracy;
      const valueLabel = isUnanswerable ? '拒答准确率' : '答案准确率';
      const row = h('div', { class: 'bar-row', title: `${type.label} · ${valueLabel}` });
      row.append(
        h(
          'div',
          { class: 'bar-name' },
          type.label,
          h('span', { class: 'n', text: metric.n !== undefined ? `n=${metric.n}` : '' }),
        ),
      );
      const track = h('div', { class: 'bar-track' });
      const fill = h('div', { class: 'bar-fill' });
      const pct = typeof rate === 'number' && isFinite(rate) ? Math.max(0, Math.min(1, rate)) * 100 : 0;
      fill.style.width = `${pct}%`;
      track.append(fill);
      row.append(track, h('div', { class: 'bar-value', text: fmtPct(rate) }));
      bars.append(row);
    }
    panelTypes.append(bars);
    panelTypes.append(
      h('div', {
        class: 'footnote',
        text: '不可答题展示拒答准确率；其余类型展示答案准确率。表格/时序与多跳题是当前主要误差来源，详见 real_datasheet_qa/failure_analysis.md。',
      }),
    );
    root.append(panelTypes);
  }

  // ---------------------------------------------------------------- settings

  function settingsDraftFrom(data) {
    return {
      base_url: data.base_url || '',
      model: data.model || '',
      api_key: '',
      input_price: data.input_price || '0',
      output_price: data.output_price || '0',
      timeout_s: data.timeout_s || '30',
    };
  }

  function settingsDirty() {
    if (!state.settings) return false;
    const base = state.settingsSnapshot || settingsDraftFrom(state.settings);
    const draft = state.settingsDraft || base;
    return ['base_url', 'model', 'api_key', 'input_price', 'output_price', 'timeout_s'].some(
      (key) => String(draft[key] ?? '') !== String(base[key] ?? ''),
    );
  }

  function updateSettingsDirtyUI() {
    const root = $('#settings-root');
    if (!root) return;
    const dirty = settingsDirty();
    const hint = root.querySelector('#settings-dirty');
    if (hint) hint.hidden = !dirty;
    const reset = root.querySelector('#settings-reset');
    if (reset) reset.disabled = !dirty;
  }

  function formatBuiltAt(value) {
    if (!value) return '—';
    const text = String(value).replace('T', ' ').replace(/(\.\d+)?(\+00:00|Z)$/, '');
    return `${text.slice(0, 16)} UTC`;
  }

  async function loadSettings() {
    const root = $('#settings-root');
    root.replaceChildren(renderLoadingBlock('正在读取配置…'));
    try {
      state.settings = await api('/api/settings');
    } catch (err) {
      root.replaceChildren(
        h('div', { class: 'panel' }, h('div', { class: 'eval-empty', text: `无法读取配置：${err.message || '请求失败'}` })),
      );
      return;
    }
    state.settingsDraft = settingsDraftFrom(state.settings);
    state.settingsSnapshot = settingsDraftFrom(state.settings);
    state.settingsErrors = {};
    state.settingsStatus = null;
    renderSettings();
  }

  function setFieldError(container, message) {
    if (!message) return;
    container.append(h('div', { class: 'field-error', text: message }));
  }

  function renderSettings() {
    const root = $('#settings-root');
    root.replaceChildren();
    const draft = state.settingsDraft || settingsDraftFrom(state.settings || {});
    const errors = state.settingsErrors || {};
    const saved = state.settings || {};

    root.append(
      h(
        'div',
        { class: 'page-head' },
        h('h1', { text: '设置' }),
        h('p', { text: '连接本地 OpenAI 兼容网关。修改会写回仓库根目录的 .env；API Key 只保存在本机，页面不会回显。' }),
      ),
    );

    const form = h('div', { class: 'form-card' });
    const connectionSection = h('div', { class: 'form-section' });
    connectionSection.append(
      h(
        'div',
        { class: 'form-section-head' },
        h('h2', { text: '模型连接' }),
        h('p', { text: '与本地 OpenAI 兼容网关的连接参数；保存后立即生效，API Key 不会回显。' }),
      ),
    );
    const billingSection = h('div', { class: 'form-section' });
    billingSection.append(
      h(
        'div',
        { class: 'form-section-head' },
        h('h2', { text: '计费与超时' }),
        h('p', { text: '可选：用于成本估算与单次请求超时，不影响检索与引用校验口径。' }),
      ),
    );

    const makeField = (name, label, opt, inputEl, hint, errorKey) => {
      const ctl = h('div', { class: 'field-ctl' });
      ctl.append(inputEl);
      if (hint) ctl.append(h('div', { class: 'field-hint', text: hint }));
      setFieldError(ctl, errors[errorKey || name]);
      const wrap = h(
        'div',
        { class: 'field', 'data-field': name },
        h('div', { class: 'field-label' }, h('span', { text: label }), opt ? h('span', { class: 'opt', text: opt }) : null),
        ctl,
      );
      return wrap;
    };

    const bind = (input, key) => {
      input.addEventListener('input', () => {
        if (!state.settingsDraft) state.settingsDraft = settingsDraftFrom(state.settings || {});
        state.settingsDraft[key] = input.value;
        if (state.settingsErrors[key]) {
          delete state.settingsErrors[key];
          input.classList.remove('is-invalid');
          const errNode = input.parentElement.querySelector('.field-error');
          if (errNode) errNode.remove();
        }
        if (state.settingsStatus) {
          state.settingsStatus = null;
          const statusNode = root.querySelector('#settings-status');
          if (statusNode) statusNode.replaceChildren();
        }
        updateSettingsDirtyUI();
        if (key === 'base_url' || key === 'model') updateComposerModelFromDraft();
      });
    };

    const updateComposerModelFromDraft = () => { /* reserved: model chip updates only after save */ };

    const baseUrl = h('input', {
      class: `field-input mono${errors.base_url ? ' is-invalid' : ''}`,
      type: 'text',
      value: draft.base_url,
      placeholder: 'http://127.0.0.1:3424/v1',
      spellcheck: 'false',
      autocomplete: 'off',
    });
    bind(baseUrl, 'base_url');
    connectionSection.append(
      makeField('base_url', '本地路由地址', 'LLM_BASE_URL', baseUrl, 'OpenAI 兼容接口的基础地址，末尾带 /v1。'),
    );

    const model = h('input', {
      class: `field-input mono${errors.model ? ' is-invalid' : ''}`,
      type: 'text',
      value: draft.model,
      placeholder: '例如 group/claude-chain',
      spellcheck: 'false',
      autocomplete: 'off',
    });
    bind(model, 'model');
    connectionSection.append(
      makeField('model', '模型 / 路由组', 'LLM_MODEL', model, '用于问答与提示词增强的模型名称或路由组。'),
    );

    const keyInput = h('input', {
      class: `field-input mono${errors.api_key ? ' is-invalid' : ''}`,
      type: 'password',
      value: draft.api_key || '',
      placeholder: saved.api_key_set ? '已配置 · 留空保持不变' : '请输入 API Key',
      autocomplete: 'new-password',
      spellcheck: 'false',
    });
    bind(keyInput, 'api_key');
    connectionSection.append(
      makeField(
        'api_key',
        'API Key',
        'LLM_API_KEY',
        keyInput,
        '只保存在本机 .env，不会通过接口返回；留空表示保持现有 Key 不变。',
      ),
    );
    form.append(connectionSection);

    const numbers = h('div', { class: 'field' });
    numbers.append(h('div', { class: 'field-label' }, h('span', { text: '单价与超时' }), h('span', { class: 'opt', text: '可选' })));
    const grid = h('div', { class: 'field-grid' });
    const makeMini = (key, label, placeholder, errorKey) => {
      const ctl = h('div');
      ctl.append(h('span', { class: 'mini-label', text: label }));
      const input = h('input', {
        class: `field-input mono${errors[errorKey] ? ' is-invalid' : ''}`,
        type: 'text',
        inputmode: 'decimal',
        value: draft[key] || '',
        placeholder,
        autocomplete: 'off',
      });
      bind(input, key);
      ctl.append(input);
      setFieldError(ctl, errors[errorKey]);
      return ctl;
    };
    grid.append(
      makeMini('input_price', '输入单价 / 1M tokens', '0', 'input_price'),
      makeMini('output_price', '输出单价 / 1M tokens', '0', 'output_price'),
      makeMini('timeout_s', '请求超时（秒）', '30', 'timeout_s'),
    );
    numbers.append(grid);
    billingSection.append(numbers);
    form.append(billingSection);

    if (errors._form) form.append(h('div', { class: 'form-banner', text: errors._form }));

    const saveBtn = h('button', { class: 'btn btn-primary', type: 'button' }, icon('check'), '保存配置');
    const testBtn = h('button', { class: 'btn', type: 'button' }, icon('refresh'), '测试连接');
    const dirty = settingsDirty();
    const resetBtn = h(
      'button',
      { class: 'btn btn-ghost', type: 'button', id: 'settings-reset', disabled: !dirty },
      icon('undo'),
      '还原为已保存',
    );
    const dirtyHint = h('span', { class: 'dirty-hint', id: 'settings-dirty', hidden: !dirty }, '有未保存修改');
    const statusNode = h('span', { class: 'form-status', id: 'settings-status' });
    if (state.settingsStatus) {
      statusNode.classList.add(state.settingsStatus.ok ? 'is-ok' : 'is-bad');
      statusNode.append(icon(state.settingsStatus.ok ? 'check' : 'x-circle'), h('span', { text: state.settingsStatus.text }));
    }
    saveBtn.addEventListener('click', () => saveSettings(saveBtn, testBtn));
    testBtn.addEventListener('click', () => testSettings(testBtn, saveBtn));
    resetBtn.addEventListener('click', () => {
      if (!settingsDirty()) return;
      state.settingsDraft = settingsDraftFrom(state.settingsSnapshot || state.settings || {});
      state.settingsErrors = {};
      state.settingsStatus = null;
      renderSettings();
    });
    form.append(h('div', { class: 'form-actions' }, saveBtn, testBtn, resetBtn, dirtyHint, statusNode));
    root.append(form);

    root.append(h('div', { class: 'sec-title', text: '运行环境' }));
    const info = h('div', { class: 'info-card' });
    info.append(
      h('b', { text: '隐私与安全' }),
      h('br'),
      '配置只写入本机 .env；API Key 不会回传到浏览器。页面默认仅监听 127.0.0.1 且没有鉴权，请勿暴露到公网。',
    );
    const meta = state.meta || {};
    const kv = h('div', { class: 'kv-inline' });
    const addInfo = (label, value) => kv.append(h('span', null, `${label}：`, h('b', { text: value })));
    addInfo('本地索引', meta.index_ready ? '已就绪' : '未构建');
    addInfo('模型连接', saved.config_ok ? '已配置' : '未配置');
    addInfo('最近问答', `${state.history.length} 条`);
    addInfo('浏览器 UI', '127.0.0.1 本机服务');
    info.append(kv);
    const kb = meta.knowledge_base || {};
    const kbBox = h('div', { class: 'kb-block' });
    kbBox.append(h('b', { text: '知识库快照' }));
    if (kb.available) {
      const kbGrid = h('div', { class: 'kb-grid' });
      const cell = (label, value) => kbGrid.append(h('div', { class: 'kb-cell' }, label, h('b', { text: value })));
      cell('文档', `${kb.documents}`);
      cell('页数', `${kb.pages}`);
      cell('分块', `${kb.chunks}`);
      cell('构建时间', formatBuiltAt(kb.built_at));
      if (kb.pdf_dir_configured && typeof kb.missing_pdfs === 'number') {
        cell('缺失源 PDF', `${kb.missing_pdfs} / ${kb.manifest_documents ?? kb.documents}`);
      }
      kbBox.append(kbGrid);
      let kbNote = '只读快照：网页不提供上传、删除、重建索引或修改检索参数；重建请运行 ingest.py 命令。';
      if (kb.missing_pdfs > 0) {
        kbNote = `有 ${kb.missing_pdfs} 份源 PDF 未在配置目录找到（不影响已构建索引的使用）。${kbNote}`;
      }
      kbBox.append(h('div', { class: 'kb-note', text: kbNote }));
    } else {
      kbBox.append(h('div', { class: 'kb-note', text: `不可用：${kb.reason || '索引尚未构建'}` }));
    }
    const check = kb.check;
    if (check && Array.isArray(check.checks)) {
      const fails = check.checks.filter((item) => item.status === 'fail');
      const warns = check.checks.filter((item) => item.status === 'warn');
      const checkBox = h('div', { class: `kb-check ${check.ok ? 'is-ok' : 'is-bad'}` });
      checkBox.append(
        h(
          'div',
          { class: 'kb-check-head' },
          icon(check.ok ? 'shield-check' : 'shield-alert'),
          h('span', { text: `一致性检查：${check.ok ? '通过' : '未通过'}` }),
          h('span', { class: 'kb-check-detail', text: `（${check.checks.length} 项，${warns.length} 项提示${fails.length ? `，${fails.length} 项失败` : ''}）` }),
        ),
      );
      fails.concat(warns).slice(0, 3).forEach((item) => {
        checkBox.append(
          h('div', { class: 'kb-check-detail', text: `${item.status === 'fail' ? '失败' : '提示'} · ${item.name}：${item.detail}` }),
        );
      });
      checkBox.append(
        h(
          'div',
          { class: 'kb-check-detail' },
          '只读检查，不自动修复；深入校验（PDF SHA-256）：',
          h('code', { class: 'kb-code', text: meta.kb_check_command || 'python real_datasheet_qa/kb_check.py --deep' }),
        ),
      );
      kbBox.append(checkBox);
    }
    info.append(kbBox);
    root.append(info);

    const info2 = h('div', { class: 'info-card' });
    info2.append(
      h('b', { text: '界面说明' }),
      h('br'),
      '最近问答保存在本地 index/recent_qa/history.json（最多 12 条，可重命名、置顶、搜索），每问另写结构化 trace 到 index/recent_qa/qa_trace.jsonl；均已被 .gitignore 忽略，不会上传到外部服务。',
    );
    root.append(info2);
  }

  function readSettingsDraft() {
    const draft = state.settingsDraft || settingsDraftFrom(state.settings || {});
    return {
      base_url: String(draft.base_url || '').trim(),
      model: String(draft.model || '').trim(),
      api_key: String(draft.api_key || '').trim(),
      input_price: String(draft.input_price ?? '').trim(),
      output_price: String(draft.output_price ?? '').trim(),
      timeout_s: String(draft.timeout_s ?? '').trim(),
    };
  }

  function setButtonBusy(btn, busy, label) {
    if (!btn) return;
    btn.disabled = busy;
    btn.classList.toggle('is-busy', busy);
    if (busy) {
      if (!btn.dataset.label) btn.dataset.label = btn.textContent.trim();
      btn.replaceChildren(h('span', { class: 'btn-spinner' }), h('span', { text: label || '处理中…' }));
    } else if (btn.dataset.label) {
      btn.textContent = btn.dataset.label;
      delete btn.dataset.label;
    }
  }

  async function saveSettings(saveBtn, testBtn) {
    state.settingsErrors = {};
    state.settingsStatus = null;
    setButtonBusy(saveBtn, true, '保存中…');
    if (testBtn) testBtn.disabled = true;
    try {
      const res = await api('/api/settings', { method: 'PUT', body: readSettingsDraft() });
      if (!res.ok) {
        state.settingsErrors = res.errors || {};
        state.settingsStatus = { ok: false, text: '保存失败，请检查标红的字段' };
        renderSettings();
        toast('保存失败，请检查字段');
        return;
      }
      state.settings = res.settings;
      state.settingsDraft = settingsDraftFrom(res.settings);
      state.settingsSnapshot = settingsDraftFrom(res.settings);
      state.settingsStatus = { ok: true, text: '已保存并生效' };
      await refreshMeta();
      renderSettings();
      toast('设置已保存');
    } catch (err) {
      state.settingsStatus = { ok: false, text: err.message || '保存失败' };
      renderSettings();
    }
  }

  async function testSettings(testBtn, saveBtn) {
    state.settingsErrors = {};
    state.settingsStatus = null;
    setButtonBusy(testBtn, true, '测试中…');
    if (saveBtn) saveBtn.disabled = true;
    try {
      const res = await api('/api/settings/test', { method: 'POST', body: readSettingsDraft() });
      state.settingsErrors = res.errors || {};
      state.settingsStatus = { ok: Boolean(res.ok), text: res.message || (res.ok ? '连接成功' : '连接失败') };
    } catch (err) {
      state.settingsStatus = { ok: false, text: err.message || '测试连接失败' };
    }
    renderSettings();
  }

  // ------------------------------------------------------------------ events

  function bindEvents() {
    $('#new-chat').addEventListener('click', newChat);
    $('#clear-history').addEventListener('click', clearHistory);
    const historySearch = $('#history-search');
    if (historySearch) {
      historySearch.addEventListener('input', () => {
        state.historyQuery = historySearch.value;
        renderHistory();
      });
    }
    $('#theme-toggle').addEventListener('click', toggleTheme);
    $$('.nav-item, .mobile-nav-btn').forEach((btn) => {
      btn.addEventListener('click', () => setView(btn.dataset.view));
    });

    const input = $('#question-input');
    input.addEventListener('input', () => { autosize(); updateComposer(); saveDraft(input.value); });
    input.addEventListener('keydown', (ev) => {
      if (ev.key !== 'Enter') return;
      if (ev.shiftKey) return;
      if (ev.isComposing || ev.keyCode === 229) return;
      ev.preventDefault();
      if (!state.loading) submitQuestion(input.value);
    });

    const thread = $('#thread');
    thread.addEventListener(
      'scroll',
      () => { state.stickToBottom = threadNearBottom(thread); },
      { passive: true },
    );

    $('#rail-backdrop').addEventListener('click', closeRail);
    $('#rail').addEventListener('keydown', (ev) => {
      if (ev.key !== 'Tab' || !state.rail.open || !isRailOverlay()) return;
      const items = railFocusables();
      if (!items.length) {
        ev.preventDefault();
        $('#rail').focus();
        return;
      }
      const first = items[0];
      const last = items[items.length - 1];
      const active = document.activeElement;
      if (ev.shiftKey && (active === first || active === $('#rail'))) {
        ev.preventDefault();
        last.focus();
      } else if (!ev.shiftKey && active === last) {
        ev.preventDefault();
        first.focus();
      }
    });
    window.addEventListener('resize', () => {
      if (state.rail.open) syncRailModal();
    });
    window.addEventListener('beforeunload', (ev) => {
      if (!settingsDirty()) return;
      ev.preventDefault();
      ev.returnValue = '';
    });

    $('#send-btn').addEventListener('click', () => {
      if (state.loading) stopRequest();
      else submitQuestion($('#question-input').value);
    });
    $('#enhance-btn').addEventListener('click', () => requestEnhance());
    $('#undo-enhance').addEventListener('click', undoEnhance);

    document.addEventListener('keydown', (ev) => {
      const mod = ev.metaKey || ev.ctrlKey;
      if (mod && ev.key.toLowerCase() === 'k') {
        ev.preventDefault();
        newChat();
      } else if (mod && ev.key.toLowerCase() === 'e') {
        if (state.view === 'ask') {
          ev.preventDefault();
          requestEnhance();
        }
      } else if (ev.key === 'Escape') {
        if (state.enhance.open) closeEnhance();
        else if (state.rail.open) closeRail();
      }
    });
  }

  function initPlatformLabels() {
    const isMac = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent || '');
    if (isMac) return;
    $$('kbd').forEach((node) => {
      if (node.textContent.includes('⌘')) node.textContent = node.textContent.replace('⌘', 'Ctrl ');
    });
  }

  function applyHash() {
    const raw = location.hash.replace(/^#/, '');
    if (!raw || raw === 'ask') {
      if (state.view !== 'ask') setView('ask');
      return;
    }
    if (raw === 'eval' || raw === 'settings') {
      if (state.view !== raw) setView(raw);
      return;
    }
    if (raw.startsWith('history=')) {
      const id = decodeURIComponent(raw.slice('history='.length));
      const item = state.history.find((entry) => entry.id === id);
      if (item) openHistory(item);
    }
  }

  async function init() {
    initTheme();
    initPlatformLabels();
    bindEvents();
    renderEnhance();
    updateComposer();
    try {
      const [meta, hist] = await Promise.all([api('/api/meta'), api('/api/history')]);
      state.meta = meta;
      state.history = hist.items || [];
    } catch (err) {
      toast(`无法连接本地服务：${err.message || ''}`);
    }
    renderSidebarStatus();
    renderSuggestions();
    renderSetupBanner();
    renderHistory();
    restoreDraft();
    autosize();
    updateComposer();
    applyHash();
    window.addEventListener('hashchange', applyHash);
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
