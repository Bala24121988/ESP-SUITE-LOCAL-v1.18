// Real commercial browser journey through a disposable loopback TLS proxy.
// Usage: SOURCE EVIDENCE ENGINE (firefox, webkit, chromium). Requires ESP_QA_TOOLS.
import assert from 'node:assert/strict';
import {auditPage} from './qa_browser_audit.mjs';
import {spawn} from 'node:child_process';
import {createHmac, randomBytes} from 'node:crypto';
import {once} from 'node:events';
import {mkdir, readFile, writeFile} from 'node:fs/promises';
import path from 'node:path';
import {setTimeout as delay} from 'node:timers/promises';
import {pathToFileURL} from 'node:url';

const [source, evidence, engine] = process.argv.slice(2);
assert(source && evidence && ['firefox', 'webkit', 'chromium'].includes(engine));
const qa = process.env.ESP_QA_TOOLS;
assert(qa, 'Set ESP_QA_TOOLS to the isolated Playwright/axe tooling');
const playwright = await import(pathToFileURL(path.join(qa, 'node_modules/playwright/index.mjs')));
const axeSource = await readFile(path.join(qa, 'node_modules/axe-core/axe.min.js'), 'utf8');
const secrets = new Set();
const report = {engine, startedUtc: new Date().toISOString(), checks: [], audits: [], errors: [], blockedExternal: []};
await mkdir(evidence, {recursive: true});
const reportPath = path.join(evidence, 'report.json');
await writeFile(reportPath, JSON.stringify(report, null, 2), {flag: 'wx'});
const child = spawn(process.env.ESP_BROWSER_PYTHON || 'python3', ['-B', 'verify_ui_commercial.py'],
  {cwd: source, stdio: ['pipe', 'pipe', 'pipe'], windowsHide: true});
let output = '';
let fixtureErrors = '';
child.stdout.on('data', bytes => { output += bytes; });
child.stderr.on('data', bytes => { fixtureErrors += bytes; });
let browser;
let fixture;
const hidden = value => { secrets.add(value); return value; };
const redact = value => { let text = String(value); for (const secret of secrets) text = text.split(secret).join('[redacted]'); return text; };

function otp(secret) {
  const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
  const bits = [...secret].map(letter => alphabet.indexOf(letter).toString(2).padStart(5, '0')).join('');
  const key = Buffer.from(bits.match(/.{8}/g).map(octet => parseInt(octet, 2)));
  const step = Buffer.alloc(8);
  step.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30000)));
  const digest = createHmac('sha1', key).update(step).digest();
  return String((digest.readUInt32BE(digest[19] & 15) & 0x7fffffff) % 1000000).padStart(6, '0');
}

async function start() {
  for (let attempt = 0; attempt < 400; attempt++) {
    const line = output.split(/\r?\n/).find(line => line.startsWith('{'));
    if (line) return JSON.parse(line);
    assert(child.exitCode === null, 'Commercial fixture failed before readiness');
    await delay(100);
  }
  throw new Error('Commercial browser fixture readiness timed out');
}

async function audit(page, label) {
  const result = await auditPage(page, axeSource);
  report.audits.push({label, path: new URL(page.url()).pathname, ...result});
  await writeFile(reportPath, JSON.stringify(report, null, 2));
}

async function submit(page, button) {
  // These server-rendered forms navigate even when they return to the same URL.
  // Wait for the new document, not the previous document's already-complete state.
  await Promise.all([page.waitForEvent('domcontentloaded'), button.click()]);
  await page.waitForLoadState('load');
}

async function password(page, origin, email, password) {
  await page.goto(origin + '/login');
  await page.getByLabel('Email address', {exact: true}).fill(email);
  await submit(page, page.getByRole('button', {name: 'Continue', exact: true}));
  await page.waitForURL(origin + '/login/password');
  await audit(page, 'password-step');
  await page.getByLabel('Password', {exact: true}).fill(password);
  await submit(page, page.getByRole('button', {name: 'Sign in', exact: true}));
}

async function enroll(page, origin, email, value, label) {
  await password(page, origin, email, value);
  await page.waitForURL(origin + '/account');
  await audit(page, label + '-mfa-required');
  await submit(page, page.getByRole('button', {name: 'Set up authenticator', exact: true}));
  const qr = page.getByRole('img', {name: 'Authenticator setup QR code', exact: true});
  await qr.waitFor({state: 'visible'});
  assert(await qr.evaluate(canvas => {
    if (canvas.width < 100 || canvas.height < 100 || canvas.dataset.uri) return false;
    const pixels = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height).data;
    let dark = 0, light = 0;
    for (let index = 0; index < pixels.length; index += 4) {
      if (pixels[index] < 10 && pixels[index + 3] === 255) dark++;
      if (pixels[index] > 245 && pixels[index + 3] === 255) light++;
    }
    return dark > 100 && light > 100;
  }), 'Authenticator QR canvas did not render');
  report.checks.push(label + ' named authenticator QR canvas rendered');
  const secret = hidden((await page.locator('#mfa-setup-key').textContent()).trim());
  assert((await page.locator('main').ariaSnapshot()).includes(secret), 'MFA setup key absent from accessibility tree');
  await audit(page, label + '-mfa-setup');
  await page.getByLabel('Authenticator code', {exact: true}).fill(hidden(otp(secret)));
  await submit(page, page.getByRole('button', {name: 'Confirm authenticator', exact: true}));
  await page.getByText('Save your one-time recovery codes', {exact: true}).waitFor();
  await page.locator('.notice.warning li code').nth(7).waitFor();
  const codes = await page.locator('.notice.warning li code').allTextContents();
  assert.equal(codes.length, 8);
  codes.forEach(hidden);
  const recoveryTree = await page.locator('main').ariaSnapshot();
  assert(codes.every(code => recoveryTree.includes(code)), 'Recovery codes absent from accessibility tree');
  await audit(page, label + '-recovery-codes');
  report.checks.push(label + ' mandatory authenticator enrollment and eight recovery codes');
  report.checks.push(label + ' MFA setup and recovery text exposed to accessibility tree');
  return {secret, codes};
}

try {
  fixture = await start();
  hidden(fixture.admin_password);
  const launch = {headless: true, proxy: {server: fixture.browser_proxy}};
  if (engine === 'chromium' && process.env.ESP_BROWSER_CHROME) launch.executablePath = process.env.ESP_BROWSER_CHROME;
  browser = await playwright[engine].launch(launch);
  report.browserVersion = browser.version();
  const contexts = [];
  async function page() {
    // Trust only this isolated context's disposable certificate. Real chain/hostname checks
    // remain covered separately by the existing trusted TLS verifier.
    const context = await browser.newContext({ignoreHTTPSErrors: true, serviceWorkers: 'block',
      viewport: {width: 1366, height: 900}, reducedMotion: 'reduce'});
    contexts.push(context);
    await context.route('**/*', route => {
      const url = new URL(route.request().url());
      if ([fixture.admin_origin, fixture.customer_origin].includes(url.origin)) return route.continue();
      report.blockedExternal.push(url.origin);
      return route.abort();
    });
    const value = await context.newPage();
    value.on('pageerror', error => report.errors.push(redact(error.message)));
    return value;
  }
  const admin = await page();
  const adminFactor = await enroll(admin, fixture.admin_origin, fixture.admin_email, fixture.admin_password, 'admin');
  await admin.goto(fixture.admin_origin + '/pilot');
  await admin.getByLabel('Invited work email', {exact: true}).fill(fixture.owner_email);
  await submit(admin, admin.getByRole('button', {name: 'Create invitation', exact: true}));
  const invitation = hidden((await admin.locator('#pilot-invite').textContent()).trim());
  const owner = await page();
  const ownerPassword = hidden(randomBytes(24).toString('base64url'));
  await owner.goto(fixture.customer_origin + '/request-workspace');
  await audit(owner, 'commercial-registration');
  await owner.getByLabel('Organization name', {exact: true}).fill('Commercial Browser Fixture');
  await owner.getByLabel('Your name', {exact: true}).fill('Synthetic Owner');
  await owner.getByLabel('Work email', {exact: true}).fill(fixture.owner_email);
  await owner.getByLabel('Invitation code', {exact: true}).fill(invitation);
  await owner.getByLabel('New password', {exact: true}).fill(ownerPassword);
  await owner.getByLabel('Confirm password', {exact: true}).fill(ownerPassword);
  await submit(owner, owner.getByRole('button', {name: 'Register organization', exact: true}));
  await owner.getByText('Sign in with your email', {exact: false}).waitFor();
  const ownerFactor = await enroll(owner, fixture.customer_origin, fixture.owner_email, ownerPassword, 'owner');
  await owner.goto(fixture.customer_origin + '/');
  await owner.getByRole('heading', {name: 'Awaiting platform approval', exact: true}).waitFor();
  await audit(owner, 'awaiting-approval');
  await admin.goto(fixture.admin_origin + '/pilot');
  const row = admin.getByRole('row').filter({hasText: fixture.owner_email});
  await submit(admin, row.getByRole('button', {name: 'Approve workspace', exact: true}));
  await owner.goto(fixture.customer_origin + '/');
  await owner.getByRole('heading', {name: 'Workspace overview', exact: true}).waitFor();
  report.checks.push('invitation registration, mandatory MFA and platform approval');
  await owner.goto(fixture.customer_origin + '/sending');
  await owner.getByLabel('New domain', {exact: true}).fill(fixture.domain);
  await submit(owner, owner.getByRole('button', {name: 'Create TXT challenge', exact: true}));
  const proof = hidden((await owner.locator('.notice.info code').filter({hasText: /^esp-verification=/}).textContent()).trim());
  await owner.getByLabel('Published TXT value', {exact: true}).fill(proof);
  await submit(owner, owner.getByRole('button', {name: 'Verify DNS', exact: true}));
  await owner.locator('.configuration-list').getByText('Verified', {exact: true}).waitFor();
  await owner.locator('select[name=channel]').selectOption('api');
  await submit(owner, owner.getByRole('button', {name: 'Create key', exact: true}));
  const key = hidden((await owner.locator('section.notice.warning code').textContent()).trim());
  await submit(owner, owner.getByRole('button', {name: 'Activate key', exact: true}));
  await owner.goto(fixture.customer_origin + '/contacts');
  await audit(owner, 'empty-commercial-contacts');
  const save = owner.locator('form').filter({has: owner.locator('button[value=save]')});
  await save.locator('[name=recipient]').fill('reader@example.com');
  await save.locator('[name=source]').fill('Synthetic browser consent fixture');
  await save.locator('[name=status]').selectOption('granted');
  await submit(owner, save.locator('button[value=save]'));
  const payload = {request_id: 'commercial-browser-1', sender: 'notice@' + fixture.domain,
    recipient: 'reader@example.com', subject: 'Synthetic browser held message', body: 'No provider traffic.'};
  const api = owner.context().request;
  const first = await api.post(fixture.customer_origin + '/api/v1/messages', {data: payload, headers: {Authorization: 'Bearer ' + key}});
  if (first.status() !== 202) report.apiError = redact(await first.text());
  assert.equal(first.status(), 202);
  const receipt = await first.json();
  assert.equal(receipt.state, 'held');
  const replay = await api.post(fixture.customer_origin + '/api/v1/messages', {data: payload, headers: {Authorization: 'Bearer ' + key}});
  assert.equal(replay.status(), 200);
  assert.deepEqual(await replay.json(), receipt);
  report.checks.push('fixture DNS proof, credential activation, consent, held API admission and idempotent replay');
  console.log(`PASS: ${engine} commercial onboarding and held API replay`);
  for (const route of process.env.ESP_COMMERCIAL_FAST ? [] : ['/', '/tenants', '/queue', '/billing', '/pilot', '/client-plans', '/access', '/audit', '/account']) {
    for (const width of [1366, 320]) {
      await admin.setViewportSize({width, height: 900});
      const response = await admin.goto(fixture.admin_origin + route);
      assert.equal(response.status(), 200, route);
      await audit(admin, `admin-${route}-${width}`);
    }
  }
  if (!process.env.ESP_COMMERCIAL_FAST) console.log(`PASS: ${engine} admin route sweep`);
  for (const route of process.env.ESP_COMMERCIAL_FAST ? [] : ['/', '/contacts', '/sending', '/templates', '/templates/edit', '/campaigns', '/automation',
    '/messages', '/analytics', '/billing', '/team', '/channels', '/developers', '/account']) {
    for (const width of [1366, 320]) {
      await owner.setViewportSize({width, height: 900});
      const response = await owner.goto(fixture.customer_origin + route);
      assert.equal(response.status(), 200, route);
      await audit(owner, `customer-${route}-${width}`);
    }
  }
  if (!process.env.ESP_COMMERCIAL_FAST) console.log(`PASS: ${engine} customer route sweep`);
  await owner.goto(fixture.customer_origin + '/team');
  const viewerEmail = 'viewer@commercial.example.test';
  const viewerPassword = hidden(randomBytes(24).toString('base64url'));
  await owner.getByLabel('Display name', {exact: true}).fill('Synthetic Viewer');
  await owner.getByLabel('Email address', {exact: true}).fill(viewerEmail);
  await owner.getByLabel('New password', {exact: true}).fill(viewerPassword);
  const creation = owner.waitForResponse(response => response.url().endsWith('/team') && response.request().method() === 'POST');
  await submit(owner, owner.getByRole('button', {name: 'Create viewer', exact: true}));
  report.teamCreateStatus = (await creation).status();
  await owner.waitForLoadState('domcontentloaded');
  report.teamUi = {width: owner.viewportSize().width, tables: await owner.getByRole('table').count(),
    cells: await owner.getByRole('cell').count(), viewerText: await owner.getByText('Synthetic Viewer', {exact: true}).count(),
    exactViewerCell: await owner.getByRole('cell', {name: 'Synthetic Viewer', exact: true}).count(),
    labelledViewerCell: await owner.getByRole('cell', {name: /Synthetic Viewer/}).count(),
    alert: redact(await owner.getByRole('alert').allTextContents())};
  assert.equal(report.teamCreateStatus, 303, 'Viewer creation was rejected');
  // Stacked phone cells include their visible column label in the accessible name.
  await owner.getByRole('cell', {name: /Synthetic Viewer/}).waitFor();
  const viewer = await page();
  await enroll(viewer, fixture.customer_origin, viewerEmail, viewerPassword, 'viewer');
  await viewer.goto(fixture.customer_origin + '/contacts');
  await audit(viewer, 'viewer-contacts');
  const csrf = hidden(await viewer.locator('input[name=csrf]').first().getAttribute('value'));
  const denied = await viewer.context().request.post(fixture.customer_origin + '/contacts', {
    headers: {Origin: fixture.customer_origin}, form: {csrf, operation: 'save',
      recipient: 'reader@example.com', status: 'withdrawn', source: 'Denied viewer fixture'}});
  assert.equal(denied.status(), 403);
  await owner.goto(fixture.customer_origin + '/contacts');
  await owner.getByRole('row').filter({hasText: 'reader@example.com'}).getByText('Subscribed', {exact: true}).waitFor();
  report.checks.push('viewer password/MFA enrollment and denied consent mutation');
  // A one-time recovery code must sign in once and be refused when replayed.
  await password(owner, fixture.customer_origin, fixture.owner_email, ownerPassword);
  await owner.waitForURL(fixture.customer_origin + '/login/authenticator');
  await audit(owner, 'authenticator-step');
  await owner.getByLabel('Authenticator or recovery code', {exact: true}).fill(ownerFactor.codes[0]);
  await submit(owner, owner.getByRole('button', {name: 'Verify and sign in', exact: true}));
  await owner.waitForURL(fixture.customer_origin + '/');
  report.checks.push('separate authenticator step and one-time recovery sign-in');
  await password(owner, fixture.customer_origin, fixture.owner_email, ownerPassword);
  await owner.waitForURL(fixture.customer_origin + '/login/authenticator');
  await owner.getByLabel('Authenticator or recovery code', {exact: true}).fill(ownerFactor.codes[0]);
  const rejected = owner.waitForResponse(response => response.url().endsWith('/login/authenticator') && response.request().method() === 'POST');
  await submit(owner, owner.getByRole('button', {name: 'Verify and sign in', exact: true}));
  assert.equal((await rejected).status(), 401);
  await owner.getByRole('alert').waitFor();
  report.checks.push('replayed recovery code refused with an announced error');
  // Keep extra fixture secrets out of all evidence, including errors.
  assert(adminFactor.secret && ownerFactor.secret);
  report.completed = true;
  report.fastMode = !!process.env.ESP_COMMERCIAL_FAST;
  await Promise.all(contexts.map(value => value.close()));
} catch (error) {
  report.failure = redact(error.message);
} finally {
  await browser?.close();
  if (child.exitCode === null) {
    child.stdin.end();
    await Promise.race([once(child, 'close'), delay(10000)]);
    if (child.exitCode === null) { child.kill(); await once(child, 'close'); }
  }
  const closed = output.split(/\r?\n/).filter(line => line.startsWith('{')).map(line => JSON.parse(line)).find(value => value.closed);
  report.fixture = closed || {closed: false, exitCode: child.exitCode};
  if (fixtureErrors) report.fixtureErrors = redact(fixtureErrors);
  report.finishedUtc = new Date().toISOString();
  report.violationCount = report.audits.reduce((sum, entry) => sum + entry.violations.length, 0);
  report.overflowCount = report.audits.filter(entry => entry.overflow > 1).length;
  report.unresolvedReviews = report.audits.reduce((sum, page) => sum
    + page.incomplete.filter(rule => rule.id !== 'color-contrast').length
    + page.contrastReview.filter(item => !item.resolved).length, 0);
  await writeFile(reportPath, JSON.stringify(report, null, 2));
}
console.log(JSON.stringify({engine, version: report.browserVersion, completed: !!report.completed,
  audits: report.audits.length, violations: report.violationCount, overflow: report.overflowCount, unresolvedReviews: report.unresolvedReviews,
  fixture: report.fixture, failure: report.failure}));
assert(report.completed, report.failure || 'Commercial journey incomplete');
assert.equal(report.fixture.dispatch_attempts, 0);
assert.equal(report.fixture.held, 1);
assert.equal(report.fixture.one_click_mime_checked, 1);
assert.equal(report.fixtureErrors, undefined, 'Unexpected commercial fixture error');
assert.equal(report.errors.length, 0);
assert.equal(report.blockedExternal.length, 0);
assert.equal(report.violationCount, 0);
assert.equal(report.overflowCount, 0);
assert.equal(report.unresolvedReviews, 0);
