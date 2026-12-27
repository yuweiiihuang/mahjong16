// Check a hosted copy of the page in a real browser: headers, files, engine, advanced opponent.
//   BROWSER=webkit node solo/tools/check_site.mjs URL
// Sends no report. Needs Playwright (PLAYWRIGHT names its folder).
import {createRequire} from 'node:module';
const playwright = createRequire(import.meta.url)(process.env.PLAYWRIGHT || 'playwright');
const {BROWSER:kind = 'webkit'} = process.env, root = new URL('/', process.argv[2]).href;
const must = (ok, what) => { if (!ok) throw new Error(what); console.log('ok', what); };

// Cloudflare may refuse the default name of a script; see Browser Integrity Check.
const get = path => fetch(new URL(path, root), {headers:{'User-Agent':'mahjong16-check'}});
const home = await get('/'), html = await home.text();
const release = html.match(/<base href="(\/r\/[0-9a-f]{12}\/)">/)?.[1];
must(home.ok && release, `the home page names its release ${release}`);
must(/max-age=0|no-cache/.test(home.headers.get('cache-control')), 'browsers check the page every time');
must(!home.headers.get('set-cookie'), 'no cookie');
for (const [path, type] of [['app.js', 'text/javascript'], ['solo.wasm', 'application/wasm'], ['model.bin.gz', '']]) {
  const file = await get(release + path);
  must(file.ok && file.headers.get('content-type').startsWith(type), `${path} is served`);
  must(/immutable/.test(file.headers.get('cache-control')), `${path} may be kept`);
  must(file.headers.get('x-content-type-options') === 'nosniff'
    && file.headers.get('content-security-policy'), `${path} has the security headers`);
  if (type) must(file.headers.get('content-encoding'), `${path} is compressed`);
  await file.body.cancel();
}
const gone = await get('/r/000000000000/app.js');
must(gone.status === 404 && gone.headers.get('cache-control') === 'no-store', 'a missing file is not kept');

const browser = await playwright[kind].launch();
const context = await browser.newContext({viewport:{width:844, height:390}, hasTouch:true, locale:'zh-TW'});
await context.addInitScript(() => localStorage.setItem('mahjong16-pace', 'fast'));
const page = await context.newPage(), problems = [], hosts = new Set(), others = new Set();
page.on('pageerror', error => problems.push(error.message));
page.on('console', message => { if (message.type() === 'error') problems.push(message.text()); });
page.on('response', response => {
  if (response.url().startsWith('http')) hosts.add(new URL(response.url()).origin);
  const {pathname} = new URL(response.url());
  if (response.url().startsWith('http') && pathname !== '/' && !pathname.startsWith(release)) others.add(pathname);
  if (response.status() >= 400) problems.push(`${response.status()} ${response.url()}`);
});
try {
  const saved = () => page.evaluate(() => JSON.parse(localStorage.getItem('mahjong16-solo-table')));
  const start = Date.now();
  await page.goto(root);
  await page.waitForSelector('#home-start:not([disabled])');
  console.log(`   home ready after ${Date.now() - start} ms`);
  await page.click('#home-start');
  await page.waitForSelector('#actions button', {timeout:60000});
  const model = page.waitForResponse(response => response.url().endsWith('model.bin.gz'));
  await page.evaluate(() => document.querySelector('#seat-1 .ai-level-toggle').click());
  await page.waitForFunction(() => JSON.parse(localStorage.getItem('mahjong16-solo-table')).levels[1] === 'advanced');
  await page.evaluate(() => document.querySelector('#actions button').click());
  must((await model).ok(), 'the advanced opponent is downloaded');
  const until = Date.now() + 60000;
  while ((await saved()).moves < 12 && !(await saved()).done) {
    if (Date.now() > until) throw new Error('the hand does not go on');
    await page.evaluate(() => {
      const buttons = [...document.querySelectorAll('#actions button:not(:disabled)')];
      (buttons.find(button => /^(過|出牌)/.test(button.textContent.trim()))
        ?? [...document.querySelectorAll('#hand button:not(:disabled)')].at(-1))?.click();
    });
    await page.waitForTimeout(100);
  }
  const before = await saved();
  must(!before.hand.degraded.some(Boolean), 'the advanced opponent plays');
  await page.reload();
  // Asked to claim a discard, the page has no tile buttons, only the actions.
  await page.waitForSelector('#hand button, #actions button, #modal[open]');
  must((await saved()).id === before.id, 'the hand goes on after a reload');
  must(hosts.size === 1, 'nothing comes from another host');
  must(!others.size, `every file belongs to this release ${[...others]}`);
  must(!(await context.cookies()).length, 'no cookie in the browser');
  must(!problems.length, `no errors ${problems.join('\n')}`);
} catch (error) {
  console.log('FAIL', error.message, problems);
  process.exitCode = 1;
}
await browser.close();
