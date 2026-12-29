import * as THREE from "./three.module.min.js";

/**
 * Neo-minimalist 3D PBR Robot Character for Nova
 * - Rounded titanium monitor head + recessed clearcoat obsidian glass + circular side ears
 * - Glowing cyan oval eyes (#00E5FF / #38BDF8) + micro-HUD ring accents + blink + cursor tracking
 * - Compact titanium torso + cylindrical neck + glowing chest status ring
 * - Multi-jointed articulated robotic arms (shoulder/elbow ball joints) + 3-fingered hands in welcoming pose
 * - Circular matte-black pedestal base + glowing cyan top rim + articulated hinge
 */
export function mountNovaBot3D(containerEl, opts = {}) {
  if (!containerEl) return null;
  const onTap = typeof opts.onTap === "function" ? opts.onTap : () => {};
  const onDoubleTap = typeof opts.onDoubleTap === "function" ? opts.onDoubleTap : null;
  const onWakeDone = typeof opts.onWakeDone === "function" ? opts.onWakeDone : () => {};

  const renderer = new THREE.WebGLRenderer({
    antialias: true,
    alpha: true,
    powerPreference: "high-performance",
  });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.18;
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.domElement.style.width = "100%";
  renderer.domElement.style.height = "100%";
  renderer.domElement.style.display = "block";
  renderer.domElement.style.touchAction = "none";
  containerEl.innerHTML = "";
  containerEl.appendChild(renderer.domElement);

  const scene = new THREE.Scene();

  // Studio environment reflections (crisp softboxes for clearcoat glass + brushed titanium)
  const pmrem = new THREE.PMREMGenerator(renderer);
  const envScene = new THREE.Scene();
  envScene.background = new THREE.Color(0x06080c);
  const softPanels = [
    { pos: [0, 8, 5], rot: [Math.PI / 3, 0, 0], size: [10, 4], col: 0xffffff, intensity: 4.5 },
    { pos: [-7, 3, 4], rot: [0, Math.PI / 3, 0], size: [5, 7], col: 0xdbeafe, intensity: 3.2 },
    { pos: [7, 2, -3], rot: [0, -Math.PI / 2.2, 0], size: [5, 8], col: 0x38bdf8, intensity: 4.0 },
    { pos: [0, -6, 3], rot: [-Math.PI / 2, 0, 0], size: [8, 8], col: 0x0ea5e9, intensity: 1.4 },
  ];
  for (const sp of softPanels) {
    const m = new THREE.Mesh(
      new THREE.PlaneGeometry(sp.size[0], sp.size[1]),
      new THREE.MeshBasicMaterial({ color: sp.col, side: THREE.DoubleSide })
    );
    m.material.color.multiplyScalar(sp.intensity);
    m.position.set(...sp.pos);
    m.rotation.set(...sp.rot);
    envScene.add(m);
  }
  const envRT = pmrem.fromScene(envScene, 0.04);
  scene.environment = envRT.texture;
  pmrem.dispose();

  const camera = new THREE.PerspectiveCamera(32, 1, 0.1, 40);
  camera.position.set(0, 0.88, 4.15);
  camera.lookAt(0, 0.80, 0);

  function resize() {
    const w = Math.max(120, containerEl.clientWidth || 260);
    const h = Math.max(100, containerEl.clientHeight || 152);
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
  }
  resize();
  window.addEventListener("resize", resize);

  // Studio Lighting
  const hemi = new THREE.HemisphereLight(0xcbd5e1, 0x090b10, 0.55);
  scene.add(hemi);

  const keyLight = new THREE.DirectionalLight(0xf8fafc, 1.85);
  keyLight.position.set(-2.4, 3.8, 3.2);
  scene.add(keyLight);

  const rimCyan = new THREE.DirectionalLight(0x38bdf8, 2.4);
  rimCyan.position.set(2.8, 2.2, -2.5);
  scene.add(rimCyan);

  const rimCool = new THREE.DirectionalLight(0xe2e8f0, 1.35);
  rimCool.position.set(-2.8, 1.6, -2.2);
  scene.add(rimCool);

  const cyanGlowLight = new THREE.PointLight(0x00e5ff, 0.9, 3.5);
  cyanGlowLight.position.set(0, 0.6, 0.95);
  scene.add(cyanGlowLight);

  // PBR Materials
  const titaniumMat = new THREE.MeshStandardMaterial({
    color: 0x20242c,
    metalness: 0.8,
    roughness: 0.35,
  });
  const jointMat = new THREE.MeshStandardMaterial({
    color: 0x454c59,
    metalness: 0.88,
    roughness: 0.24,
  });
  const pedestalMat = new THREE.MeshStandardMaterial({
    color: 0x111318,
    metalness: 0.68,
    roughness: 0.42,
  });
  const obsidianGlassMat = new THREE.MeshPhysicalMaterial({
    color: 0x030508,
    metalness: 0.08,
    roughness: 0.05,
    clearcoat: 1.0,
    clearcoatRoughness: 0.04,
    reflectivity: 0.95,
  });
  const cyanEmissiveMat = new THREE.MeshStandardMaterial({
    color: 0x38bdf8,
    emissive: new THREE.Color(0x00e5ff),
    emissiveIntensity: 1.65,
    roughness: 0.15,
    metalness: 0.1,
    toneMapped: false,
  });
  const hudRingMat = new THREE.MeshBasicMaterial({
    color: 0x38bdf8,
    transparent: true,
    opacity: 0.72,
    side: THREE.DoubleSide,
  });

  // Soft radial cyan bloom sprite helper (subtle localized glow, no full-screen wash)
  function createGlowTexture(hex = "#00E5FF") {
    const c = document.createElement("canvas");
    c.width = 64;
    c.height = 64;
    const g = c.getContext("2d");
    const grd = g.createRadialGradient(32, 32, 2, 32, 32, 30);
    grd.addColorStop(0, "rgba(255,255,255,0.95)");
    grd.addColorStop(0.28, hex + "99");
    grd.addColorStop(0.65, hex + "24");
    grd.addColorStop(1, "rgba(0,0,0,0)");
    g.fillStyle = grd;
    g.fillRect(0, 0, 64, 64);
    return new THREE.CanvasTexture(c);
  }
  const glowTex = createGlowTexture("#00E5FF");

  // Rounded Extruded Box helper for machined beveled monitor head & torso
  function createRoundedBox(w, h, d, radius = 0.12, bevel = 0.035) {
    const iw = Math.max(0.05, w - bevel * 2);
    const ih = Math.max(0.05, h - bevel * 2);
    const r = Math.min(radius, iw * 0.45, ih * 0.45);
    const x = -iw / 2;
    const y = -ih / 2;
    const shape = new THREE.Shape();
    shape.moveTo(x + r, y);
    shape.lineTo(x + iw - r, y);
    shape.quadraticCurveTo(x + iw, y, x + iw, y + r);
    shape.lineTo(x + iw, y + ih - r);
    shape.quadraticCurveTo(x + iw, y + ih, x + iw - r, y + ih);
    shape.lineTo(x + r, y + ih);
    shape.quadraticCurveTo(x, y + ih, x, y + ih - r);
    shape.lineTo(x, y + r);
    shape.quadraticCurveTo(x, y, x + r, y);

    const depth = Math.max(0.02, d - bevel * 2);
    const geo = new THREE.ExtrudeGeometry(shape, {
      depth,
      bevelEnabled: true,
      bevelThickness: bevel,
      bevelSize: bevel,
      bevelSegments: 4,
      curveSegments: 12,
    });
    geo.translate(0, 0, -depth / 2);
    geo.computeVertexNormals();
    return geo;
  }

  // ── Assemble Hierarchical Robot Rig ──────────────────────
  const root = new THREE.Group();
  scene.add(root);

  // 1. Desktop Pedestal Base + Glowing Cyan Top Rim + Articulated Hinge
  const baseGroup = new THREE.Group();
  root.add(baseGroup);

  const pedBottom = new THREE.Mesh(new THREE.CylinderGeometry(0.58, 0.64, 0.09, 48), pedestalMat);
  pedBottom.position.y = 0.045;
  baseGroup.add(pedBottom);

  const pedDeck = new THREE.Mesh(new THREE.CylinderGeometry(0.50, 0.56, 0.055, 48), titaniumMat);
  pedDeck.position.y = 0.11;
  baseGroup.add(pedDeck);

  const baseLedRing = new THREE.Mesh(new THREE.TorusGeometry(0.51, 0.014, 16, 64), cyanEmissiveMat.clone());
  baseLedRing.rotation.x = Math.PI / 2;
  baseLedRing.position.y = 0.135;
  baseGroup.add(baseLedRing);

  // Articulated base hinge clevis
  const hingeBracket = new THREE.Mesh(new THREE.CylinderGeometry(0.11, 0.13, 0.10, 24), jointMat);
  hingeBracket.position.y = 0.17;
  baseGroup.add(hingeBracket);

  const hingePin = new THREE.Mesh(new THREE.CylinderGeometry(0.055, 0.055, 0.24, 20), jointMat);
  hingePin.rotation.z = Math.PI / 2;
  hingePin.position.y = 0.22;
  baseGroup.add(hingePin);

  // 2. Torso Group pivoting cleanly at the base hinge
  const torsoPivot = new THREE.Group();
  torsoPivot.position.set(0, 0.22, 0);
  baseGroup.add(torsoPivot);

  const spineStem = new THREE.Mesh(new THREE.CylinderGeometry(0.075, 0.085, 0.16, 24), jointMat);
  spineStem.position.y = 0.08;
  torsoPivot.add(spineStem);

  const torsoBody = new THREE.Group();
  torsoBody.position.set(0, 0.36, 0);
  torsoPivot.add(torsoBody);

  const torsoMesh = new THREE.Mesh(createRoundedBox(0.68, 0.52, 0.38, 0.11, 0.032), titaniumMat);
  torsoBody.add(torsoMesh);

  // Subtle recessed dark chest port + glowing circular cyan status ring
  const chestWell = new THREE.Mesh(new THREE.CylinderGeometry(0.135, 0.135, 0.02, 36), pedestalMat);
  chestWell.rotation.x = Math.PI / 2;
  chestWell.position.set(0, 0.02, 0.185);
  torsoBody.add(chestWell);

  const chestRing = new THREE.Mesh(new THREE.TorusGeometry(0.095, 0.015, 16, 48), cyanEmissiveMat.clone());
  chestRing.position.set(0, 0.02, 0.197);
  torsoBody.add(chestRing);

  const chestCore = new THREE.Mesh(new THREE.CircleGeometry(0.028, 24), cyanEmissiveMat.clone());
  chestCore.position.set(0, 0.02, 0.198);
  torsoBody.add(chestCore);

  // 3. Multi-Jointed Articulated Robotic Arms + 3-Fingered Welcoming Hands
  function createArm(side) {
    // side = -1 (left) or +1 (right)
    const shoulder = new THREE.Group();
    shoulder.position.set(side * 0.40, 0.14, 0.01);

    const shoulderBall = new THREE.Mesh(new THREE.SphereGeometry(0.082, 24, 24), jointMat);
    shoulder.add(shoulderBall);

    const upperArm = new THREE.Mesh(new THREE.CylinderGeometry(0.046, 0.040, 0.25, 20), titaniumMat);
    upperArm.position.set(side * 0.04, -0.12, 0.02);
    upperArm.rotation.z = side * 0.26;
    upperArm.rotation.x = -0.12;
    shoulder.add(upperArm);

    const elbow = new THREE.Group();
    elbow.position.set(side * 0.085, -0.24, 0.04);
    shoulder.add(elbow);

    const elbowBall = new THREE.Mesh(new THREE.SphereGeometry(0.062, 20, 20), jointMat);
    elbow.add(elbowBall);

    const forearm = new THREE.Mesh(new THREE.CylinderGeometry(0.038, 0.034, 0.22, 20), titaniumMat);
    forearm.position.set(side * 0.04, -0.04, 0.11);
    forearm.rotation.x = 1.05;
    forearm.rotation.z = -side * 0.24;
    elbow.add(forearm);

    // Wrist + 3-fingered mechanical hand in an open welcoming pose
    const hand = new THREE.Group();
    hand.position.set(side * 0.08, -0.09, 0.21);
    hand.rotation.set(0.32, side * -0.28, side * 0.18);
    elbow.add(hand);

    const wrist = new THREE.Mesh(new THREE.CylinderGeometry(0.034, 0.034, 0.04, 16), jointMat);
    wrist.rotation.x = Math.PI / 2;
    hand.add(wrist);

    const palm = new THREE.Mesh(createRoundedBox(0.086, 0.072, 0.036, 0.018, 0.008), titaniumMat);
    palm.position.set(0, 0, 0.042);
    hand.add(palm);

    const fingerMeshes = [];
    const fingerOffsets = [
      { pos: [-side * 0.032, 0.024, 0.065], rot: [0.22, -side * 0.35, -side * 0.3] }, // thumb
      { pos: [0, 0.028, 0.074], rot: [-0.24, 0, 0] },                                   // index
      { pos: [side * 0.028, 0.020, 0.072], rot: [-0.22, side * 0.18, 0] },             // third digit
    ];
    for (const fg of fingerOffsets) {
      const fGroup = new THREE.Group();
      fGroup.position.set(...fg.pos);
      fGroup.rotation.set(...fg.rot);
      fGroup.userData.baseRotX = fg.rot[0];
      const knuckle = new THREE.Mesh(new THREE.SphereGeometry(0.012, 12, 12), jointMat);
      fGroup.add(knuckle);
      const phalanx = new THREE.Mesh(new THREE.CylinderGeometry(0.009, 0.008, 0.052, 12), titaniumMat);
      phalanx.rotation.x = Math.PI / 2;
      phalanx.position.z = 0.026;
      fGroup.add(phalanx);
      const tip = new THREE.Mesh(new THREE.SphereGeometry(0.008, 10, 10), jointMat);
      tip.position.z = 0.053;
      fGroup.add(tip);
      hand.add(fGroup);
      fingerMeshes.push(fGroup);
    }

    return { shoulder, elbow, hand, fingers: fingerMeshes };
  }

  const leftArm = createArm(-1);
  const rightArm = createArm(1);
  torsoBody.add(leftArm.shoulder);
  torsoBody.add(rightArm.shoulder);

  // 4. Neck Joint + Neo-Minimalist Monitor Head
  const neckCollar = new THREE.Mesh(new THREE.CylinderGeometry(0.11, 0.125, 0.09, 28), jointMat);
  neckCollar.position.set(0, 0.285, 0);
  torsoBody.add(neckCollar);

  const headPivot = new THREE.Group();
  headPivot.position.set(0, 0.35, 0.01);
  torsoBody.add(headPivot);

  const headCenterY = 0.33;
  const headGroup = new THREE.Group();
  headGroup.position.y = headCenterY;
  headPivot.add(headGroup);

  // Rounded rectangular monitor head chassis
  const headChassis = new THREE.Mesh(createRoundedBox(1.06, 0.72, 0.56, 0.16, 0.042), titaniumMat);
  headGroup.add(headChassis);

  // Dark inner bezel frame
  const screenBezel = new THREE.Mesh(createRoundedBox(0.88, 0.54, 0.04, 0.11, 0.01), pedestalMat);
  screenBezel.position.z = 0.268;
  headGroup.add(screenBezel);

  // Recessed glossy obsidian glass screen (clearcoat 1.0)
  const glassScreen = new THREE.Mesh(createRoundedBox(0.82, 0.48, 0.025, 0.09, 0.006), obsidianGlassMat);
  glassScreen.position.z = 0.278;
  headGroup.add(glassScreen);

  // Circular side-ear details (stepped metallic hub + subtle cyan ring)
  for (const side of [-1, 1]) {
    const earOuter = new THREE.Mesh(new THREE.CylinderGeometry(0.135, 0.145, 0.06, 32), jointMat);
    earOuter.rotation.z = Math.PI / 2;
    earOuter.position.set(side * 0.54, 0, -0.02);
    headGroup.add(earOuter);

    const earCap = new THREE.Mesh(new THREE.CylinderGeometry(0.088, 0.088, 0.072, 32), pedestalMat);
    earCap.rotation.z = Math.PI / 2;
    earCap.position.set(side * 0.548, 0, -0.02);
    headGroup.add(earCap);

    const earLed = new THREE.Mesh(new THREE.TorusGeometry(0.094, 0.008, 12, 36), cyanEmissiveMat.clone());
    earLed.rotation.y = side * (Math.PI / 2);
    earLed.position.set(side * 0.575, 0, -0.02);
    headGroup.add(earLed);
  }

  // 5. Eyes + Micro-HUD Ring Accents inside Obsidian Visor
  const eyesRoot = new THREE.Group();
  eyesRoot.position.set(0, 0.01, 0.296);
  headGroup.add(eyesRoot);

  function createEye(xPos) {
    const eyeWrap = new THREE.Group();
    eyeWrap.position.set(xPos, 0, 0);

    // Subtle soft bloom sprite
    const halo = new THREE.Sprite(
      new THREE.SpriteMaterial({ map: glowTex, transparent: true, opacity: 0.42, depthWrite: false, blending: THREE.AdditiveBlending })
    );
    halo.scale.set(0.32, 0.36, 1);
    halo.position.z = -0.002;
    eyeWrap.add(halo);

    // Glowing cyan oval eye
    const eyeGeo = new THREE.SphereGeometry(0.072, 24, 24);
    eyeGeo.scale(0.84, 1.32, 0.22);
    const eyeMesh = new THREE.Mesh(eyeGeo, cyanEmissiveMat.clone());
    eyeWrap.add(eyeMesh);

    // Micro-HUD outer broken ring segments + hairline circle
    const hudGroup = new THREE.Group();
    hudGroup.position.z = 0.003;
    const arc1 = new THREE.Mesh(new THREE.RingGeometry(0.115, 0.123, 32, 1, 0.35, 1.65), hudRingMat.clone());
    const arc2 = new THREE.Mesh(new THREE.RingGeometry(0.115, 0.123, 32, 1, Math.PI + 0.35, 1.65), hudRingMat.clone());
    const arcInner = new THREE.Mesh(new THREE.RingGeometry(0.098, 0.102, 40), hudRingMat.clone());
    arcInner.material.opacity = 0.25;
    hudGroup.add(arc1, arc2, arcInner);
    eyeWrap.add(hudGroup);

    eyesRoot.add(eyeWrap);
    return { eyeWrap, eyeMesh, halo, hudGroup };
  }

  const leftEye = createEye(-0.185);
  const rightEye = createEye(0.185);

  // ── Interaction, Cursor Tracking, Micro-Movements & Gestures ─
  let botState = "waking"; // sleeping | waking | idle | listening | thinking | speaking | error
  let wakeProgress = 0;
  let wakeStart = performance.now();
  let tPhase = 0;
  let blinkTimer = 0;

  let gestureName = ""; // "" | "greet" | "nod" | "shake" | "scan"
  let gestureStart = 0;
  let gestureDur = 0;

  // Ambient idle glance so the bot looks naturally curious even when mouse is still
  let ambientYaw = 0, ambientPitch = 0, ambientRoll = 0, nextGlanceTs = performance.now() + 2600;

  let cursorX = 0, cursorY = 0, lastCursorTs = 0;
  let dragYaw = 0, dragPitch = 0, isDragging = false, pointerMoved = 0, lastPX = 0, lastPY = 0;
  let lastTapTs = 0, singleTapTimer = null;

  window.addEventListener("pointermove", (e) => {
    const r = renderer.domElement.getBoundingClientRect();
    if (!r.width) return;
    cursorX = Math.max(-1, Math.min(1, (e.clientX - (r.left + r.width / 2)) / 360));
    cursorY = Math.max(-1, Math.min(1, (e.clientY - (r.top + r.height / 2)) / 280));
    lastCursorTs = performance.now();
  });

  renderer.domElement.addEventListener("pointerdown", (e) => {
    isDragging = true;
    pointerMoved = 0;
    lastPX = e.clientX;
    lastPY = e.clientY;
    try { renderer.domElement.setPointerCapture(e.pointerId); } catch (_) {}
  });
  renderer.domElement.addEventListener("pointermove", (e) => {
    if (!isDragging) return;
    const dx = e.clientX - lastPX;
    const dy = e.clientY - lastPY;
    pointerMoved += Math.abs(dx) + Math.abs(dy);
    dragYaw = Math.max(-0.85, Math.min(0.85, dragYaw + dx * 0.01));
    dragPitch = Math.max(-0.35, Math.min(0.45, dragPitch + dy * 0.008));
    lastPX = e.clientX;
    lastPY = e.clientY;
  });
  renderer.domElement.addEventListener("pointerup", () => {
    isDragging = false;
    if (pointerMoved < 7) {
      const now = performance.now();
      if (now - lastTapTs < 280 && botState !== "sleeping") {
        clearTimeout(singleTapTimer);
        lastTapTs = 0;
        playGesture("greet");
        if (onDoubleTap) onDoubleTap();
      } else {
        lastTapTs = now;
        if (onDoubleTap && botState !== "sleeping") {
          singleTapTimer = setTimeout(() => { onTap(); }, 250);
        } else {
          onTap();
        }
      }
    }
  });

  function playGesture(name, durationMs = 1100) {
    gestureName = name;
    gestureStart = performance.now();
    gestureDur = name === "greet" ? 1350 : (name === "nod" ? 650 : (name === "shake" ? 700 : durationMs));
  }

  function setState(nextState) {
    if (!nextState) return;
    if (nextState === "waking") {
      botState = "waking";
      wakeStart = performance.now();
      wakeProgress = 0;
      return;
    }
    botState = nextState;
  }

  // Smooth animation loop
  let rafId = 0;
  function animate(now = 0) {
    rafId = requestAnimationFrame(animate);
    if (document.hidden) return;

    const isSleep = botState === "sleeping";
    const isWake = botState === "waking";
    const isListen = botState === "listening";
    const isThink = botState === "thinking";
    const isSpeak = botState === "speaking";
    const isErr = botState === "error";

    tPhase += isSleep ? 0.014 : isListen || isSpeak ? 0.075 : 0.032;

    if (isWake) {
      wakeProgress = Math.min(1, (now - wakeStart) / 1350);
      if (wakeProgress >= 1) {
        botState = "idle";
        onWakeDone();
      }
    }

    // Active gesture timeline
    let gProg = 0;
    if (gestureName) {
      gProg = (now - gestureStart) / Math.max(1, gestureDur);
      if (gProg >= 1) {
        gestureName = "";
        gProg = 0;
      }
    }

    // Periodic curious idle glances & head tilts
    if (!isSleep && !isWake && !gestureName && now > nextGlanceTs) {
      nextGlanceTs = now + 2400 + Math.random() * 3000;
      if (Math.random() < 0.72) {
        ambientYaw = (Math.random() - 0.5) * 0.34;
        ambientPitch = (Math.random() - 0.5) * 0.14;
        ambientRoll = (Math.random() - 0.5) * 0.11;
      } else {
        ambientYaw = 0; ambientPitch = 0; ambientRoll = 0;
      }
    }

    // Spring-return orbit drag cleanly when not dragging
    if (!isDragging) {
      dragYaw *= 0.92;
      dragPitch *= 0.92;
    }
    root.rotation.y += (dragYaw - root.rotation.y) * 0.14;
    root.rotation.x += (dragPitch - root.rotation.x) * 0.14;

    // Breathing / floating & torso hinge posture
    let targetTorsoPitch = 0;
    let targetHeadPitch = 0;
    let targetHeadYaw = 0;
    let targetHeadRoll = 0;
    let floatY = 0;
    let ledPower = 1.65;
    let eyeScaleY = 1;
    let eyeColorHex = 0x00e5ff;

    if (isSleep) {
      targetTorsoPitch = 0.20;
      targetHeadPitch = 0.44;
      targetHeadRoll = Math.sin(tPhase * 0.5) * 0.03;
      floatY = Math.sin(tPhase) * 0.015;
      ledPower = 0.10 + (Math.sin(tPhase) * 0.5 + 0.5) * 0.10; // slow dormant heartbeat on dock LEDs
      eyeScaleY = 0.07;
    } else if (isWake) {
      const k = Math.min(1, wakeProgress * 1.4);
      const ease = 1 - Math.pow(1 - k, 3);
      targetTorsoPitch = (1 - ease) * 0.20;
      targetHeadPitch = (1 - ease) * 0.44 - Math.sin(ease * Math.PI) * 0.08;
      targetHeadYaw = wakeProgress > 0.38 ? Math.sin(((wakeProgress - 0.38) / 0.62) * Math.PI * 2) * 0.34 : 0;
      ledPower = 0.15 + ease * 1.55;
      eyeScaleY = wakeProgress < 0.22 ? 0.07 : Math.min(1.15, (wakeProgress - 0.22) * 3.2);
      floatY = Math.sin(ease * Math.PI) * 0.035;
    } else {
      floatY = Math.sin(tPhase) * (isSpeak ? 0.025 : 0.018);
      const cursorActive = now - lastCursorTs < 3000;
      if (isThink) {
        targetHeadYaw = 0.24;
        targetHeadPitch = -0.15;
        targetHeadRoll = -0.09;
        ledPower = 1.35 + Math.sin(tPhase * 2) * 0.35;
      } else if (isListen) {
        targetHeadPitch = -0.07;
        targetHeadYaw = cursorActive ? cursorX * 0.15 : 0;
        targetHeadRoll = 0.04;
        ledPower = 2.1 + Math.sin(tPhase * 3.5) * 0.45;
        eyeScaleY = 1.12;
      } else if (isSpeak) {
        targetHeadPitch = Math.sin(tPhase * 2.2) * 0.06;
        targetHeadYaw = cursorActive ? cursorX * 0.22 : Math.sin(tPhase * 0.7) * 0.09;
        targetHeadRoll = Math.cos(tPhase * 1.3) * 0.05;
        ledPower = 1.85 + Math.abs(Math.sin(tPhase * 4)) * 0.55;
      } else if (isErr) {
        eyeColorHex = 0xef4444;
        ledPower = 1.8;
      } else {
        targetHeadYaw = cursorActive ? cursorX * 0.34 : ambientYaw;
        targetHeadPitch = cursorActive ? cursorY * 0.20 : ambientPitch;
        targetHeadRoll = cursorActive ? -cursorX * 0.07 : ambientRoll;
      }
    }

    // Layer interactive gesture offsets on top of state pose
    if (gestureName === "greet") {
      targetHeadRoll += Math.sin(gProg * Math.PI) * 0.18;
      targetHeadPitch -= Math.sin(gProg * Math.PI) * 0.09;
      eyeScaleY = 0.42; // friendly cheerful squint
      ledPower = 2.1;
    } else if (gestureName === "nod") {
      targetHeadPitch += Math.sin(gProg * Math.PI * 2) * 0.18;
      ledPower = 2.0;
    } else if (gestureName === "shake") {
      targetHeadYaw += Math.sin(gProg * Math.PI * 3) * 0.26;
      eyeColorHex = isSleep ? 0x38bdf8 : 0xf59e0b;
      ledPower = isSleep ? 0.6 : 1.7;
    } else if (gestureName === "scan") {
      targetHeadYaw += Math.sin(gProg * Math.PI * 2) * 0.42;
      eyeScaleY = 1.2;
      ledPower = 2.2;
    }

    torsoPivot.rotation.x += (targetTorsoPitch - torsoPivot.rotation.x) * 0.10;
    torsoBody.position.y = 0.36 + floatY;

    headPivot.rotation.y += (targetHeadYaw - headPivot.rotation.y) * 0.11;
    headPivot.rotation.x += (targetHeadPitch - headPivot.rotation.x) * 0.11;
    headPivot.rotation.z += (targetHeadRoll - headPivot.rotation.z) * 0.10;

    // Gentle blinking (with occasional natural double-blink)
    blinkTimer = (blinkTimer + 1) % 210;
    if (!isSleep && !isWake && !gestureName && (blinkTimer > 204 || (blinkTimer > 192 && blinkTimer < 196))) {
      eyeScaleY = 0.08;
    }

    // Apply emissive & HUD animations
    baseLedRing.material.emissiveIntensity = ledPower * 0.85;
    chestRing.material.emissiveIntensity = ledPower;
    chestCore.material.emissiveIntensity = ledPower * 1.1;
    cyanGlowLight.intensity = isSleep ? 0.12 : 0.75 + (ledPower - 1.0) * 0.25;

    const hudSpin = isThink || gestureName === "scan" ? 0.05 : isListen ? 0.025 : 0.006;
    const cursorShiftX = (!isSleep && !isWake && !isThink) ? cursorX * 0.025 : (isThink ? 0.018 : 0);
    const cursorShiftY = (!isSleep && !isWake && !isThink) ? -cursorY * 0.018 : (isThink ? 0.014 : 0);

    for (const [idx, eye] of [leftEye, rightEye].entries()) {
      eye.eyeMesh.material.emissive.setHex(eyeColorHex);
      eye.eyeMesh.material.emissiveIntensity = ledPower;
      eye.eyeMesh.scale.y += (eyeScaleY - eye.eyeMesh.scale.y) * 0.28;
      eye.halo.material.opacity = isSleep ? 0.04 : 0.38;
      eye.hudGroup.rotation.z += hudSpin * (idx === 0 ? 1 : -1);
      eye.eyeWrap.position.x += ((idx === 0 ? -0.185 : 0.185) + cursorShiftX - eye.eyeWrap.position.x) * 0.16;
      eye.eyeWrap.position.y += (cursorShiftY - eye.eyeWrap.position.y) * 0.16;
    }

    // Articulated arm pose, finger micro-curls & friendly wave gesture
    const armLift = isSleep ? -0.28 : isSpeak ? Math.sin(tPhase * 2) * 0.08 + 0.06 : isWake ? 0.09 : 0;
    const armWave = Math.sin(tPhase * 0.9) * 0.045;
    let rShoulderX = -0.12 - armLift + armWave;
    let rShoulderZ = 0.14 + (isSleep ? -0.08 : 0.05);
    let rElbowX = isSleep ? 0.25 : -0.15 + Math.cos(tPhase) * 0.045;
    let rHandZ = -0.18;

    if (gestureName === "greet") {
      const waveEnv = Math.sin(gProg * Math.PI);
      rShoulderX = -0.95 * waveEnv - 0.12;
      rShoulderZ = 0.42 * waveEnv + 0.18;
      rElbowX = -0.65 * waveEnv;
      rHandZ = Math.sin(gProg * Math.PI * 5) * 0.35 * waveEnv;
    }

    leftArm.shoulder.rotation.x += (-0.12 - armLift - armWave - leftArm.shoulder.rotation.x) * 0.10;
    rightArm.shoulder.rotation.x += (rShoulderX - rightArm.shoulder.rotation.x) * 0.13;
    leftArm.shoulder.rotation.z += (-0.14 - (isSleep ? -0.08 : 0.05) - leftArm.shoulder.rotation.z) * 0.10;
    rightArm.shoulder.rotation.z += (rShoulderZ - rightArm.shoulder.rotation.z) * 0.13;
    leftArm.elbow.rotation.x += ((isSleep ? 0.25 : -0.15 + Math.sin(tPhase) * 0.045) - leftArm.elbow.rotation.x) * 0.10;
    rightArm.elbow.rotation.x += (rElbowX - rightArm.elbow.rotation.x) * 0.14;
    rightArm.hand.rotation.z += (rHandZ - rightArm.hand.rotation.z) * 0.18;

    // Subtle 3-finger breathing curl
    for (const [armIdx, arm] of [leftArm, rightArm].entries()) {
      (arm.fingers || []).forEach((fg, fIdx) => {
        const curl = isSleep ? 0.28 : (gestureName === "greet" && armIdx === 1 ? -0.15 : Math.sin(tPhase * 1.4 + fIdx * 0.7 + armIdx) * 0.08);
        fg.rotation.x = (fg.userData.baseRotX || 0) + curl;
      });
    }

    renderer.render(scene, camera);
  }
  animate();

  return {
    setState,
    playGesture,
    resize,
    destroy() {
      cancelAnimationFrame(rafId);
      window.removeEventListener("resize", resize);
      renderer.dispose();
    },
  };
}
