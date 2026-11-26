const transcript = document.querySelector('#transcript');
const form = document.querySelector('#composer');
const input = document.querySelector('#message');
const button = form.querySelector('button');
const status = document.querySelector('#status');
let messages = [];
let state = null;
let pending = false;

function addMessage(role, text) {
  const row = document.createElement('div');
  row.className = `message ${role}`;
  if (role === 'assistant') {
    const avatar = document.createElement('div');
    avatar.className = 'avatar';
    avatar.setAttribute('aria-hidden', 'true');
    const crest = document.createElement('div');
    crest.className = 'crest';
    avatar.append(crest);
    row.append(avatar);
  }
  const bubble = document.createElement('div');
  bubble.className = 'bubble';
  // Only local PDF links produced by the backend; everything else remains plain text.
  const sourceLink = /\[([^\]\n]+)\]\((\/artifacts\/data\/latentia\/documents\/[^\s)]+#page=\d+)\)/g;
  let offset = 0;
  for (const match of role === 'assistant' ? text.matchAll(sourceLink) : []) {
    bubble.append(document.createTextNode(text.slice(offset, match.index)));
    const link = document.createElement('a');
    link.textContent = match[1];
    link.href = match[2];
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    bubble.append(link);
    offset = match.index + match[0].length;
  }
  bubble.append(document.createTextNode(text.slice(offset)));
  row.append(bubble);
  transcript.append(row);
  transcript.scrollTop = transcript.scrollHeight;
  return row;
}

function resizeInput() {
  input.style.height = 'auto';
  input.style.height = `${Math.min(input.scrollHeight, 140)}px`;
}

input.addEventListener('input', resizeInput);
input.addEventListener('keydown', (event) => {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    if (!pending) form.requestSubmit();
  }
});

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  const message = input.value.trim();
  if (pending || !message) return;
  pending = true;
  button.disabled = true;
  input.disabled = true;
  status.className = '';
  status.textContent = 'The assistant is thinking…';
  const submitted = addMessage('user', message);
  input.value = '';
  resizeInput();
  try {
    const response = await fetch('/api/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message, messages, state }),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || 'The assistant could not complete this turn.');
    messages = result.messages;
    state = result.state;
    addMessage('assistant', result.answer);
    status.textContent = '';
  } catch (error) {
    submitted.remove();
    input.value = message;
    resizeInput();
    status.className = 'error';
    status.textContent = `${error.message} Your message is ready to retry.`;
  } finally {
    pending = false;
    button.disabled = false;
    input.disabled = false;
    input.focus();
  }
});
