const $ = (id) => document.getElementById(id);
let token = null; // Kept in memory only, so it is gone when the page closes.

async function post(path, body) {
  const headers = { 'Content-Type': 'application/json' };
  if (token) headers.Authorization = `Bearer ${token}`;
  const response = await fetch(path, { method: 'POST', headers, body: JSON.stringify(body) });
  if (!response.ok) throw Object.assign(new Error(), { status: response.status });
  return response.json();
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

$('logout').addEventListener('click', () => signOut());
