export const WIND_LABELS = {E: '東', S: '南', W: '西', N: '北'};

// 本手門風：開門者為東，依座次（下家方向）為南、西、北。座位風位另見 seat_winds。
export function doorWinds(state) {
  const order = state?.seating_order;
  if (!state || state.waiting || !Array.isArray(order) || !order.includes(state.opener)) return null;
  const start = order.indexOf(state.opener), result = [];
  order.forEach((_, i) => { result[order[(start + i) % order.length]] = ['E','S','W','N'][i]; });
  return result;
}

// 圈風加上這一圈第幾家做莊，例如「東風二局」。用數字，才不會和本手門風混淆。抽座位前沒有名稱。
export function roundName(state) {
  const round = WIND_LABELS[state?.quan_feng], dealer = {E: '一', S: '二', W: '三', N: '四'}[state?.seat_winds?.[state.dealer]];
  return round && dealer && !state.waiting ? `${round}風${dealer}局` : '';
}

/** What the compass and its dice show, in words; who(pid) names a player. */
export function tableLabel(state, who) {
  const door = doorWinds(state);
  return [
    state.done ? '本局結束' : state.phase === 'REACTION' || state.actor === null ? '等待回應' : `輪到${who(state.actor)}`,
    `剩餘 ${state.remaining} 張`, roundName(state), state.dealer_streak && `連莊 ${state.dealer_streak}`,
    door && `${who(state.opener)}開門${state.dice ? `，骰子 ${state.dice.join('、')}` : ''}`,
    door && `門風 ${state.seating_order.map(pid => `${who(pid)}${WIND_LABELS[door[pid]]}`).join('、')}`,
  ].filter(Boolean).join('；');
}
