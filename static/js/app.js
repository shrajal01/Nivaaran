const chat = document.getElementById('chat');
const form = document.getElementById('chatForm');
const question = document.getElementById('question');
const trace = document.getElementById('trace');
const sourceUsed = document.getElementById('sourceUsed');

let chatHistory = [];

function escapeHtml(s = '') {
  return s.replace(/[&<>'"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;' }[c]));
}

function renderMarkdown(md = '') {
  if (window.marked && window.DOMPurify) {
    marked.setOptions({ breaks: true, gfm: true });
    return DOMPurify.sanitize(marked.parse(md));
  }
  return escapeHtml(md).replace(/\n/g, '<br>');
}

function formatSourceLabel(src = '') {
  const labels = {
    private_kb: 'Private Company KB',
    web_search: 'External Web Search',
    ticket_escalated: 'IT Service Desk Ticket',
    direct: 'Direct Assistant',
  };
  return labels[src] || src;
}

function createAssistantBubble() {
  const wrap = document.createElement('div');
  wrap.className = 'message assistant';
  wrap.innerHTML = `<div class="avatar">NV</div><div class="bubble markdown-body"><span class="stream-text">Thinking...</span></div>`;
  chat.appendChild(wrap);
  chat.scrollTop = chat.scrollHeight;
  return wrap.querySelector('.bubble');
}

function addMessage(role, text, source = '', citations = []) {
  const wrap = document.createElement('div');
  wrap.className = `message ${role}`;
  const citeHtml = citations.length
    ? `<div class="citations"><strong>Sources</strong><br>${citations.map(c => c.url ? `<a href="${escapeHtml(c.url)}" target="_blank" rel="noopener">${escapeHtml(c.title)}</a>` : escapeHtml(c.title)).join('<br>')}</div>`
    : '';
  const bodyHtml = role === 'assistant' ? renderMarkdown(text) : escapeHtml(text).replace(/\n/g, '<br>');
  wrap.innerHTML = `<div class="avatar">NV</div><div class="bubble markdown-body">${bodyHtml}${source ? `<div class="answer-source">Outcome: ${escapeHtml(formatSourceLabel(source))}</div>` : ''}${citeHtml}</div>`;
  chat.appendChild(wrap);
  chat.scrollTop = chat.scrollHeight;
}

function renderTrace(items = []) {
  trace.innerHTML = items.length
    ? items.map(x => `<div class="trace-item">${escapeHtml(x)}</div>`).join('')
    : '<div class="empty">No trace.</div>';
}

function appendTraceStep(step) {
  if (trace.querySelector('.empty')) {
    trace.innerHTML = '';
  }
  const item = document.createElement('div');
  item.className = 'trace-item';
  item.textContent = step;
  trace.appendChild(item);
}

async function askAgent(q) {
  addMessage('user', q);
  question.value = '';
  trace.innerHTML = '<div class="empty">Running Nivaaran LangGraph workflow...</div>';
  sourceUsed.textContent = 'Running...';

  const btn = form.querySelector('button');
  btn.disabled = true;

  const bubble = createAssistantBubble();
  const textEl = bubble.querySelector('.stream-text');
  let fullText = '';

  const historySnapshot = [...chatHistory];

  try {
    const res = await fetch('/api/chat/stream', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question: q, history: historySnapshot }),
    });

    if (!res.ok || !res.body) {
      throw new Error('Streaming request failed');
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const events = buffer.split('\n\n');
      buffer = events.pop() || '';

      for (const rawEvent of events) {
        const line = rawEvent.trim();
        if (!line.startsWith('data: ')) continue;
        const data = JSON.parse(line.slice(6));

        if (data.type === 'trace') {
          appendTraceStep(data.step);
        } else if (data.type === 'token') {
          fullText += data.content;
          textEl.innerHTML = renderMarkdown(fullText);
          chat.scrollTop = chat.scrollHeight;
        } else if (data.type === 'done') {
          const outcome = formatSourceLabel(data.source_used || 'done');
          sourceUsed.textContent = outcome;
          const citations = data.citations || [];
          const citeHtml = citations.length
            ? `<div class="citations"><strong>Sources</strong><br>${citations.map(c => c.url ? `<a href="${escapeHtml(c.url)}" target="_blank" rel="noopener">${escapeHtml(c.title)}</a>` : escapeHtml(c.title)).join('<br>')}</div>`
            : '';
          bubble.innerHTML = `${renderMarkdown(fullText)}${data.source_used ? `<div class="answer-source">Outcome: ${escapeHtml(outcome)}</div>` : ''}${citeHtml}`;
          chat.scrollTop = chat.scrollHeight;

          chatHistory.push({ role: 'user', content: q });
          chatHistory.push({ role: 'assistant', content: fullText });
          if (chatHistory.length > 12) chatHistory = chatHistory.slice(-12);
        } else if (data.type === 'error') {
          throw new Error(data.detail || 'Stream error');
        }
      }
    }
  } catch (e) {
    bubble.innerHTML = escapeHtml(`Error: ${e.message}`);
    renderTrace(['Request failed']);
    sourceUsed.textContent = 'Error';
  } finally {
    btn.disabled = false;
  }
}

form.addEventListener('submit', e => {
  e.preventDefault();
  const q = question.value.trim();
  if (q) askAgent(q);
});

question.addEventListener('keydown', e => {
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault();
    const q = question.value.trim();
    if (q) askAgent(q);
  }
});

document.querySelectorAll('.example').forEach(b =>
  b.addEventListener('click', () => askAgent(b.textContent.trim()))
);

document.getElementById('newChatBtn').onclick = () => {
  chatHistory = [];
  chat.innerHTML = `
    <div class="message assistant">
      <div class="avatar">NV</div>
      <div class="bubble markdown-body">
        <strong>New session started.</strong>
        <p>Ask any IT support question or request a support ticket.</p>
      </div>
    </div>`;
  trace.innerHTML = '<div class="empty">No request yet.</div>';
  sourceUsed.textContent = '—';
};

// Upload Modal
const uploadModal = document.getElementById('uploadModal');
document.getElementById('openUpload').onclick = () => uploadModal.classList.remove('hidden');
document.getElementById('closeUpload').onclick = () => uploadModal.classList.add('hidden');
document.getElementById('uploadBtn').onclick = async () => {
  const file = document.getElementById('fileInput').files[0];
  const key = document.getElementById('adminKey').value;
  const status = document.getElementById('uploadStatus');
  if (!file) {
    status.textContent = 'Choose a file first.';
    return;
  }
  status.textContent = 'Indexing document...';
  const fd = new FormData();
  fd.append('file', file);
  try {
    const r = await fetch('/api/ingest', {
      method: 'POST',
      headers: { 'X-Admin-Key': key },
      body: fd,
    });
    const d = await r.json();
    if (!r.ok) throw new Error(d.detail || 'Upload failed');
    status.textContent = `Indexed ${d.file}: ${d.chunks} chunks.`;
  } catch (e) {
    status.textContent = `Error: ${e.message}`;
  }
};

// Audit & Tickets Modal
const auditModal = document.getElementById('auditModal');
const auditContent = document.getElementById('auditContent');
const tabTickets = document.getElementById('tabTickets');
const tabAudits = document.getElementById('tabAudits');

async function loadTickets() {
  tabTickets.classList.add('active');
  tabAudits.classList.remove('active');
  auditContent.innerHTML = 'Loading tickets...';
  try {
    const r = await fetch('/api/tickets');
    const data = await r.json();
    if (!data.tickets?.length) {
      auditContent.innerHTML = '<div class="empty">No support tickets raised yet.</div>';
      return;
    }
    auditContent.innerHTML = data.tickets.map(t => `
      <div class="audit-card">
        <div class="audit-top">
          <strong>${escapeHtml(t.ticket_id)} • ${escapeHtml(t.title)}</strong>
          <span class="badge-prio">${escapeHtml(t.priority)} | ${escapeHtml(t.status)}</span>
        </div>
        <div class="audit-meta">${escapeHtml(t.category)} • ${new Date(t.created_at).toLocaleString()}</div>
        <p>${escapeHtml(t.description)}</p>
      </div>
    `).join('');
  } catch (e) {
    auditContent.innerHTML = `Error: ${escapeHtml(e.message)}`;
  }
}

async function loadAudits() {
  tabAudits.classList.add('active');
  tabTickets.classList.remove('active');
  auditContent.innerHTML = 'Loading audit trail...';
  try {
    const r = await fetch('/api/audit');
    const data = await r.json();
    if (!data.audits?.length) {
      auditContent.innerHTML = '<div class="empty">No audit records yet.</div>';
      return;
    }
    auditContent.innerHTML = data.audits.map(a => `
      <div class="audit-card">
        <div class="audit-top">
          <strong>${escapeHtml(a.question)}</strong>
          <span class="badge-prio">${escapeHtml(formatSourceLabel(a.source_used))}</span>
        </div>
        <div class="audit-meta">${new Date(a.created_at).toLocaleString()}</div>
        <div class="audit-trace">${a.trace.map(s => escapeHtml(s)).join(' → ')}</div>
      </div>
    `).join('');
  } catch (e) {
    auditContent.innerHTML = `Error: ${escapeHtml(e.message)}`;
  }
}

document.getElementById('openAudit').onclick = () => {
  auditModal.classList.remove('hidden');
  loadTickets();
};
document.getElementById('closeAudit').onclick = () => auditModal.classList.add('hidden');
tabTickets.onclick = loadTickets;
tabAudits.onclick = loadAudits;