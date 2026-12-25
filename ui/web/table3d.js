import { DEFAULT_ORDER, sortHand } from './hand-sort.mjs';
import { DEFAULT_TILE_FONT, validTileFont, tileAsset } from './tile-fonts.mjs?v=imahjong-full-4';
import * as THREE from './vendor/three.module.js';
import { RoundedBoxGeometry } from './vendor/RoundedBoxGeometry.js';
import { loadTileImage } from './tile-images.mjs';
import { doorWinds } from './door-wind.mjs?v=opener-1';

// All seats share these physical dimensions, this table, and this camera.
const TILE = { width: 1, height: 1.4, depth: .42, pitch: 1.045 };
// Keep one concealed slot free for the claim-before-discard stage.
const MELD_START = -9.1;
const HAND_END = 15 * TILE.pitch / 2;
const DRAWN_X = HAND_END + TILE.pitch + .55;
const OWN_HAND_Z = 1.8;
const ANGLES = [0, Math.PI / 2, Math.PI, -Math.PI / 2];
const SEATS = [[0, 9.1], [11.2, 0], [0, -9.1], [-11.2, 0]];
const RIVERS = [[0, 3.3], [4.45, 0], [0, -3.3], [-4.45, 0]];
// Round-wind dice cup right of the compass; tests keep it clear of every river.
const DIE_CUP = { radius: .55, squash: .82, x: 2.88, z: 1.53 };
const WIND_TILE = { E: 27, S: 28, W: 29, N: 30 };
const DISCARD_FALLBACK_MS = 1000;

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
    const rim = new THREE.Mesh(new THREE.CylinderGeometry(2.08,2.08,.08,96),
      new THREE.MeshStandardMaterial({color:0xd3cbb5,roughness:.5}));
    rim.position.y=.04; rim.castShadow=true; rim.receiveShadow=true; this.scene.add(rim);
    const center = new THREE.Mesh(new THREE.CylinderGeometry(2.04,2.08,.25,96),
      this.ivory);
    center.position.y=.175; center.castShadow=true; center.receiveShadow=true; this.scene.add(center);
    this.indicatorCanvas = document.createElement('canvas');
    this.indicatorCanvas.width = this.indicatorCanvas.height = 1024;
    this.indicatorContext = this.indicatorCanvas.getContext('2d');
    this.indicatorContext.scale(2,2);
    this.indicatorTexture = new THREE.CanvasTexture(this.indicatorCanvas);
    this.indicatorTexture.colorSpace = THREE.SRGBColorSpace;
    this.indicatorTexture.anisotropy = Math.min(16,this.renderer.capabilities.getMaxAnisotropy());
    const display = new THREE.Mesh(new THREE.PlaneGeometry(4.08,4.08),
      new THREE.MeshBasicMaterial({map:this.indicatorTexture,toneMapped:false,transparent:true}));
    display.rotation.x=-Math.PI/2; display.position.y=.302; this.scene.add(display);
    this.scene.add(this.makeRoundWindDie());
    this.updateIndicator(null);
  }

  makeRoundWindDie() {
    const R = DIE_CUP.radius, cut = R * .62, rim = Math.sqrt(R * R - cut * cut);
    const side = rim * 1.32, start = Math.acos(cut / R), h = side / 2;
    const cupMaterial = this.jade.clone(); // a little more matte than the tile backs
    cupMaterial.roughness = .6; cupMaterial.clearcoat = .06;
    const shellMaterial = cupMaterial.clone();
    shellMaterial.side = THREE.DoubleSide; // the inside, not the felt, shows around the die
    const shell = new THREE.Mesh(new THREE.SphereGeometry(R, 64, 32, 0, Math.PI * 2,
      start, Math.PI - start), shellMaterial);
    const top = new THREE.Shape(); top.absarc(0, 0, rim, 0, Math.PI * 2);
    const hole = new THREE.Path();
    hole.moveTo(-h, -h); hole.lineTo(h, -h); hole.lineTo(h, h); hole.lineTo(-h, h);
    hole.closePath(); top.holes.push(hole);
    const cap = new THREE.Mesh(new THREE.ShapeGeometry(top, 48), cupMaterial);
    cap.rotation.x = -Math.PI / 2; cap.position.y = cut;
    const size = side * .995;
    const die = new THREE.Mesh(new RoundedBoxGeometry(size, size, size, 3, size * .06), this.ivory);
    die.position.y = cut - size / 2 + .012;
    const face = new THREE.Mesh(new THREE.PlaneGeometry(size * .86, size * .86));
    face.rotation.x = -Math.PI / 2; face.position.y = cut + .014; face.visible = false;
    shell.castShadow = true;
    shell.receiveShadow = cap.receiveShadow = die.receiveShadow = true;
    const group = new THREE.Group(); group.add(shell, cap, die, face);
    group.scale.y = DIE_CUP.squash;
    group.position.set(DIE_CUP.x, R * DIE_CUP.squash - .06, DIE_CUP.z);
    this.roundWindFace = face;
    return group;
  }

  updateRoundWindDie(state) {
    const face = this.roundWindFace;
    if (!face) return;
    const source = this.faceMaterials.get(WIND_TILE[state?.quan_feng]);
    face.visible = Boolean(source);
    if (!source) return;
    this.dieFaceMaterials ||= new WeakMap();
    if (!this.dieFaceMaterials.has(source)) {
      // Tile faces are 384×538; show the centred square on the die.
      const map = source.map.clone(), k = 384 / 538;
      map.repeat.set(1, k); map.offset.set(0, (1 - k) / 2); map.needsUpdate = true;
      const material = source.clone(); material.map = map;
      this.dieFaceMaterials.set(source, material);
    }
    face.material = this.dieFaceMaterials.get(source);
  }

  updateIndicator(state) {
    const ctx = this.indicatorContext;
    const colors = {E:'#efbd62', S:'#ed8690', W:'#76cbd8', N:'#b9a0e6'}; // canvas can't read CSS vars: keep in sync with --wind-* in style.css
    const labels = {E:'東', S:'南', W:'西', N:'北'};
    ctx.clearRect(0,0,512,512);
    ctx.textAlign='center'; ctx.textBaseline='middle';
    ctx.fillStyle='#f3efdf';
    ctx.beginPath(); ctx.arc(256,256,256,0,Math.PI*2); ctx.fill();
    const order = state?.seating_order || [0,1,2,3];
    const ownSeat = order.indexOf(0);
    const angles = [Math.PI/2,0,-Math.PI/2,Math.PI];
    const door = doorWinds(state); // green marks the seat whose door wind is East this hand
    angles.forEach((angle, seat) => {
      const pid = order[(ownSeat+seat)%4];
      const wind = state ? state.seat_winds[pid] : ['E','S','W','N'][pid]; // null until seats are drawn
      const color = colors[wind] || '#d1c8b5';
      const active = state && !state.done && state.phase !== 'REACTION' && state.actor === pid;
      const start = angle-Math.PI/4+.045, end = angle+Math.PI/4-.045;
      ctx.shadowColor=color; ctx.shadowBlur=active?18:0;
      ctx.fillStyle=active?color:`${color}26`; // idle lamps keep a faint seat tint
      ctx.beginPath();
      ctx.arc(256,256,238,start,end);
      ctx.arc(256,256,132,end,start,true);
      ctx.closePath(); ctx.fill();
      ctx.shadowBlur=0; ctx.strokeStyle='#d1c8b5'; ctx.lineWidth=2; ctx.stroke();
      ctx.font=`${active?'700':'500'} 64px ${this.uiFont||'sans-serif'}`;
      ctx.fillStyle=active?'#102d29':'#8a978b';
      if (wind) ctx.fillText(labels[wind],256+Math.cos(angle)*184,256+Math.sin(angle)*184);
    });
    ctx.fillStyle='#faf6e8';
    ctx.beginPath(); ctx.arc(256,256,120,0,Math.PI*2); ctx.fill();
    ctx.strokeStyle='#d1c8b5'; ctx.lineWidth=2; ctx.stroke();
    angles.forEach((angle, seat) => {
      const pid = order[(ownSeat+seat)%4];
      ctx.fillStyle = door && pid === state.opener ? '#78ab7d' : '#eae6d5';
      ctx.beginPath();
      ctx.arc(256,256,118,angle-Math.PI/4,angle+Math.PI/4);
      ctx.arc(256,256,82,angle+Math.PI/4,angle-Math.PI/4,true);
      ctx.closePath(); ctx.fill();
      ctx.strokeStyle='#dfdbc6'; ctx.lineWidth=2; ctx.stroke();
    });
    ctx.fillStyle='#153e32'; ctx.font='600 102px ui-monospace,"SFMono-Regular",monospace';
    ctx.fillText(state ? String(state.remaining) : '—',256,256);
    this.indicatorTexture.needsUpdate=true;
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
    // CHI stores the claimed discard last; display it between the sorted hand tiles.
    const tiles = meld.type === 'CHI'
      ? [Math.min(...meld.tiles.slice(0, 2)), meld.tiles[2], Math.max(...meld.tiles.slice(0, 2))]
      : meld.tiles;
    tiles.forEach((id, i) => {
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
      if (this.width && this.height) this.renderer.render(this.scene,this.camera);
      this.latestAnimation = requestAnimationFrame(tick);
    };
    this.latestAnimation = requestAnimationFrame(tick);
  }

  update(state,selection,sortOrder=DEFAULT_ORDER) {
    if (this.discardAnimating) {
      this.pendingUpdate = [state,selection,sortOrder];
      return;
    }
    this.snapshot=state;this.selection=selection;this.sortOrder=sortOrder;
    this.seatPositions = state.players.map((_, pid) =>
      (state.seating_order.indexOf(pid) - state.seating_order.indexOf(0) + 4) % 4);
    this.updateIndicator(state);
    this.updateRoundWindDie(state);
    this.latestPointer = null;
    this.tiles.clear();this.handObjects=[];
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
    const start = source.getWorldPosition(new THREE.Vector3());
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
    const start = river.worldToLocal(startPoint?.clone() || new THREE.Vector3(SEATS[seat][0],.8,
      SEATS[seat][1]+(seat===0?OWN_HAND_Z:0)));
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

  hitBoxes() {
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
    const style=getComputedStyle(this.container);
    this.safeFrame=null;
    if(style.getPropertyValue('--table-mobile').trim()==='1'){
      const inset=side=>parseFloat(style.getPropertyValue(`--safe-${side}`))||0;
      this.safeFrame={left:inset('left'),right:this.width-inset('right'),
        top:inset('top')+8,bottom:this.height-inset('bottom')-10};
      this.camera.clearViewOffset();
      // Fit fixed tile slots, not the empty felt, so drawing never changes the scale.
      const points=[],ownPoints=[];
      for(let seat=0;seat<4;seat++){
        for(const x of [MELD_START-.55,DRAWN_X+.55]){
          for(const y of [0,1.405])for(const z of [-.72,seat===0?2.02:.22]){
            const angle=ANGLES[seat];
            const point=this.project([SEATS[seat][0]+x*Math.cos(angle)+z*Math.sin(angle),
              y,SEATS[seat][1]-x*Math.sin(angle)+z*Math.cos(angle)]);
            points.push(point);
            if(seat===0)ownPoints.push(point);
          }
        }
      }
      const left=Math.min(...points.map(p=>p.x)),right=Math.max(...points.map(p=>p.x));
      const top=Math.min(...points.map(p=>p.y)),bottom=Math.max(...points.map(p=>p.y));
      const frame=this.safeFrame;
      const center=(left+right)/2,target=(frame.left+frame.right)/2;
      const ownLeft=Math.min(...ownPoints.map(p=>p.x)),ownRight=Math.max(...ownPoints.map(p=>p.x));
      // Let the far identity overlap tiles; fit local controls safely and other tiles on screen.
      this.zoom=Math.min(target/(center-left),(this.width-target)/(right-center),
        (target-frame.left)/(center-ownLeft),(frame.right-target)/(ownRight-center),
        (frame.bottom-frame.top)/(bottom-top));
      this.camera.setViewOffset(this.width,this.height,
        center-target/this.zoom,top-frame.top/this.zoom,
        this.width/this.zoom,this.height/this.zoom);
      this.container.style.setProperty('--table-zoom',this.zoom);
    }
    this.camera.updateMatrixWorld();
    this.draw();
  }

  refresh() {
    this.resize();
    const pending = this.pendingUpdate;
    if (pending) this.update(...pending);
    else if (this.snapshot) this.update(this.snapshot,this.selection,this.sortOrder);
  }

  draw() {
    if(!this.width||!this.height)return;
    this.renderer.render(this.scene,this.camera);
    this.onProject?.(this);
  }
}
