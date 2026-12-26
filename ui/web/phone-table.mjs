import * as THREE from './vendor/three.module.js';
import { sortHand } from './hand-sort.mjs';

// Landscape phones keep the shared 3D table but place it with these table units.
// The own hand is a separate front layer, so its size depends only on screen width.
// The distant camera with a tight crop keeps the side rows nearly upright.
export const PHONE = {
  elevation: 41 * Math.PI / 180, distance: 60, focusZ: -.5,
  river: { near: 2.75, side: 6.35, own: 10, pitch: 1.07, row: 1.46 },
  far: { x: 1.97, z: -5.98, length: 11.75 }, // concealed row and melds of the opposite seat
  // The seats on the left and right: melds in one row down to the hand, and rivers of five
  // moved back a little so the own name fits below the left one.
  side: { x: 10.8, near: 4.5, columns: 5, shift: -.5, meldPitch: 3.45 },
  back: .76, sideBack: .72, meld: .8, meldPitch: 3.255, gap: .35, center: 1.1,
  flower: { scale: .7, pitch: .756 },
};
const ANGLES = [0, Math.PI / 2, Math.PI, -Math.PI / 2];
const TILT = .36, SLOTS = 17, TILE_ASPECT = 1.4, OWN_MELD = .92;

/** Screen boxes, in CSS pixels, for the hand and the controls around it. */
export function phoneFrame(width, height, safe) {
  const left = Math.max(safe.left, 8), right = width - Math.max(safe.right, 8);
  // The hand may use half of the camera inset; the last tile still clears the round corner.
  const handRight = width - (safe.right ? Math.min(30, safe.right) : 8);
  const gap = 8, tile = (handRight - left - 2 * gap - 2) / SLOTS;
  const base = height - Math.max(safe.bottom * .4, 7);
  const handTop = base - tile * TILE_ASPECT * Math.cos(TILT) - tile * .46 * Math.sin(TILT);
  const scale = Math.max(.86, Math.min(1.06, (right - left) / 734));
  return { left, right, handRight, gap, tile, base, handTop, scale };
}

function project(camera, width, height, position) {
  const v = new THREE.Vector3(...position).project(camera);
  return { x: (v.x + 1) * width / 2, y: (1 - v.y) * height / 2 };
}

/** Fit the table between the top edge and the hand; returns how far back the side rows may reach.
 * Action buttons may cover the table, but replay controls stay open, so the table then ends above them. */
export function fitPhoneCamera(camera, width, height, safe, frame, replaying = false) {
  camera.aspect = width / height;
  camera.clearViewOffset();
  camera.position.set(0, PHONE.distance * Math.sin(PHONE.elevation),
    PHONE.distance * Math.cos(PHONE.elevation) + PHONE.focusZ);
  camera.lookAt(0, 0, PHONE.focusZ);
  camera.updateProjectionMatrix(); camera.updateMatrixWorld();
  const point = (x, y, z) => project(camera, width, height, [x, y, z]);
  const top = 7, controls = (height > 370 ? 58 : 50) * frame.scale;
  const far = point(0, 1.08, PHONE.far.z).y;
  const own = point(0, 0, PHONE.river.near + PHONE.river.row + .72).y;
  const room = frame.handTop - (replaying ? controls : 5) - 2 - top;
  // Keep side rows clear of the camera cutout, which ends just inside the safe inset.
  const edge = safe.left ? safe.left * .95 : 3;
  const row = PHONE.side, side = point(row.x + 1.28, 0, row.near);
  const zoom = Math.min((width / 2 - edge) / (side.x - width / 2),
    room / (Math.max(own, side.y) - far));
  const slack = room - (Math.max(own, side.y) - far) * zoom;
  camera.setViewOffset(width, height, width / 2 - width / 2 / zoom,
    far - (top + slack * .6) / zoom, width / zoom, height / zoom);
  camera.updateMatrixWorld();
  // The side rows start below the boxes along the top edge.
  let rowFar = PHONE.far.z;
  while (point(row.x, .65, rowFar).y < top + 38 * frame.scale) rowFar += .05;
  return rowFar;
}

function seatGroup(view, pid, x, z) {
  const group = new THREE.Group();
  group.position.set(x, 0, z);
  group.rotation.y = ANGLES[view.seatPositions[pid]];
  view.tiles.add(group);
  return group;
}

/** Size of the opposite row, and where its melds end on the table. */
function oppositeRow(melds) {
  // Every seat reserves the drawn slot, so tiles do not move when a tile is drawn.
  const { x, length } = PHONE.far, meldLength = melds.length * PHONE.meldPitch * PHONE.meld;
  const natural = (SLOTS - 3 * melds.length) * PHONE.back * 1.03 + meldLength + PHONE.gap;
  const scale = Math.min(1, length / natural);
  return { natural, scale, meldLength, meldsEnd: x + (natural / 2 - meldLength) * scale };
}

function addFlowers(view, pid, { flowers, melds }, crowded) {
  const { scale, pitch } = PHONE.flower, seat = view.seatPositions[pid];
  const add = (id, group, x, z, size = scale) => {
    const tile = view.makeTile(id, false);
    tile.scale.setScalar(size);
    tile.position.set(x, .19, z);
    group.add(tile);
  };
  if (seat % 2) {
    // Facing their owner like the river, in rows of four behind its far end.
    const side = seat === 1 ? 1 : -1, { columns, shift } = PHONE.side;
    const group = seatGroup(view, pid, 0, 0);
    const end = columns * PHONE.river.pitch / 2 - shift + pitch / 2 + .05;
    flowers.forEach((id, i) => add(id, group, side * (end + Math.floor(i / 4) * pitch),
      PHONE.river.side + (i % 4) * TILE_ASPECT * scale * 1.05));
    return;
  }
  // Own flowers continue to the right of the own river. The opposite ones stay in one row above
  // their river and grow to the left, up to the side seats; a longer row shrinks. A second row of
  // discards pushes them back to the concealed tiles, where they also end before the melds.
  const right = crowded ? Math.min(-.87, oppositeRow(melds).meldsEnd - .05) : -.87;
  const fit = seat === 0 ? Math.min(1, 6 / flowers.length)
    : Math.min(1, (right + 5.41) / (flowers.length * pitch));
  const start = seat === 0 ? 5.8 : Math.min(-2.76, right - (flowers.length - .5) * pitch * fit);
  flowers.forEach((id, i) => add(id, view.tiles, start + i * pitch * fit,
    seat === 0 ? 4.4 : crowded ? -5.46 : -4.23, scale * fit));
}

/** CHI stores the claimed discard last; show it between the two sorted hand tiles. */
export function meldTiles({ type, tiles }) {
  if (type !== 'CHI') return tiles;
  const own = tiles.slice(0, 2);
  return [Math.min(...own), tiles[2], Math.max(...own)];
}

function addMelds(view, pid, melds, group, start, direction, scale,
  pitch = PHONE.meldPitch) {
  const width = pitch * scale;
  melds.forEach((meld, i) => {
    const holder = new THREE.Group();
    holder.scale.setScalar(scale);
    holder.position.x = start + direction * i * width + (direction > 0 ? 0 : -width) + .5 * scale;
    view.addMeld(pid, meld, holder, 0, 0);
    group.add(holder);
  });
}

function addBacks(view, group, player, start, direction, size, z) {
  const pitch = size * 1.03;
  for (let i = 0; i < player.count; i++) {
    const tile = view.makeTile(null, true);
    tile.scale.setScalar(size);
    const apart = player.has_drawn && i === player.count - 1 ? .35 * size : 0;
    tile.position.set(start + direction * ((i + .5) * pitch + apart), .705 * size, z);
    group.add(tile);
  }
}

/** Opponent hands stay as small standing backs beside their exposed melds. */
export function placePhoneSeat(view, pid, state) {
  const seat = view.seatPositions[pid], player = state.players[pid], { melds } = player;
  addFlowers(view, pid, player, state.rivers[pid].length > 15);
  if (seat === 0) return;
  const slots = SLOTS - 3 * melds.length;
  if (seat === 2) {
    const { natural, scale, meldLength } = oppositeRow(melds);
    const group = seatGroup(view, pid, PHONE.far.x, PHONE.far.z);
    // Melds sit on the viewer's right.
    addMelds(view, pid, melds, group, -natural * scale / 2, 1, PHONE.meld * scale);
    addBacks(view, group, player,
      (-natural / 2 + meldLength + PHONE.gap) * scale, 1, PHONE.back * scale, .2);
    return;
  }
  // Side seats keep their backs on the outer edge at the far end, so the melds beside them can
  // use the whole length: a fourth meld makes the row slightly smaller instead of longer.
  const { x, near, meldPitch } = PHONE.side, far = view.phone.rowFar, length = near - far;
  const side = seat === 1 ? 1 : -1;
  const group = seatGroup(view, pid, side * x, (near + far) / 2);
  addMelds(view, pid, melds, group, -side * length / 2, side,
    Math.min(PHONE.meld, length / (Math.max(1, melds.length) * meldPitch)), meldPitch);
  // The row also leaves room for the gap before a drawn tile.
  const row = slots * 1.03 + .35, back = Math.min(PHONE.sideBack, length / row);
  addBacks(view, group, player, side * (length / 2 - row * back), side, back, 1.1);
}

export function placePhoneRiver(view, pid, river, last) {
  const seat = view.seatPositions[pid], shape = PHONE.river;
  const columns = seat % 2 ? PHONE.side.columns : shape.own, limit = seat % 2 ? 3 : 2;
  const radius = seat % 2 ? shape.side : shape.near;
  const group = seatGroup(view, pid, [0, radius, 0, -radius][seat], [radius, PHONE.side.shift, -radius, PHONE.side.shift][seat]);
  group.userData.riverPid = pid;
  // Extra rows shrink into the reserved depth, so no discard is hidden.
  const depth = rows => (rows - 1) * shape.row + TILE_ASPECT;
  const rows = Math.ceil(river.length / columns);
  const scale = Math.min(1, depth(limit) / depth(Math.max(1, rows)));
  river.forEach((id, i) => {
    const tile = view.makeTile(id, false);
    tile.scale.setScalar(scale); tile.position.y *= scale;
    tile.position.x = (i % columns - (columns - 1) / 2) * shape.pitch * scale;
    tile.position.z = Math.floor(i / columns) * shape.row * scale - (1 - scale) * TILE_ASPECT / 2;
    if (seat === 2) tile.rotation.z = Math.PI;
    if (last?.pid === pid && i === river.length - 1) view.markLatest(tile);
    tile.userData.riverIndex = i;
    group.add(tile);
  });
}

/** Own melds and hand in fixed slots of the front layer; the melds lie flat, the hand stands. */
export function placePhoneHand(view, state, selected, sortOrder) {
  const { frame, height, handLayer, ownMelds } = view.phone;
  const melds = state.players[0].melds;
  const gap = Math.min(frame.gap,
    (frame.handRight - frame.left - SLOTS * frame.tile) / (melds.length + 1));
  let x = frame.left;
  const add = (tile, left, lift = 0) => {
    const holder = new THREE.Group();
    tile.position.set(0, TILE_ASPECT / 2 + lift, 0);
    holder.add(tile);
    holder.scale.setScalar(frame.tile * .975);
    holder.rotation.x = TILT;
    holder.position.set(left + frame.tile / 2, height - frame.base, 0);
    handLayer.add(holder);
    if (tile.userData.action) {
      const top = frame.handTop - lift * frame.tile;
      tile.userData.hit = { left, top, width: frame.tile, height: height - top };
    }
  };
  for (const meld of melds) {
    // Three slots hold any meld: the fourth tile of a kong lies on top, as on the table.
    const holder = new THREE.Group(), size = frame.tile * .975 * OWN_MELD;
    view.addMeld(0, meld, holder, 0, 0);
    holder.scale.setScalar(size);
    // The front edge meets the bottom of the hand; ownMelds is tilted by the camera elevation.
    const y = height - frame.base + TILE_ASPECT / 2 * Math.sin(PHONE.elevation) * size;
    holder.position.set(x + size / 2, y * Math.cos(PHONE.elevation), -y * Math.sin(PHONE.elevation));
    ownMelds.add(holder);
    x += 3 * frame.tile + gap;
  }
  const blocked = id => Boolean(state.blocked_discards?.includes(id));
  const candidate = (id, from) => Boolean(
    selected?.tingCandidates?.some(a => a.from === from && (from === 'drawn' || a.tile === id)));
  // Raised tiles stay below the action buttons.
  const LIFT = .22;
  sortHand(state.hand, sortOrder).forEach((id, index) => {
    const action = selected?.chiCards ? { type: 'CHI_PICK', tile: id, from: 'hand' }
      : blocked(id) ? { type: 'DISCARD', tile: id, from: 'hand' }
        : state.legal_actions.find(a => a.type === 'DISCARD' && a.tile === id && a.from === 'hand');
    const ting = candidate(id, 'hand');
    const chosen = ting || (selected?.tile === id && selected?.from === 'hand'
      && (selected.index === undefined || selected.index === index))
      || Boolean(selected?.chiCards?.some(a => a.index === index));
    const tile = view.makeTile(id, true, action, chosen, blocked(id));
    tile.userData.index = index;
    add(tile, x, chosen ? LIFT : 0);
    x += frame.tile;
  });
  if (state.drawn === null || state.drawn === undefined) return;
  const id = state.drawn;
  const action = blocked(id) ? { type: 'DISCARD', tile: id, from: 'drawn' }
    : state.legal_actions.find(a => a.type === 'DISCARD' && a.from === 'drawn');
  const ting = candidate(id, 'drawn'), chosen = ting || selected?.from === 'drawn';
  add(view.makeTile(id, true, action, chosen, blocked(id)), x + gap,
    chosen ? LIFT : 0);
}

/** Table point under a hand tile, where its discard animation starts. */
export function phoneDiscardStart(camera, width, height, hit) {
  const ray = new THREE.Vector3((hit.left + hit.width / 2) / width * 2 - 1,
    1 - (hit.top + hit.width * .7) / height * 2, .5).unproject(camera).sub(camera.position);
  return camera.position.clone().addScaledVector(ray, (.8 - camera.position.y) / ray.y);
}
