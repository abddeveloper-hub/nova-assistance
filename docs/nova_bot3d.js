import * as THREE from "./three.module.min.js";

/**
 * Neo-minimalist Expressive 3D PBR Robot Character for Nova
 * - Rounded titanium monitor head + recessed clearcoat obsidian glass + pulsing circular side ears
 * - Glowing cyan oval eyes (#00E5FF / #38BDF8) + micro-HUD rings + dynamic visor mouth & brow animations
 * - Expressive intelligence: smiling, hearing/listening waves, speaking lip-sync, shocked recoil, curious typing gaze, sleeping zzz
 * - Multi-jointed articulated robotic arms + 3-fingered hands + autonomous idle micro-behaviors
 */
export function mountNovaBot3D(containerEl, opts = {}) {
  if (!containerEl) return null;
  const onTap = typeof opts.onTap === "function" ? opts.onTap : () => {};
  const onDoubleTap = typeof opts.onDoubleTap === "function" ? opts.onDoubleTap : null;
  const onTripleTap = typeof opts.onTripleTap === "function" ? opts.onTripleTap : null;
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
    { pos: [0, 11, 1.5], rot: [Math.PI / 2.6, 0, 0], size: [8, 3], col: 0xffffff, intensity: 2.4 },
    { pos: [-7, 3, 4], rot: [0, Math.PI / 3, 0], size: [5, 7], col: 0xdbeafe, intensity: 3.0 },
    { pos: [7, 2, -3], rot: [0, -Math.PI / 2.2, 0], size: [5, 8], col: 0x38bdf8, intensity: 3.8 },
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

  // Soft radial cyan bloom sprite helper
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
      { pos: [-side * 0.032, 0.024, 0.065], rot: [0.22, -side * 0.35, -side * 0.3] },
      { pos: [0, 0.028, 0.074], rot: [-0.24, 0, 0] },
      { pos: [side * 0.028, 0.020, 0.072], rot: [-0.22, side * 0.18, 0] },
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

  const headChassis = new THREE.Mesh(createRoundedBox(1.06, 0.72, 0.56, 0.16, 0.042), titaniumMat);
  headGroup.add(headChassis);

  const screenBezel = new THREE.Mesh(createRoundedBox(0.88, 0.54, 0.04, 0.11, 0.01), pedestalMat);
  screenBezel.position.z = 0.268;
  headGroup.add(screenBezel);

  const glassScreen = new THREE.Mesh(createRoundedBox(0.82, 0.48, 0.025, 0.09, 0.006), obsidianGlassMat);
  glassScreen.position.z = 0.278;
  headGroup.add(glassScreen);

  // Circular side-ear hubs with live controllable ear LEDs (pulse when hearing!)
  const earLedMeshes = [];
  for (const side of [-1, 1]) {
    const earOuter = new THREE.Mesh(new THREE.CylinderGeometry(0.135, 0.145, 0.06, 32), jointMat);
    earOuter.rotation.z = Math.PI / 2;
    earOuter.position.set(side * 0.54, 0, -0.02);
    headGroup.add(earOuter);

    const earCap = new THREE.Mesh(new THREE.CylinderGeometry(0.088, 0.088, 0.072, 32), pedestalMat);
    earCap.rotation.z = Math.PI / 2;
    earCap.position.set(side * 0.548, 0, -0.02);
    headGroup.add(earCap);

    const earLed = new THREE.Mesh(new THREE.TorusGeometry(0.094, 0.009, 12, 36), cyanEmissiveMat.clone());
    earLed.rotation.y = side * (Math.PI / 2);
    earLed.position.set(side * 0.575, 0, -0.02);
    headGroup.add(earLed);
    earLedMeshes.push(earLed);
  }

  // 5. Expressive Visor Facial Decal Canvas (mouth actions, cheeks, brows, hearing arcs, zzz)
  const faceCanvas = document.createElement("canvas");
  faceCanvas.width = 512;
  faceCanvas.height = 256;
  const fCtx = faceCanvas.getContext("2d");
  const faceTex = new THREE.CanvasTexture(faceCanvas);
  faceTex.colorSpace = THREE.SRGBColorSpace;
  const facePlane = new THREE.Mesh(
    new THREE.PlaneGeometry(0.76, 0.42),
    new THREE.MeshBasicMaterial({
      map: faceTex,
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    })
  );
  facePlane.renderOrder = 2;
  facePlane.position.set(0, -0.005, 0.2975);
  headGroup.add(facePlane);

  function drawVisorExpression(expr, phase, colorHex, glowAlpha = 0.95) {
    const W = 512, H = 256;
    fCtx.clearRect(0, 0, W, H);
    if (glowAlpha <= 0.02) {
      faceTex.needsUpdate = true;
      return;
    }

    const col = colorHex || "#00E5FF";
    const cx = W / 2;
    const mouthY = 198;

    fCtx.save();
    fCtx.globalAlpha = Math.max(0, Math.min(1, glowAlpha));
    fCtx.strokeStyle = col;
    fCtx.fillStyle = col;
    fCtx.lineCap = "round";
    fCtx.lineJoin = "round";
    fCtx.shadowColor = col;
    fCtx.shadowBlur = 18;

    // Eye positions inside 512x256 projection map: left ~136, right ~376
    const lEyeX = 134, rEyeX = 378, browY = 30;

    if (expr === "sleep") {
      // Soft peaceful closed mouth line + drifting gentle Zzz
      fCtx.lineWidth = 6;
      fCtx.beginPath();
      const breathW = 18 + Math.sin(phase * 1.4) * 5;
      fCtx.moveTo(cx - breathW, mouthY);
      fCtx.lineTo(cx + breathW, mouthY);
      fCtx.stroke();

      fCtx.font = "700 26px monospace";
      const zFloat = ((phase * 0.6) % 1);
      fCtx.globalAlpha = Math.max(0.15, (1 - zFloat) * 0.75);
      fCtx.fillText("z", 436, 62 - zFloat * 22);
      fCtx.font = "700 18px monospace";
      fCtx.fillText("z", 458, 42 - ((zFloat + 0.4) % 1) * 18);
    } else if (expr === "shock") {
      // Raised surprised eyebrows
      fCtx.lineWidth = 8;
      fCtx.beginPath();
      fCtx.arc(lEyeX, browY + 14, 34, Math.PI * 1.18, Math.PI * 1.82);
      fCtx.stroke();
      fCtx.beginPath();
      fCtx.arc(rEyeX, browY + 14, 34, Math.PI * 1.18, Math.PI * 1.82);
      fCtx.stroke();

      // Big surprised 'O' mouth pulsing slightly
      const oR = 26 + Math.sin(phase * 6) * 2.5;
      fCtx.lineWidth = 9;
      fCtx.beginPath();
      fCtx.ellipse(cx, mouthY - 4, oR * 0.88, oR, 0, 0, Math.PI * 2);
      fCtx.stroke();
    } else if (expr === "smile" || expr === "happy") {
      // Cheerful lifted brows
      fCtx.lineWidth = 7.5;
      fCtx.beginPath();
      fCtx.arc(lEyeX, browY + 14, 30, Math.PI * 1.24, Math.PI * 1.76);
      fCtx.stroke();
      fCtx.beginPath();
      fCtx.arc(rEyeX, browY + 14, 30, Math.PI * 1.24, Math.PI * 1.76);
      fCtx.stroke();

      // Warm curved smile mouth + glowing cheeks
      fCtx.lineWidth = 10;
      fCtx.beginPath();
      fCtx.arc(cx, mouthY - 30, 46, Math.PI * 0.17, Math.PI * 0.83);
      fCtx.stroke();

      // Cute cheek blips
      fCtx.globalAlpha *= 0.55;
      fCtx.beginPath();
      fCtx.ellipse(94, 174, 18, 6.5, 0, 0, Math.PI * 2);
      fCtx.ellipse(418, 174, 18, 6.5, 0, 0, Math.PI * 2);
      fCtx.fill();
    } else if (expr === "speak") {
      // Smooth animated talking mouth (open-close harmonic speech capsule + subtle voice bars)
      const talkOpen = 5 + Math.abs(Math.sin(phase * 4.4)) * 18 + Math.abs(Math.cos(phase * 7.1)) * 7;
      const talkW = 34 + Math.sin(phase * 3.1) * 10;
      fCtx.lineWidth = 8;
      fCtx.beginPath();
      fCtx.roundRect(cx - talkW, mouthY - talkOpen * 0.6, talkW * 2, Math.max(8, talkOpen * 1.25), 14);
      fCtx.stroke();

      fCtx.globalAlpha *= 0.45;
      fCtx.beginPath();
      fCtx.roundRect(cx - talkW * 0.65, mouthY - 2, talkW * 1.3, 4, 2);
      fCtx.fill();
    } else if (expr === "listen") {
      // Inquisitive cocked brow + attentive small oval listening mouth + glowing sound-wave arcs at edges
      fCtx.lineWidth = 6.5;
      fCtx.beginPath();
      fCtx.moveTo(lEyeX - 24, browY + 8);
      fCtx.lineTo(lEyeX + 24, browY + 14);
      fCtx.stroke();
      fCtx.beginPath();
      fCtx.arc(rEyeX, browY + 20, 30, Math.PI * 1.25, Math.PI * 1.75);
      fCtx.stroke();

      // Attentive little 'o' / subtle smile
      const pulseR = 11 + Math.sin(phase * 3.5) * 3;
      fCtx.lineWidth = 7.5;
      fCtx.beginPath();
      fCtx.ellipse(cx, mouthY - 4, pulseR * 1.2, pulseR * 0.85, 0, 0, Math.PI * 2);
      fCtx.stroke();

      // Hearing wave ripples near left & right bezel edges
      fCtx.lineWidth = 5;
      for (let i = 0; i < 2; i++) {
        const waveA = 0.25 + 0.55 * Math.abs(Math.sin(phase * 3.2 - i * 0.8));
        fCtx.globalAlpha = glowAlpha * waveA;
        fCtx.beginPath();
        fCtx.arc(38, 128, 18 + i * 16, -0.55, 0.55);
        fCtx.stroke();
        fCtx.beginPath();
        fCtx.arc(W - 38, 128, 18 + i * 16, Math.PI - 0.55, Math.PI + 0.55);
        fCtx.stroke();
      }
    } else if (expr === "think") {
      // Concentrated slanted brows + animated 3-dot thinking wave mouth
      fCtx.lineWidth = 6.5;
      fCtx.beginPath();
      fCtx.moveTo(lEyeX - 24, browY + 12);
      fCtx.lineTo(lEyeX + 24, browY + 18);
      fCtx.moveTo(rEyeX - 24, browY + 18);
      fCtx.lineTo(rEyeX + 24, browY + 8);
      fCtx.stroke();

      for (let i = -1; i <= 1; i++) {
        const bounce = Math.sin(phase * 3.4 - i * 0.9) * 5;
        fCtx.beginPath();
        fCtx.arc(cx + i * 26, mouthY - 2 + bounce, 6.5, 0, Math.PI * 2);
        fCtx.fill();
      }
    } else if (expr === "curious") {
      // Curious tilted smirk/squiggly smile when reading user typing
      fCtx.lineWidth = 7.5;
      fCtx.beginPath();
      fCtx.moveTo(cx - 30, mouthY - 2);
      fCtx.quadraticCurveTo(cx - 6, mouthY + 10, cx + 10, mouthY - 4);
      fCtx.quadraticCurveTo(cx + 22, mouthY - 10, cx + 32, mouthY - 3);
      fCtx.stroke();
    } else if (expr === "yawn") {
      const yR = 16 + Math.sin(phase * 2.5) * 6;
      fCtx.lineWidth = 7.5;
      fCtx.beginPath();
      fCtx.ellipse(cx, mouthY - 3, yR * 0.78, yR, 0, 0, Math.PI * 2);
      fCtx.stroke();
    } else {
      // Calm friendly resting micro-smile
      fCtx.lineWidth = 7.5;
      fCtx.beginPath();
      fCtx.arc(cx, mouthY - 36, 46, Math.PI * 0.28, Math.PI * 0.72);
      fCtx.stroke();
    }

    fCtx.restore();
    faceTex.needsUpdate = true;
  }

  // 6. Eyes + Micro-HUD Ring Accents inside Obsidian Visor
  const eyesRoot = new THREE.Group();
  eyesRoot.position.set(0, 0.022, 0.299);
  headGroup.add(eyesRoot);

  function createEye(xPos) {
    const eyeWrap = new THREE.Group();
    eyeWrap.position.set(xPos, 0, 0);

    const halo = new THREE.Sprite(
      new THREE.SpriteMaterial({ map: glowTex, transparent: true, opacity: 0.42, depthWrite: false, blending: THREE.AdditiveBlending })
    );
    halo.scale.set(0.32, 0.36, 1);
    halo.position.z = -0.002;
    eyeWrap.add(halo);

    const eyeGeo = new THREE.SphereGeometry(0.072, 24, 24);
    eyeGeo.scale(0.84, 1.32, 0.22);
    const eyeMesh = new THREE.Mesh(eyeGeo, cyanEmissiveMat.clone());
    eyeWrap.add(eyeMesh);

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

  // ── Interaction, Cursor Tracking, Autonomous Moods & Expressions ─
  let botState = "waking"; // sleeping | waking | idle | listening | thinking | speaking | error
  let wakeProgress = 0;
  let wakeStart = performance.now();
  let tPhase = 0;
  let blinkTimer = 0;

  let gestureName = ""; // "" | "greet" | "nod" | "shake" | "scan" | "shock" | "happy" | "curious"
  let gestureStart = 0;
  let gestureDur = 0;

  let isTypingLook = false;
  let typingEndTs = 0;

  // Autonomous idle micro-intelligence
  let ambientYaw = 0, ambientPitch = 0, ambientRoll = 0, nextGlanceTs = performance.now() + 2400;
  let ambientMood = "", ambientMoodUntil = 0, nextMoodTs = performance.now() + 4200;

  let cursorX = 0, cursorY = 0, lastCursorTs = 0;
  let dragYaw = 0, dragPitch = 0, isDragging = false, pointerMoved = 0, lastPX = 0, lastPY = 0;
  let tapCount = 0, tapResetTimer = null, singleTapTimer = null;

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
      if (botState === "sleeping") {
        onTap();
        return;
      }
      tapCount += 1;
      clearTimeout(tapResetTimer);
      clearTimeout(singleTapTimer);

      if (tapCount >= 3) {
        tapCount = 0;
        playGesture("shock", 1350);
        if (onTripleTap) onTripleTap();
        return;
      }
      if (tapCount === 2) {
        tapResetTimer = setTimeout(() => {
          tapCount = 0;
          playGesture("greet", 1350);
          if (onDoubleTap) onDoubleTap();
        }, 220);
        return;
      }
      tapResetTimer = setTimeout(() => { tapCount = 0; }, 380);
      singleTapTimer = setTimeout(() => {
        if (tapCount <= 1) {
          playGesture("happy", 1000);
          onTap();
        }
      }, 240);
    }
  });

  function playGesture(name, durationMs = 1100) {
    gestureName = name;
    gestureStart = performance.now();
    gestureDur = name === "greet" ? 1350
      : name === "shock" ? 1350
      : name === "happy" ? 1150
      : name === "nod" ? 750
      : name === "shake" ? 780
      : durationMs;
  }

  function setTyping(active = true) {
    isTypingLook = Boolean(active);
    if (active) typingEndTs = performance.now() + 1800;
  }

  function setState(nextState) {
    if (!nextState) return;
    if (nextState === "waking") {
      botState = "waking";
      wakeStart = performance.now();
      wakeProgress = 0;
      return;
    }
    if (nextState === "error" && botState !== "error") {
      playGesture("shock", 1200);
    }
    botState = nextState;
  }

  let frameCounter = 0;
  let rafId = 0;
  let prevNow = performance.now();
  function animate(now = performance.now()) {
    rafId = requestAnimationFrame(animate);
    if (document.hidden) { prevNow = now; return; }
    frameCounter += 1;
    const dt = Math.min(0.05, Math.max(0.008, (now - prevNow) / 1000));
    prevNow = now;
    const lerp = (speed) => 1 - Math.exp(-speed * dt);

    const isSleep = botState === "sleeping";
    const isWake = botState === "waking";
    const isListen = botState === "listening";
    const isThink = botState === "thinking";
    const isSpeak = botState === "speaking";
    const isErr = botState === "error";

    if (isTypingLook && now > typingEndTs) isTypingLook = false;

    tPhase += (isSleep ? 0.9 : isListen || isSpeak ? 4.8 : 2.1) * dt;

    if (isWake) {
      wakeProgress = Math.max(0, Math.min(1, (now - wakeStart) / 1450));
      if (wakeProgress >= 1) {
        botState = "idle";
        playGesture("happy", 1050);
        onWakeDone();
      }
    }

    let gProg = 0;
    if (gestureName) {
      gProg = Math.max(0, (now - gestureStart) / Math.max(1, gestureDur));
      if (gProg >= 1) {
        gestureName = "";
        gProg = 0;
      }
    }

    // Autonomous micro-glances and moods while awake & idle
    if (!isSleep && !isWake && !gestureName && !isTypingLook && botState === "idle") {
      if (now > nextGlanceTs) {
        nextGlanceTs = now + 2200 + Math.random() * 2800;
        if (Math.random() < 0.76) {
          ambientYaw = (Math.random() - 0.5) * 0.36;
          ambientPitch = (Math.random() - 0.5) * 0.14;
          ambientRoll = (Math.random() - 0.5) * 0.12;
        } else {
          ambientYaw = 0; ambientPitch = 0; ambientRoll = 0;
        }
      }
      if (now > nextMoodTs) {
        nextMoodTs = now + 4800 + Math.random() * 4200;
        const pick = Math.random();
        if (pick < 0.45) {
          ambientMood = "smile";
          ambientMoodUntil = now + 2000;
        } else if (pick < 0.75) {
          ambientMood = "curious";
          ambientMoodUntil = now + 1700;
          ambientRoll = (Math.random() > 0.5 ? 1 : -1) * 0.15;
        } else {
          ambientMood = "";
        }
      }
      if (ambientMood && now > ambientMoodUntil) ambientMood = "";
    } else if (botState !== "idle") {
      ambientMood = "";
    }

    if (!isDragging) {
      dragYaw *= 0.92;
      dragPitch *= 0.92;
    }
    root.rotation.y += (dragYaw - root.rotation.y) * 0.14;
    root.rotation.x += (dragPitch - root.rotation.x) * 0.14;

    let targetTorsoPitch = 0;
    let targetHeadPitch = 0;
    let targetHeadYaw = 0;
    let targetHeadRoll = 0;
    let floatY = 0;
    let ledPower = 1.65;
    let eyeScaleX = 1;
    let eyeScaleY = 1;
    let eyeColorHex = 0x00e5ff;
    let earPower = 0.85;
    let visorExpr = "idle";

    if (isSleep) {
      targetTorsoPitch = 0.22;
      targetHeadPitch = 0.45;
      targetHeadRoll = Math.sin(tPhase * 0.5) * 0.03;
      floatY = Math.sin(tPhase) * 0.015;
      ledPower = 0.10 + (Math.sin(tPhase) * 0.5 + 0.5) * 0.10;
      earPower = 0.08;
      eyeScaleY = 0.07;
      visorExpr = "sleep";
    } else if (isWake) {
      const k = Math.min(1, wakeProgress * 1.35);
      const ease = 1 - Math.pow(1 - k, 3);
      targetTorsoPitch = (1 - ease) * 0.22;
      targetHeadPitch = (1 - ease) * 0.45 - Math.sin(ease * Math.PI) * 0.10;
      targetHeadYaw = wakeProgress > 0.40 ? Math.sin(((wakeProgress - 0.40) / 0.60) * Math.PI * 2) * 0.30 : 0;
      ledPower = 0.20 + ease * 1.55;
      earPower = 0.25 + ease * 0.8;
      eyeScaleY = wakeProgress < 0.20 ? 0.07 : Math.min(1.16, (wakeProgress - 0.20) * 3.0);
      floatY = Math.sin(ease * Math.PI) * 0.038;
      visorExpr = wakeProgress < 0.55 ? "yawn" : "smile";
    } else {
      floatY = Math.sin(tPhase) * (isSpeak ? 0.026 : 0.018);
      const cursorActive = now - lastCursorTs < 3000;
      if (isThink) {
        targetHeadYaw = 0.24;
        targetHeadPitch = -0.15;
        targetHeadRoll = -0.10;
        ledPower = 1.35 + Math.sin(tPhase * 2) * 0.35;
        earPower = 1.05;
        visorExpr = "think";
      } else if (isListen) {
        // Hearing posture: lean slightly forward and tilt ear toward the user!
        targetTorsoPitch = -0.04;
        targetHeadPitch = -0.05;
        targetHeadYaw = cursorActive ? cursorX * 0.16 : -0.10;
        targetHeadRoll = 0.20;
        ledPower = 2.05 + Math.sin(tPhase * 3.5) * 0.45;
        earPower = 1.9 + Math.abs(Math.sin(tPhase * 4.2)) * 1.2;
        eyeScaleY = 1.14;
        visorExpr = "listen";
      } else if (isSpeak) {
        targetHeadPitch = Math.sin(tPhase * 2.2) * 0.065;
        targetHeadYaw = cursorActive ? cursorX * 0.22 : Math.sin(tPhase * 0.7) * 0.10;
        targetHeadRoll = Math.cos(tPhase * 1.3) * 0.055;
        ledPower = 1.85 + Math.abs(Math.sin(tPhase * 4)) * 0.55;
        earPower = 1.25;
        visorExpr = "speak";
      } else if (isErr) {
        eyeColorHex = 0xef4444;
        ledPower = 1.85;
        earPower = 1.5;
        visorExpr = "shock";
      } else if (isTypingLook) {
        // Curious lean down toward input box while user types!
        targetTorsoPitch = 0.07;
        targetHeadPitch = 0.21;
        targetHeadYaw = Math.sin(tPhase * 1.2) * 0.08 - 0.05;
        targetHeadRoll = 0.07;
        eyeScaleY = 1.06;
        visorExpr = "curious";
      } else {
        targetHeadYaw = cursorActive ? cursorX * 0.34 : ambientYaw;
        targetHeadPitch = cursorActive ? cursorY * 0.20 : ambientPitch;
        targetHeadRoll = cursorActive ? -cursorX * 0.07 : ambientRoll;
        visorExpr = ambientMood || "idle";
      }
    }

    // Interactive gesture layering (Smile / Greet / Nod / Shock / Shake / Scan)
    let shockJump = 0;
    if (gestureName === "greet") {
      targetHeadRoll += Math.sin(gProg * Math.PI) * 0.18;
      targetHeadPitch -= Math.sin(gProg * Math.PI) * 0.09;
      eyeScaleY = 0.44;
      ledPower = 2.15;
      visorExpr = "smile";
    } else if (gestureName === "happy") {
      const bounce = Math.abs(Math.sin(gProg * Math.PI * 2));
      floatY += bounce * 0.032;
      targetHeadRoll += Math.sin(gProg * Math.PI * 2) * 0.09;
      eyeScaleY = 0.52;
      ledPower = 2.1;
      visorExpr = "smile";
    } else if (gestureName === "nod") {
      targetHeadPitch += Math.sin(gProg * Math.PI * 2) * 0.20;
      ledPower = 2.0;
      visorExpr = "smile";
    } else if (gestureName === "shock") {
      const env = Math.sin(Math.min(1, gProg * 1.2) * Math.PI);
      const decay = 1 - gProg;
      shockJump = env * 0.045;
      targetTorsoPitch -= env * 0.10;
      targetHeadPitch -= env * 0.08;
      targetHeadYaw += Math.sin(gProg * Math.PI * 4) * 0.09 * decay;
      eyeScaleX = 1 + env * 0.26;
      eyeScaleY = 1 + env * 0.40;
      eyeColorHex = gProg < 0.30 ? 0xf59e0b : 0x38bdf8;
      ledPower = 2.45;
      earPower = 2.2;
      visorExpr = "shock";
    } else if (gestureName === "shake") {
      targetHeadYaw += Math.sin(gProg * Math.PI * 3) * 0.26;
      eyeColorHex = isSleep ? 0x38bdf8 : 0xf59e0b;
      ledPower = isSleep ? 0.65 : 1.75;
      visorExpr = isSleep ? "sleep" : "shock";
    } else if (gestureName === "scan") {
      targetHeadYaw += Math.sin(gProg * Math.PI * 2) * 0.42;
      eyeScaleY = 1.22;
      ledPower = 2.2;
      visorExpr = "think";
    }

    torsoPivot.rotation.x += (targetTorsoPitch - torsoPivot.rotation.x) * lerp(8.5);
    torsoBody.position.y = 0.36 + floatY + shockJump;

    headPivot.rotation.y += (targetHeadYaw - headPivot.rotation.y) * lerp(8.0);
    headPivot.rotation.x += (targetHeadPitch - headPivot.rotation.x) * lerp(8.0);
    headPivot.rotation.z += (targetHeadRoll - headPivot.rotation.z) * lerp(7.5);

    // Gentle blinking (time-based for 60/120Hz parity)
    blinkTimer = (blinkTimer + dt) % 3.6;
    if (!isSleep && !isWake && gestureName !== "shock" && gestureName !== "greet" && gestureName !== "happy"
      && ((blinkTimer > 3.24 && blinkTimer < 3.31) || blinkTimer > 3.49)) {
      eyeScaleY = 0.08;
    }

    // Update chest/base/ear emissives
    baseLedRing.material.emissiveIntensity = ledPower * 0.85;
    chestRing.material.emissiveIntensity = ledPower;
    chestCore.material.emissiveIntensity = ledPower * 1.1;
    cyanGlowLight.intensity = isSleep ? 0.12 : 0.75 + (ledPower - 1.0) * 0.25;
    for (const eLed of earLedMeshes) {
      eLed.material.emissive.setHex(eyeColorHex);
      eLed.material.emissiveIntensity = earPower;
    }

    // Draw visor face expression on frame 1 immediately, then every 2nd frame for smooth animation
    if (frameCounter <= 2 || frameCounter % 2 === 0 || gestureName === "shock") {
      const hexStr = "#" + eyeColorHex.toString(16).padStart(6, "0");
      drawVisorExpression(visorExpr, tPhase, hexStr, isSleep ? 0.45 : 0.96);
    }

    const hudSpin = (isThink || gestureName === "scan" || gestureName === "shock" ? 3.2 : isListen ? 1.7 : 0.36) * dt;
    const cursorShiftX = (!isSleep && !isWake && !isThink) ? (isTypingLook ? -0.01 : cursorX * 0.025) : (isThink ? 0.022 : 0);
    const cursorShiftY = (!isSleep && !isWake && !isThink) ? (isTypingLook ? -0.024 : -cursorY * 0.018) : (isThink ? 0.018 : 0);

    for (const [idx, eye] of [leftEye, rightEye].entries()) {
      eye.eyeMesh.material.emissive.setHex(eyeColorHex);
      eye.eyeMesh.material.emissiveIntensity = ledPower;
      eye.eyeMesh.scale.x += (eyeScaleX - eye.eyeMesh.scale.x) * lerp(15);
      eye.eyeMesh.scale.y += (eyeScaleY - eye.eyeMesh.scale.y) * lerp(15);
      eye.halo.material.opacity = isSleep ? 0.04 : 0.38;
      eye.hudGroup.rotation.z += hudSpin * (idx === 0 ? 1 : -1);
      eye.eyeWrap.position.x += ((idx === 0 ? -0.185 : 0.185) + cursorShiftX - eye.eyeWrap.position.x) * lerp(10);
      eye.eyeWrap.position.y += (cursorShiftY - eye.eyeWrap.position.y) * lerp(10);
    }

    // Articulated arm pose + finger actions across emotions
    const armLift = isSleep ? -0.28 : isSpeak ? Math.sin(tPhase * 2) * 0.09 + 0.08 : isWake ? 0.12 : 0;
    const armWave = Math.sin(tPhase * 0.9) * 0.045;
    let lShoulderX = -0.12 - armLift - armWave;
    let rShoulderX = -0.12 - armLift + armWave;
    let lShoulderZ = -0.14 - (isSleep ? -0.08 : 0.05);
    let rShoulderZ = 0.14 + (isSleep ? -0.08 : 0.05);
    let lElbowX = isSleep ? 0.25 : -0.15 + Math.sin(tPhase) * 0.045;
    let rElbowX = isSleep ? 0.25 : -0.15 + Math.cos(tPhase) * 0.045;
    let rHandZ = -0.18;

    if (isListen) {
      // One hand lifts attentively near chest/ear posture
      rShoulderX = -0.45;
      rShoulderZ = 0.28;
      rElbowX = -0.52;
    } else if (isThink) {
      // Thoughtful hand raised near chin
      rShoulderX = -0.56;
      rShoulderZ = 0.08;
      rElbowX = -0.78;
    }

    if (gestureName === "greet") {
      const waveEnv = Math.sin(gProg * Math.PI);
      rShoulderX = -0.95 * waveEnv - 0.12;
      rShoulderZ = 0.42 * waveEnv + 0.18;
      rElbowX = -0.65 * waveEnv;
      rHandZ = Math.sin(gProg * Math.PI * 5) * 0.35 * waveEnv;
    } else if (gestureName === "happy") {
      const hop = Math.abs(Math.sin(gProg * Math.PI * 2));
      lShoulderX = -0.42 * hop - 0.12;
      rShoulderX = -0.42 * hop - 0.12;
      lShoulderZ = -0.28 * hop - 0.14;
      rShoulderZ = 0.28 * hop + 0.14;
    } else if (gestureName === "shock") {
      const sEnv = Math.sin(Math.min(1, gProg * 1.25) * Math.PI);
      lShoulderX = -0.72 * sEnv - 0.12;
      rShoulderX = -0.72 * sEnv - 0.12;
      lShoulderZ = -0.58 * sEnv - 0.14;
      rShoulderZ = 0.58 * sEnv + 0.14;
      lElbowX = -0.45 * sEnv;
      rElbowX = -0.45 * sEnv;
    }

    leftArm.shoulder.rotation.x += (lShoulderX - leftArm.shoulder.rotation.x) * lerp(9.0);
    rightArm.shoulder.rotation.x += (rShoulderX - rightArm.shoulder.rotation.x) * lerp(9.0);
    leftArm.shoulder.rotation.z += (lShoulderZ - leftArm.shoulder.rotation.z) * lerp(9.0);
    rightArm.shoulder.rotation.z += (rShoulderZ - rightArm.shoulder.rotation.z) * lerp(9.0);
    leftArm.elbow.rotation.x += (lElbowX - leftArm.elbow.rotation.x) * lerp(9.0);
    rightArm.elbow.rotation.x += (rElbowX - rightArm.elbow.rotation.x) * lerp(9.0);
    rightArm.hand.rotation.z += (rHandZ - rightArm.hand.rotation.z) * lerp(11.0);

    // 3-finger expressive curl (splay wide during shock!)
    for (const [armIdx, arm] of [leftArm, rightArm].entries()) {
      (arm.fingers || []).forEach((fg, fIdx) => {
        const curl = isSleep ? 0.28
          : gestureName === "shock" ? -0.32
          : (gestureName === "greet" && armIdx === 1) ? -0.15
          : Math.sin(tPhase * 1.4 + fIdx * 0.7 + armIdx) * 0.08;
        fg.rotation.x = (fg.userData.baseRotX || 0) + curl;
      });
    }

    renderer.render(scene, camera);
  }
  animate(performance.now());

  return {
    setState,
    playGesture,
    setTyping,
    resize,
    destroy() {
      cancelAnimationFrame(rafId);
      window.removeEventListener("resize", resize);
      renderer.dispose();
    },
  };
}
