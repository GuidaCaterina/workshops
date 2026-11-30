const transcript = document.querySelector('#transcript');
const composer = document.querySelector('#composer');
const input = document.querySelector('#message');
const sendButton = document.querySelector('#send-button');
const chatStatus = document.querySelector('#chat-status');
const proposal = document.querySelector('#proposal');
const proposalDetails = document.querySelector('#proposal-details');
const uploadForm = document.querySelector('#upload-form');
const uploadButton = document.querySelector('#upload-button');
const uploadStatus = document.querySelector('#upload-status');
const uploadSummaryStatus = document.querySelector('#upload-summary-status');
let busy = false;
let proposalPending = false;

function addMessage(role, text, citations = []) {
  const article = document.createElement('article');
  article.className = `message ${role}`;
  if (role === 'assistant') {
    const avatar = document.createElement('img');
    avatar.className = 'assistant-avatar';
    avatar.src = '/static/crest.png';
    avatar.alt = '';
    avatar.setAttribute('aria-hidden', 'true');
    article.append(avatar);
  }
  const body = document.createElement('div');
  body.className = 'message-content';
  if (role === 'assistant') {
    appendMarkdown(body, text);
  } else {
    const paragraph = document.createElement('p');
    paragraph.textContent = text;
    body.append(paragraph);
  }
  article.append(body);
  if (role === 'assistant' && citations.length) {
    const heading = document.createElement('h3');
    heading.textContent = 'Sources';
    const list = document.createElement('ul');
    list.className = 'citations';
    for (const citation of citations) {
      const item = document.createElement('li');
      item.textContent = `${citation.document_id}, page ${citation.page}`;
      list.append(item);
    }
    body.append(heading, list);
  }
  transcript.append(article);
  article.scrollIntoView({ block: 'nearest' });
}

function appendMarkdown(container, text) {
  const lines = text.split(/\r?\n/);
  let paragraphLines = [];
  let list = null;

  function flushParagraph() {
    if (!paragraphLines.length) return;
    const paragraph = document.createElement('p');
    paragraphLines.forEach((line, index) => {
      if (index) paragraph.append(document.createElement('br'));
      appendInlineMarkdown(paragraph, line);
    });
    container.append(paragraph);
    paragraphLines = [];
  }

  function flushList() {
    if (!list) return;
    container.append(list);
    list = null;
  }

  for (const line of lines) {
    const bullet = line.match(/^\s*[-*+]\s+(.+)$/);
    const heading = line.match(/^\s{0,3}(#{1,3})\s+(.+)$/);
    if (bullet) {
      flushParagraph();
      if (!list) list = document.createElement('ul');
      const item = document.createElement('li');
      appendInlineMarkdown(item, bullet[1]);
      list.append(item);
    } else if (heading) {
      flushParagraph();
      flushList();
      const title = document.createElement(`h${heading[1].length + 1}`);
      appendInlineMarkdown(title, heading[2]);
      container.append(title);
    } else if (!line.trim()) {
      flushParagraph();
      flushList();
    } else {
      flushList();
      paragraphLines.push(line);
    }
  }
  flushParagraph();
  flushList();
}

function appendInlineMarkdown(container, text) {
  const token = /(`[^`\n]+`|\*\*[^*\n]+\*\*)/g;
  let offset = 0;
  for (const match of text.matchAll(token)) {
    container.append(document.createTextNode(text.slice(offset, match.index)));
    const value = match[0];
    if (value.startsWith('`')) {
      const code = document.createElement('code');
      code.textContent = value.slice(1, -1);
      container.append(code);
    } else {
      const strong = document.createElement('strong');
      strong.textContent = value.slice(2, -2);
      container.append(strong);
    }
    offset = match.index + value.length;
  }
  container.append(document.createTextNode(text.slice(offset)));
}

function setBusy(value) {
  busy = value;
  sendButton.disabled = value;
  input.disabled = value;
  document.querySelector('#new-chat').disabled = value;
  document.querySelector('#confirm-proposal').disabled = value || !proposalPending;
  document.querySelector('#cancel-proposal').disabled = value || !proposalPending;
}

async function sendMessage(message) {
  if (busy || !message.trim()) return;
  setBusy(true);
  chatStatus.textContent = 'The assistant is responding…';
  addMessage('user', message);
  try {
    const response = await fetch('/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message }),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : 'The assistant could not complete this turn.');
    addMessage('assistant', result.reply, result.citations || []);
    proposalPending = result.proposal_pending;
    if (proposalPending) {
      if (result.reply.includes('Proposal:')) {
        proposalDetails.textContent = result.reply;
      } else if (!proposalDetails.textContent) {
        proposalDetails.textContent = 'A proposal is pending in this chat. Confirm to save it or cancel to discard it.';
      }
    } else {
      proposalDetails.textContent = '';
    }
    proposal.hidden = !proposalPending;
    chatStatus.textContent = '';
  } catch (error) {
    chatStatus.textContent = error.message;
    chatStatus.className = 'status error';
  } finally {
    setBusy(false);
  }
}

composer.addEventListener('submit', (event) => {
  event.preventDefault();
  const message = input.value.trim();
  if (!message || busy) return;
  input.value = '';
  sendMessage(message);
});

document.querySelector('#confirm-proposal').addEventListener('click', () => sendMessage('confirm'));
document.querySelector('#cancel-proposal').addEventListener('click', () => sendMessage('cancel'));

document.querySelector('#new-chat').addEventListener('click', async () => {
  if (busy) return;
  setBusy(true);
  chatStatus.textContent = 'Starting a new chat…';
  try {
    const response = await fetch('/session/reset', { method: 'POST' });
    if (!response.ok) throw new Error('Could not start a new chat.');
    transcript.replaceChildren();
    addMessage('assistant', 'A new chat is ready. How can I help?');
    proposalPending = false;
    proposal.hidden = true;
    proposalDetails.textContent = '';
    chatStatus.textContent = '';
    chatStatus.className = 'status';
  } catch (error) {
    chatStatus.textContent = error.message;
    chatStatus.className = 'status error';
  } finally {
    setBusy(false);
  }
});

uploadForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  const file = document.querySelector('#pdf-file').files[0];
  if (!file || uploadButton.disabled) return;
  uploadButton.disabled = true;
  uploadStatus.className = 'status';
  uploadStatus.textContent = 'Uploading and indexing…';
  uploadSummaryStatus.textContent = 'Uploading…';
  uploadSummaryStatus.title = 'Uploading and indexing the PDF';
  try {
    const formData = new FormData();
    formData.append('file', file);
    const response = await fetch('/documents', { method: 'POST', body: formData });
    const result = await response.json();
    if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : 'The PDF could not be processed.');
    uploadStatus.textContent = `Ready · Document ID: ${result.document_id}`;
    uploadSummaryStatus.textContent = `Ready · ${result.document_id}`;
    uploadSummaryStatus.title = `Ready · Document ID: ${result.document_id}`;
  } catch (error) {
    uploadStatus.textContent = error.message;
    uploadStatus.className = 'status error';
    uploadSummaryStatus.textContent = 'Upload failed';
    uploadSummaryStatus.title = error.message;
  } finally {
    uploadButton.disabled = false;
  }
});
