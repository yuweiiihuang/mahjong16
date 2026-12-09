// 本手門風：開門者為東，依座次（下家方向）為南、西、北。座位風位另見 seat_winds。
export function doorWinds(state) {
  const order = state?.seating_order;
  if (!state || state.waiting || !Array.isArray(order) || !order.includes(state.opener)) return null;
  const start = order.indexOf(state.opener), result = [];
  order.forEach((_, i) => { result[order[(start + i) % order.length]] = ['E','S','W','N'][i]; });
  return result;
}
