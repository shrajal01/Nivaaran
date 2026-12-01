const chat = document.getElementById('chat');
const form = document.getElementById('chatForm');
const question = document.getElementById('question');
const trace = document.getElementById('trace');
const sourceUsed = document.getElementById('sourceUsed');

function escapeHtml(s = '') {
  return s.replace(/[&<>'"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;' }[c]));
}

function formatText(s = '') {
  return escapeHtml(s).replace(/\n/g, '<br>');
}

function createAssistantBubble() {
  const wrap = document.createElement('div');
  wrap.className = 'message assistant';
  wrap.innerHTML = `<div class="avatar">AI</div><div class="bubble"><span class="stream-text">Thinking...</span></div>`;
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
  wrap.innerHTML = `<div class="avatar">AI</div><div class="bubble">${formatText(text)}${source ? `<div class="answer-source">Source: ${escapeHtml(source)}</div>` : ''}${citeHtml}</div>`;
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
  trace.innerHTML = '<div class="empty">Running LangGraph workflow...</div>';
  sourceUsed.textContent = 'Running';

  const btn = form.querySelector('button');
  btn.disabled = true;

  const bubble = createAssistantBubble();
  const textEl = bubble.querySelector('.stream-text');
  let fullText = '';

  try {
    const res = await fetch('/api/chat/stream', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question: q }),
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
          textEl.innerHTML = formatText(fullText);
          chat.scrollTop = chat.scrollHeight;
        } else if (data.type === 'done') {
          sourceUsed.textContent = data.source_used || 'done';
          const citations = data.citations || [];
          const citeHtml = citations.length
            ? `<div class="citations"><strong>Sources</strong><br>${citations.map(c => c.url ? `<a href="${escapeHtml(c.url)}" target="_blank" rel="noopener">${escapeHtml(c.title)}</a>` : escapeHtml(c.title)).join('<br>')}</div>`
            : '';
          bubble.innerHTML = `${formatText(fullText)}${data.source_used ? `<div class="answer-source">Source: ${escapeHtml(data.source_used)}</div>` : ''}${citeHtml}`;
          chat.scrollTop = chat.scrollHeight;
        } else if (data.type === 'error') {
          throw new Error(data.detail || 'Stream error');
        }
      }
    }
  } catch (e) {
    bubble.innerHTML = formatText(`Error: ${e.message}`);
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

document.querySelectorAll('.example').forEach(b =>
  b.addEventListener('click', () => askAgent(b.textContent.trim()))
);

const modal = document.getElementById('uploadModal');
document.getElementById('openUpload').onclick = () => modal.classList.remove('hidden');
document.getElementById('closeUpload').onclick = () => modal.classList.add('hidden');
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