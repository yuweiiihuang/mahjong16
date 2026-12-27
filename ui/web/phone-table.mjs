import * as THREE from './vendor/three.module.js';
import { sortHand } from './hand-sort.mjs';

// Landscape phones keep the shared 3D table but place it with these table units.
// The own hand is a separate front layer, so its size depends only on screen width.
// The distant camera with a tight crop keeps the side rows nearly upright.
export const PHONE = {
  elevation: 41 * Math.PI / 180, distance: 60, focusZ: -.5,
  river: { near: 2.75, side: 6.35, own: 10, pitch: 1.07, row: 1.46 },
  far: { x: 1.97, z: -5.98, length: 11.75 }, // concealed row and melds of the opposite seat
  // The seats on the right and left: melds in one row down to the hand, and rivers of five. The
  // shifts leave room for each owner's flowers at the near or far end, and for the own name.
  side: { x: 10.8, near: 4.5, columns: 5, shift: { 1: -.5, 3: -.15 }, meldPitch: 3.45 },
  back: .76, sideBack: .72, meld: .8, meldPitch: 3.255, gap: .35, center: 1.1,
  flower: { scale: .7, pitch: .756 },
  name: { width: 104, height: 38 }, // most the own name plate takes, in pixels before scaling
};
const ANGLES = [0, Math.PI / 2, Math.PI, -Math.PI / 2];
const LEFT_FLOWERS_FAR = -5.86; // four full-size flowers beyond the left river
const OPPOSITE_FLOWERS = 4.7; // longest row of opposite flowers, up to the right river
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
  // The tops of the standing backs at the near end of the left row reach further out, but may
  // stand beside the cutout.
  const row = PHONE.side, side = point(row.x + 1.28, 0, row.near);
  const back = point(row.x + 1.28, PHONE.sideBack * TILE_ASPECT, row.near);
  const zoom = Math.min((width / 2 - edge) / (side.x - width / 2), (width / 2 - 1) / (back.x - width / 2),
    room / (Math.max(own, side.y) - far));
  const slack = room - (Math.max(own, side.y) - far) * zoom;
  camera.setViewOffset(width, height, width / 2 - width / 2 / zoom,
    far - (top + slack * .6) / zoom, width / zoom, height / zoom);
  camera.updateMatrixWorld();
  // The side rows start below the boxes along the top edge.
  let rowFar = PHONE.far.z;
  while (rowFar < 0 && point(row.x, .65, rowFar).y < top + 38 * frame.scale) rowFar += .05;
  return rowFar;
}

/** Room between the tiles and the names. By the own name in the lower corner: `rowNear`, where the
 * left seat's row ends above it, and `flowers`, where the own flowers may start. Along the top edge,
 * in pixels: `opposite`, where the opposite name must end; `right`, where the right name may start,
 * which leaves half the size for that many opposite flowers. On the table: `flowersEnd`, the room for
 * those flowers before the right name; and `leftFar`, how far back the left flowers may reach given
 * the number of rows, the end of the left name and the start of the opposite one. */
export function phoneCorner(camera, width, height, frame) {
  const point = (x, z, y = 0) => project(camera, width, height, [x, y, z]), { x, near } = PHONE.side;
  const { far, river, flower } = PHONE, namesEnd = 7 + 38 * frame.scale;
  const top = frame.handTop - 6 - PHONE.name.height * frame.scale;
  // Every search stops at a limit, so a window too low for the table still gets a layout.
  let rowNear = near;
  while (rowNear > 2 && point(-x, rowNear).y > top - 2) rowNear -= .05;
  const z = PHONE.river.near + PHONE.river.row + TILE_ASPECT / 2, unit = point(1, z).x - width / 2;
  let below = LEFT_FLOWERS_FAR;
  const outer = -PHONE.river.side - 2 * PHONE.river.row - TILE_ASPECT / 2;
  while (below < 0 && point(outer, below, .3).y < namesEnd) below += .03;
  // Everything further back lies to the right of this point.
  const beside = point(outer, below).x - 3;
  const rowEnd = rows => point(outer + rows * TILE_ASPECT * flower.scale * 1.05, LEFT_FLOWERS_FAR, .4).x + 3;
  const halfRiver = river.own / 2 * river.pitch, secondRow = -river.near - river.row - TILE_ASPECT / 2;
  const row = point(-halfRiver, secondRow, .4), rowRight = point(halfRiver, secondRow, .4);
  let opposite = point(far.x - far.length / 2, far.z, .8).x;
  if (row.y < namesEnd) opposite = Math.min(opposite, row.x);
  return { rowNear, flowers: (frame.left + PHONE.name.width * frame.scale + 4 - width / 2) / unit,
    opposite,
    right: flowers => Math.max(point(far.x + far.length / 2, far.z, .8).x,
      rowRight.y < namesEnd
        ? point(halfRiver + .03 + Math.min(OPPOSITE_FLOWERS, flowers * flower.pitch) / 2, secondRow, .4).x : 0),
    flowersEnd: nextName => rowRight.y < namesEnd ? Math.min(OPPOSITE_FLOWERS,
      (nextName - 3 - width / 2) / (point(1, secondRow, .4).x - width / 2) - halfRiver - .03) : OPPOSITE_FLOWERS,
    leftFar: (rows, nameEnd, nextName) =>
      nameEnd <= beside && rowEnd(rows) <= nextName ? LEFT_FLOWERS_FAR : below };
}

function seatGroup(view, pid, x, z) {
  const group = new THREE.Group();
  group.position.set(x, 0, z);
  group.rotation.y = ANGLES[view.seatPositions[pid]];
  view.tiles.add(group);
  return group;
}

/** Size of the opposite row. */
function oppositeRow(melds) {
  // Every seat reserves the drawn slot, so tiles do not move when a tile is drawn.
  const meldLength = melds.length * PHONE.meldPitch * PHONE.meld;
  const natural = (SLOTS - 3 * melds.length) * PHONE.back * 1.03 + meldLength + PHONE.gap;
  return { natural, scale: Math.min(1, PHONE.far.length / natural), meldLength };
}

/** Group with the first discard row on its x axis: x grows to the owner's right, z towards them. */
function riverGroup(view, pid) {
  const seat = view.seatPositions[pid], { near, side } = PHONE.river, { shift } = PHONE.side;
  return seatGroup(view, pid, [0, side, 0, -side][seat], [near, shift[1], -near, shift[3]][seat]);
}

/** As on the full table: beside the river at the owner's left hand, level with its outer edge. */
function addFlowers(view, pid, flowers) {
  const { scale, pitch } = PHONE.flower, seat = view.seatPositions[pid], side = seat % 2;
  const add = (id, group, x, z, size = scale) => {
    const tile = view.makeTile(id, false);
    tile.scale.setScalar(size);
    tile.position.set(x, .19, z);
    if (seat === 2) tile.rotation.z = Math.PI;
    group.add(tile);
  };
  const { pitch: column, row } = PHONE.river, group = riverGroup(view, pid);
  const edge = -((side ? PHONE.side.columns : PHONE.river.own) - 1) / 2 * column - .5;
  // Four in a row, then more rows inwards. The opposite seat has no room for a second row, so its
  // single row shrinks to end before the melds on the right.
  const inRow = seat === 2 ? Math.max(4, flowers.length) : 4;
  const { corner } = view.phone, names = seat > 1 && view.topNames?.();
  const room = seat === 0 ? edge - .03 - corner.flowers : seat === 2
    ? corner.flowersEnd(names ? names.right : Infinity)
    // The left ones pass between the left and the opposite name, or end below them.
    : seat === 3 ? edge - .03 + PHONE.side.shift[3] - corner.leftFar(Math.ceil(flowers.length / inRow),
      names ? names.leftEnd : Infinity, names ? names.opposite : 0) : Infinity;
  const fit = Math.max(.3, Math.min(1, room / (Math.min(inRow, flowers.length) * pitch)));
  const size = scale * fit;
  const outer = (side ? 2 : 1) * row + TILE_ASPECT / 2 - size * TILE_ASPECT / 2;
  flowers.forEach((id, i) => add(id, group, edge - (i % inRow + .5) * pitch * fit - .03,
    outer - Math.floor(i / inRow) * TILE_ASPECT * size * 1.05, size));
}

/** CHI stores the claimed discard last; show it between the two sorted hand tiles. */
export function meldTiles({ type, tiles }) {
  if (type !== 'CHI') return tiles;
  const own = tiles.slice(0, 2);
  return [Math.min(...own), tiles[2], Math.max(...own)];
}

function addMelds(view, pid, melds, group, start, scale,
  pitch = PHONE.meldPitch) {
  const width = pitch * scale;
  melds.forEach((meld, i) => {
    const holder = new THREE.Group();
    holder.scale.setScalar(scale);
    holder.position.x = start + i * width + .5 * scale;
    view.addMeld(pid, meld, holder, 0, 0);
    group.add(holder);
  });
}

function addBacks(view, group, player, start, size, z) {
  const pitch = size * 1.03;
  for (let i = 0; i < player.count; i++) {
    const tile = view.makeTile(null, true);
    tile.scale.setScalar(size);
    const apart = player.has_drawn && i === player.count - 1 ? .35 * size : 0;
    tile.position.set(start + (i + .5) * pitch + apart, .705 * size, z);
    group.add(tile);
  }
}

/** Opponent hands stay as small standing backs beside their exposed melds. */
export function placePhoneSeat(view, pid, state) {
  const seat = view.seatPositions[pid], player = state.players[pid], { melds } = player;
  addFlowers(view, pid, player.flowers);
  if (seat === 0) return;
  const slots = SLOTS - 3 * melds.length;
  if (seat === 2) {
    const { natural, scale, meldLength } = oppositeRow(melds);
    const group = seatGroup(view, pid, PHONE.far.x, PHONE.far.z);
    addMelds(view, pid, melds, group, -natural * scale / 2, PHONE.meld * scale);
    addBacks(view, group, player,
      (-natural / 2 + meldLength + PHONE.gap) * scale, PHONE.back * scale, .2);
    return;
  }
  // Side seats keep their backs on the outer edge at the owner's right, so the melds beside them
  // can use the whole length: a fourth meld makes the row slightly smaller instead of longer.
  const { x, meldPitch } = PHONE.side, far = view.phone.rowFar;
  // On low screens the left row ends above the own name.
  const near = seat === 1 ? PHONE.side.near : view.phone.corner.rowNear, length = near - far;
  const group = seatGroup(view, pid, seat === 1 ? x : -x, (near + far) / 2);
  addMelds(view, pid, melds, group, -length / 2,
    Math.min(PHONE.meld, length / (Math.max(1, melds.length) * meldPitch)), meldPitch);
  // The row also leaves room for the gap before a drawn tile.
  const row = slots * 1.03 + .35, back = Math.min(PHONE.sideBack, length / row);
  addBacks(view, group, player, length / 2 - row * back, back, 1.1);
}

export function placePhoneRiver(view, pid, river, last) {
  const seat = view.seatPositions[pid], shape = PHONE.river;
  const columns = seat % 2 ? PHONE.side.columns : shape.own, limit = seat % 2 ? 3 : 2;
  const group = riverGroup(view, pid);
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
