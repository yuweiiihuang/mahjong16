import { DEFAULT_ORDER, sortHand } from './hand-sort.mjs';
import { DEFAULT_TILE_FONT, validTileFont, tileAsset } from './tile-fonts.mjs?v=imahjong-full-4';
import * as THREE from './vendor/three.module.js';
import { RoundedBoxGeometry } from './vendor/RoundedBoxGeometry.js';
import { loadTileImage } from './tile-images.mjs';
import { WIND_LABELS, doorWinds } from './door-wind.mjs?v=compass-4';
import { PHONE, fitPhoneCamera, meldTiles, phoneDiscardStart, phoneFrame, placePhoneHand,
  phoneCorner, placePhoneRiver, placePhoneSeat } from './phone-table.mjs?v=wide-43';

// All seats share these physical dimensions, this table, and this camera.
const TILE = { width: 1, height: 1.4, depth: .42, pitch: 1.045 };
// Keep one concealed slot free for the claim-before-discard stage.
const MELD_START = -9.1;
const HAND_END = 15 * TILE.pitch / 2;
const DRAWN_X = HAND_END + TILE.pitch + .55;
const OWN_HAND_Z = 1.8;
const ANGLES = [0, Math.PI / 2, Math.PI, -Math.PI / 2];
const SEATS = [[0, 9.1], [11.2, 0], [0, -9.1], [-11.2, 0]];
const RIVERS = [[0, 3.3], [5.6, 0], [0, -3.3], [-5.6, 0]];
// Table centre, all in table units: an ivory plate with the winds and dice, the round-wind die on its
// left, and the wall count on its right with three wall tiles on the opener's side of the number.
const COMPASS = {width: 4.3, depth: 3.3, height: .3, band: .76, gap: .07, margin: .13,
  die: .4, rolled: .46, roundDie: {x: -2.78, z: 1.15, size: .72, turn: .3},
  count: {x: 3.55, z: -.24, width: 1, depth: .9}, wallScale: .4, wallTilt: -14*Math.PI/180};
const WIND_TILE = { E: 27, S: 28, W: 29, N: 30 }, WIND_ORDER = Object.keys(WIND_TILE);
const PIPS = {1:[[0,0]], 2:[[-1,-1],[1,1]], 3:[[-1,-1],[0,0],[1,1]], 4:[[-1,-1],[1,-1],[-1,1],[1,1]],
  5:[[-1,-1],[1,-1],[0,0],[-1,1],[1,1]], 6:[[-1,-1],[-1,0],[-1,1],[1,-1],[1,0],[1,1]]};
const COMPASS_PIXELS = 240;
// Seat colours, the same as --wind-* in style.css, which a canvas cannot read. A side is a pale tint
// of its colour until its player is to act; it is plain while the winds are unknown.
const WIND_COLORS = {E:'#efbd62', S:'#ed8690', W:'#76cbd8', N:'#b9a0e6'};
const COMPASS_TINT = '59', COMPASS_PLAIN = '#e6e2d0';
const DISCARD_FALLBACK_MS = 1000;
// Loose tiles and dice on either side of the home buttons, in tile widths from each group's middle.
const HOME = {panel:280, margin:14, tile:1.7, low:.61, width:4.1,
  tiles:[[31,-1.39,.15,.16],[32,-.05,-.18,-.07],[33,1.28,.32,-.3],[null,.58,-1.95,.42]],
  dice:[[3,-.8,.4,.35],[5,.35,-.45,-.42],[1,.56,1.02,.14]], die:.66};

// The five faces seen on a standing die. Opposite faces add up to seven, and 1, 2, 3 run
// clockwise around their corner. The front never shows the red 1 or 4 below another number.
export function dieFaces(top) {
  const front = {1:5, 6:5, 2:3, 5:3, 3:2, 4:2}[top];
  const low = value => Math.min(value,7-value), right = 6-low(top)-low(front);
  const flips = [top > 3, front > 3, low(front) % 3 === (low(top)+1) % 3].filter(Boolean).length;
  const side = flips % 2 ? 7-right : right;
  return {top, front, right:side, back:7-front, left:7-side};
}

export class MahjongTableView {
  constructor(container, onPick, faceFont = DEFAULT_TILE_FONT) {
    this.container = container;
    this.onPick = onPick;
    // canvas text can't use var(): resolve the shared UI font stack once
    this.uiFont = globalThis.getComputedStyle?.(container).getPropertyValue('--font-ui').trim() || 'sans-serif';
    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(30, 1, .1, 180);
    this.camera.position.set(0, 24, 42);
    this.camera.lookAt(0, 0, .2);
    this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    this.renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.22;
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    this.renderer.domElement.className = 'table-canvas';
    this.renderer.domElement.setAttribute('aria-hidden', 'true');
    container.prepend(this.renderer.domElement);
    this.scene.add(new THREE.HemisphereLight(0xf2f8f5, 0x476451, 2.25));
    const key = new THREE.DirectionalLight(0xfff8ee, 3.2);
    key.position.set(-12, 30, 18);
    key.castShadow = true;
    key.shadow.mapSize.set(2048, 2048);
    key.shadow.camera.left = -24; key.shadow.camera.right = 24;
    key.shadow.camera.top = 24; key.shadow.camera.bottom = -24;
    key.shadow.camera.far = 90;
    key.shadow.normalBias = .03; key.shadow.bias = -.0002;
    key.shadow.radius = 3;
    this.scene.add(key);
    const fill = new THREE.DirectionalLight(0xdbeae5, .6);
    fill.position.set(18, 12, -12); this.scene.add(fill);
    this.ivory = new THREE.MeshPhysicalMaterial({ color: 0xf7f6ef, roughness: .32,
      metalness: 0, clearcoat: .18, clearcoatRoughness: .3 });
    this.jade = new THREE.MeshPhysicalMaterial({ color: 0x196241, roughness: .35,
      metalness: 0, clearcoat: .22, clearcoatRoughness: .3 });
    this.bodyGeometry = new RoundedBoxGeometry(TILE.width, TILE.height, .34, 3, .045);
    this.backGeometry = new RoundedBoxGeometry(TILE.width, TILE.height, .12, 3, .045);
    this.faceGeometry = new THREE.PlaneGeometry(.9,1.26);
    this.faceMaterials = new Map();
    this.faceFont = validTileFont(faceFont) ? faceFont : DEFAULT_TILE_FONT;
    this.fontMaterials = new Map();
    this.fontRequest = 0;
    this.tiles = new THREE.Group(); this.scene.add(this.tiles);
    this.handObjects = [];
    this.makeTable();
    this.resizeObserver = new ResizeObserver(() => this.resize());
    this.resizeObserver.observe(container);
    this.renderer.domElement.addEventListener('webglcontextlost', e => {
      e.preventDefault(); container.classList.add('context-lost');
    });
    this.renderer.domElement.addEventListener('webglcontextrestored', () => {
      container.classList.remove('context-lost'); this.refresh();
    });
    document.addEventListener('visibilitychange', () => {
      if (!document.hidden) this.refresh();
    });
    window.addEventListener('pageshow', () => this.refresh());
    this.ready = this.loadFaces();
    this.resize();
  }

  makeTable() {
    const canvas = document.createElement('canvas'); canvas.width = canvas.height = 256;
    const ctx = canvas.getContext('2d'); ctx.fillStyle = '#285747'; ctx.fillRect(0,0,256,256);
    const felt = new THREE.CanvasTexture(canvas); felt.colorSpace = THREE.SRGBColorSpace;
    felt.wrapS = felt.wrapT = THREE.RepeatWrapping; felt.repeat.set(8,8);
    const board = new THREE.Mesh(new RoundedBoxGeometry(29.5,.45,24,3,.18),
      new THREE.MeshStandardMaterial({color:0xffffff,map:felt,roughness:1}));
    board.position.y=-.25; board.receiveShadow=true; this.scene.add(board);
    const border = new THREE.Mesh(new RoundedBoxGeometry(30.1,.38,24.6,3,.2),
      new THREE.MeshStandardMaterial({color:0x133e31,roughness:.7}));
    border.position.y=-.53; this.scene.add(border);
    this.compass = this.makeCompass(); this.scene.add(this.compass);
    this.updateIndicator(null);
  }

  makeCompass() {
    const {width, depth, height, roundDie, count} = COMPASS;
    const rim = new THREE.Mesh(new RoundedBoxGeometry(width+.1,.12,depth+.1,4,.06),
      new THREE.MeshStandardMaterial({color:0xd3cbb5,roughness:.5}));
    rim.position.y=.05;
    const plate = new THREE.Mesh(new RoundedBoxGeometry(width,height,depth,5,.13), this.ivory);
    plate.position.y=height/2;
    for (const mesh of [rim,plate]) mesh.castShadow=mesh.receiveShadow=true;
    const print = (w, d) => {
      const {context, texture, material} = this.makePrint(w,d,COMPASS_PIXELS);
      const mesh = new THREE.Mesh(new THREE.PlaneGeometry(w,d),material);
      mesh.rotation.x=-Math.PI/2;
      return {context, texture, mesh};
    };
    const face = print(width,depth), number = print(count.width,count.depth);
    face.mesh.position.y=height+.004;
    number.mesh.position.set(count.x,.02,count.z);
    this.indicatorContext = face.context; this.indicatorTexture = face.texture;
    this.countContext = number.context; this.countTexture = number.texture;
    // Seen from the opener's seat: one stack of two, then a single tile where the wall opens.
    this.wallTiles = new THREE.Group(); this.wallTiles.scale.setScalar(COMPASS.wallScale);
    for (const [x,y] of [[.5,0],[.5,.46],[-.5,0]]) {
      const tile = this.makeTile(null,false);
      tile.rotation.x=Math.PI/2; tile.position.set(x,y+.235,0); this.wallTiles.add(tile);
    }
    this.wallMark = new THREE.Group(); this.wallMark.add(this.wallTiles,number.mesh);
    this.roundDie = this.makeDie(); this.roundDie.scale.setScalar(roundDie.size);
    this.roundDie.position.set(roundDie.x,0,roundDie.z); this.roundDie.rotation.y=roundDie.turn;
    this.dealerDice = new THREE.Group(); this.rolledDice = new THREE.Group();
    const compass = new THREE.Group();
    compass.add(rim,plate,face.mesh,this.wallMark,this.roundDie,this.dealerDice,this.rolledDice);
    return compass;
  }

  // A transparent canvas drawn in its own units from the middle.
  makePrint(width, depth, pixels) {
    const canvas = document.createElement('canvas');
    canvas.width = Math.round(width*pixels); canvas.height = Math.round(depth*pixels);
    const context = canvas.getContext('2d');
    context.scale(pixels,pixels); context.translate(width/2,depth/2);
    const texture = new THREE.CanvasTexture(canvas);
    texture.colorSpace = THREE.SRGBColorSpace;
    texture.anisotropy = Math.min(16,this.renderer.capabilities.getMaxAnisotropy());
    const material = new THREE.MeshBasicMaterial({map:texture,toneMapped:false,transparent:true,depthWrite:false});
    return {context, texture, material};
  }

  // One unit wide, standing on y=0. The face it stands on is never seen, so it has no mark.
  makeDie() {
    this.dieGeometry ||= new RoundedBoxGeometry(1,1,1,4,.1);
    this.dieFaceGeometry ||= new THREE.PlaneGeometry(.74,.74);
    const body = new THREE.Mesh(this.dieGeometry,this.ivory); body.position.y=.5;
    body.castShadow=body.receiveShadow=true;
    const die = new THREE.Group(); die.add(body);
    const face = (x, y, z, turn) => {
      const mesh = new THREE.Mesh(this.dieFaceGeometry);
      mesh.position.set(x*.506,.5+y*.506,z*.506); mesh.rotation.set(y*-Math.PI/2,turn,0);
      die.add(mesh); return mesh;
    };
    die.userData.faces = {top:face(0,1,0,0), front:face(0,0,1,0), right:face(1,0,0,Math.PI/2),
      back:face(0,0,-1,Math.PI), left:face(-1,0,0,-Math.PI/2)};
    return die;
  }

  // Pips are shapes, not a picture: they stay round and whole at any size.
  pips(value) {
    this.pipShapes ||= new Map();
    if (!this.pipShapes.has(value)) {
      const radius = value === 1 ? .16 : .09;
      const geometry = new THREE.ShapeGeometry(PIPS[value].map(([x,y]) =>
        new THREE.Shape().absarc(x*.2,y*.2,radius,0,Math.PI*2)),24);
      const material = new THREE.MeshBasicMaterial({color:value === 1 || value === 4 ? 0xb83a32 : 0x153e32,
        toneMapped:false,polygonOffset:true,polygonOffsetFactor:-1,polygonOffsetUnits:-1});
      this.pipShapes.set(value,{geometry,material});
    }
    return this.pipShapes.get(value);
  }

  // Each die is {value, x, z, turn, size}; it stands on the plate, or y above it on another die.
  layDice(group, dice) {
    while (group.children.length < dice.length) group.add(this.makeDie());
    group.children.forEach((die, i) => {
      die.visible = i < dice.length;
      if (!die.visible) return;
      const {value, x, y = 0, z, turn, size} = dice[i];
      die.position.set(x,COMPASS.height+y,z); die.rotation.y=turn; die.scale.setScalar(size);
      die.userData.values = dieFaces(value);
      for (const [side, mesh] of Object.entries(die.userData.faces))
        Object.assign(mesh,this.pips(die.userData.values[side]));
    });
  }

  updateRoundDie(state) {
    this.roundDie.visible = Boolean(state) && !state.waiting;
    const {top, front, right, back, left} = this.roundDie.userData.faces, round = state?.quan_feng;
    const first = WIND_ORDER.indexOf(round);
    back.visible = false; // never seen, and there are only three other winds
    [top,front,right,left].forEach((mesh, i) => {
      const material = first < 0 ? null : this.dieWind(WIND_ORDER[(first+i)%4]);
      mesh.visible = Boolean(material);
      if (material) mesh.material = material;
    });
  }

  dieWind(wind) {
    const source = this.faceMaterials.get(WIND_TILE[wind]);
    if (!source) return null;
    this.dieFaceMaterials ||= new WeakMap();
    if (!this.dieFaceMaterials.has(source)) {
      // The middle square of the tile face, with its white background made clear.
      const {image} = source.map, size = Math.round(image.width*.86);
      const {context, material} = this.makePrint(1,1,size), canvas = context.canvas;
      context.resetTransform();
      context.drawImage(image,(image.width-size)/2,(image.height-size)/2,size,size,0,0,size,size);
      const pixels = context.getImageData(0,0,canvas.width,canvas.height), {data} = pixels;
      for (let i = 0; i < data.length; i += 4) {
        const ink = 255-Math.min(data[i],data[i+1],data[i+2]);
        for (let c = i; c < i+3; c++) data[c] = ink && 255-(255-data[c])*255/ink;
        data[i+3] = ink < 24 ? 0 : ink; // the background is slightly off white
      }
      context.putImageData(pixels,0,0);
      this.dieFaceMaterials.set(source,material);
    }
    return this.dieFaceMaterials.get(source);
  }

  /** Dress the empty table for the home screen; it is cleared when a table opens. */
  dressHome() {
    if (this.snapshot || this.home) return;
    const tiles = new THREE.Group(), dice = new THREE.Group();
    for (const [id, x, z, turn] of HOME.tiles) {
      const tile = this.makeTile(id,false), spot = new THREE.Group();
      if (id === null) tile.rotation.x = Math.PI/2;
      spot.add(tile); spot.position.set(x,0,z); spot.rotation.y = turn; tiles.add(spot);
    }
    for (const [value, x, z, turn] of HOME.dice) {
      const die = this.makeDie(), values = dieFaces(value);
      for (const [side, mesh] of Object.entries(die.userData.faces)) Object.assign(mesh,this.pips(values[side]));
      die.position.set(x,0,z); die.rotation.y = turn; die.scale.setScalar(HOME.die); dice.add(die);
    }
    this.home = [tiles,dice]; this.scene.add(...this.home);
    this.showCenter(false); this.draw();
  }

  /** Take the hand off the table for the home page. */
  leave() {
    this.snapshot = this.pendingUpdate = this.latestPointer = null;
    this.tiles.clear(); this.handObjects = [];
    this.phone?.handLayer.clear(); this.phone?.ownMelds.clear();
    this.dressHome();
  }

  // Each group sits in the middle of the space beside the buttons and shrinks to fit it.
  placeHome() {
    const middle = this.width/2, left = this.safeFrame?.left ?? 0, right = this.safeFrame?.right ?? this.width;
    const spots = [(left+middle-HOME.panel/2)/2, (right+middle+HOME.panel/2)/2];
    const free = Math.min(middle-left,right-middle)-HOME.panel/2-2*HOME.margin;
    this.home.forEach((group, i) => {
      const [x, z] = this.tablePoint(spots[i],this.height*HOME.low);
      const unit = this.project([x+1,0,z]).x-this.project([x,0,z]).x;
      group.position.set(x,0,z);
      group.scale.setScalar(Math.max(.01,Math.min(HOME.tile,free/unit/HOME.width)));
    });
  }

  clearHome() {
    this.scene.remove(...this.home); this.home = null;
    if (!this.phone) this.showCenter(true);
  }

  showCenter(visible) { this.compass.visible=visible; }

  scaleCenter(scale) { this.compass.scale.set(scale,1,scale); }

  // The table is seen at an angle: taller glyphs look upright, and their own bounds centre them.
  printCompass(ctx, text, x, y, size, color, weight) {
    ctx.save(); ctx.translate(x,y); ctx.scale(.01,.013);
    ctx.textAlign='center'; ctx.textBaseline='alphabetic';
    ctx.font=`${weight} ${size*100}px ${this.uiFont||'sans-serif'}`; ctx.fillStyle=color;
    const bounds = ctx.measureText(text);
    ctx.fillText(text,0,(bounds.actualBoundingBoxAscent-bounds.actualBoundingBoxDescent)/2);
    ctx.restore();
  }

  updateIndicator(state) {
    const ctx = this.indicatorContext, {width, depth, band, gap, margin, die, rolled, count} = COMPASS;
    const block = (x, y, w, h, color) => {
      ctx.fillStyle=color; ctx.beginPath();
      // Safari before 16 has no roundRect; square corners will do there.
      if (ctx.roundRect) ctx.roundRect(x,y,w,h,.1); else ctx.rect(x,y,w,h);
      ctx.fill();
    };
    ctx.clearRect(-width/2,-depth/2,width,depth);
    block(-width/2+.06,-depth/2+.06,width-.12,depth-.12,'#f3efdf');
    const started = Boolean(state) && !state.waiting;
    const order = state?.seating_order || [0,1,2,3], ownSeat = order.indexOf(0);
    const seatOf = pid => order.includes(pid) ? (order.indexOf(pid)-ownSeat+4)%4 : null;
    const door = doorWinds(state);
    const x = width/2-margin, y = depth/2-margin, mid = band/2, inset = band+gap;
    // Own seat first and then counter-clockwise. Each band runs into its owner's right-hand corner,
    // where the dealer's dice stand; the lit band is to act. The winds stay on the plate's own
    // centre lines, whoever deals. Dice stand up, so those of the far seats start further in.
    const sides = [
      {box:[-x+inset,y-band,2*x-inset,band], wind:[0,y-mid], dice:[x-.36,y-.26]},
      {box:[x-band,-y,band,2*y-inset], wind:[x-mid,0], dice:[x-mid,-y+.62]},
      {box:[-x,-y,2*x-inset,band], wind:[0,-y+mid], dice:[-x+.36,-y+band-.22]},
      {box:[-x,-y+inset,band,2*y-inset], wind:[-x+mid,0], dice:[-x+mid,y-.24]},
    ];
    sides.forEach(({box, wind:spot}, seat) => {
      const pid = order[(ownSeat+seat)%4];
      const active = Boolean(state) && !state.done && state.phase !== 'REACTION' && state.actor === pid;
      const wind = started ? state.seat_winds?.[pid] : null, color = WIND_COLORS[wind];
      block(...box,color ? color+(active ? '' : COMPASS_TINT) : COMPASS_PLAIN);
      const label = WIND_LABELS[wind];
      if (label) this.printCompass(ctx,label,...spot,.41,
        active?'#102d29':'#6f7f74',active?700:500);
    });
    block(-x+inset,-y+inset,2*(x-inset),2*(y-inset),'#ebe7d6');

    this.updateRoundDie(state);
    // The pips add up to how many hands in a row this dealer has dealt. A die goes on top of every
    // full six, each at its own angle, so the layers and the top die give the number.
    const dealerSeat = started ? seatOf(state.dealer) : null, hands = (state?.dealer_streak || 0)+1;
    const dealt = dealerSeat === null ? [] : Array.from({length:Math.ceil(hands/6)}, (_, i) => {
      const [x, z] = sides[dealerSeat].dice;
      return {value:Math.min(6,hands-i*6), size:die, x, y:i*die, z, turn:[-.28,.2,-.6,.5][i%4]};
    });
    this.layDice(this.dealerDice,dealt);
    // The three dice that opened this hand's wall; the middle stays empty when they are unknown.
    const roll = started && state.dice?.length === 3 && state.dice.every(value => PIPS[value]) ? state.dice : [];
    const thrown = roll.map((value, i) => ({value, size:rolled,
      x:[-.72,0,.72][i], z:[.3,.2,.34][i], turn:[.25,-.35,.12][i]}));
    this.layDice(this.rolledDice,thrown);
    // The print is unlit, so the dice's shadows are printed too, away from the table light.
    for (const {x, z, turn, size} of [...dealt.slice(0,1),...thrown]) {
      ctx.save(); ctx.translate(x+.07,z-.03); ctx.rotate(-turn);
      block(-size/2,-size/2,size,size,'rgba(16,45,41,.2)');
      ctx.restore();
    }
    this.indicatorTexture.needsUpdate=true;

    this.wallMark.visible = started;
    if (!started) return;
    this.countContext.clearRect(-count.width/2,-count.depth/2,count.width,count.depth);
    this.printCompass(this.countContext,String(state.remaining),0,0,.62,'#f1f3df',700);
    this.countTexture.needsUpdate=true;
    const opener = door ? seatOf(state.opener) : null;
    this.wallTiles.visible = opener !== null;
    if (opener === null) return;
    const [dx, dz] = [[0,1.25],[.86,.1],[0,-.79],[-.9,.1]][opener];
    this.wallTiles.position.set(count.x+dx,0,count.z+dz);
    this.wallTiles.rotation.y = opener*Math.PI/2+COMPASS.wallTilt*(opener === 3 ? 1.4 : 1);
  }

  async loadFaces() {
    this.faceMaterials = await this.loadFontMaterials(this.faceFont);
    this.fontMaterials.set(this.faceFont, Promise.resolve(new Map(
      this.faceMaterials)));
    if(this.snapshot)this.update(this.snapshot,this.selection,this.sortOrder);
  }

  async loadFaceMaterial(url) {
    const image = await loadTileImage(url);
    const canvas=document.createElement('canvas');canvas.width=384;canvas.height=538;
    const ctx=canvas.getContext('2d');ctx.fillStyle='#f7f6ef';ctx.fillRect(0,0,384,538);
    ctx.drawImage(image,12,17,360,504);
    const texture=new THREE.CanvasTexture(canvas);
    texture.colorSpace=THREE.SRGBColorSpace;
    texture.anisotropy=Math.min(4,this.renderer.capabilities.getMaxAnisotropy());
    const material=new THREE.MeshBasicMaterial({map:texture,toneMapped:false});
    material.polygonOffset=true;material.polygonOffsetFactor=-1;material.polygonOffsetUnits=-1;
    return material;
  }

  async loadFontMaterials(font) {
    const materials = new Map();
    let next = 0;
    // Leave room for settings previews and gameplay requests on mobile connections.
    await Promise.all(Array.from({length:4}, async () => {
      while (next < 42) {
        const id = next++;
        materials.set(id, await this.loadFaceMaterial(tileAsset(id,font)));
      }
    }));
    return materials;
  }

  async setFaceFont(font) {
    if (!validTileFont(font)) throw new Error('無效的牌面字體');
    const request = ++this.fontRequest;
    await this.ready;
    if (!this.fontMaterials.has(font)) {
      const loading = this.loadFontMaterials(font);
      this.fontMaterials.set(font,loading);
      loading.catch(() => this.fontMaterials.delete(font));
    }
    const materials = await this.fontMaterials.get(font);
    if (request !== this.fontRequest) return;
    for (const [id,material] of materials) this.faceMaterials.set(id,material);
    this.faceFont = font;
    if(this.snapshot)this.update(this.snapshot,this.selection,this.sortOrder);
  }

  makeTile(id, upright=true, action=null, selected=false, blocked=false) {
    const group=new THREE.Group();
    const body=new THREE.Mesh(this.bodyGeometry,this.ivory);body.position.z=.04;
    body.castShadow=true;body.receiveShadow=true;group.add(body);
    if(id!==null && this.faceMaterials.has(id)) {
      const face=new THREE.Mesh(this.faceGeometry,this.faceMaterials.get(id));
      face.position.z=.216;group.add(face);
    }
    const back=new THREE.Mesh(this.backGeometry,this.jade);back.position.z=-.17;
    back.castShadow=true;back.receiveShadow=true;group.add(back);
    if(blocked) {
      this.blockedMaterials ||= new WeakMap();
      for(const mesh of group.children) {
        if(!this.blockedMaterials.has(mesh.material)) {
          const dark=mesh.material.clone();dark.color.multiplyScalar(.55);
          this.blockedMaterials.set(mesh.material,dark);
        }
        mesh.material=this.blockedMaterials.get(mesh.material);
      }
    }
    if(upright){group.rotation.x=0;group.position.y=.705+(selected?.22:0);}
    else{group.rotation.x=-Math.PI/2;group.position.y=.235;}
    group.userData={id,action,selected,blocked};
    if(action)this.handObjects.push(group);
    return group;
  }

  seatGroup(pid) {
    const seat = this.seatPositions[pid];
    const group=new THREE.Group();group.position.set(SEATS[seat][0],0,SEATS[seat][1]);
    group.rotation.y=ANGLES[seat];this.tiles.add(group);return group;
  }

  addMeld(pid, meld, group, x, z) {
    meldTiles(meld).forEach((id, i) => {
      const top = meld.tiles.length === 4 && i === 3;
      const faceDown = meld.type === 'ANGANG' && (pid !== 0 || !top);
      const tile = this.makeTile(faceDown ? null : id, false);
      if (this.seatPositions[pid] === 2) tile.rotation.z = Math.PI;
      if (faceDown) tile.rotation.x = Math.PI / 2;
      tile.position.x = x + (top ? 1 : i) * TILE.pitch;
      tile.position.z = z;
      // The full ivory body and green back span .44; .46 clears either orientation.
      if (top) tile.position.y += .46;
      group.add(tile);
    });
    return x + Math.min(3, meld.tiles.length) * TILE.pitch + .04;
  }

  addConcealed(pid,state,selected,sortOrder) {
    if (state.room && !state.room.started) return;
    if (this.phone) {
      placePhoneSeat(this,pid,state);
      if (pid === 0) placePhoneHand(this,state,selected,sortOrder);
      return;
    }
    const group=this.seatGroup(pid);
    const drawn=pid===0?state.drawn!==null&&state.drawn!==undefined:
      Boolean(state.players[pid].has_drawn);
    const hand=pid===0?sortHand(state.hand,sortOrder):
      Array.from({length:state.players[pid].count-Number(drawn)},()=>null);
    // Hands fill fixed slots from the right; drawn tiles have a separate fixed slot.
    let x=HAND_END-(hand.length-1)*TILE.pitch;
    let offset=MELD_START;
    // Flat and upright tile bodies share the same outer edge.
    const meldZ=(pid===0?OWN_HAND_Z:0)+.21-TILE.height/2;
    if(pid===0)for(const meld of state.players[0].melds){
      offset=this.addMeld(pid,meld,group,offset,meldZ);
    }
    hand.forEach((id,index)=>{
      const blocked=pid===0 && Boolean(state.blocked_discards?.includes(id));
      const action=pid===0?(selected?.chiCards
        ? {type:'CHI_PICK',tile:id,from:'hand'}
        : blocked ? {type:'DISCARD',tile:id,from:'hand'}
        : state.legal_actions.find(a=>a.type==='DISCARD'&&a.tile===id&&a.from==='hand')):null;
      const chosen=pid===0&&((selected?.tile===id&&selected?.from==='hand'&&(selected.index===undefined||selected.index===index))
        || selected?.tingCandidates?.some(a=>a.tile===id&&a.from==='hand')
        || selected?.chiCards?.some(a=>a.index===index));
      const tile=this.makeTile(id,true,action,chosen,blocked);tile.position.x=x;group.add(tile);x+=TILE.pitch;
      if (pid === 0) tile.position.z = OWN_HAND_Z;
      tile.userData.index=index;
    });
    if(drawn){const blocked=pid===0 && Boolean(state.blocked_discards?.includes(state.drawn));
      const action=blocked?{type:'DISCARD',tile:state.drawn,from:'drawn'}:
        state.legal_actions.find(a=>a.type==='DISCARD'&&a.from==='drawn');
      const t=this.makeTile(pid===0?state.drawn:null,true,pid===0?action:null,
        pid===0&&(selected?.from==='drawn'||selected?.tingCandidates?.some(a=>a.from==='drawn')),blocked);t.position.x=DRAWN_X;
      if (pid === 0) t.position.z = OWN_HAND_Z;
      group.add(t);}
    if (pid === 0 && selected?.tingCandidates) {
      for (const tile of group.children) {
        if (tile.userData.selected) tile.position.y += .55;
      }
    }
    if(pid!==0){
      const melds=state.players[pid].melds;
      for(const meld of melds)offset=this.addMeld(pid,meld,group,offset,meldZ);
    }
    // Align flowers with the reserved river outer edge in every seat.
    const seat = this.seatPositions[pid];
    const riverDepth = Math.hypot(SEATS[seat][0]-RIVERS[seat][0],
      SEATS[seat][1]-RIVERS[seat][1]);
    state.players[pid].flowers.forEach((id,i)=>{
      const tile=this.makeTile(id,false);
      if (this.seatPositions[pid] === 2) tile.rotation.z = Math.PI;
      tile.scale.setScalar(.8);
      tile.position.y=.19;
      tile.position.x=-4-(i%4)*.9;
      tile.position.z=-riverDepth+2*1.58+TILE.height/2-.8*TILE.height/2
        -Math.floor(i/4)*1.2;
      group.add(tile);
    });
  }

  addRiver(pid,river,last) {
    if (this.phone) { placePhoneRiver(this,pid,river,last); return; }
    const seat = this.seatPositions[pid];
    const group=new THREE.Group();group.position.set(RIVERS[seat][0],0,RIVERS[seat][1]);
    group.rotation.y=ANGLES[seat];group.userData.riverPid=pid;this.tiles.add(group);
    // Overflow stays inside the original three-row footprint; no discards are hidden.
    const rows = Math.ceil(river.length / 6);
    const scale = Math.min(1, (2 * 1.58 + TILE.height)
      / (Math.max(0, rows - 1) * 1.58 + TILE.height));
    river.forEach((id,i)=>{
      const tile=this.makeTile(id,false);
      tile.scale.setScalar(scale); tile.position.y *= scale;
      tile.position.x=(i%6-2.5)*1.12*scale;
      if (seat === 2) tile.rotation.z = Math.PI;
      tile.position.z=Math.floor(i/6)*1.58*scale-(1-scale)*TILE.height/2;
      if(last?.pid===pid&&i===river.length-1){
        this.markLatest(tile);
      }
      tile.userData.riverIndex=i;group.add(tile);
    });
  }

  markLatest(tile) {
    if (!this.latestOutlineGeometry) {
      const shape = new THREE.Shape();
      shape.moveTo(-.555,-.755); shape.lineTo(.555,-.755);
      shape.lineTo(.555,.755); shape.lineTo(-.555,.755); shape.closePath();
      const hole = new THREE.Path();
      hole.moveTo(-.495,-.695); hole.lineTo(-.495,.695);
      hole.lineTo(.495,.695); hole.lineTo(.495,-.695); hole.closePath();
      shape.holes.push(hole);
      this.latestOutlineGeometry = new THREE.ShapeGeometry(shape);
    }
    const outline = new THREE.Mesh(this.latestOutlineGeometry,
      this.latestOutlineMaterial ||= new THREE.MeshBasicMaterial({color:0xb94037,
        side:THREE.DoubleSide, toneMapped:false, depthWrite:false}));
    outline.position.z = -.2;
    tile.add(outline);
    const pointer = new THREE.Group();
    const geometry = this.latestPointerGeometry ||= new THREE.ConeGeometry(.325,.468,3,1,true);
    const material = this.latestPointerMaterial ||= new THREE.MeshStandardMaterial({
      color:0xb94037, roughness:.65, metalness:.08, flatShading:true});
    const upper = new THREE.Mesh(geometry,material);
    upper.position.y = .234;
    upper.castShadow = true;
    const lower = new THREE.Mesh(geometry,material);
    lower.rotation.z = Math.PI;
    lower.position.y = -.234;
    lower.castShadow = true;
    pointer.add(upper,lower);
    pointer.rotation.x = Math.PI / 2;
    pointer.rotation.y = .35;
    pointer.position.z = 1.05;
    tile.add(pointer);
    tile.userData.latestMarkers = [outline,pointer];
    this.latestPointer = pointer;
    this.rotateLatest();
  }

  rotateLatest() {
    if (this.latestAnimation || typeof requestAnimationFrame !== 'function' ||
        (typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches)) return;
    const tick = now => {
      this.latestAnimation = null;
      if (!this.latestPointer) return;
      this.latestPointer.rotation.y = .35 + now * Math.PI / 5000;
      // Only the pointer moves: do not rebuild hand hit targets each animation frame.
      if (this.width && this.height) this.render();
      this.latestAnimation = requestAnimationFrame(tick);
    };
    this.latestAnimation = requestAnimationFrame(tick);
  }

  update(state,selection,sortOrder=DEFAULT_ORDER) {
    if (this.discardAnimating) {
      this.pendingUpdate = [state,selection,sortOrder];
      return;
    }
    if (this.home) this.clearHome();
    this.snapshot=state;this.selection=selection;this.sortOrder=sortOrder;
    this.seatPositions = state.players.map((_, pid) =>
      (state.seating_order.indexOf(pid) - state.seating_order.indexOf(0) + 4) % 4);
    this.updateIndicator(state);
    this.latestPointer = null;
    this.tiles.clear();this.handObjects=[];this.phone?.handLayer.clear();this.phone?.ownMelds.clear();
    if (this.phone) this.showCenter(!state.room || Boolean(state.room.started));
    const event = state.events?.at(-1);
    const latest = state.last_discard ||
      (event && ['DISCARD','TING'].includes(event.type) ? event : null);
    for(let pid=0;pid<4;pid++){
      this.addConcealed(pid,state,selection,sortOrder);
      this.addRiver(pid,state.rivers[pid],latest);
    }
    this.draw();
  }

  previewDiscard(action) {
    const state = this.snapshot;
    if (this.discardAnimating || !['DISCARD','TING'].includes(action.type) ||
        !state?.legal_actions.some(a => a.type===action.type &&
          a.tile===action.tile && a.from===action.from)) return null;
    const source = this.handObjects.find(tile => tile.userData.id===action.tile &&
      tile.userData.action.from===action.from &&
      (action.index===undefined || tile.userData.index===action.index));
    if (!source) return null;
    this.scene.updateMatrixWorld(true);
    const start = this.phone
      ? phoneDiscardStart(this.camera,this.width,this.height,source.userData.hit)
      : source.getWorldPosition(new THREE.Vector3());
    const hand = [...state.hand];
    if (action.from==='hand') {
      hand.splice(hand.indexOf(action.tile),1);
      if (state.drawn!==null && state.drawn!==undefined) hand.push(state.drawn);
    }
    const rivers = state.rivers.map((river,pid) => pid===0?[...river,action.tile]:river);
    // Visual prediction only: the caller retains the authoritative state until acknowledgement.
    this.update({...state,hand,drawn:null,rivers,legal_actions:[],
      last_discard:{pid:0,tile:action.tile}},null,this.sortOrder);
    return this.animateDiscard(0,start);
  }

  animateDiscard(pid, startPoint) {
    const river = this.tiles.children.find(group => group.userData.riverPid === pid);
    const tile = river?.children.find(child =>
      child.userData.riverIndex === this.snapshot.rivers[pid].length-1);
    if (!tile) return Promise.resolve();
    const end = tile.position.clone(), seat = this.seatPositions[pid];
    this.scene.updateMatrixWorld(true);
    const [seatX,seatZ] = this.phone && seat===2 ? [PHONE.far.x,PHONE.far.z] : SEATS[seat];
    const start = river.worldToLocal(startPoint?.clone() || new THREE.Vector3(seatX,.8,
      seatZ+(seat===0?OWN_HAND_Z:0)));
    const markers = tile.userData.latestMarkers || [];
    this.discardAnimating = true;
    for (const marker of markers) marker.visible = false;
    tile.position.copy(start);
    this.draw();
    const began = performance.now();
    return new Promise(resolve => {
      let landed = false;
      const land = () => {
        if (landed) return;
        landed = true;
        clearTimeout(fallback);
        tile.position.copy(end);
        for (const marker of markers) marker.visible = true;
        this.discardAnimating = false;
        const pending = this.pendingUpdate;
        this.pendingUpdate = null;
        if (pending) this.update(...pending); else this.draw();
        resolve();
      };
      // Background tabs can pause animation frames while room polling awaits landing.
      const fallback = setTimeout(land, DISCARD_FALLBACK_MS);
      const tick = now => {
        if (landed) return;
        const progress = Math.min(1,(now-began)/250);
        if (progress < 1) {
          tile.position.lerpVectors(start,end,1-(1-progress)**3);
          this.draw();
          requestAnimationFrame(tick);
        } else land();
      };
      requestAnimationFrame(tick);
    });
  }

  project(point) {
    const v=new THREE.Vector3(...point).project(this.camera);
    return {x:(v.x+1)*this.width/2,y:(1-v.y)*this.height/2};
  }

  /** Where a screen point falls on the table top, as [x, z]. */
  tablePoint(x, y) {
    const from = this.camera.position;
    const to = new THREE.Vector3(x/this.width*2-1,1-y/this.height*2,.5).unproject(this.camera);
    const reach = from.y/(from.y-to.y);
    return [from.x+(to.x-from.x)*reach, from.z+(to.z-from.z)*reach];
  }

  hitBoxes() {
    if (this.phone) return this.handObjects.map(({userData}) => ({...userData,...userData.hit}));
    this.scene.updateMatrixWorld(true);
    return this.handObjects.map(group=>{
      const box=new THREE.Box3().setFromObject(group);const points=[];
      for(const x of [box.min.x,box.max.x])for(const y of [box.min.y,box.max.y])
        for(const z of [box.min.z,box.max.z])points.push(this.project([x,y,z]));
      const left=Math.min(...points.map(p=>p.x)),top=Math.min(...points.map(p=>p.y));
      return {...group.userData,left,top,width:Math.max(...points.map(p=>p.x))-left,
        height:Math.max(...points.map(p=>p.y))-top};
    });
  }

  resize() {
    this.width=this.container.clientWidth;this.height=this.container.clientHeight;
    if(!this.width||!this.height)return;
    const style=getComputedStyle(this.container);
    if (style.getPropertyValue('--table-mobile').trim()==='1') { this.resizePhone(style); return; }
    const leavingPhone=Boolean(this.phone);
    if (leavingPhone) { this.phone=null; this.scaleCenter(1); this.showCenter(!this.home); }
    this.safeFrame=null;
    const wideDesktop=this.width>950&&this.width/this.height>=1.5;
    this.zoom=wideDesktop?1.30:1.19;
    this.container.style.setProperty('--table-zoom',this.zoom);
    this.renderer.setSize(this.width,this.height);
    this.camera.clearViewOffset();
    this.camera.aspect=this.width/this.height;
    // Frame a fixed, full 17-tile hand. Every object still uses this one camera.
    // The fit changes on viewport resize, never independently per seat or tile.
    let near=.32,far=1.4;
    for(let i=0;i<18;i++){
      const scale=(near+far)/2;
      this.camera.position.set(0,24*scale,42*scale);
      let low=-6,high=12;
      for(let j=0;j<18;j++){
        const focus=(low+high)/2;this.camera.lookAt(0,0,focus);
        this.camera.updateProjectionMatrix();this.camera.updateMatrixWorld();
        const y=this.project([0,.77,9.1]).y/this.height;
        if(y>.79)low=focus;else high=focus;
      }
      const handZ=SEATS[0][1]+OWN_HAND_Z;
      const span=(this.project([DRAWN_X+.55,.77,handZ]).x-
        this.project([MELD_START-.55,.77,handZ]).x)/this.width;
      const farY=this.project([0,1.75,-9.1]).y/this.height;
      if(span>.7 || farY<.14)near=scale;else far=scale;
    }
    // Crop the same perspective uniformly, including projected hit targets.
    this.camera.setViewOffset(this.width,this.height,
      (this.width-this.width/this.zoom)/2,this.height*(wideDesktop?.20:.1375),
      this.width/this.zoom,this.height/this.zoom);
    this.camera.updateMatrixWorld();
    if (leavingPhone) this.rebuild(); else this.draw();
  }

  resizePhone(style) {
    const inset=side=>parseFloat(style.getPropertyValue(`--safe-${side}`))||0;
    const safe={left:inset('left'),right:inset('right'),top:inset('top'),bottom:inset('bottom')};
    const {width,height}=this, frame=phoneFrame(width,height,safe);
    if (!this.phone) {
      this.phone={scene:new THREE.Scene(),handLayer:new THREE.Group(),
        meldScene:new THREE.Scene(),ownMelds:new THREE.Group(),
        camera:new THREE.OrthographicCamera(0,1,1,0,-2000,2000)};
      // Own melds lie on a level of their own, tilted with the table lights to match the other melds.
      const level=new THREE.Group(); level.rotation.x=PHONE.elevation;
      level.add(this.phone.ownMelds); this.phone.meldScene.add(level);
      for (const light of this.scene.children.filter(child=>child.isLight)) {
        const [copy,flat]=[light.clone(),light.clone()];
        copy.castShadow=flat.castShadow=false;
        this.phone.scene.add(copy); level.add(flat);
      }
      const front=new THREE.DirectionalLight(0xffffff,1.6); // table lights miss upright backs
      front.position.set(0,0,1); this.phone.scene.add(front);
      this.phone.scene.add(this.phone.handLayer);
      this.scaleCenter(PHONE.center);
    }
    Object.assign(this.phone,{frame,height,layout:PHONE});
    this.renderer.setSize(width,height);
    this.phone.rowFar=fitPhoneCamera(this.camera,width,height,safe,frame,
      style.getPropertyValue('--table-replaying').trim()==='1');
    this.phone.corner=phoneCorner(this.camera,width,height,frame);
    Object.assign(this.phone.camera,{right:width,top:height});
    this.phone.camera.updateProjectionMatrix();
    this.zoom=frame.scale; // overlays share one scale; the camera fit above is independent
    this.safeFrame={left:frame.left,right:frame.right,top:safe.top+7,bottom:frame.handTop-6};
    const css=this.container.style;
    css.setProperty('--table-zoom',frame.scale);
    css.setProperty('--phone-left',`${frame.left}px`);
    css.setProperty('--phone-right',`${width-frame.right}px`);
    this.rebuild();
  }

  rebuild() {
    // The home buttons take the middle of a phone screen until a table opens.
    if (this.phone && !this.snapshot) this.showCenter(false);
    if (!this.snapshot) { this.draw(); return; }
    if (this.discardAnimating) {
      this.pendingUpdate ??= [this.snapshot,this.selection,this.sortOrder]; this.draw();
    } else this.update(this.snapshot,this.selection,this.sortOrder);
  }

  refresh() {
    this.resize();
    const pending = this.pendingUpdate;
    if (pending) this.update(...pending);
    else if (this.snapshot) this.update(this.snapshot,this.selection,this.sortOrder);
  }

  render() {
    this.renderer.render(this.scene,this.camera);
    if (!this.phone) return;
    this.renderer.autoClear=false;
    this.renderer.clearDepth();
    this.renderer.render(this.phone.scene,this.phone.camera);
    this.renderer.render(this.phone.meldScene,this.phone.camera);
    this.renderer.autoClear=true;
  }

  draw() {
    if(!this.width||!this.height)return;
    if (this.home) this.placeHome();
    this.render();
    this.onProject?.(this);
  }
}
