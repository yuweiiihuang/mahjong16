import assert from 'node:assert/strict';
import { test } from 'node:test';
import { doorWinds, roundName, tableLabel } from '../../ui/web/door-wind.mjs';

test('door winds start at the opener and follow seating order', () => {
  assert.deepEqual(doorWinds({seating_order:[0,2,1,3], opener:1}), ['W','E','N','S']);
});

test('door winds are unavailable without a valid opener or while waiting', () => {
  const base = {seating_order:[0,2,1,3]};
  for (const state of [base, {...base, opener:null}, {...base, opener:7},
    {...base, opener:1, waiting:true}, null]) assert.equal(doorWinds(state), null);
});

test('the round is named after the round wind and the dealer seat', () => {
  const state = {quan_feng:'E', dealer:1, seat_winds:['E','S','W','N']};
  assert.equal(roundName(state), '東風二局');
  assert.equal(roundName({...state, quan_feng:'N', dealer:2}), '北風三局');
  for (const before of [null, {...state, waiting:true}, {...state, seat_winds:[null,null,null,null]},
    {...state, quan_feng:null}]) assert.equal(roundName(before), '');
});

test('the compass label says whose turn it is, the seats, the opener, the dice and every door wind', () => {
  const who = pid => ['你','右家','對家','左家'][pid];
  const state = {seating_order:[0,1,2,3], opener:2, dice:[3,5,1], dealer:0, dealer_streak:2, quan_feng:'E',
    seat_winds:['E','S','W','N'], actor:1, phase:'TURN', remaining:40, done:false};
  assert.equal(tableLabel(state, who),
    '輪到右家；剩餘 40 張；東風一局；連莊 2；座位 你東、右家南、對家西、左家北；對家開門，骰子 3、5、1；本局門風 你西、右家北、對家東、左家南');
  assert.equal(tableLabel({...state, dice:null, dealer_streak:0, phase:'REACTION'}, who),
    '等待回應；剩餘 40 張；東風一局；座位 你東、右家南、對家西、左家北；對家開門；本局門風 你西、右家北、對家東、左家南');
  assert.equal(tableLabel({...state, opener:null, done:true}, who), '本局結束；剩餘 40 張；東風一局；連莊 2；座位 你東、右家南、對家西、左家北');
});
