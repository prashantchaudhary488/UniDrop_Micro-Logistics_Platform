import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { extname, join } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';

const executable = process.env.BROWSER_BIN;
assert(executable, 'Set BROWSER_BIN to a Chromium browser executable.');
const profile = await mkdtemp(join(tmpdir(), 'unidrop-routing-'));
const html = await readFile(new URL('../dist/index.html', import.meta.url));
let role;
let logouts = 0;
let imports = 0;
let scans = 0;
let demoEnabled = false;
let loginRequests = 0;
let loginMatches = false;
const server = createServer(async (req, res) => {
  const path = new URL(req.url, 'http://localhost').pathname;
  if (path.startsWith('/api/')) {
    if (path === '/api/v1/auth/login') {
      loginRequests++;
      let body = '';
      for await (const chunk of req) body += chunk;
      const submitted = JSON.parse(body);
      loginMatches = submitted.email === 'autofilled@example.com' && submitted.password === 'autofilled-password';
      await delay(300);
      res.writeHead(503, { 'Content-Type': 'application/json' }).end('{}');
      return;
    }
    if (path === '/api/v1/auth/logout') logouts += 1;
    if (req.method === 'POST' && path.endsWith('/schedule/scan')) {
      scans++;
      req.resume();
      res.writeHead(scans === 1 ? 422 : 200, { 'Content-Type': 'application/json' }).end(JSON.stringify({
        entries: [{ day_of_week: 1, subject_name: '', start_time: '09:00', end_time: '10:00',
          room_or_lab: null, faculty_name: null, review_status: 'incomplete', warnings: ['Check the subject.'] }],
      }));
      return;
    }
    if (req.method === 'POST' && path.endsWith('/schedule/import')) {
      let chunks = '';
      for await (const chunk of req) chunks += chunk;
      const body = JSON.parse(chunks);
      const approved = body.confirmed === true && body.mode === 'merge' && body.classes[0]?.subject_name === 'Synthetic Math';
      if (approved) imports++;
      res.writeHead(approved ? 200 : 422, { 'Content-Type': 'application/json' })
        .end(JSON.stringify({ added: 1, skipped: 0, replaced: 0 }));
      return;
    }
    const fixtures = {
      '/api/v1/students/me/schedule': { lectures: [] },
      '/api/v1/students/me/schedule/pickup-window': { starts_at: null, ends_at: null },
      '/api/v1/students/me/schedule/import': { revision: 'a'.repeat(32), existing: 0 },
      '/api/v1/payments/my': { items: [], has_more: false },
      '/api/v1/payments/staff': { items: [], has_more: false },
      '/api/v1/expected-parcels/my': { items: [], has_more: false },
      '/api/v1/expected-parcels/staff': { items: [], has_more: false },
      '/api/v1/auth/me': { id: 'synthetic', student_id: 'synthetic-student', role, full_name: 'Synthetic Operator' },
      '/api/v1/auth/db-status': { live_connected: false, demo_login_enabled: demoEnabled },
      '/api/v1/notifications/logs': { items: [], next_cursor: null },
      '/api/v1/parcels/my': { items: [], total: 0 },
      '/api/v1/hostel/operations': [],
    };
    const data = fixtures[path] ?? {};
    res.writeHead(200, { 'Content-Type': 'application/json' }).end(JSON.stringify(data));
  } else if (/^\/assets\/[\w.-]+$/.test(path)) {
    try {
      const data = await readFile(new URL('../dist' + path, import.meta.url));
      res.writeHead(200, { 'Content-Type': extname(path) === '.css' ? 'text/css' : 'text/javascript' }).end(data);
    } catch {
      res.writeHead(404).end();
    }
  } else {
    res.writeHead(200, { 'Content-Type': 'text/html' }).end(html);
  }
});

async function eventually(check, message) {
  for (let i = 0; i < 100; i += 1) {
    if (await check()) return;
    await delay(100);
  }
  assert.fail(message);
}

let browser;
let socket;
try {
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  const base = `http://127.0.0.1:${server.address().port}`;
  browser = spawn(executable, ['--headless', '--no-first-run', '--disable-background-networking',
    '--remote-debugging-port=0', `--user-data-dir=${profile}`, 'about:blank'], { stdio: 'ignore' });
  let browserError;
  browser.on('error', error => { browserError = error; });
  let port;
  await eventually(async () => {
    if (browserError) throw browserError;
    try { [port] = (await readFile(join(profile, 'DevToolsActivePort'), 'utf8')).split(/\r?\n/); }
    catch { return false; }
    return Boolean(port);
  }, 'Browser debugging port did not open');
  const pages = await fetch(`http://127.0.0.1:${port}/json/list`).then(response => response.json());
  socket = new WebSocket(pages.find(page => page.type === 'page').webSocketDebuggerUrl);
  await once(socket, 'open');
  let id = 0;
  function command(method, params) {
    const requestId = ++id;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => { socket.removeEventListener('message', receive); reject(new Error(method + ' timed out')); }, 5000);
      function receive(event) {
        const result = JSON.parse(event.data);
        if (result.id !== requestId) return;
        clearTimeout(timer);
        socket.removeEventListener('message', receive);
        if (result.error) reject(new Error(method + ' failed'));
        else resolve(result.result);
      }
      socket.addEventListener('message', receive);
      socket.send(JSON.stringify({ id: requestId, method, params }));
    });
  }
  const evaluate = async expression => (await command('Runtime.evaluate', { expression, returnByValue: true })).result.value;
  await command('Network.enable');
  await command('Network.setBlockedURLs', { urls: ['*supabase.co*', '*supabase.in*'] });
  await command('Page.enable');
  let seed;
  async function visit(path, expectedPath, text, asRole = null) {
    role = asRole;
    if (seed) await command('Page.removeScriptToEvaluateOnNewDocument', { identifier: seed });
    ({ identifier: seed } = await command('Page.addScriptToEvaluateOnNewDocument', {
      source: `if (location.origin === ${JSON.stringify(base)}) localStorage.${role ? "setItem('unidrop_access_token', 'synthetic-token')" : "removeItem('unidrop_access_token')"};`,
    }));
    await command('Page.navigate', { url: base + path });
    await expectPage(expectedPath, text);
  }
  async function expectPage(path, text) {
    await eventually(() => evaluate(`location.pathname === ${JSON.stringify(path)} && document.querySelector('main')?.innerText.includes(${JSON.stringify(text)})`), `Expected ${path} to display ${text}`);
  }
  await visit('/', '/', 'How UniDrop works');
  await visit('/login', '/login', 'Sign In');
  assert.equal(await evaluate('document.body.textContent.includes("Quick Demo Role Logins")'), false);
  assert.equal(await evaluate('document.body.innerText.includes("Default test password")'), false);
  assert.equal(await evaluate('document.body.innerText.includes("v1.1")'), true);
  await evaluate('for(const [type,value] of [["email","synthetic@example.com"],["password","synthetic-password"]]){const field=document.querySelector("input[type="+type+"]");Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value").set.call(field,value); field.dispatchEvent(new Event("input",{bubbles:true}));}');
  // Model a password manager writing visible values without firing React input events.
  assert.equal(await evaluate('for(const [type,value] of [["email","autofilled@example.com"],["password","autofilled-password"]]){const field=document.querySelector("input[type="+type+"]");field.value=value;} document.querySelector("form").checkValidity()'), true);
  await evaluate('document.querySelector("form").dispatchEvent(new Event("submit", {bubbles:true,cancelable:true})); document.querySelector("form").dispatchEvent(new Event("submit", {bubbles:true,cancelable:true}))');
  await expectPage('/login', 'Sign-in is temporarily unavailable');
  assert.equal(loginRequests, 1);
  assert.equal(loginMatches, true, "Submitted credentials must match the visible autofilled fields");
  demoEnabled = true;
  await visit('/login?mode=demo', '/login', 'Default test password');
  await expectPage('/login', 'Default test password');
  demoEnabled = false;
  console.log('PASS: live and demo login visibility, version, duplicate submit and safe outage message');
  await visit('/hub', '/login', 'Sign In');
  await visit('/student', '/student', 'Synthetic Operator', 'student');
  await expectPage('/student', 'No classes yet');
  const click = text => evaluate(`[...document.querySelectorAll('button')].find(b => b.textContent.trim() === ${JSON.stringify(text)})?.click()`);
  await evaluate(`(() => {
    const field = document.querySelector('input[type=file]');
    const files = new DataTransfer();
    files.items.add(new File(['synthetic'], 'timetable.png', {type:'image/png'}));
    field.files = files.files;
    field.dispatchEvent(new Event('change', {bubbles:true}));
  })()`);
  await click('Scan timetable');
  await expectPage('/student', 'supported, readable timetable');
  await click('Scan timetable');
  await expectPage('/student', 'Needs correction');
  assert.equal(imports, 0);
  assert.equal(await evaluate(`[...document.querySelectorAll('button')].find(b => b.textContent.trim() === 'Confirm and save').disabled`), true);
  await evaluate(`(() => {
    const input = [...document.querySelectorAll('fieldset label')].find(label => label.textContent === 'Subject').querySelector('input');
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, 'Synthetic Math');
    input.dispatchEvent(new Event('input', {bubbles:true}));
    window.confirm = () => false;
  })()`);
  await click('Confirm and save');
  assert.equal(imports, 0);
  await evaluate('window.confirm = () => true');
  await click('Confirm and save');
  await expectPage('/student', 'Saved 1, skipped 0, replaced 0.');
  assert.equal(imports, 1);
  console.log('PASS: mocked scanner upload failure, review, validation and consent');

  await visit('/hub', '/hub', 'Open Pickup Desk', 'hub_staff');
  await visit('/hostel/dropoff', '/hostel/dropoff', 'My assigned hostel batches', 'hostel_runner');
  await visit('/admin', '/admin', 'Manage directory', 'admin');
  await visit('/admin', '/unauthorized', 'Access Restricted', 'student');
  await visit('/hub', '/hub', 'Open Pickup Desk', 'hub_staff');
  await evaluate(`document.querySelector('[aria-label="Sign out of UniDrop"]')?.click()`);
  await expectPage('/login', 'Sign In');
  assert.equal(await evaluate("localStorage.getItem('unidrop_access_token')"), null);
  assert.equal(logouts, 1);
  await visit('/no-such-page', '/no-such-page', 'Page Not Found');
  console.log('10 routing checks passed with mocked authentication.');
} finally {
  socket?.close();
  if (browser?.pid && browser.exitCode === null) {
    const exited = once(browser, 'exit');
    browser.kill();
    await exited;
  }
  server.close();
  await rm(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 250 });
}
