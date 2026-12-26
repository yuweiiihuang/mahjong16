export const WIND_LABELS = {E: '東', S: '南', W: '西', N: '北'};

// 本局門風：開門者為東，依座次（下家方向）為南、西、北。每局會換，只影響計台。
// 座位風（seat_winds）一將內不變，首任莊家坐東。
export function doorWinds(state) {
  const order = state?.seating_order;
  if (!state || state.waiting || !Array.isArray(order) || !order.includes(state.opener)) return null;
  const start = order.indexOf(state.opener), result = [];
  order.forEach((_, i) => { result[order[(start + i) % order.length]] = ['E','S','W','N'][i]; });
  return result;
}

// 圈風加上這一圈第幾家做莊，例如「東風二局」。抽座位前沒有名稱。
export function roundName(state) {
  const round = WIND_LABELS[state?.quan_feng], dealer = {E: '一', S: '二', W: '三', N: '四'}[state?.seat_winds?.[state.dealer]];
  return round && dealer && !state.waiting ? `${round}風${dealer}局` : '';
}

/** What the compass and its dice show, in words; who(pid) names a player. */
export function tableLabel(state, who) {
  const door = doorWinds(state);
  const list = winds => state.seating_order.map(pid => `${who(pid)}${WIND_LABELS[winds[pid]]}`).join('、');
  return [
    state.done ? '本局結束' : state.phase === 'REACTION' || state.actor === null ? '等待回應' : `輪到${who(state.actor)}`,
    `剩餘 ${state.remaining} 張`, roundName(state), state.dealer_streak && `連莊 ${state.dealer_streak}`,
    !state.waiting && state.seat_winds?.every(wind => WIND_LABELS[wind]) && `座位 ${list(state.seat_winds)}`,
    door && `${who(state.opener)}開門${state.dice ? `，骰子 ${state.dice.join('、')}` : ''}`,
    door && `本局門風 ${list(door)}`,
  ].filter(Boolean).join('；');
}
