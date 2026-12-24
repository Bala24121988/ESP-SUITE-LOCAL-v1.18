// Sweep every navigation route of both portals in headless Chrome and record rendered UI checks.
// Usage: node verify_ui_matrix.mjs SOURCE EVIDENCE_DIR LABEL
// Uses disposable `suite.py --demo` data on loopback ports, then held pilot portals from verify_ui_pilot.py
// with synthetic organisations and the offline Razorpay Test Mode fixture. Delivery stays held throughout.
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {once} from 'node:events';
import {mkdir, mkdtemp, readFile, realpath, rm, writeFile} from 'node:fs/promises';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';
import {setTimeout as delay} from 'node:timers/promises';

const [source, evidenceRoot, label] = process.argv.slice(2);
assert(source && evidenceRoot && /^[a-z0-9-]+$/.test(label || ''), 'usage: SOURCE EVIDENCE_DIR LABEL');
const evidence = path.join(evidenceRoot, label);
await mkdir(evidence, {recursive: true});
const python = process.env.ESP_BROWSER_PYTHON || 'python3';
const chrome = process.env.ESP_BROWSER_CHROME || 'google-chrome';
const temporaryRoot = await realpath(os.tmpdir());
const profile = await mkdtemp(path.join(temporaryRoot, 'esp-chrome-'));
const VIEWPORTS = {desktop: [1366, 900], wide: [1920, 1080], tablet: [768, 1024], mobile: [390, 844], narrow: [320, 800]};
// Routes captured at every viewport; all other routes are captured at desktop only.
const RESPONSIVE = new Set(['/', '/tenants', '/queue', '/billing', '/contacts', '/campaigns', '/automation', '/templates/edit', '/access',
  '/pilot', '/client-plans', '/plans', '/request-workspace', '/signup']);

async function localPort() {
  const server = net.createServer().listen(0, '127.0.0.1');
  await once(server, 'listening');
  const port = server.address().port;
  await new Promise(resolve => server.close(resolve));
  return port;
}

async function until(read, attempts = 150) {
  for (let attempt = 0; attempt < attempts; attempt++) {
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
const portNames = new Map([[adminPort, 'admin'], [customerPort, 'customer']]);
let pilot;
let pilotStartup = '';
const browser = spawn(chrome, ['--headless=new', '--disable-background-networking', '--no-first-run', '--hide-scrollbars',
  '--remote-debugging-port=0', '--remote-debugging-address=127.0.0.1', '--user-data-dir=' + profile, 'about:blank'],
  {stdio: 'ignore', windowsHide: true});

// In-page audit. Returns plain data only.
const AUDIT = `(() => {
  const visible = el => { const s = getComputedStyle(el); const r = el.getBoundingClientRect();
    return s.display !== 'none' && s.visibility !== 'hidden' && r.width > 0 && r.height > 0; };
  const name = el => (el.getAttribute('aria-label') || el.getAttribute('aria-labelledby') && document.getElementById(el.getAttribute('aria-labelledby'))?.textContent || el.textContent || el.title || el.value || '').trim();
  const issues = [];
  if (!document.documentElement.lang) issues.push('document-language-missing');
  if (!document.title.trim()) issues.push('document-title-missing');
  for (const el of document.querySelectorAll('input:not([type=hidden]), select, textarea')) {
    if (!visible(el) && !el.classList.contains('sr-only')) continue;
    const labelled = el.labels?.length || el.getAttribute('aria-label') || el.getAttribute('aria-labelledby') || el.title;
    if (!labelled && el.tabIndex !== -1) issues.push('unlabelled-control:' + (el.name || el.id || el.type));
  }
  for (const el of document.querySelectorAll('button, a[href], [role=button]')) {
    if (visible(el) && !name(el)) issues.push('unnamed-control:' + el.outerHTML.slice(0, 60));
  }
  for (const el of document.querySelectorAll('img')) if (!el.hasAttribute('alt')) issues.push('img-no-alt');
  const ids = {}; for (const el of document.querySelectorAll('[id]')) ids[el.id] = (ids[el.id] || 0) + 1;
  for (const [id, n] of Object.entries(ids)) if (n > 1) issues.push('duplicate-id:' + id);
  for (const th of document.querySelectorAll('thead th')) if (!th.hasAttribute('scope')) { issues.push('th-without-scope'); break; }
  const h1 = document.querySelectorAll('h1').length;
  if (h1 !== 1) issues.push('h1-count:' + h1);
  const levels = [...document.querySelectorAll('h1, h2, h3, h4, h5, h6')].filter(visible).map(h => Number(h.tagName[1]));
  const skip = levels.findIndex((level, index) => index && level > levels[index - 1] + 1);
  if (skip > 0) issues.push('heading-skip:h' + levels[skip - 1] + '>h' + levels[skip]);
  if (document.querySelectorAll('main').length !== 1) issues.push('main-landmark:' + document.querySelectorAll('main').length);
  // WCAG 2.2 target size (minimum): 24 x 24 CSS px for buttons and disclosure controls.
  const small = [...document.querySelectorAll('button, a.button, summary')].filter(visible)
    .filter(el => { const r = el.getBoundingClientRect(); return r.height < 24 || r.width < 24; })
    .map(el => (el.id || el.textContent.trim() || el.className).slice(0, 30));
  if (small.length) issues.push('small-targets:' + small.join('|'));
  const doc = document.documentElement;
  const overflow = doc.scrollWidth - innerWidth;
  if (overflow > 1) issues.push('page-overflow:' + overflow);
  const fontsLoaded = [...document.fonts].some(f => f.family.replace(/"/g, '') === 'Inter' && f.status === 'loaded');
  return {title: document.title, h1: document.querySelector('h1')?.textContent.trim() || '',
    overflow, fontsLoaded, issues, height: doc.scrollHeight,
    nav: [...document.querySelectorAll('.desktop-nav a[href], nav[aria-label="Main navigation"] a[href]')].map(a => a.getAttribute('href'))};
})()`;

// Roles a screen reader announces by name. Checked against Chrome's computed accessibility tree.
const NAMED_ROLES = new Set(['button', 'link', 'textbox', 'searchbox', 'combobox', 'listbox', 'checkbox', 'radio',
  'spinbutton', 'slider', 'switch', 'menuitem', 'tab', 'navigation', 'region', 'form', 'group', 'meter', 'progressbar']);
const OPTIONAL_NAME = new Set(['navigation', 'region', 'form', 'group']);
const report = {label, startedAt: new Date().toISOString(), pages: [], consoleErrors: []};
let socket;
try {
  await until(() => startup.includes('Customer Workspace at'));
  const debuggerPort = await until(async () => {
    try { return (await readFile(path.join(profile, 'DevToolsActivePort'), 'utf8')).split(/\r?\n/)[0]; }
    catch (error) { if (error.code !== 'ENOENT') throw error; }
  });
  const target = await until(async () => {
    try { return (await (await fetch(`http://127.0.0.1:${debuggerPort}/json/list`)).json()).find(entry => entry.type === 'page'); }
    catch (error) { if (error.name !== 'TypeError') throw error; }
  });
  socket = new WebSocket(target.webSocketDebuggerUrl);
  await once(socket, 'open');
  const pending = new Map();
  let sequence = 0;
  let currentRoute = '';
  socket.addEventListener('message', event => {
    const message = JSON.parse(event.data);
    if (message.method === 'Runtime.exceptionThrown') report.consoleErrors.push({route: currentRoute, text: message.params.exceptionDetails.exception?.description || message.params.exceptionDetails.text});
    if (message.method === 'Runtime.consoleAPICalled' && message.params.type === 'error') report.consoleErrors.push({route: currentRoute, text: message.params.args.map(a => a.value).join(' ')});
    if (message.method === 'Log.entryAdded' && message.params.entry.level === 'error') report.consoleErrors.push({route: currentRoute, text: message.params.entry.text});
    if (!pending.has(message.id)) return;
    const {resolve, reject} = pending.get(message.id);
    pending.delete(message.id);
    if (message.error) reject(new Error(message.error.message)); else resolve(message.result);
  });
  const send = (method, params = {}) => new Promise((resolve, reject) => {
    const id = ++sequence;
    pending.set(id, {resolve, reject});
    socket.send(JSON.stringify({id, method, params}));
  });
  async function evaluate(expression) {
    const {result, exceptionDetails} = await send('Runtime.evaluate', {expression, returnByValue: true, awaitPromise: true});
    assert(!exceptionDetails, exceptionDetails?.exception?.description);
    return result.value;
  }
  const settled = () => evaluate("document.readyState === 'complete' && document.fonts.ready.then(() => true)");
  async function open(port, route) {
    currentRoute = `${portNames.get(port)}${route}`;
    const url = `http://127.0.0.1:${port}${route}`;
    await send('Page.navigate', {url});
    await until(async () => (await evaluate(`location.href === ${JSON.stringify(url)}`)) && settled());
  }
  async function viewport(kind) {
    const [width, height] = VIEWPORTS[kind];
    await send('Emulation.setDeviceMetricsOverride', {width, height, deviceScaleFactor: 1, mobile: kind === 'mobile'});
  }
  async function capture(portal, route, kind, fullPage, state = '') {
    await settled();
    const audit = await evaluate(AUDIT);
    const {nodes} = await send('Accessibility.getFullAXTree');
    const unnamed = nodes.filter(node => !node.ignored && NAMED_ROLES.has(node.role?.value)
      && !OPTIONAL_NAME.has(node.role.value) && !String(node.name?.value || '').trim()).map(node => node.role.value);
    if (unnamed.length) audit.issues.push('ax-unnamed:' + [...new Set(unnamed)].join('|'));
    audit.axNodes = nodes.filter(node => !node.ignored).length;
    const slug = (route.replace(/[^a-z0-9]+/gi, '-').replace(/^-|-$/g, '') || 'overview') + (state ? '-' + state : '');
    const file = `${portal}-${slug}-${kind}.png`;
    const params = {format: 'png'};
    if (fullPage) {
      const [width] = VIEWPORTS[kind];
      params.captureBeyondViewport = true;
      params.clip = {x: 0, y: 0, width, height: Math.min(audit.height, 4000), scale: 1};
    }
    const {data} = await send('Page.captureScreenshot', params);
    await writeFile(path.join(evidence, file), Buffer.from(data, 'base64'));
    report.pages.push({portal, route, state: state || undefined, viewport: kind, screenshot: file, ...audit, nav: undefined});
    return audit;
  }
  async function submitField(name, value) {
    await evaluate(`{ const field = document.querySelector('[name=${name}]'); field.value = ${JSON.stringify(value)}; field.form.requestSubmit(); true; }`);
  }
  async function login(port, account, text = startup) {
    const email = text.match(new RegExp(`^${account} email: (\\S+)`, 'm'))?.[1];
    const password = text.match(new RegExp(`^${account} initial password: (\\S+)`, 'm'))?.[1];
    assert(email && password, 'Synthetic credentials missing');
    await submitField('email', email);
    await until(() => evaluate(`location.pathname === '/login/password' && document.readyState === 'complete'`));
    await submitField('password', password);
    await until(() => evaluate(`location.pathname === '/' && document.readyState === 'complete'`));
  }
  await send('Page.enable');
  await send('Runtime.enable');
  await send('Log.enable');
  await send('Accessibility.enable');
  await viewport('desktop');

  for (const [portal, port, account, extra] of [
    ['admin', adminPort, 'Super Admin', []],
    ['customer', customerPort, 'Customer owner', ['/templates/edit']],
  ]) {
    await open(port, '/login');
    await capture(portal, '/login', 'desktop', false);
    await viewport('mobile');
    await open(port, '/login');
    await capture(portal, '/login', 'mobile', false);
    await viewport('desktop');
    await open(port, '/login');
    await login(port, account);
    const first = await evaluate(AUDIT);
    const routes = [...new Set([...first.nav, ...extra])];
    if (portal === 'admin') {
      const tenant = await evaluate("document.querySelector('main a[href^=\"/tenants/\"]')?.getAttribute('href')");
      if (tenant) routes.push(tenant);
    }
    for (const route of routes) {
      const kinds = RESPONSIVE.has(route) ? ['desktop', 'wide', 'tablet', 'mobile', 'narrow'] : ['desktop'];
      for (const kind of kinds) {
        await viewport(kind);
        await open(port, route);
        await capture(portal, route, kind, kind !== 'wide');
      }
    }
    await viewport('desktop');
  }
  // Interaction checks on synthetic demo data. Delivery stays held throughout.
  const interactions = {};
  await viewport('desktop');
  await open(adminPort, '/login');
  await login(adminPort, 'Super Admin');
  await send('Input.dispatchKeyEvent', {type: 'keyDown', key: 'Tab', code: 'Tab', windowsVirtualKeyCode: 9});
  await send('Input.dispatchKeyEvent', {type: 'keyUp', key: 'Tab', code: 'Tab', windowsVirtualKeyCode: 9});
  interactions.firstTabIsSkipLink = await evaluate("document.activeElement.classList.contains('skip')");
  interactions.skipLinkVisible = await evaluate("document.activeElement.getBoundingClientRect().top >= 0 && getComputedStyle(document.activeElement).outlineStyle !== 'none'");
  await send('Input.dispatchKeyEvent', {type: 'keyDown', key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13});
  await send('Input.dispatchKeyEvent', {type: 'keyUp', key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13});
  interactions.skipLinkTargetsMain = await evaluate("location.hash === '#main' && !!document.querySelector('main#main')");
  await open(adminPort, '/queue');
  const heldBefore = await evaluate("document.querySelectorAll('.confirm').length");
  interactions.confirmHiddenBeforeClick = await evaluate("getComputedStyle(document.querySelector('.confirm-pop button')).display === 'none' || !document.querySelector('.confirm').open");
  await evaluate("document.querySelector('.confirm summary').click(); true");
  interactions.confirmVisibleAfterClick = await evaluate("document.querySelector('.confirm').open && document.querySelector('.confirm-pop button').getBoundingClientRect().height > 0");
  interactions.confirmButtonLabel = await evaluate("document.querySelector('.confirm-pop button').textContent");
  await evaluate("document.querySelector('.confirm-pop button').click(); true");
  await until(async () => (await evaluate("document.readyState === 'complete' && location.pathname === '/queue'")) && (await evaluate("document.querySelectorAll('.confirm').length")) === heldBefore - 1);
  interactions.heldJobCancelledAfterConfirm = true;
  await open(adminPort, '/access');
  await evaluate("document.querySelector('.row-manage summary').click(); true");
  interactions.manageRevealsForms = await evaluate("document.querySelectorAll('.row-manage[open] form').length");
  await open(customerPort, '/login');
  await login(customerPort, 'Customer owner');
  await viewport('narrow');
  await open(customerPort, '/contacts');
  await evaluate("document.querySelector('.mobile-nav > summary').focus(); true");
  for (const type of ['rawKeyDown', 'keyUp']) await send('Input.dispatchKeyEvent', {type, key: ' ', code: 'Space', windowsVirtualKeyCode: 32});
  await delay(100);
  interactions.mobileMenuKeyboardState = await evaluate("({open: document.querySelector('.mobile-nav').open, height: document.querySelector('.mobile-nav nav a').getBoundingClientRect().height, focused: document.activeElement.tagName})");
  interactions.mobileMenuKeyboardOpens = interactions.mobileMenuKeyboardState.open && interactions.mobileMenuKeyboardState.height >= 24;
  for (const type of ['rawKeyDown', 'keyUp']) await send('Input.dispatchKeyEvent', {type, key: ' ', code: 'Space', windowsVirtualKeyCode: 32});
  interactions.mobileMenuKeyboardCloses = await evaluate("!document.querySelector('.mobile-nav').open");
  await viewport('desktop');
  await open(customerPort, '/templates/edit');
  const collapsed = await evaluate("document.body.classList.contains('navigation-compact')");
  await evaluate("document.querySelector('#editor-nav-toggle').click(); true");
  interactions.editorRailExpands = collapsed && await evaluate("!document.body.classList.contains('navigation-compact') && document.querySelector('.desktop-nav .nav-label').getBoundingClientRect().width > 20");
  report.interactions = interactions;
  assert(interactions.firstTabIsSkipLink && interactions.skipLinkVisible && interactions.skipLinkTargetsMain
    && interactions.mobileMenuKeyboardOpens && interactions.mobileMenuKeyboardCloses
    && interactions.confirmHiddenBeforeClick && interactions.confirmVisibleAfterClick
    && interactions.manageRevealsForms === 3 && interactions.editorRailExpands, JSON.stringify(interactions));

  // Pilot phase: registrations, plan catalog, public plans and client billing over the offline payment fixture.
  const [pilotAdminPort, pilotCustomerPort] = await Promise.all([localPort(), localPort()]);
  portNames.set(pilotAdminPort, 'pilot-admin').set(pilotCustomerPort, 'pilot-customer');
  pilot = spawn(python, ['-B', 'verify_ui_pilot.py', String(pilotAdminPort), String(pilotCustomerPort)],
    {cwd: source, stdio: ['pipe', 'pipe', 'pipe'], windowsHide: true});
  pilot.stdout.on('data', bytes => { pilotStartup += bytes; });
  pilot.stderr.on('data', bytes => { process.stderr.write(bytes); });
  await until(() => pilotStartup.includes('Customer Workspace at'));
  async function sweep(portal, port, routes) {
    for (const route of routes) {
      const kinds = RESPONSIVE.has(route) ? ['desktop', 'wide', 'tablet', 'mobile', 'narrow'] : ['desktop'];
      for (const kind of kinds) {
        await viewport(kind);
        await open(port, route);
        await capture(portal, route, kind, kind !== 'wide');
      }
    }
    await viewport('desktop');
  }
  await sweep('pilot-customer', pilotCustomerPort, ['/plans', '/request-workspace', '/signup']);
  await open(pilotAdminPort, '/login');
  await login(pilotAdminPort, 'Super Admin', pilotStartup);
  const pilotAdminNav = (await evaluate(AUDIT)).nav;
  assert(pilotAdminNav.includes('/pilot') && pilotAdminNav.includes('/client-plans'), JSON.stringify(pilotAdminNav));
  await sweep('pilot-admin', pilotAdminPort, ['/', '/pilot', '/client-plans', '/billing']);
  await open(pilotAdminPort, '/pilot');
  interactions.pilotReviewNeedsConfirm = await evaluate("[...document.querySelectorAll('.confirm summary')].some(s => /decline/i.test(s.textContent))");
  // Open sign-up review: each submitted request is a card with its details and review actions.
  interactions.signupDetailsShown = await evaluate("[...document.querySelectorAll('.review-list article')].some(card => card.textContent.includes('Plan at submission') && card.textContent.includes('Professional') && card.querySelector('button[value=approve]'))");
  await open(pilotCustomerPort, '/login');
  await login(pilotCustomerPort, 'Pilot owner', pilotStartup);
  await sweep('pilot-customer', pilotCustomerPort, ['/', '/billing']);
  // Start a test checkout. The fixture records it locally; the hosted checkout link is never opened.
  await evaluate("{ const form = document.querySelector('form input[name=plan][value=growth]').form; form.requestSubmit(form.querySelector('button[name=operation]')); true; }");
  await until(async () => (await evaluate("document.readyState === 'complete' && location.pathname === '/billing'"))
    && (await evaluate("!document.querySelector('form input[name=plan][value=growth]')")));
  interactions.pilotCheckoutPending = await evaluate("document.body.textContent.includes('Open Razorpay test checkout')");
  for (const kind of ['desktop', 'mobile']) {
    await viewport(kind);
    await open(pilotCustomerPort, '/billing');
    await capture('pilot-customer', '/billing', kind, true, 'checkout-pending');
  }
  await viewport('desktop');
  // A signed-up organization confirms payment before submitting its request from the overview.
  await send('Network.clearBrowserCookies');
  await open(pilotCustomerPort, '/login');
  await login(pilotCustomerPort, 'Explorer owner', pilotStartup);
  interactions.explorerNeedsPayment = await evaluate("!!document.querySelector('#approval a[href=\"/billing\"]') && !document.querySelector('#approval form')");
  for (const kind of ['desktop', 'mobile']) {
    await viewport(kind);
    await open(pilotCustomerPort, '/');
    await capture('pilot-customer', '/', kind, true, 'exploring');
  }
  await viewport('desktop');
  await open(pilotCustomerPort, '/billing');
  await capture('pilot-customer', '/billing', 'desktop', true, 'exploring');
  await evaluate(`document.querySelector('button[value="confirm-subscription"]').click(); true;`);
  await until(async () => await evaluate("document.readyState === 'complete' && document.body.innerText.includes('Payment confirmed')"));
  await open(pilotCustomerPort, '/contacts');
  await capture('pilot-customer', '/contacts', 'desktop', true, 'exploring');
  await open(pilotCustomerPort, '/');
  interactions.explorerSeesApprovalForm = await evaluate("!!document.querySelector('#approval form[action=\"/approval\"]')");
  await evaluate(`{ const f = document.querySelector('#approval form');
    f.volume.value = '10k-50k'; f.purpose.value = 'A monthly newsletter for readers who subscribed in our shop.';
    f.requestSubmit(); true; }`);
  await until(async () => (await evaluate("document.readyState === 'complete' && location.pathname === '/'"))
    && (await evaluate("!document.querySelector('#approval form')")));
  interactions.explorerRequestSubmitted = await evaluate("document.querySelector('#approval')?.textContent.includes('In review') ?? false");
  await capture('pilot-customer', '/', 'desktop', true, 'approval-requested');
  assert(interactions.pilotReviewNeedsConfirm && interactions.pilotCheckoutPending && interactions.signupDetailsShown
    && interactions.explorerNeedsPayment && interactions.explorerSeesApprovalForm && interactions.explorerRequestSubmitted, JSON.stringify(interactions));
  const version = await send('Browser.getVersion');
  report.browser = version.product;
  report.finishedAt = new Date().toISOString();
  const totals = {};
  for (const page of report.pages) for (const issue of page.issues) {
    const key = issue.split(':')[0];
    totals[key] = (totals[key] || 0) + 1;
  }
  report.issueTotals = totals;
  report.pagesWithoutInter = report.pages.filter(page => !page.fontsLoaded).length;
  await writeFile(path.join(evidence, 'report.json'), JSON.stringify(report, null, 2));
  console.log(JSON.stringify({label, browser: report.browser, captures: report.pages.length, interactions: report.interactions,
    consoleErrors: report.consoleErrors.length, pagesWithoutInter: report.pagesWithoutInter, issueTotals: totals}));
  assert.equal(Object.keys(totals).length, 0, 'Rendered UI findings; see report.json');
  assert.equal(report.consoleErrors.length, 0, 'Browser errors; see report.json');
  assert.equal(report.pagesWithoutInter, 0, 'Portal font failed to load; see report.json');
} finally {
  socket?.close();
  // Closing standard input lets the pilot launcher remove its temporary workspace before exiting.
  if (pilot && pilot.exitCode === null) {
    pilot.stdin.end();
    await Promise.race([once(pilot, 'close'), delay(5000)]);
  }
  await Promise.all([portals, browser, pilot].filter(Boolean).map(child => {
    if (child.exitCode !== null || child.signalCode !== null) return Promise.resolve();
    const closed = once(child, 'close');
    child.kill();
    return closed;
  }));
  const resolved = await realpath(profile);
  assert.equal(path.dirname(resolved), temporaryRoot);
  assert(path.basename(resolved).startsWith('esp-chrome-'));
  await rm(resolved, {recursive: true, force: true, maxRetries: 10, retryDelay: 200});
}
