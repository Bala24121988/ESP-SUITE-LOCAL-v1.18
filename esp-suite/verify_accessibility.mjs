// Firefox/WebKit accessibility and interaction checks over disposable held workspaces.
// QA packages live outside the repository in ESP_QA_TOOLS (playwright and axe-core).
import assert from 'node:assert/strict';
import {auditPage} from './qa_browser_audit.mjs';
import {spawn} from 'node:child_process';
import {once} from 'node:events';
import {mkdir, readFile, writeFile} from 'node:fs/promises';
import net from 'node:net';
import path from 'node:path';
import {setTimeout as delay} from 'node:timers/promises';
import {pathToFileURL} from 'node:url';

const [source, evidence, engine] = process.argv.slice(2);
assert(source && evidence && ['firefox', 'webkit'].includes(engine), 'Usage: SOURCE EVIDENCE ENGINE');
assert(process.env.ESP_QA_TOOLS, 'Set ESP_QA_TOOLS to the isolated QA package directory');
const qa = process.env.ESP_QA_TOOLS;
const playwright = await import(pathToFileURL(path.join(qa, 'node_modules/playwright/index.mjs')));
const axeSource = await readFile(path.join(qa, 'node_modules/axe-core/axe.min.js'), 'utf8');
const python = process.env.ESP_BROWSER_PYTHON || 'python3';
await mkdir(evidence, {recursive: true});
const report = {engine, startedUtc: new Date().toISOString(), pages: [], interactions: {}, pageErrors: [], blockedExternal: []};
// Refuse to overwrite acceptance or failure evidence from another invocation.
await writeFile(path.join(evidence, 'report.json'), JSON.stringify(report, null, 2), {flag: 'wx'});
const children = [];
let browser;

async function port() {
  const server = net.createServer().listen(0, '127.0.0.1');
  await once(server, 'listening');
  const result = server.address().port;
  await new Promise(resolve => server.close(resolve));
  return result;
}

async function serve(pilot) {
  const ports = [await port(), await port()];
  const args = pilot ? ['-B', 'verify_ui_pilot.py', ...ports.map(String)]
    : ['-B', 'suite.py', '--demo', '--admin-port', String(ports[0]), '--customer-port', String(ports[1])];
  const child = spawn(python, args, {cwd: source, stdio: ['pipe', 'pipe', 'pipe'], windowsHide: true});
  children.push(child);
  let output = '';
  let failed = false;
  child.stdout.on('data', bytes => { output += bytes; });
  child.stderr.on('data', bytes => { process.stderr.write(bytes); });
  child.on('error', () => { failed = true; });
  for (let attempt = 0; attempt < 200; attempt++) {
    if (output.includes('Customer Workspace at')) return {ports, output};
    assert(!failed && child.exitCode === null, 'Disposable portal failed to start');
    await delay(100);
  }
  throw new Error('Timed out starting disposable portals');
}

async function context() {
  const result = await browser.newContext({viewport: {width: 1366, height: 900}, reducedMotion: 'reduce', serviceWorkers: 'block'});
  await result.route('**/*', async route => {
    const url = new URL(route.request().url());
    if (url.hostname === '127.0.0.1') return route.continue();
    report.blockedExternal.push(url.origin);
    return route.abort();
  });
  const page = await result.newPage();
  page.on('pageerror', error => report.pageErrors.push({url: page.url(), message: error.message}));
  return {context: result, page};
}

async function open(page, base, route) {
  const response = await page.goto(base + route);
  assert(response?.status() === 200, `${route}: expected 200, got ${response?.status()}`);
  await page.evaluate(() => document.fonts.ready);
}

async function login(page, base, output, label) {
  await open(page, base, '/login');
  const email = output.match(new RegExp(`^${label} email: (\\S+)`, 'm'))?.[1];
  const password = output.match(new RegExp(`^${label} initial password: (\\S+)`, 'm'))?.[1];
  assert(email && password, 'Synthetic credentials missing');
  await page.locator('[name=email]').fill(email);
  await page.getByRole('button', {name: 'Continue', exact: true}).click();
  await page.waitForURL(base + '/login/password');
  await audit(page, label.replaceAll(' ', '-').toLowerCase(), '/login/password', 1366);
  await page.locator('[name=password]').fill(password);
  await page.getByRole('button', {name: 'Sign in', exact: true}).click();
  await page.waitForURL(base + '/');
}

async function audit(page, label, route, width, state = '') {
  const result = await auditPage(page, axeSource);
  const entry = {portal: label, route, width, state, ...result};
  report.pages.push(entry);
  if (entry.violations.length || entry.overflow > 1 || !entry.fontsLoaded) {
    const filename = `${label}-${route.replace(/[^a-z0-9]/gi, '-') || 'overview'}-${width}-${state || 'default'}.png`;
    await page.screenshot({path: path.join(evidence, filename), fullPage: true});
    entry.screenshot = filename;
  }
}

async function sweep(page, base, label, routes) {
  for (const route of [...new Set(routes)]) {
    for (const width of [1366, 320]) {
      await page.setViewportSize({width, height: 900});
      await open(page, base, route);
      await audit(page, label, route, width);
    }
  }
}

try {
  browser = await playwright[engine].launch({headless: true});
  report.browserVersion = browser.version();
  const demo = await serve(false);
  for (const [index, label, account] of [[0, 'admin', 'Super Admin'], [1, 'customer', 'Customer owner']]) {
    const {context: ctx, page} = await context();
    const base = `http://127.0.0.1:${demo.ports[index]}`;
    await sweep(page, base, label, ['/login']);
    await login(page, base, demo.output, account);
    const routes = await page.locator('.desktop-nav a[href]').evaluateAll(links => links.map(link => link.getAttribute('href')));
    if (index === 0) {
      routes.push('/tenants?create=1');
      const tenant = await page.locator('main a[href^="/tenants/"]').first().getAttribute('href');
      if (tenant) routes.push(tenant);
    } else routes.push('/templates/edit');
    await sweep(page, base, label, routes);
    await page.setViewportSize({width: 320, height: 900});
    await open(page, base, '/');
    const menu = page.locator('.mobile-nav > summary');
    await menu.focus();
    await page.keyboard.press('Space');
    await page.waitForFunction(() => document.querySelector('.mobile-nav').open);
    report.interactions[label + 'MobileMenuOpens'] = true;
    await audit(page, label, '/', 320, 'menu-open');
    await page.keyboard.press('Space');
    await page.waitForFunction(() => !document.querySelector('.mobile-nav').open);
    report.interactions[label + 'MobileMenuCloses'] = true;
    await page.setViewportSize({width: 1366, height: 900});
    await open(page, base, '/');
    await page.keyboard.press('Tab');
    assert(await page.locator('.skip').evaluate(link => link === document.activeElement && link.getBoundingClientRect().top >= 0));
    await page.keyboard.press('Enter');
    assert(new URL(page.url()).hash === '#main');
    report.interactions[label + 'SkipLink'] = true;
    if (index === 0) {
      await page.setViewportSize({width: 320, height: 900});
      await open(page, base, '/tenants');
      const table = page.locator('.table-scroll').first();
      assert(await table.evaluate(el => el.scrollWidth > el.clientWidth));
      await table.focus();
      await page.keyboard.press('ArrowRight');
      await page.waitForFunction(() => document.querySelector('.table-scroll').scrollLeft > 0);
      report.interactions.tableScrollKeyboard = true;
    }
    await ctx.close();
    console.log(`PASS: ${engine} ${label} route sweep completed`);
  }
  const pilot = await serve(true);
  const base = `http://127.0.0.1:${pilot.ports[1]}`;
  const {context: publicCtx, page: publicPage} = await context();
  await sweep(publicPage, base, 'pilot-public', ['/login', '/plans', '/request-workspace', '/signup']);
  await publicCtx.close();
  for (const [index, label, account, routes] of [
    [0, 'pilot-admin', 'Super Admin', ['/', '/pilot', '/client-plans', '/billing']],
    [1, 'pilot-customer', 'Pilot owner', ['/', '/contacts', '/templates/edit', '/billing']],
    [1, 'pilot-explorer', 'Explorer owner', ['/', '/billing', '/contacts']],
  ]) {
    const {context: ctx, page} = await context();
    const origin = `http://127.0.0.1:${pilot.ports[index]}`;
    await login(page, origin, pilot.output, account);
    await sweep(page, origin, label, routes);
    await ctx.close();
  }
  report.completed = true;
} finally {
  report.finishedUtc = new Date().toISOString();
  report.violationCount = report.pages.reduce((sum, page) => sum + page.violations.length, 0);
  report.overflowCount = report.pages.filter(page => page.overflow > 1).length;
  report.incompleteRuleCount = report.pages.reduce((sum, page) => sum + page.incomplete.length, 0);
  report.unresolvedReviews = report.pages.reduce((sum, page) => sum
    + page.incomplete.filter(rule => rule.id !== 'color-contrast').length
    + page.contrastReview.filter(item => !item.resolved).length, 0);
  await writeFile(path.join(evidence, 'report.json'), JSON.stringify(report, null, 2));
  await browser?.close();
  for (const child of children) {
    if (child.exitCode !== null) continue;
    child.stdin.end();
    await Promise.race([once(child, 'close'), delay(3000)]);
    if (child.exitCode === null) {
      child.kill();
      await once(child, 'close');
    }
  }
}
console.log(JSON.stringify({engine, browserVersion: report.browserVersion, pages: report.pages.length,
  violations: report.violationCount, overflow: report.overflowCount, incompleteRules: report.incompleteRuleCount,
  unresolvedReviews: report.unresolvedReviews,
  pageErrors: report.pageErrors.length, blockedExternal: report.blockedExternal.length}));
assert(report.completed && report.pages.length > 50, 'Incomplete route sweep');
assert.equal(report.violationCount, 0, 'Accessibility violations; inspect report.json');
assert.equal(report.overflowCount, 0, 'Page overflow; inspect report.json');
assert.equal(report.pageErrors.length, 0, 'JavaScript errors; inspect report.json');
assert.equal(report.unresolvedReviews, 0, 'Undecided accessibility checks; inspect report.json');
assert.equal(report.blockedExternal.length, 0, 'Unexpected external requests; inspect report.json');
