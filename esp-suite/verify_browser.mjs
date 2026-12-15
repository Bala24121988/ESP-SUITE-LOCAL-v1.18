// Render synthetic portal screens in headless Chrome using the local DevTools connection.
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {createHmac} from 'node:crypto';
import {once} from 'node:events';
import {mkdtemp, readFile, realpath, rm, writeFile} from 'node:fs/promises';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';
import {setTimeout as delay} from 'node:timers/promises';

const [source, evidence, label] = process.argv.slice(2);
assert(source && evidence && /^(baseline|remediation|ui-refresh|staged-sign-in|automatic-ids|commercial-copy|design-system)$/.test(label));
const python = process.env.ESP_BROWSER_PYTHON || 'python3';
const chrome = process.env.ESP_BROWSER_CHROME || 'google-chrome';
const temporaryRoot = await realpath(os.tmpdir());
const profile = await mkdtemp(path.join(temporaryRoot, 'esp-chrome-'));

async function localPort() {
  const server = net.createServer().listen(0, '127.0.0.1');
  await once(server, 'listening');
  const port = server.address().port;
  await new Promise(resolve => server.close(resolve));
  return port;
}

async function until(read) {
  for (let attempt = 0; attempt < 100; attempt++) {
    const value = await read();
    if (value) return value;
    await delay(100);
  }
  throw new Error('Timed out waiting for local browser or portal');
}

const [adminPort, customerPort] = await Promise.all([localPort(), localPort()]);
const portals = spawn(python, ['-B', 'suite.py', '--demo', '--admin-port', String(adminPort),
  '--customer-port', String(customerPort)], {cwd: source, stdio: ['ignore', 'pipe', 'pipe'], windowsHide: true});
let startup = '';
portals.stdout.on('data', bytes => { startup += bytes; });
portals.stderr.on('data', bytes => { process.stderr.write(bytes); });
const browser = spawn(chrome, ['--headless=new', '--disable-background-networking', '--no-first-run',
  '--remote-debugging-port=0', '--remote-debugging-address=127.0.0.1', '--user-data-dir=' + profile, 'about:blank'],
  {stdio: 'ignore', windowsHide: true});

function authenticatorCode(secret) {
  const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
  const bits = [...secret].map(letter => alphabet.indexOf(letter).toString(2).padStart(5, '0')).join('');
  const key = Buffer.from(bits.match(/.{8}/g).map(octet => parseInt(octet, 2)));
  const step = Buffer.alloc(8);
  step.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30000)));
  const digest = createHmac('sha1', key).update(step).digest();
  const value = digest.readUInt32BE(digest[19] & 15) & 0x7fffffff;
  return String(value % 1000000).padStart(6, '0');
}

let socket;
try {
  await until(() => startup.includes('Customer Workspace at'));
  const debuggerPort = await until(async () => {
    try {
      return (await readFile(path.join(profile, 'DevToolsActivePort'), 'utf8')).split(/\r?\n/)[0];
    } catch (error) {
      if (error.code !== 'ENOENT') throw error;
    }
  });
  const target = await until(async () => {
    try {
      const response = await fetch(`http://127.0.0.1:${debuggerPort}/json/list`);
      const targets = await response.json();
      return targets.find(entry => entry.type === 'page');
    } catch (error) {
      if (error.name !== 'TypeError') throw error;
    }
  });
  socket = new WebSocket(target.webSocketDebuggerUrl);
  await once(socket, 'open');
  const pending = new Map();
  let sequence = 0;
  socket.addEventListener('message', event => {
    const response = JSON.parse(event.data);
    if (!pending.has(response.id)) return;
    const {resolve, reject} = pending.get(response.id);
    pending.delete(response.id);
    if (response.error) reject(new Error(response.error.message));
    else resolve(response.result);
  });
  function send(method, params = {}) {
    return new Promise((resolve, reject) => {
      const id = ++sequence;
      pending.set(id, {resolve, reject});
      socket.send(JSON.stringify({id, method, params}));
    });
  }
  async function evaluate(expression) {
    const {result, exceptionDetails} = await send('Runtime.evaluate', {expression, returnByValue: true, awaitPromise: true});
    assert(!exceptionDetails, exceptionDetails?.exception?.description);
    return result.value;
  }
  async function open(port, route) {
    const url = `http://127.0.0.1:${port}${route}`;
    await send('Page.navigate', {url});
    try {
      await until(() => evaluate(`location.href === ${JSON.stringify(url)} && document.readyState === 'complete'`));
    } catch (error) {
      throw new Error(`Could not open ${route}. Current URL: ${await evaluate('location.href')}`, {cause: error});
    }
    if (label === 'commercial-copy' || label === 'design-system') {
      assert.doesNotMatch(await evaluate('document.body.innerText'), /\bdemo\b/i, route);
    }
  }
  async function screenshot(name) {
    // Capture only after the bundled webfont has loaded, so evidence never shows the fallback font.
    assert(await evaluate("document.fonts.ready.then(() => [...document.fonts].some(font => font.family.replace(/\"/g, '') === 'Inter' && font.status === 'loaded'))"), 'Inter webfont not loaded');
    const {data} = await send('Page.captureScreenshot', {format: 'png'});
    await writeFile(path.join(evidence, `${label}-${name}.png`), Buffer.from(data, 'base64'));
  }
  async function submitField(name, value) {
    await evaluate(`{ const field = document.querySelector('[name=${name}]'); field.value = ${JSON.stringify(value)}; field.form.requestSubmit(); true; }`);
  }
  async function waitForPath(port, route) {
    await until(() => evaluate(`location.href === 'http://127.0.0.1:${port}${route}' && document.readyState === 'complete'`));
  }
  async function login(port, account, recovery) {
    const email = startup.match(new RegExp(`^${account} email: (\\S+)`, 'm'))?.[1];
    if (email) {
      await submitField('email', email);
      await waitForPath(port, '/login/password');
      assert(await evaluate("!document.querySelector('[name=factor]')"));
      if (label === 'staged-sign-in' && port === adminPort) await screenshot('password');
      const password = startup.match(new RegExp(`^${account} initial password: (\\S+)`, 'm'))?.[1];
      assert(password, 'Synthetic password missing');
      await submitField('password', password);
      if (recovery) {
        await waitForPath(port, '/login/authenticator');
        assert(await evaluate("!document.querySelector('[name=password]')"));
        await screenshot('authenticator');
        await submitField('factor', recovery);
      }
    } else {
      const code = startup.match(new RegExp(`^${account} access code: (\\S+)`, 'm'))?.[1];
      assert(code, 'Synthetic access code missing');
      await submitField('code', code);
    }
    await waitForPath(port, '/');
  }
  await send('Page.enable');
  await send('Emulation.setDeviceMetricsOverride', {width: 1366, height: 900, deviceScaleFactor: 1, mobile: false});
  await open(adminPort, '/login');
  const loginAX = await send('Accessibility.getFullAXTree');
  assert(loginAX.nodes.some(node => node.role?.value === 'button' && node.name?.value));
  await screenshot('admin-sign-in');
  await login(adminPort, 'Super Admin');
  await screenshot('admin-overview');
  if (label === 'automatic-ids') {
    await open(adminPort, '/tenants');
    assert(await evaluate("!document.querySelector('input[name=tenant]')"));
    await submitField('name', 'Browser verification tenant');
    await until(() => evaluate("location.pathname.startsWith('/tenants/tenant-') && document.querySelector('h1')?.textContent === 'Browser verification tenant'"));
    await screenshot('generated-tenant');
  }
  for (const route of ['/tenants', '/abuse', '/billing', '/audit', '/access', '/account']) {
    await open(adminPort, route);
    assert(await evaluate('Boolean(document.querySelector("h1")?.textContent.trim())'), route);
    if (['commercial-copy', 'design-system'].includes(label) && route === '/billing') {
      assert.match(await evaluate('document.querySelector("main").innerText'), /Create plan/);
      await screenshot('admin-billing');
    }
  }
  await open(adminPort, '/queue');
  assert.match(await evaluate('document.body.innerText'), /queue/i);
  await screenshot('admin-queue');
  if (label === 'staged-sign-in') {
    await open(adminPort, '/account');
    await evaluate("document.querySelector('[value=mfa-start]').form.requestSubmit(); true");
    const secret = await until(() => evaluate("document.querySelector('#mfa-setup-key')?.textContent"));
    await submitField('factor', authenticatorCode(secret));
    const recovery = await until(() => evaluate("document.querySelector('.notice li code')?.textContent"));
    await evaluate("Array.from(document.forms).find(form => form.action.endsWith('/logout')).requestSubmit(); true");
    await waitForPath(adminPort, '/login');
    await login(adminPort, 'Super Admin', recovery);
  }
  await open(customerPort, '/login');
  await login(customerPort, 'Customer owner');
  await screenshot('customer-overview');
  for (const route of ['/contacts', '/campaigns', '/automation', '/analytics', '/billing', '/sending',
    '/account', '/team', '/developers', '/templates', '/messages', '/forms']) {
    await open(customerPort, route);
    assert(await evaluate('Boolean(document.querySelector("h1")?.textContent.trim())'), route);
    if (['commercial-copy', 'design-system'].includes(label) && route === '/billing') await screenshot('customer-billing');
  }
  await open(customerPort, '/templates/edit');
  await evaluate("document.querySelector('#tools-tab').click(); document.querySelector('#ai-panel summary').click(); true");
  await evaluate("document.querySelector('#ai-generate').click(); true");
  assert.equal(await evaluate("document.querySelector('#ai-status').textContent"), 'Write a brief first.');
  assert(await evaluate("document.activeElement.id === 'ai-brief'"));
  await evaluate(`document.querySelector('#ai-brief').value = 'A sample held workspace update.'; document.querySelector('#ai-generate').click(); true`);
  await until(() => evaluate("document.querySelector('#ai-credits').textContent === '9'"));
  assert.match(await evaluate("document.querySelector('#ai-status').textContent"), /Review the draft/);
  await screenshot('customer-editor');
  if (label === 'automatic-ids') {
    assert(await evaluate("document.querySelector('#email-editor [name=id]').type === 'hidden'"));
    await evaluate(`document.querySelector('#ai-insert').click();
      const field = document.querySelector('#email-editor [name=name]');
      field.value = 'Browser verification template';
      field.dispatchEvent(new Event('input', {bubbles: true}));
      document.querySelector('#editor-save').click(); true;`);
    await waitForPath(customerPort, '/templates');
    assert.match(await evaluate('document.querySelector("main").innerText'), /Browser verification template/);
  }
  await send('Emulation.setDeviceMetricsOverride', {width: 390, height: 844, deviceScaleFactor: 1, mobile: true});
  await open(customerPort, '/automation');
  await screenshot('mobile-automation');
  const layout = await evaluate('({viewport: innerWidth, document: document.documentElement.scrollWidth})');
  assert.equal(layout.viewport, layout.document, 'Mobile page overflows its viewport');
  await evaluate("document.querySelector('.mobile-nav summary').click(); true");
  assert(await evaluate("document.querySelector('.mobile-nav[open] a[aria-current=page]').textContent.includes('Automation')"));
  await screenshot('mobile-navigation');
  await open(customerPort, '/templates/edit');
  const mobileEditor = await evaluate('({viewport: innerWidth, document: document.documentElement.scrollWidth})');
  assert.equal(mobileEditor.viewport, mobileEditor.document, 'Editor overflows its mobile viewport');
  await screenshot('mobile-editor');
  const version = await send('Browser.getVersion');
  console.log(JSON.stringify({label, browser: version.product, namedLoginButton: true,
    aiErrorFocus: true, committedAiBalance: 9, mobileAutomation: layout, mobileEditor,
    screenshots: ['staged-sign-in', 'commercial-copy', 'design-system'].includes(label) ? 10 : label === 'automatic-ids' ? 9 : 8}));
} finally {
  socket?.close();
  const exits = [portals, browser].map(child => {
    if (child.exitCode !== null || child.signalCode !== null) return Promise.resolve();
    const closed = once(child, 'close');
    child.kill();
    return closed;
  });
  await Promise.all(exits);
  const resolved = await realpath(profile);
  assert.equal(path.dirname(resolved), temporaryRoot);
  assert(path.basename(resolved).startsWith('esp-chrome-'));
  await rm(resolved, {recursive: true, force: true, maxRetries: 10, retryDelay: 200});
}
