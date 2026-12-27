// The rules a player may choose before a table opens: defaults, checks, and the dialog for them.
// Each key but `own_flower_tai` is a setting of the engine; see engine/src/rules.rs.

export const DEFAULTS = Object.freeze({
  base_points:100, tai_points:20, tai_cap:null, include_flowers:true,
  own_flower_tai:true, enable_flower_wins:true,
  pass_blocks_wins:true, pass_blocks_pong:true,
  allow_upstream_gang:false, allow_immediate_kakan_after_pong:false, allow_open_kong_draw_win:false,
  allow_same_tile_discard_after_chi:false, allow_other_end_discard_after_chi:false,
  allow_same_tile_discard_after_pong:false,
});
const STAKES = [[50, 20], [100, 20], [300, 100]];
// Session::restore keeps points as 32-bit numbers; these stay far below that for any table.
const LIMITS = {base_points:[0, 10000], tai_points:[0, 10000], tai_cap:[1, 1000]};
const MORE = [
  ['過水過碰', [['pass_blocks_wins', '能胡不胡，暫時不能再胡'], ['pass_blocks_pong', '能碰不碰，出牌前不能再碰']]],
  ['槓', [['allow_upstream_gang', '可以明槓上家的牌'], ['allow_immediate_kakan_after_pong', '碰後可以馬上加槓'],
    ['allow_open_kong_draw_win', '明槓補牌可以自摸']]],
  ['吃碰後出牌', [['allow_same_tile_discard_after_chi', '吃後可以打同一種牌'],
    ['allow_other_end_discard_after_chi', '吃後可以打另一端的牌'],
    ['allow_same_tile_discard_after_pong', '碰後可以打同一種牌']]],
];
const FLOWERS = ['own_flower_tai', 'enable_flower_wins'];
const SHOWN = ['base_points', 'tai_points', 'include_flowers'];

const within = (key, value) => Number.isInteger(value) && value >= LIMITS[key][0] && value <= LIMITS[key][1];
/** Whether every setting is there, with a value the engine takes. */
export const valid = rules => Boolean(rules) && Object.keys(rules).length === Object.keys(DEFAULTS).length
  && Object.entries(DEFAULTS).every(([key, value]) => key in LIMITS
    ? within(key, rules[key]) || value === null && rules[key] === null
    : typeof rules[key] === 'boolean');

/** The numbers `Settings::read` in src/table.rs takes, in its order. */
export const numbers = rules => Object.keys(DEFAULTS).map(key => Number(rules[key] ?? 0));

/** What the settings of a hand record say on a table with these rules. */
export function recorded(record, {own_flower_tai, ...rules}) {
  return {...record, rules:{...record.rules, ...rules,
    enable_flower_wins:rules.include_flowers && rules.enable_flower_wins,
    award_tai:own_flower_tai ? {} : {zheng_hua:0}}};
}

/** Whether 更多規則 differs from the default. Flower settings say nothing without flowers. */
const changed = rules => Object.keys(DEFAULTS).some(key => !SHOWN.includes(key)
  && (rules.include_flowers || !FLOWERS.includes(key)) && rules[key] !== DEFAULTS[key]);

export const summary = rules => [`場規 ${rules.base_points}/${rules.tai_points}`,
  rules.include_flowers ? '有花' : '無花', ...changed(rules) ? ['自訂規則'] : []].join('・');

const toggle = ([key, text]) => `<label class="setting-row">${text}<input type="checkbox" data-rule="${key}"></label>`;
const number = (key, placeholder = '') => `<input type="text" inputmode="numeric" maxlength="5" autocomplete="off" data-rule="${key}" placeholder="${placeholder}">`;
const group = (name, rows) => `<section class="settings-section"><h3>${name}</h3>${rows}</section>`;

/** Fill the dialog that `modal` opens. `save` gets the whole set after every change. */
export function openRules({modal, rules, save}) {
  modal('場規', `<div class="settings-header"></div><div class="settings-body">
    <fieldset class="stakes"><legend>底／台</legend>${[...STAKES.map(pair => pair.join('/')), '自訂'].map(name =>
      `<label><input type="radio" name="stakes" value="${name}"><span>${name}</span></label>`).join('')}</fieldset>
    <div class="own-stakes"><label>底${number('base_points')}</label><label>每台${number('tai_points')}</label></div>
    ${toggle(['include_flowers', '花牌'])}
    <details><summary>更多規則</summary>
      ${group('台數', `<label class="setting-row">總台上限<span>${number('tai_cap', '不限')}台</span></label>`
        + toggle(['own_flower_tai', '正花計台']) + toggle(['enable_flower_wins', '花胡（七搶一、八仙過海）']))}
      ${MORE.map(([name, rows]) => group(name, rows.map(toggle).join(''))).join('')}
      <button type="button" class="reset-rules">恢復預設</button>
    </details></div>`, 'settings-dialog table-rules-dialog');
  const dialog = document.querySelector('.table-rules-dialog'), find = selector => dialog.querySelector(selector);
  find('.settings-header').append(find('#modal-title'));
  const fields = [...dialog.querySelectorAll('[data-rule]')], stakes = [...dialog.querySelectorAll('[name=stakes]')];
  let own = !STAKES.some(([base, tai]) => base === rules.base_points && tai === rules.tai_points);

  const show = () => {
    for (const field of fields) {
      const value = rules[field.dataset.rule];
      if (field.type === 'checkbox') field.checked = value;
      else if (field !== document.activeElement) field.value = value ?? '';
    }
    for (const key of FLOWERS) {
      const field = find(`[data-rule=${key}]`);
      field.disabled = !rules.include_flowers;
      field.checked &&= rules.include_flowers;
    }
    for (const choice of stakes) {
      choice.checked = choice.value === (own ? '自訂' : `${rules.base_points}/${rules.tai_points}`);
    }
    find('.own-stakes').hidden = !own;
    find('.reset-rules').hidden = !changed(rules);
  };
  const change = values => {
    const next = {...rules, ...values};
    if (!valid(next)) return;
    const same = Object.keys(next).every(key => next[key] === rules[key]);
    rules = next;
    show();
    if (!same) save(rules);
  };
  for (const field of fields) {
    const key = field.dataset.rule;
    if (field.type === 'checkbox') { field.onchange = () => change({[key]:field.checked}); continue; }
    let before;
    field.onfocus = () => { before = rules[key]; };
    field.oninput = () => {
      const text = field.value.trim();
      const value = text === '' && DEFAULTS[key] === null ? null : /^\d+$/.test(text) ? Number(text) : NaN;
      // The part of a number that turns out too large must not stay.
      change({[key]:value === null || within(key, value) ? value : before});
    };
    field.onblur = show;  // A number that is not taken gives way to the one before it.
  }
  for (const choice of stakes) {
    choice.onchange = () => {
      own = choice.value === '自訂';
      const [base_points, tai_points] = own ? [rules.base_points, rules.tai_points] : choice.value.split('/').map(Number);
      change({base_points, tai_points});
    };
  }
  find('.reset-rules').onclick = () => change({...DEFAULTS, ...Object.fromEntries(SHOWN.map(key => [key, rules[key]]))});
  show();
}
