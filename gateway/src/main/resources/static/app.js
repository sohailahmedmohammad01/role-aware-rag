const $ = (id) => document.getElementById(id);
let token = null; // Kept in memory only, so it is gone when the page closes.

async function post(path, body) {
  const isForm = body instanceof FormData; // The browser sets the content type for forms.
  const headers = isForm ? {} : { 'Content-Type': 'application/json' };
  if (token) headers.Authorization = `Bearer ${token}`;
  const response = await fetch(path, { method: 'POST', headers, body: isForm ? body : JSON.stringify(body) });
  const result = await response.json().catch(() => ({}));
  if (!response.ok) throw Object.assign(new Error(), { status: response.status, detail: result.detail });
  return result;
}

function line(className, text) {
  const p = document.createElement('p');
  p.className = className;
  p.textContent = text; // Never innerHTML: document text is not trusted markup.
  return p;
}

function signOut(message = '') {
  token = null;
  $('login').hidden = false;
  $('chat').hidden = true;
  $('answers').replaceChildren();
  $('upload').reset();
  $('add').open = false;
  $('message').textContent = message;
}

async function submit(event, action) {
  event.preventDefault();
  const button = event.target.querySelector('button');
  button.disabled = true;
  $('message').textContent = '';
  try {
    await action();
  } finally {
    button.disabled = false;
  }
}

$('login').addEventListener('submit', (event) => submit(event, async () => {
  try {
    const result = await post('/api/login', { username: $('username').value, password: $('password').value });
    token = result.token;
    $('role').textContent = $('username').selectedOptions[0].text;
    $('add').hidden = result.role !== 'hr'; // Only for show. The RAG service enforces it.
    $('login').hidden = true;
    $('chat').hidden = false;
    $('question').focus();
  } catch (error) {
    $('message').textContent = error.status === 401
      ? 'Wrong password. It is DEMO_PASSWORD in your .env file.'
      : 'Sign-in is not working. Check that the gateway is running.';
  }
}));

$('ask').addEventListener('submit', (event) => submit(event, async () => {
  const question = $('question').value;
  try {
    const result = await post('/api/ask', { question });
    const item = document.createElement('li');
    item.append(
      line('meta', question),
      line('', result.answer),
      line('meta', result.refused ? 'No source' : `Source: ${result.sources.join(', ')}`),
    );
    $('answers').prepend(item);
    $('question').value = '';
  } catch (error) {
    if (error.status === 401) signOut('Your session ended. Sign in again.');
    else $('message').textContent = 'The assistant did not answer. Check that the RAG service is running, then ask again.';
  }
}));

$('upload').addEventListener('submit', (event) => submit(event, async () => {
  const form = new FormData(event.target);
  if (!form.has('roles')) {
    $('message').textContent = 'Choose at least one role that can read the document.';
    return;
  }
  if (form.get('file').size > 20 * 1024 * 1024) {
    $('message').textContent = 'The file is larger than 20 MB.';
    return;
  }
  $('message').textContent = 'Reading the file. Scanned pages can take a minute…';
  try {
    const result = await post('/api/documents', form);
    const notes = [`${result.replaced ? 'Replaced' : 'Added'} “${result.title}”. Readable by: ${result.roles.join(', ')}.`];
    if (result.pictures) notes.push(`Pictures read: ${result.pictures}.`);
    if (result.unread_pictures) notes.push(`Pictures or charts with nothing readable: ${result.unread_pictures}.`);
    $('message').textContent = notes.join(' ');
    $('upload').reset();
  } catch (error) {
    if (error.status === 401) signOut('Your session ended. Sign in again.');
    else $('message').textContent = error.detail && error.status !== 503 ? error.detail : 'The document was not added. Try again shortly.';
  }
}));

$('logout').addEventListener('click', () => signOut());
