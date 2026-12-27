// The rules of the table, in short; docs/rules/ has them in full. Points and tai come from the build.
/** A table of names and texts, without the ones whose text is empty. */
const rows = items => `<table>${items.filter(([, text]) => text).map(([name, text]) =>
  `<tr><th scope="row">${name}</th><td>${text}</td></tr>`).join('')}</table>`;

/** What the rules dialog shows. */
export function rulesPage({rules, scoring:{values, labels}}) {
  const off = [...rules.include_flowers ? [] : ['zheng_hua', 'hua_gang'],
    ...rules.enable_flower_wins ? [] : ['qi_qiang_yi', 'ba_xian']];
  const byTai = new Map();
  for (const [name, tai] of Object.entries({...values, ...rules.award_tai})) {
    // The dealer's grows with each hand kept, so it is under payment.
    if (name !== 'dealer' && tai && !off.includes(name)) byTai.set(tai, [...byTai.get(tai) ?? [], labels[name]]);
  }
  const tai = [...byTai].sort(([a], [b]) => a - b)
    .map(([count, names]) => [`${count} 台`, names.map(name => `<span>${name}</span>`).join('')])
    .concat([['已包含', '門清自摸：門清、自摸<br>全求人：獨聽<br>大、小三元：三元牌<br>大四喜：圈風牌、門風牌'],
      ['花胡', rules.enable_flower_wins && '七搶一和八仙過海只另加莊家的台']]);
  const chi = [!rules.allow_same_tile_discard_after_chi && '同一種牌',
    !rules.allow_other_end_discard_after_chi && '該組順子的另一端'].filter(Boolean).join('，或');
  const pong = [!rules.allow_same_tile_discard_after_pong && '不能打同一種牌',
    !rules.allow_immediate_kakan_after_pong && '不能加槓'].filter(Boolean).join('，也');
  return `<div class="rules-body" tabindex="0">
    <section><h3>收付</h3>${rows([
      ['底', `${rules.base_points}`],
      ['每台', `${rules.tai_points}${rules.tai_cap === null ? '，無上限' : `，上限 ${rules.tai_cap} 台`}`],
      ['放槍', '放槍者付一份'],
      ['自摸', '三家各付一份'],
      ['莊家', `收付加 ${values.dealer} 台，每連莊一次再加 2 台`],
    ])}</section>
    <section><h3>限制</h3>${rows([
      ['吃', chi && `當次不能打${chi}`],
      ['碰', pong && `當次${pong}`],
      ['槓', [!rules.allow_upstream_gang && '不能明槓上家的牌',
        !rules.allow_open_kong_draw_win && '明槓補進的牌不能自摸'].filter(Boolean).join('<br>')],
      ['過碰', rules.pass_blocks_pong && '能碰不碰，自己出牌前不能再碰同一種牌'],
      ['過水', rules.pass_blocks_wins && `能胡不胡、打出自己聽的牌或聽牌時明槓${
        rules.allow_open_kong_draw_win ? '卻沒補到胡的牌' : ''}後，${rules.enable_flower_wins
        ? '除了花胡' : ''}都不能胡<br>摸進不能胡的牌並打出一張後解除，吃、碰、明槓後的出牌不算`],
      ['搶胡', '多家都能胡時，由離放槍者最近的下家胡'],
      ['流局', `牌牆留 ${rules.dead_wall_base} 張，莊家連莊`],
    ])}</section>
    <section class="rules-tai"><h3>台數</h3>${rows(tai)}</section>
  </div>`;
}
