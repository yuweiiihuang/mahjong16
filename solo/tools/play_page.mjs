// Play the built page in a real browser: whole hands with reloads in between, then a report.
//   BROWSER=webkit SIZE=phone HANDS=2 LEVEL=advanced node solo/tools/play_page.mjs URL SHOTS
// Needs Playwright (PLAYWRIGHT names its folder) and solo/tools/trial.py serving `build.sh --report`.
import {createRequire} from 'node:module';
import {mkdirSync} from 'node:fs';
const playwright = createRequire(import.meta.url)(process.env.PLAYWRIGHT || 'playwright');
const {BROWSER:kind = 'webkit', SIZE:size = 'phone', HANDS = '1', LEVEL:level = 'standard'} = process.env;
const [url, shots] = process.argv.slice(2), hands = Number(HANDS), start = Date.now();
const seconds = () => ((Date.now() - start) / 1000).toFixed(0);
mkdirSync(shots, {recursive:true});

const browser = await playwright[kind].launch({args:kind === 'chromium'
  ? ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'] : []});
const context = await browser.newContext({reducedMotion:'reduce', locale:'zh-TW', ...size === 'phone'
  ? {viewport:{width:844, height:390}, isMobile:kind !== 'firefox', hasTouch:true}
  : {viewport:{width:1280, height:800}}});
await context.addInitScript(() => localStorage.setItem('mahjong16-pace', 'fast'));
const page = await context.newPage(), problems = [], api = [];
let requests = 0;
page.on('pageerror', error => problems.push(error.message));
page.on('console', message => { if (message.type() === 'error') problems.push(message.text()); });
page.on('request', request => {
  const to = request.url();
  if (to.startsWith('http')) requests++;
  if (to.includes('/api/') || !(to.startsWith(url) || /^(blob|data):/.test(to))) api.push(to);
});
const shot = name => page.screenshot({path:`${shots}/${kind}-${size}-${level}-${name}.png`});
const saved = () => page.evaluate(() => JSON.parse(localStorage.getItem('mahjong16-solo-table')));
const must = (ok, what) => { if (!ok) throw new Error(what); };

// What a simple player presses: win or pong when offered, else pass, else throw the last tile.
const press = () => page.evaluate(() => {
  if (document.querySelector('#modal').open) return document.querySelector('#result-new') ? 'over' : '';
  const buttons = [...document.querySelectorAll('#actions button:not(:disabled)')];
  const pick = ['胡', '自摸', '碰', '過', '開始對局', '出牌'].map(text =>
    buttons.find(button => button.textContent.trim().startsWith(text))).find(Boolean);
  if (pick) { pick.click(); return pick.textContent.trim(); }
  const tile = [...document.querySelectorAll('#hand button:not(:disabled)')].at(-1);
  tile?.click();
  return tile ? 'tile' : '';
});

try {
  await page.goto(url);
  await page.waitForSelector('#home-start:not([disabled])');
  await shot('home');
  await page.click('#home-start');
  await page.waitForSelector('#actions button', {timeout:60000});
  if (level === 'advanced') {
    for (const seat of [1, 2, 3]) {
      await page.evaluate(seat => document.querySelector(`#seat-${seat} .ai-level-toggle`).click(), seat);
      await page.waitForFunction(seat => JSON.parse(localStorage.getItem('mahjong16-solo-table'))
        .levels[seat] === 'advanced', seat);
    }
  }
  await shot('waiting');
  let over = 0, moves = 0, reloads = 0, trips = 0, last = '';
  while (over < hands) {
    must(Date.now() - start < 900000, `stuck after ${over} hands, ${moves} presses, last ${last}`);
    const did = await press();
    if (did === 'over') {
      const {round, hand, done} = await saved();
      must(done, 'the result shows before the hand is saved as over');
      console.log(`${seconds()}s hand ${++over}: round ${round}, ${hand.steps.length} steps`);
      await shot(`result${over}`);
      await page.reload();
      await page.waitForSelector('#result-new');
      must(JSON.stringify(await saved()).includes(JSON.stringify(hand)), 'a finished hand changed on reload');
      if (over < hands) {
        await page.click('#result-new');
        await page.waitForFunction(round => JSON.parse(localStorage.getItem('mahjong16-solo-table'))
          .round > round && !document.querySelector('#modal').open, round);
      }
    } else if (did) {
      last = did;
      if (++moves === 8) await shot('table');
      if (moves % 10 === 0) {
        const {id} = await saved(), asked = requests;
        await page.evaluate(() => document.querySelector('.brand').click());
        must(await page.isVisible('#home-resume') && !await page.isVisible('#me'), 'home does not show at once');
        await page.waitForTimeout(300);
        must(requests === asked, 'going home loads files');
        if (moves % 20) await page.click('#home-resume'); else await page.goForward();
        await page.waitForSelector('#home-panel', {state:'hidden'});
        must((await saved()).id === id, 'another table after a trip home');
        trips++;
      }
      if (moves % 25 === 0) {
        const before = await saved();
        await page.reload();
        await page.waitForSelector('#hand button, #modal[open]');
        const after = await saved();
        must(before.id === after.id && after.hand.steps.length >= before.hand.steps.length
          && JSON.stringify(after.hand.steps).startsWith(JSON.stringify(before.hand.steps).slice(0, -1)),
        'the hand changed on reload');
        reloads++;
      }
    }
    await page.waitForTimeout(40);
  }
  console.log(`${seconds()}s ${moves} presses, ${reloads} reloads and ${trips} trips home during play`);
  must(!api.length, `requests left the page: ${api}`);
  await page.evaluate(() => document.querySelector('#modal').close());
  await page.evaluate(() => document.querySelector('#report').click());
  await page.fill('#report-text', '自動測試');
  await shot('report');
  await page.click('#report-form button');
  await page.waitForFunction(() => !document.querySelector('#modal').open);
  must(api.length === 1 && api[0].endsWith('/api/report'), 'one report');
  must(!problems.length, problems.join('\n'));
  console.log(`${seconds()}s OK`);
} catch (error) {
  await shot('failed').catch(() => {});
  console.log('FAIL', error.message, problems, api);
  process.exitCode = 1;
}
await browser.close();
