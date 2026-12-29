import * as THREE from "./three.module.min.js";

/**
 * Neo-minimalist Expressive & Autonomous 3D PBR Robot Character for Nova
 * - Larger studio scale with dynamic frustum-aware roaming, edge hiding & peekaboo
 * - Expressive visor face & 3D reactions: smile, laugh, wink, love, cool shades,
 *   hearing/listening waves, talking mouth, shock, sneeze, yawn, dance, spin, bow, dizzy, sleep zzz
 * - Multi-jointed articulated robotic arms + 3-fingered hands + autonomous idle intelligence
 */
export function mountNovaBot3D(containerEl, opts = {}) {
  if (!containerEl) return null;
  const onTap = typeof opts.onTap === "function" ? opts.onTap : () => {};
  const onDoubleTap = typeof opts.onDoubleTap === "function" ? opts.onDoubleTap : null;
  const onTripleTap = typeof opts.onTripleTap === "function" ? opts.onTripleTap : null;
  const onWakeDone = typeof opts.onWakeDone === "function" ? opts.onWakeDone : () => {};
  const onBehavior = typeof opts.onBehavior === "function" ? opts.onBehavior : null;

  const renderer = new THREE.WebGLRenderer({
    antialias: true,
    alpha: true,
    powerPreference: "high-performance",
  });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.2;
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.domElement.style.width = "100%";
  renderer.domElement.style.height = "100%";
  renderer.domElement.style.display = "block";
  renderer.domElement.style.touchAction = "none";
  containerEl.innerHTML = "";
  containerEl.appendChild(renderer.domElement);

  const scene = new THREE.Scene();

  // Studio environment reflections
  const pmrem = new THREE.PMREMGenerator(renderer);
  const envScene = new THREE.Scene();
  envScene.background = new THREE.Color(0x06080c);
  const softPanels = [
    { pos: [0, 11, 1.5], rot: [Math.PI / 2.6, 0, 0], size: [8, 3], col: 0xffffff, intensity: 2.5 },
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

  const FOV = 32;
  const camera = new THREE.PerspectiveCamera(FOV, 1, 0.1, 40);
  const BASE_CAM_Z = 3.55;
  camera.position.set(0, 0.85, BASE_CAM_Z);
  camera.lookAt(0, 0.81, 0);

  function getHalfFrustumW() {
    const visH = 2 * BASE_CAM_Z * Math.tan((FOV * Math.PI) / 360);
    return (visH * Math.max(0.8, camera.aspect)) / 2;
  }

  function resize() {
    const w = Math.max(120, containerEl.clientWidth || 280);
    const h = Math.max(100, containerEl.clientHeight || 180);
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
  }
  resize();
  window.addEventListener("resize", resize);
  let ro = null;
  if (typeof ResizeObserver !== "undefined") {
    ro = new ResizeObserver(resize);
    ro.observe(containerEl);
  }

  // Studio Lighting
  const hemi = new THREE.HemisphereLight(0xcbd5e1, 0x090b10, 0.58);
  scene.add(hemi);

  const keyLight = new THREE.DirectionalLight(0xf8fafc, 1.9);
  keyLight.position.set(-2.4, 3.8, 3.2);
  scene.add(keyLight);

  const rimCyan = new THREE.DirectionalLight(0x38bdf8, 2.5);
  rimCyan.position.set(2.8, 2.2, -2.5);
  scene.add(rimCyan);

  const rimCool = new THREE.DirectionalLight(0xe2e8f0, 1.4);
  rimCool.position.set(-2.8, 1.6, -2.2);
  scene.add(rimCool);

  const cyanGlowLight = new THREE.PointLight(0x00e5ff, 0.95, 3.8);
  cyanGlowLight.position.set(0, 0.6, 0.95);
  scene.add(cyanGlowLight);

  // PBR Materials
  const titaniumMat = new THREE.MeshStandardMaterial({ color: 0x20242c, metalness: 0.8, roughness: 0.35 });
  const jointMat = new THREE.MeshStandardMaterial({ color: 0x454c59, metalness: 0.88, roughness: 0.24 });
  const pedestalMat = new THREE.MeshStandardMaterial({ color: 0x111318, metalness: 0.68, roughness: 0.42 });
  const obsidianGlassMat = new THREE.MeshPhysicalMaterial({
    color: 0x030508, metalness: 0.08, roughness: 0.05, clearcoat: 1.0, clearcoatRoughness: 0.04, reflectivity: 0.95,
  });
  const cyanEmissiveMat = new THREE.MeshStandardMaterial({
    color: 0x38bdf8, emissive: new THREE.Color(0x00e5ff), emissiveIntensity: 1.65, roughness: 0.15, metalness: 0.1, toneMapped: false,
  });
  const hudRingMat = new THREE.MeshBasicMaterial({
    color: 0x38bdf8, transparent: true, opacity: 0.72, side: THREE.DoubleSide,
  });

  function createGlowTexture(hex = "#00E5FF") {
    const c = document.createElement("canvas");
    c.width = 64; c.height = 64;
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
    const x = -iw / 2, y = -ih / 2;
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
      depth, bevelEnabled: true, bevelThickness: bevel, bevelSize: bevel, bevelSegments: 4, curveSegments: 12,
    });
    geo.translate(0, 0, -depth / 2);
    geo.computeVertexNormals();
    return geo;
  }

  // ── Assemble Hierarchical Robot Rig ──────────────────────
  const root = new THREE.Group();
  root.scale.setScalar(1.06); // slightly larger, crisp studio hero scale
  scene.add(root);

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

  function createArm(side) {
    const shoulder = new THREE.Group();
    shoulder.position.set(side * 0.40, 0.14, 0.01);
    shoulder.add(new THREE.Mesh(new THREE.SphereGeometry(0.082, 24, 24), jointMat));

    const elbowVec = new THREE.Vector3(side * 0.085, -0.24, 0.04);
    const upperLen = elbowVec.length();
    const upperPivot = new THREE.Group();
    upperPivot.quaternion.setFromUnitVectors(new THREE.Vector3(0, -1, 0), elbowVec.clone().normalize());
    const upperArm = new THREE.Mesh(new THREE.CylinderGeometry(0.044, 0.038, upperLen, 22), titaniumMat);
    upperArm.position.y = -upperLen * 0.5;
    upperPivot.add(upperArm);
    const upperBand = new THREE.Mesh(new THREE.TorusGeometry(0.043, 0.006, 10, 24), jointMat);
    upperBand.rotation.x = Math.PI / 2;
    upperBand.position.y = -upperLen * 0.5;
    upperPivot.add(upperBand);
    shoulder.add(upperPivot);

    const elbow = new THREE.Group();
    elbow.position.copy(elbowVec);
    shoulder.add(elbow);
    elbow.add(new THREE.Mesh(new THREE.SphereGeometry(0.060, 24, 24), jointMat));

    // Align forearm dead-center from elbow(0,0,0) into wristPos so zero stump pokes out
    const wristPos = new THREE.Vector3(side * 0.075, -0.045, 0.215);
    const forearmLen = wristPos.length();
    const forearmDir = wristPos.clone().normalize();
    const forearmGroup = new THREE.Group();
    forearmGroup.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), forearmDir);

    const forearm = new THREE.Mesh(new THREE.CylinderGeometry(0.040, 0.034, forearmLen - 0.04, 24), titaniumMat);
    forearm.position.y = forearmLen * 0.46;
    forearmGroup.add(forearm);

    const wristCuff = new THREE.Mesh(new THREE.CylinderGeometry(0.044, 0.042, 0.036, 24), pedestalMat);
    wristCuff.position.y = forearmLen - 0.042;
    forearmGroup.add(wristCuff);

    const wristLed = new THREE.Mesh(new THREE.TorusGeometry(0.043, 0.0055, 10, 28), cyanEmissiveMat.clone());
    wristLed.rotation.x = Math.PI / 2;
    wristLed.position.y = forearmLen - 0.025;
    forearmGroup.add(wristLed);
    elbow.add(forearmGroup);

    // Multi-piece Detailed Robotic Hand seated cleanly on the wrist ball joint
    const hand = new THREE.Group();
    hand.position.copy(wristPos);
    hand.rotation.set(0.18, side * -0.26, side * 0.22);
    elbow.add(hand);

    const wristBall = new THREE.Mesh(new THREE.SphereGeometry(0.036, 20, 20), jointMat);
    hand.add(wristBall);

    const palm = new THREE.Mesh(createRoundedBox(0.098, 0.076, 0.038, 0.022, 0.009), titaniumMat);
    palm.position.set(0, 0.005, 0.056);
    hand.add(palm);

    // Dorsal armor plate + inner palm pad + glowing cyan palm accent dot
    const dorsalPlate = new THREE.Mesh(createRoundedBox(0.074, 0.052, 0.012, 0.012, 0.004), jointMat);
    dorsalPlate.position.set(side * 0.006, 0.006, 0.074);
    hand.add(dorsalPlate);

    const palmPad = new THREE.Mesh(createRoundedBox(0.068, 0.048, 0.012, 0.012, 0.004), pedestalMat);
    palmPad.position.set(-side * 0.006, 0.004, 0.036);
    hand.add(palmPad);

    const palmCore = new THREE.Mesh(new THREE.RingGeometry(0.010, 0.015, 20), cyanEmissiveMat.clone());
    palmCore.position.set(-side * 0.006, 0.004, 0.029);
    palmCore.rotation.y = Math.PI;
    hand.add(palmCore);

    // 4 Articulated 2-Segment Fingers (Opposable Thumb + Index + Middle + Ring)
    const fingerSpecs = [
      { pos: [-side * 0.048, -0.006, 0.044], rot: [0.24, -side * 0.55, -side * 0.48], len1: 0.034, len2: 0.028, r: 0.0105, thumb: true },
      { pos: [-side * 0.025, 0.032, 0.064],  rot: [-0.95, -side * 0.10, -side * 0.12], len1: 0.038, len2: 0.030, r: 0.0095 },
      { pos: [0,             0.036, 0.068],  rot: [-0.98, 0,             0],             len1: 0.042, len2: 0.032, r: 0.010 },
      { pos: [side * 0.025,  0.031, 0.063],  rot: [-0.92, side * 0.12,   side * 0.12],  len1: 0.035, len2: 0.027, r: 0.0092 },
    ];
    const fingerMeshes = [];
    for (const fs of fingerSpecs) {
      const fGroup = new THREE.Group();
      fGroup.position.set(...fs.pos);
      fGroup.rotation.set(...fs.rot);
      fGroup.userData.baseRotX = fs.rot[0];
      fGroup.userData.isThumb = !!fs.thumb;

      // Knuckle servo sphere
      fGroup.add(new THREE.Mesh(new THREE.SphereGeometry(fs.r * 1.25, 14, 14), jointMat));

      // Proximal phalanx along +Z
      const seg1 = new THREE.Mesh(new THREE.CylinderGeometry(fs.r * 0.92, fs.r, fs.len1, 14), titaniumMat);
      seg1.rotation.x = Math.PI / 2;
      seg1.position.z = fs.len1 * 0.5;
      fGroup.add(seg1);

      // Middle hinge joint + Distal phalanx group (curls inward naturally)
      const midPivot = new THREE.Group();
      midPivot.position.z = fs.len1;
      midPivot.rotation.x = fs.thumb ? 0.25 : 0.42;
      midPivot.userData.baseDistalX = midPivot.rotation.x;
      midPivot.add(new THREE.Mesh(new THREE.SphereGeometry(fs.r * 1.05, 12, 12), jointMat));

      const seg2 = new THREE.Mesh(new THREE.CylinderGeometry(fs.r * 0.72, fs.r * 0.90, fs.len2, 12), titaniumMat);
      seg2.rotation.x = Math.PI / 2;
      seg2.position.z = fs.len2 * 0.5;
      midPivot.add(seg2);

      const tip = new THREE.Mesh(new THREE.SphereGeometry(fs.r * 0.85, 12, 12), pedestalMat);
      tip.position.z = fs.len2;
      midPivot.add(tip);

      fGroup.add(midPivot);
      fGroup.userData.midPivot = midPivot;
      hand.add(fGroup);
      fingerMeshes.push(fGroup);
    }

    return { shoulder, elbow, hand, fingers: fingerMeshes, wristLed };
  }

  const leftArm = createArm(-1);
  const rightArm = createArm(1);
  torsoBody.add(leftArm.shoulder);
  torsoBody.add(rightArm.shoulder);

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

  headGroup.add(new THREE.Mesh(createRoundedBox(1.06, 0.72, 0.56, 0.16, 0.042), titaniumMat));

  const screenBezel = new THREE.Mesh(createRoundedBox(0.88, 0.54, 0.04, 0.11, 0.01), pedestalMat);
  screenBezel.position.z = 0.268;
  headGroup.add(screenBezel);

  const glassScreen = new THREE.Mesh(createRoundedBox(0.82, 0.48, 0.025, 0.09, 0.006), obsidianGlassMat);
  glassScreen.position.z = 0.278;
  headGroup.add(glassScreen);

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

  // Expressive Visor Facial Decal Canvas (bold luminous strokes visible even on mobile)
  const faceCanvas = document.createElement("canvas");
  faceCanvas.width = 512;
  faceCanvas.height = 256;
  const fCtx = faceCanvas.getContext("2d");
  const faceTex = new THREE.CanvasTexture(faceCanvas);
  faceTex.colorSpace = THREE.SRGBColorSpace;
  const facePlane = new THREE.Mesh(
    new THREE.PlaneGeometry(0.78, 0.45),
    new THREE.MeshBasicMaterial({
      map: faceTex,
      transparent: true,
      depthWrite: false,
      toneMapped: false,
      blending: THREE.NormalBlending,
    })
  );
  facePlane.renderOrder = 3;
  facePlane.position.set(0, -0.004, 0.301);
  headGroup.add(facePlane);

  function drawVisorExpression(expr, phase, colorHex, glowAlpha = 1.0) {
    const W = 512, H = 256;
    fCtx.clearRect(0, 0, W, H);
    if (glowAlpha <= 0.02) { faceTex.needsUpdate = true; return; }

    const col = colorHex || "#00E5FF";
    const coreCol = expr === "love" ? "#FFD6EC" : expr === "shock" ? "#FFF7CC" : "#E8FFFF";
    const cx = W / 2;
    const mouthY = 190;
    const lEyeX = 134, rEyeX = 378, eyeCenterY = 98, browY = 30;

    fCtx.save();
    fCtx.globalAlpha = Math.max(0, Math.min(1, glowAlpha));
    fCtx.lineCap = "round";
    fCtx.lineJoin = "round";

    const strokeGlow = (w, drawPath) => {
      // Layered alpha strokes instead of shadowBlur so mobile Skia/WebGL never renders solid bounding boxes
      fCtx.shadowBlur = 0;
      fCtx.strokeStyle = col;
      fCtx.globalAlpha = Math.max(0, Math.min(1, glowAlpha * 0.22));
      fCtx.lineWidth = w * 1.9;
      fCtx.beginPath(); drawPath(); fCtx.stroke();

      fCtx.globalAlpha = Math.max(0, Math.min(1, glowAlpha * 0.62));
      fCtx.lineWidth = w * 1.15;
      fCtx.beginPath(); drawPath(); fCtx.stroke();

      fCtx.strokeStyle = coreCol;
      fCtx.globalAlpha = Math.max(0, Math.min(1, glowAlpha));
      fCtx.lineWidth = Math.max(4, w * 0.48);
      fCtx.beginPath(); drawPath(); fCtx.stroke();
    };

    const fillGlow = (drawPath, withCore = true) => {
      fCtx.shadowBlur = 0;
      fCtx.fillStyle = col;
      fCtx.globalAlpha = Math.max(0, Math.min(1, glowAlpha * 0.26));
      fCtx.beginPath(); drawPath(); fCtx.fill();

      fCtx.globalAlpha = Math.max(0, Math.min(1, glowAlpha * 0.92));
      fCtx.beginPath(); drawPath(); fCtx.fill();
      if (withCore) {
        fCtx.globalAlpha = Math.max(0, Math.min(1, glowAlpha * 0.45));
        fCtx.fillStyle = coreCol;
        fCtx.beginPath(); drawPath(); fCtx.fill();
      }
      fCtx.globalAlpha = Math.max(0, Math.min(1, glowAlpha));
    };

    const drawSmileBrows = (lift = 14) => {
      strokeGlow(14, () => {
        fCtx.moveTo(lEyeX - 32, browY + lift);
        fCtx.quadraticCurveTo(lEyeX, browY + lift - 18, lEyeX + 32, browY + lift);
      });
      strokeGlow(14, () => {
        fCtx.moveTo(rEyeX - 32, browY + lift);
        fCtx.quadraticCurveTo(rEyeX, browY + lift - 18, rEyeX + 32, browY + lift);
      });
    };

    const drawCheeks = (alphaMul = 0.68) => {
      fCtx.save();
      fCtx.shadowBlur = 0;
      fCtx.fillStyle = col;
      fCtx.globalAlpha = Math.max(0, Math.min(1, glowAlpha * alphaMul * 0.35));
      fCtx.beginPath();
      fCtx.ellipse(86, 156, 32, 13, 0, 0, Math.PI * 2);
      fCtx.ellipse(426, 156, 32, 13, 0, 0, Math.PI * 2);
      fCtx.fill();
      fCtx.globalAlpha = Math.max(0, Math.min(1, glowAlpha * alphaMul));
      fCtx.beginPath();
      fCtx.ellipse(86, 156, 22, 8, 0, 0, Math.PI * 2);
      fCtx.ellipse(426, 156, 22, 8, 0, 0, Math.PI * 2);
      fCtx.fill();
      fCtx.restore();
    };

    if (expr === "sleep") {
      // Peaceful closed crescent eyes + tiny breathing line mouth + floating Zz
      strokeGlow(15, () => {
        fCtx.arc(lEyeX, eyeCenterY + 6, 36, Math.PI * 0.14, Math.PI * 0.86);
      });
      strokeGlow(15, () => {
        fCtx.arc(rEyeX, eyeCenterY + 6, 36, Math.PI * 0.14, Math.PI * 0.86);
      });
      const bw = 24 + Math.sin(phase * 1.4) * 7;
      strokeGlow(12, () => {
        fCtx.moveTo(cx - bw, mouthY - 6);
        fCtx.lineTo(cx + bw, mouthY - 6);
      });

      fCtx.font = "800 34px monospace";
      const zFloat = ((phase * 0.55) % 1);
      fCtx.globalAlpha = Math.max(0.25, (1 - zFloat) * 0.9);
      fCtx.fillStyle = coreCol;
      fCtx.shadowBlur = 0;
      fCtx.fillText("Z", 434, 66 - zFloat * 24);
      fCtx.font = "800 24px monospace";
      fCtx.fillText("z", 460, 44 - ((zFloat + 0.4) % 1) * 18);
    } else if (expr === "shock") {
      drawSmileBrows(8);
      const oR = 30 + Math.sin(phase * 6) * 3;
      strokeGlow(18, () => {
        fCtx.ellipse(cx, mouthY - 6, oR * 0.92, oR, 0, 0, Math.PI * 2);
      });
    } else if (expr === "smile" || expr === "happy") {
      drawSmileBrows(12);
      strokeGlow(18, () => {
        fCtx.arc(cx, mouthY - 38, 56, Math.PI * 0.16, Math.PI * 0.84);
      });
      drawCheeks(0.7);
    } else if (expr === "laugh") {
      // Bold squeezed '^ ^' laughing eyes + wide bright open 'D' laughing mouth!
      strokeGlow(18, () => {
        fCtx.moveTo(lEyeX - 42, eyeCenterY + 14);
        fCtx.quadraticCurveTo(lEyeX, eyeCenterY - 26, lEyeX + 42, eyeCenterY + 14);
      });
      strokeGlow(18, () => {
        fCtx.moveTo(rEyeX - 42, eyeCenterY + 14);
        fCtx.quadraticCurveTo(rEyeX, eyeCenterY - 26, rEyeX + 42, eyeCenterY + 14);
      });
      const hop = Math.abs(Math.sin(phase * 8)) * 6;
      fillGlow(() => {
        fCtx.moveTo(cx - 54, mouthY - 28 + hop);
        fCtx.lineTo(cx + 54, mouthY - 28 + hop);
        fCtx.quadraticCurveTo(cx + 50, mouthY + 34 + hop, cx, mouthY + 34 + hop);
        fCtx.quadraticCurveTo(cx - 50, mouthY + 34 + hop, cx - 54, mouthY - 28 + hop);
      }, true);
      drawCheeks(0.85);
    } else if (expr === "wink") {
      // Left eye stays bright 3D oval with lifted brow; right eye becomes bold curved wink + playful grin!
      strokeGlow(14, () => {
        fCtx.arc(lEyeX, browY + 12, 32, Math.PI * 1.22, Math.PI * 1.78);
      });
      strokeGlow(18, () => {
        fCtx.arc(rEyeX, eyeCenterY + 18, 42, Math.PI * 1.15, Math.PI * 1.85);
      });
      strokeGlow(18, () => {
        fCtx.moveTo(cx - 46, mouthY - 10);
        fCtx.quadraticCurveTo(cx + 12, mouthY + 24, cx + 56, mouthY - 24);
      });
      drawCheeks(0.65);
    } else if (expr === "love") {
      // Large vibrant glowing heart eyes + big sweet smile + warm cheeks
      const drawHeart = (hx, hy, sc) => {
        fillGlow(() => {
          fCtx.save();
          fCtx.translate(hx, hy);
          fCtx.scale(sc, sc);
          fCtx.moveTo(0, -8);
          fCtx.bezierCurveTo(-18, -34, -52, -16, -42, 16);
          fCtx.bezierCurveTo(-34, 40, 0, 56, 0, 56);
          fCtx.bezierCurveTo(0, 56, 34, 40, 42, 16);
          fCtx.bezierCurveTo(52, -16, 18, -34, 0, -8);
          fCtx.restore();
        }, true);
      };
      const pulse = 1.0 + Math.sin(phase * 5) * 0.09;
      drawHeart(lEyeX, eyeCenterY - 12, pulse);
      drawHeart(rEyeX, eyeCenterY - 12, pulse);
      strokeGlow(17, () => {
        fCtx.arc(cx, mouthY - 34, 48, Math.PI * 0.16, Math.PI * 0.84);
      });
      drawCheeks(0.9);
    } else if (expr === "cool") {
      // Bold cyber shades blocking both eyes + confident smirk
      fillGlow(() => {
        fCtx.roundRect(lEyeX - 66, eyeCenterY - 34, 130, 68, 16);
        fCtx.roundRect(rEyeX - 64, eyeCenterY - 34, 130, 68, 16);
      }, false);
      strokeGlow(10, () => {
        fCtx.roundRect(lEyeX - 66, eyeCenterY - 34, 130, 68, 16);
        fCtx.roundRect(rEyeX - 64, eyeCenterY - 34, 130, 68, 16);
        fCtx.moveTo(lEyeX + 64, eyeCenterY - 6);
        fCtx.lineTo(rEyeX - 64, eyeCenterY - 6);
      });
      // Glare stripes across shades
      fCtx.strokeStyle = coreCol;
      fCtx.lineWidth = 8;
      fCtx.beginPath();
      fCtx.moveTo(lEyeX - 38, eyeCenterY - 22); fCtx.lineTo(lEyeX - 10, eyeCenterY + 20);
      fCtx.moveTo(rEyeX - 38, eyeCenterY - 22); fCtx.lineTo(rEyeX - 10, eyeCenterY + 20);
      fCtx.stroke();
      strokeGlow(16, () => {
        fCtx.moveTo(cx - 38, mouthY - 8);
        fCtx.quadraticCurveTo(cx + 14, mouthY + 20, cx + 52, mouthY - 16);
      });
    } else if (expr === "dance") {
      drawSmileBrows(10);
      for (let i = -2; i <= 2; i++) {
        const bh = 16 + Math.abs(Math.sin(phase * 6.5 + i * 0.95)) * 38;
        fillGlow(() => {
          fCtx.roundRect(cx + i * 26 - 9, mouthY - 4 - bh / 2, 18, bh, 7);
        }, true);
      }
      drawCheeks(0.7);
    } else if (expr === "speak") {
      const talkOpen = 10 + Math.abs(Math.sin(phase * 4.4)) * 28 + Math.abs(Math.cos(phase * 7.1)) * 8;
      const talkW = 46 + Math.sin(phase * 3.1) * 14;
      strokeGlow(15, () => {
        fCtx.roundRect(cx - talkW, mouthY - 6 - talkOpen * 0.55, talkW * 2, Math.max(14, talkOpen * 1.15), 18);
      });
      fillGlow(() => {
        fCtx.roundRect(cx - talkW * 0.65, mouthY - 8, talkW * 1.3, 6, 3);
      }, false);
    } else if (expr === "listen") {
      strokeGlow(13, () => {
        fCtx.moveTo(lEyeX - 32, browY + 12); fCtx.lineTo(lEyeX + 32, browY + 18);
      });
      strokeGlow(13, () => {
        fCtx.arc(rEyeX, browY + 18, 34, Math.PI * 1.22, Math.PI * 1.78);
      });
      const pulseR = 16 + Math.sin(phase * 3.5) * 4;
      strokeGlow(15, () => {
        fCtx.ellipse(cx, mouthY - 8, pulseR * 1.3, pulseR * 0.95, 0, 0, Math.PI * 2);
      });
      for (let i = 0; i < 2; i++) {
        fCtx.globalAlpha = glowAlpha * (0.4 + 0.6 * Math.abs(Math.sin(phase * 3.2 - i * 0.8)));
        strokeGlow(9, () => { fCtx.arc(34, 128, 22 + i * 20, -0.58, 0.58); });
        strokeGlow(9, () => { fCtx.arc(W - 34, 128, 22 + i * 20, Math.PI - 0.58, Math.PI + 0.58); });
      }
    } else if (expr === "think") {
      strokeGlow(13, () => {
        fCtx.moveTo(lEyeX - 30, browY + 14); fCtx.lineTo(lEyeX + 30, browY + 22);
        fCtx.moveTo(rEyeX - 30, browY + 22); fCtx.lineTo(rEyeX + 30, browY + 10);
      });
      for (let i = -1; i <= 1; i++) {
        const bounce = Math.sin(phase * 3.4 - i * 0.9) * 7;
        fillGlow(() => { fCtx.arc(cx + i * 34, mouthY - 6 + bounce, 10, 0, Math.PI * 2); }, true);
      }
    } else if (expr === "shy" || expr === "peek") {
      drawCheeks(0.95);
      strokeGlow(15, () => {
        fCtx.arc(cx - 19, mouthY - 12, 19, 0.1, Math.PI - 0.1);
        fCtx.arc(cx + 19, mouthY - 12, 19, 0.1, Math.PI - 0.1);
      });
    } else if (expr === "curious") {
      strokeGlow(15, () => {
        fCtx.moveTo(cx - 40, mouthY - 6);
        fCtx.quadraticCurveTo(cx - 8, mouthY + 14, cx + 14, mouthY - 6);
        fCtx.quadraticCurveTo(cx + 30, mouthY - 18, cx + 44, mouthY - 4);
      });
    } else if (expr === "dizzy") {
      for (const ex of [lEyeX, rEyeX]) {
        strokeGlow(11, () => {
          for (let a = 0; a < Math.PI * 5.2; a += 0.22) {
            const rad = a * 2.5;
            const px = ex + Math.cos(a + phase * 6) * rad;
            const py = eyeCenterY + Math.sin(a + phase * 6) * rad;
            if (a === 0) fCtx.moveTo(px, py); else fCtx.lineTo(px, py);
          }
        });
      }
      strokeGlow(14, () => {
        for (let x = -46; x <= 46; x += 5) {
          const yy = mouthY - 4 + Math.sin(x * 0.14 + phase * 6) * 10;
          if (x === -46) fCtx.moveTo(cx + x, yy); else fCtx.lineTo(cx + x, yy);
        }
      });
    } else if (expr === "yawn") {
      const yR = 22 + Math.sin(phase * 2.5) * 7;
      strokeGlow(16, () => {
        fCtx.ellipse(cx, mouthY - 6, yR * 0.82, yR, 0, 0, Math.PI * 2);
      });
    } else {
      // Vivid friendly resting smile so idle always looks alive and expressive!
      strokeGlow(15, () => {
        fCtx.arc(cx, mouthY - 38, 48, Math.PI * 0.20, Math.PI * 0.80);
      });
    }

    fCtx.restore();
    faceTex.needsUpdate = true;
  }

  // Eyes + Micro-HUD Ring Accents (positioned in upper visor band cleanly above mouth)
  const eyesRoot = new THREE.Group();
  eyesRoot.position.set(0, 0.048, 0.299);
  headGroup.add(eyesRoot);

  function createEye(xPos) {
    const eyeWrap = new THREE.Group();
    eyeWrap.position.set(xPos, 0, 0);

    const halo = new THREE.Sprite(
      new THREE.SpriteMaterial({ map: glowTex, transparent: true, opacity: 0.36, depthWrite: false, blending: THREE.AdditiveBlending })
    );
    halo.scale.set(0.28, 0.30, 1);
    halo.position.z = -0.002;
    eyeWrap.add(halo);

    const eyeGeo = new THREE.SphereGeometry(0.062, 24, 24);
    eyeGeo.scale(0.84, 1.24, 0.22);
    const eyeMesh = new THREE.Mesh(eyeGeo, cyanEmissiveMat.clone());
    eyeWrap.add(eyeMesh);

    const hudGroup = new THREE.Group();
    hudGroup.position.z = 0.003;
    const arc1 = new THREE.Mesh(new THREE.RingGeometry(0.102, 0.109, 32, 1, 0.35, 1.65), hudRingMat.clone());
    const arc2 = new THREE.Mesh(new THREE.RingGeometry(0.102, 0.109, 32, 1, Math.PI + 0.35, 1.65), hudRingMat.clone());
    const arcInner = new THREE.Mesh(new THREE.RingGeometry(0.088, 0.092, 40), hudRingMat.clone());
    arcInner.material.opacity = 0.24;
    hudGroup.add(arc1, arc2, arcInner);
    eyeWrap.add(hudGroup);

    eyesRoot.add(eyeWrap);
    return { eyeWrap, eyeMesh, halo, hudGroup };
  }

  const leftEye = createEye(-0.185);
  const rightEye = createEye(0.185);

  // ── Interaction, Autonomous Roam/Hide & Choreography ─────
  let botState = "waking";
  let wakeProgress = 0, wakeStart = performance.now();
  let tPhase = 0, blinkTimer = 0;

  let gestureName = "";
  let gestureStart = 0, gestureDur = 0;
  let gestureMeta = { side: 1 };

  // Autonomous roaming / hiding position targets
  let posX = 0, posY = 0, posZ = 0;
  let targetPosX = 0, targetPosY = 0, targetPosZ = 0;
  let autoBehavior = ""; // "" | "roam" | "hide_side" | "hide_bottom"
  let behaviorStart = 0, behaviorDur = 0, nextAutoTs = performance.now() + 18000;
  let lastAutoKind = "";

  let isTypingLook = false, typingEndTs = 0;
  let ambientYaw = 0, ambientPitch = 0, ambientRoll = 0, nextGlanceTs = performance.now() + 3400;
  let ambientMood = "";

  let cursorX = 0, cursorY = 0, lastCursorTs = 0;
  let dragYaw = 0, dragPitch = 0, isDragging = false, pointerMoved = 0, lastPX = 0, lastPY = 0;
  let tapCount = 0, tapResetTimer = null, singleTapTimer = null;

  function notifyBehavior(tag) {
    if (onBehavior) onBehavior(tag);
  }

  function homeNow(clearAuto = true) {
    targetPosX = 0; targetPosY = 0; targetPosZ = 0;
    if (clearAuto) {
      autoBehavior = "";
      nextAutoTs = performance.now() + 22000 + Math.random() * 14000;
      if (botState === "idle") notifyBehavior("");
    }
  }

  window.addEventListener("pointermove", (e) => {
    const r = renderer.domElement.getBoundingClientRect();
    if (!r.width) return;
    cursorX = Math.max(-1, Math.min(1, (e.clientX - (r.left + r.width / 2)) / Math.max(180, r.width * 0.45)));
    cursorY = Math.max(-1, Math.min(1, (e.clientY - (r.top + r.height / 2)) / 240));
    lastCursorTs = performance.now();
    // If cursor hovers directly over the stage while robot is hiding, peek/hop back!
    if (e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom) {
      if (autoBehavior === "hide_side" || autoBehavior === "hide_bottom") homeNow(true);
    }
  });

  renderer.domElement.addEventListener("pointerdown", (e) => {
    isDragging = true;
    pointerMoved = 0;
    lastPX = e.clientX;
    lastPY = e.clientY;
    homeNow(true);
    try { renderer.domElement.setPointerCapture(e.pointerId); } catch (_) {}
  });
  renderer.domElement.addEventListener("pointermove", (e) => {
    if (!isDragging) return;
    const dx = e.clientX - lastPX;
    const dy = e.clientY - lastPY;
    pointerMoved += Math.abs(dx) + Math.abs(dy);
    dragYaw = Math.max(-0.95, Math.min(0.95, dragYaw + dx * 0.01));
    dragPitch = Math.max(-0.35, Math.min(0.45, dragPitch + dy * 0.008));
    lastPX = e.clientX;
    lastPY = e.clientY;
  });
  renderer.domElement.addEventListener("pointerup", () => {
    isDragging = false;
    if (pointerMoved < 7) {
      if (botState === "sleeping") { onTap(); return; }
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
          playGesture("happy", 1050);
          onTap();
        }
      }, 240);
    }
  });

  const GESTURE_DURATIONS = {
    greet: 1400,
    happy: 1200,
    laugh: 1650,
    wink: 1250,
    love: 1850,
    dance: 2900,
    spin: 1350,
    shock: 1350,
    sneeze: 1950,
    yawn: 2100,
    cool: 2200,
    shy: 1800,
    bow: 1450,
    dizzy: 1700,
    nod: 780,
    shake: 800,
    scan: 1600,
    roam: 4600,
    peek_side: 6400,
    hide_bottom: 4400,
    inspect: 2800,
  };

  function startSpatialBehavior(kind, durationMs) {
    gestureName = "";
    const hw = getHalfFrustumW();
    const side = Math.random() > 0.5 ? 1 : -1;
    autoBehavior = kind;
    behaviorStart = performance.now();
    behaviorDur = durationMs || GESTURE_DURATIONS[kind] || 4200;
    gestureMeta = { side, roamX: side * Math.max(0.55, hw - 0.80) * (0.60 + Math.random() * 0.40), halfW: hw };

    if (kind === "roam") notifyBehavior("UNIT · WALKING");
    else if (kind === "peek_side") notifyBehavior("UNIT · WALKING TO SIDE");
    else if (kind === "hide_bottom") notifyBehavior("UNIT · HIDING");
    else if (kind === "inspect") notifyBehavior("UNIT · CURIOUS");
  }

  function playGesture(name, durationMs) {
    if (!name) {
      gestureName = "";
      return;
    }
    if (name === "roam" || name === "peek_side" || name === "hide_bottom" || name === "inspect") {
      startSpatialBehavior(name, durationMs);
      return;
    }
    homeNow(true);
    gestureName = name;
    gestureStart = performance.now();
    gestureDur = durationMs || GESTURE_DURATIONS[name] || 1300;
    if (name === "dance") notifyBehavior("UNIT · GROOVING");
    else if (name === "laugh") notifyBehavior("UNIT · LAUGHING");
    else if (name === "wink") notifyBehavior("UNIT · WINKING");
    else if (name === "love") notifyBehavior("UNIT · HAPPY");
    else if (name === "sneeze") notifyBehavior("UNIT · ACHOO!");
    else if (name === "yawn") notifyBehavior("UNIT · STRETCHING");
    else if (name === "cool") notifyBehavior("UNIT · CHILL");
  }

  function setTyping(active = true) {
    isTypingLook = Boolean(active);
    if (active) {
      typingEndTs = performance.now() + 2000;
      homeNow(true);
    }
  }

  function setState(nextState) {
    if (!nextState) return;
    if (nextState === "waking") {
      botState = "waking";
      wakeStart = performance.now();
      wakeProgress = 0;
      homeNow(true);
      return;
    }
    if (nextState !== "idle") homeNow(true);
    if (nextState === "error" && botState !== "error") playGesture("shock", 1250);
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
        playGesture("happy", 1100);
        onWakeDone();
      }
    }

    let gProg = 0;
    if (gestureName) {
      gProg = Math.max(0, (now - gestureStart) / Math.max(1, gestureDur));
      if (gProg >= 1) {
        gestureName = "";
        gProg = 0;
        if (botState === "idle" && !autoBehavior) notifyBehavior("");
      }
    }

    // Subtle idle roaming / edge peeking only when idle for a while (no random out-of-context moods!)
    let spatialExpr = "";
    let spatialYaw = 0, spatialPitch = 0, spatialRoll = 0, spatialEyeY = 1, spatialEyeX = 1;
    let spatialBodyYaw = 0, spatialWalkHop = 0, spatialArmPose = null, fingerGrip = 0;
    if (!isSleep && !isWake && !gestureName && !isTypingLook && botState === "idle") {
      if (!autoBehavior && now > nextAutoTs) {
        const pool = ["roam", "peek_side", "hide_bottom"];
        let pick = pool[Math.floor(Math.random() * pool.length)];
        if (pick === lastAutoKind) pick = pool[(pool.indexOf(pick) + 1) % pool.length];
        lastAutoKind = pick;
        nextAutoTs = now + 24000 + Math.random() * 16000;
        startSpatialBehavior(pick);
      }

      if (autoBehavior) {
        const bp = Math.max(0, (now - behaviorStart) / Math.max(1, behaviorDur));
        const hw = gestureMeta.halfW || getHalfFrustumW();
        const side = gestureMeta.side || 1;
        if (bp >= 1) {
          homeNow(true);
        } else if (autoBehavior === "roam") {
          if (bp < 0.36) {
            const step = Math.sin(bp * Math.PI * 10);
            targetPosX = gestureMeta.roamX;
            spatialWalkHop = Math.abs(step) * 0.065;
            spatialBodyYaw = side * 0.42 + step * 0.08;
            spatialYaw = -side * 0.14;
            spatialArmPose = { lx: -0.15 + step * 0.42, rx: -0.15 - step * 0.42, lex: -0.22, rex: -0.22 };
            spatialExpr = "smile";
          } else if (bp < 0.72) {
            targetPosX = gestureMeta.roamX;
            spatialYaw = -side * 0.24;
            spatialExpr = bp > 0.45 && bp < 0.62 ? "curious" : "smile";
          } else {
            const step = Math.sin(bp * Math.PI * 10);
            targetPosX = 0;
            spatialWalkHop = Math.abs(step) * 0.065;
            spatialBodyYaw = -side * 0.38 + step * 0.08;
            spatialArmPose = { lx: -0.15 + step * 0.40, rx: -0.15 - step * 0.40, lex: -0.22, rex: -0.22 };
            spatialExpr = "happy";
          }
        } else if (autoBehavior === "peek_side") {
          if (bp < 0.34) {
            // Phase 1: Walk briskly over toward the side edge with stepping bounce & arm swing
            const step = Math.sin(bp * Math.PI * 12);
            targetPosX = side * (hw + 0.44);
            spatialWalkHop = Math.abs(step) * 0.07;
            spatialBodyYaw = side * 0.56 + step * 0.08;
            spatialYaw = side * 0.15;
            spatialArmPose = { lx: -0.18 + step * 0.46, rx: -0.18 - step * 0.46, lex: -0.25, rex: -0.25 };
            spatialExpr = "curious";
          } else if (bp < 0.44) {
            // Phase 2: Tucked briefly behind the wall edge catching breath
            notifyBehavior("UNIT · HIDING");
            targetPosX = side * (hw + 0.52);
            spatialBodyYaw = side * 0.32;
            spatialExpr = "shy";
          } else if (bp < 0.84) {
            // Phase 3: Lean around edge gripping frame with inner detailed hand & peek right at user!
            notifyBehavior("UNIT · PEEKING");
            targetPosX = side * (hw + 0.16);
            spatialBodyYaw = -side * 0.12;
            spatialYaw = -side * 0.44 + Math.sin(bp * Math.PI * 5) * 0.08;
            spatialRoll = -side * 0.30;
            spatialPitch = 0.04;
            spatialEyeY = 1.12;
            fingerGrip = 0.48; // curl detailed fingers holding the bezel edge!
            // Inner arm reaches out onto the screen frame edge while outer arm stays tucked
            spatialArmPose = side === 1
              ? { lx: -0.62, lz: -0.52, lex: -0.35, rx: 0.15, rz: 0.05 }
              : { rx: -0.62, rz: 0.52, rex: -0.35, lx: 0.15, lz: -0.05 };
            spatialExpr = "peek";
          } else {
            // Phase 4: Walk happily back to center!
            notifyBehavior("UNIT · ONLINE");
            const step = Math.sin(bp * Math.PI * 10);
            targetPosX = 0;
            spatialWalkHop = Math.abs(step) * 0.065;
            spatialBodyYaw = -side * 0.34;
            spatialArmPose = { lx: -0.15 + step * 0.38, rx: -0.15 - step * 0.38 };
            spatialExpr = "smile";
          }
        } else if (autoBehavior === "hide_bottom") {
          if (bp < 0.25) {
            // Duck completely below bottom edge
            targetPosY = -1.95;
            spatialPitch = 0.25;
            spatialExpr = "shy";
          } else if (bp < 0.76) {
            // Rise just enough for head, eyes & both gripping hands to peek over bottom ledge!
            targetPosY = -1.04;
            spatialPitch = -0.08;
            spatialYaw = Math.sin(bp * Math.PI * 6) * 0.28;
            fingerGrip = 0.55;
            spatialArmPose = { lx: -0.78, rx: -0.78, lz: -0.22, rz: 0.22, lex: -0.32, rex: -0.32 };
            spatialExpr = "peek";
          } else {
            targetPosY = 0;
            spatialExpr = "happy";
          }
        } else if (autoBehavior === "inspect") {
          if (bp < 0.75) {
            targetPosZ = 0.78;
            targetPosY = -0.12;
            spatialRoll = 0.09;
            spatialExpr = "curious";
          } else {
            targetPosZ = 0; targetPosY = 0;
          }
        }
      }

      if (now > nextGlanceTs && !autoBehavior) {
        nextGlanceTs = now + 3200 + Math.random() * 3400;
        if (Math.random() < 0.72) {
          ambientYaw = (Math.random() - 0.5) * 0.30;
          ambientPitch = (Math.random() - 0.5) * 0.12;
          ambientRoll = (Math.random() - 0.5) * 0.10;
        } else {
          ambientYaw = 0; ambientPitch = 0; ambientRoll = 0;
        }
      }
      ambientMood = "";
    } else if (botState !== "idle") {
      ambientMood = "";
    }

    // Smooth positional glide + walking cadence + bank roll toward travel velocity
    const dxVel = targetPosX - posX;
    posX += dxVel * lerp(4.2);
    posY += (targetPosY - posY) * lerp(4.8);
    posZ += (targetPosZ - posZ) * lerp(4.0);
    root.position.set(posX, posY + spatialWalkHop, posZ);

    if (!isDragging) { dragYaw *= 0.92; dragPitch *= 0.92; }

    let spinYawOffset = 0;
    if (gestureName === "spin") {
      const easeSpin = gProg < 0.5 ? 2 * gProg * gProg : 1 - Math.pow(-2 * gProg + 2, 2) / 2;
      spinYawOffset = easeSpin * Math.PI * 2;
    }
    root.rotation.y += (dragYaw + spinYawOffset + spatialBodyYaw - root.rotation.y) * lerp(8.5);
    root.rotation.x += (dragPitch - root.rotation.x) * lerp(10);
    root.rotation.z += (Math.max(-0.22, Math.min(0.22, -dxVel * 0.18)) - root.rotation.z) * lerp(6);

    let targetTorsoPitch = 0, targetHeadPitch = 0, targetHeadYaw = 0, targetHeadRoll = 0;
    let floatY = 0, ledPower = 1.65;
    let eyeScaleX = spatialEyeX, eyeScaleY = spatialEyeY, rEyeScaleYOverride = null;
    let eyeColorHex = 0x00e5ff, earPower = 0.85, visorExpr = "idle";

    if (isSleep) {
      targetTorsoPitch = 0.22; targetHeadPitch = 0.45;
      targetHeadRoll = Math.sin(tPhase * 0.5) * 0.03;
      floatY = Math.sin(tPhase) * 0.015;
      ledPower = 0.10 + (Math.sin(tPhase) * 0.5 + 0.5) * 0.10;
      earPower = 0.08; eyeScaleY = 0.07; visorExpr = "sleep";
    } else if (isWake) {
      const k = Math.min(1, wakeProgress * 1.35);
      const ease = 1 - Math.pow(1 - k, 3);
      targetTorsoPitch = (1 - ease) * 0.22;
      targetHeadPitch = (1 - ease) * 0.45 - Math.sin(ease * Math.PI) * 0.10;
      targetHeadYaw = wakeProgress > 0.40 ? Math.sin(((wakeProgress - 0.40) / 0.60) * Math.PI * 2) * 0.30 : 0;
      ledPower = 0.20 + ease * 1.55; earPower = 0.25 + ease * 0.8;
      eyeScaleY = wakeProgress < 0.20 ? 0.07 : Math.min(1.16, (wakeProgress - 0.20) * 3.0);
      floatY = Math.sin(ease * Math.PI) * 0.038;
      visorExpr = wakeProgress < 0.55 ? "yawn" : "smile";
    } else {
      floatY = Math.sin(tPhase) * (isSpeak ? 0.026 : 0.018);
      const cursorActive = now - lastCursorTs < 3000;
      if (isThink) {
        targetHeadYaw = 0.24; targetHeadPitch = -0.15; targetHeadRoll = -0.10;
        ledPower = 1.35 + Math.sin(tPhase * 2) * 0.35; earPower = 1.05; visorExpr = "think";
      } else if (isListen) {
        targetTorsoPitch = -0.04; targetHeadPitch = -0.05;
        targetHeadYaw = cursorActive ? cursorX * 0.16 : -0.10;
        targetHeadRoll = 0.20;
        ledPower = 2.05 + Math.sin(tPhase * 3.5) * 0.45;
        earPower = 1.9 + Math.abs(Math.sin(tPhase * 4.2)) * 1.2;
        eyeScaleY = 1.14; visorExpr = "listen";
      } else if (isSpeak) {
        targetHeadPitch = Math.sin(tPhase * 2.2) * 0.065;
        targetHeadYaw = cursorActive ? cursorX * 0.22 : Math.sin(tPhase * 0.7) * 0.10;
        targetHeadRoll = Math.cos(tPhase * 1.3) * 0.055;
        ledPower = 1.85 + Math.abs(Math.sin(tPhase * 4)) * 0.55; earPower = 1.25; visorExpr = "speak";
      } else if (isErr) {
        eyeColorHex = 0xef4444; ledPower = 1.85; earPower = 1.5; visorExpr = "shock";
      } else if (isTypingLook) {
        targetTorsoPitch = 0.07; targetHeadPitch = 0.21;
        targetHeadYaw = Math.sin(tPhase * 1.2) * 0.08 - 0.05;
        targetHeadRoll = 0.07; eyeScaleY = 1.06; visorExpr = "curious";
      } else if (autoBehavior) {
        targetHeadYaw = spatialYaw;
        targetHeadPitch = spatialPitch;
        targetHeadRoll = spatialRoll;
        visorExpr = spatialExpr || "idle";
      } else {
        targetHeadYaw = cursorActive ? cursorX * 0.34 : ambientYaw;
        targetHeadPitch = cursorActive ? cursorY * 0.20 : ambientPitch;
        targetHeadRoll = cursorActive ? -cursorX * 0.07 : ambientRoll;
        visorExpr = ambientMood || "idle";
      }
    }

    // Gesture & Mood Overrides
    let shockJump = 0;
    let overrideArmPose = spatialArmPose;

    if (gestureName === "greet") {
      targetHeadRoll += Math.sin(gProg * Math.PI) * 0.18;
      targetHeadPitch -= Math.sin(gProg * Math.PI) * 0.09;
      eyeScaleY = 0.44; ledPower = 2.15; visorExpr = "smile";
    } else if (gestureName === "happy") {
      const bounce = Math.abs(Math.sin(gProg * Math.PI * 2));
      floatY += bounce * 0.04;
      targetHeadRoll += Math.sin(gProg * Math.PI * 2) * 0.10;
      eyeScaleY = 0.52; ledPower = 2.1; visorExpr = "smile";
      overrideArmPose = { lx: -0.45 * bounce - 0.12, rx: -0.45 * bounce - 0.12, lz: -0.28 * bounce - 0.14, rz: 0.28 * bounce + 0.14 };
    } else if (gestureName === "laugh") {
      const chuckle = Math.abs(Math.sin(gProg * Math.PI * 6));
      floatY += chuckle * 0.032;
      targetTorsoPitch = -0.06 - chuckle * 0.08;
      targetHeadPitch = -0.08 + chuckle * 0.06;
      eyeScaleY = 0.32; ledPower = 2.2; visorExpr = "laugh";
      overrideArmPose = { lx: -0.35 * chuckle - 0.12, rx: -0.35 * chuckle - 0.12, lz: -0.22, rz: 0.22 };
    } else if (gestureName === "wink") {
      targetHeadRoll = -0.14 * Math.sin(gProg * Math.PI);
      targetHeadYaw = 0.08 * Math.sin(gProg * Math.PI);
      rEyeScaleYOverride = 0.05; // Right 3D eye shuts while visor draws curved wink arc!
      ledPower = 2.0; visorExpr = "wink";
      overrideArmPose = { rx: -0.58 * Math.sin(gProg * Math.PI) - 0.12, rz: 0.25, rex: -0.6 };
    } else if (gestureName === "love") {
      floatY += Math.sin(gProg * Math.PI * 3) * 0.035;
      targetHeadRoll = Math.sin(gProg * Math.PI * 2) * 0.12;
      eyeColorHex = 0xec4899; // warm glowing rose-pink hearts!
      eyeScaleX = 0.15; eyeScaleY = 0.15; // dim spheres slightly so the glowing visor hearts shine cleanly!
      ledPower = 2.2; earPower = 1.9; visorExpr = "love";
      overrideArmPose = { lx: -0.35, rx: -0.35, lz: -0.12, rz: 0.12, lex: -0.45, rex: -0.45 };
    } else if (gestureName === "dance") {
      const beat = Math.sin(gProg * Math.PI * 6);
      const bounce = Math.abs(Math.sin(gProg * Math.PI * 6));
      floatY += bounce * 0.042;
      targetHeadRoll = beat * 0.16;
      targetHeadYaw = beat * 0.18;
      targetTorsoPitch = Math.cos(gProg * Math.PI * 6) * 0.07;
      targetPosX = beat * 0.22; // groove side-to-side!
      eyeScaleY = 0.72 + bounce * 0.28;
      ledPower = 1.8 + bounce * 0.8; earPower = 1.8 + bounce * 1.1; visorExpr = "dance";
      overrideArmPose = {
        lx: -0.65 - beat * 0.45, rx: -0.65 + beat * 0.45,
        lz: -0.35 - bounce * 0.2, rz: 0.35 + bounce * 0.2,
        lex: -0.55 - Math.max(0, beat) * 0.4, rex: -0.55 - Math.max(0, -beat) * 0.4,
      };
    } else if (gestureName === "spin") {
      floatY += Math.sin(gProg * Math.PI) * 0.05;
      visorExpr = gProg > 0.7 ? "wink" : "cool";
      ledPower = 2.25;
      overrideArmPose = { lx: -0.25, rx: -0.25, lz: -0.42 * Math.sin(gProg * Math.PI), rz: 0.42 * Math.sin(gProg * Math.PI) };
    } else if (gestureName === "cool") {
      targetHeadYaw = Math.sin(gProg * Math.PI) * 0.18;
      targetHeadRoll = -0.10 * Math.sin(gProg * Math.PI);
      eyeScaleY = 0.45; ledPower = 1.9; visorExpr = "cool";
      overrideArmPose = { rx: -0.42, rz: 0.18, rex: -0.72 };
    } else if (gestureName === "sneeze") {
      if (gProg < 0.46) {
        const k = gProg / 0.46;
        targetTorsoPitch = -0.18 * k; targetHeadPitch = -0.36 * k;
        eyeScaleY = 0.22; visorExpr = "curious";
      } else if (gProg < 0.68) {
        const boom = Math.sin(((gProg - 0.46) / 0.22) * Math.PI);
        targetTorsoPitch = 0.24 * boom; targetHeadPitch = 0.30 * boom;
        shockJump = boom * 0.045;
        eyeScaleX = 1.25; eyeScaleY = 0.18; eyeColorHex = 0xf59e0b; ledPower = 2.5;
        visorExpr = "shock";
        overrideArmPose = { lx: -0.65 * boom, rx: -0.65 * boom, lz: -0.5 * boom, rz: 0.5 * boom };
      } else {
        targetHeadYaw = Math.sin(gProg * Math.PI * 8) * 0.14;
        visorExpr = "shy";
        overrideArmPose = { rx: -0.78, rz: 0.08, rex: -0.82 };
      }
    } else if (gestureName === "yawn") {
      const env = Math.sin(gProg * Math.PI);
      targetTorsoPitch = -0.12 * env; targetHeadPitch = -0.22 * env;
      eyeScaleY = Math.max(0.16, 1 - env * 0.85);
      visorExpr = gProg < 0.78 ? "yawn" : "smile";
      overrideArmPose = { lx: -1.15 * env - 0.12, rx: -1.15 * env - 0.12, lz: -0.45 * env - 0.14, rz: 0.45 * env + 0.14, lex: 0, rex: 0 };
    } else if (gestureName === "shy") {
      const env = Math.sin(gProg * Math.PI);
      targetHeadYaw = 0.32 * env; targetHeadRoll = -0.18 * env; targetHeadPitch = 0.15 * env;
      eyeColorHex = 0x67e8f9; visorExpr = "shy";
      overrideArmPose = { lx: -0.48 * env, rx: -0.48 * env, lz: 0.1 * env, rz: -0.1 * env, lex: -0.7 * env, rex: -0.7 * env };
    } else if (gestureName === "bow") {
      const env = Math.sin(gProg * Math.PI);
      targetTorsoPitch = 0.34 * env; targetHeadPitch = 0.16 * env;
      eyeScaleY = Math.max(0.25, 1 - env * 0.72);
      visorExpr = "smile";
      overrideArmPose = { rx: -0.52 * env - 0.12, rz: -0.12 * env, rex: -0.75 * env };
    } else if (gestureName === "dizzy") {
      targetHeadYaw = Math.sin(gProg * Math.PI * 4) * 0.25;
      targetHeadRoll = Math.cos(gProg * Math.PI * 4) * 0.22;
      eyeScaleY = 0.75 + Math.sin(gProg * Math.PI * 6) * 0.25;
      visorExpr = "dizzy";
    } else if (gestureName === "nod") {
      targetHeadPitch += Math.sin(gProg * Math.PI * 2) * 0.20;
      ledPower = 2.0; visorExpr = "smile";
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
      ledPower = 2.45; earPower = 2.2; visorExpr = "shock";
    } else if (gestureName === "shake") {
      targetHeadYaw += Math.sin(gProg * Math.PI * 3) * 0.26;
      eyeColorHex = isSleep ? 0x38bdf8 : 0xf59e0b;
      ledPower = isSleep ? 0.65 : 1.75;
      visorExpr = isSleep ? "sleep" : "shock";
    } else if (gestureName === "scan") {
      targetHeadYaw += Math.sin(gProg * Math.PI * 2) * 0.42;
      eyeScaleY = 1.22; ledPower = 2.2; visorExpr = "think";
    }

    torsoPivot.rotation.x += (targetTorsoPitch - torsoPivot.rotation.x) * lerp(8.5);
    torsoBody.position.y = 0.36 + floatY + shockJump;

    headPivot.rotation.y += (targetHeadYaw - headPivot.rotation.y) * lerp(8.0);
    headPivot.rotation.x += (targetHeadPitch - headPivot.rotation.x) * lerp(8.0);
    headPivot.rotation.z += (targetHeadRoll - headPivot.rotation.z) * lerp(7.5);

    // Gentle time-based blinking
    blinkTimer = (blinkTimer + dt) % 3.6;
    if (!isSleep && !isWake && gestureName !== "shock" && gestureName !== "greet" && gestureName !== "happy"
      && gestureName !== "wink" && gestureName !== "sneeze" && gestureName !== "yawn" && gestureName !== "love"
      && ((blinkTimer > 3.24 && blinkTimer < 3.31) || blinkTimer > 3.49)) {
      eyeScaleY = 0.08;
    }

    baseLedRing.material.emissiveIntensity = ledPower * 0.85;
    chestRing.material.emissiveIntensity = ledPower;
    chestCore.material.emissiveIntensity = ledPower * 1.1;
    cyanGlowLight.intensity = isSleep ? 0.12 : 0.75 + (ledPower - 1.0) * 0.25;
    for (const eLed of earLedMeshes) {
      eLed.material.emissive.setHex(eyeColorHex);
      eLed.material.emissiveIntensity = earPower;
    }

    if (frameCounter <= 2 || frameCounter % 2 === 0 || gestureName === "shock" || gestureName === "dance") {
      const hexStr = "#" + eyeColorHex.toString(16).padStart(6, "0");
      drawVisorExpression(visorExpr, tPhase, hexStr, isSleep ? 0.92 : 1.0);
    }

    // Hide physical 3D eye spheres when visor draws custom hero eye art (love hearts, laugh arcs, wink eye, cool shades, dizzy spirals, sleep)
    const customBothEyes = visorExpr === "love" || visorExpr === "laugh" || visorExpr === "cool" || visorExpr === "dizzy" || visorExpr === "sleep";
    const hudSpin = (isThink || gestureName === "scan" || gestureName === "shock" || gestureName === "dizzy" ? 3.4 : isListen ? 1.7 : 0.36) * dt;
    const cursorShiftX = (!isSleep && !isWake && !isThink) ? (isTypingLook ? -0.01 : cursorX * 0.025) : (isThink ? 0.022 : 0);
    const cursorShiftY = (!isSleep && !isWake && !isThink) ? (isTypingLook ? -0.024 : -cursorY * 0.018) : (isThink ? 0.018 : 0);

    for (const [idx, eye] of [leftEye, rightEye].entries()) {
      const hideThisEye = customBothEyes || (visorExpr === "wink" && idx === 1);
      eye.eyeMesh.visible = !hideThisEye;
      eye.halo.visible = !hideThisEye;
      eye.hudGroup.visible = !customBothEyes && !(visorExpr === "wink" && idx === 1);
      const targetEy = (idx === 1 && rEyeScaleYOverride !== null) ? rEyeScaleYOverride : eyeScaleY;
      eye.eyeMesh.material.emissive.setHex(eyeColorHex);
      eye.eyeMesh.material.emissiveIntensity = ledPower;
      eye.eyeMesh.scale.x += (eyeScaleX - eye.eyeMesh.scale.x) * lerp(15);
      eye.eyeMesh.scale.y += (targetEy - eye.eyeMesh.scale.y) * lerp(16);
      eye.halo.material.opacity = isSleep || hideThisEye ? 0.0 : 0.34;
      eye.hudGroup.rotation.z += hudSpin * (idx === 0 ? 1 : -1);
      eye.eyeWrap.position.x += ((idx === 0 ? -0.185 : 0.185) + cursorShiftX - eye.eyeWrap.position.x) * lerp(10);
      eye.eyeWrap.position.y += (cursorShiftY - eye.eyeWrap.position.y) * lerp(10);
    }

    // Articulated arm pose + finger actions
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
      rShoulderX = -0.45; rShoulderZ = 0.28; rElbowX = -0.52;
    } else if (isThink) {
      rShoulderX = -0.56; rShoulderZ = 0.08; rElbowX = -0.78;
    }

    if (overrideArmPose) {
      if (overrideArmPose.lx !== undefined) lShoulderX = overrideArmPose.lx;
      if (overrideArmPose.rx !== undefined) rShoulderX = overrideArmPose.rx;
      if (overrideArmPose.lz !== undefined) lShoulderZ = overrideArmPose.lz;
      if (overrideArmPose.rz !== undefined) rShoulderZ = overrideArmPose.rz;
      if (overrideArmPose.lex !== undefined) lElbowX = overrideArmPose.lex;
      if (overrideArmPose.rex !== undefined) rElbowX = overrideArmPose.rex;
    } else if (gestureName === "greet") {
      const waveEnv = Math.sin(gProg * Math.PI);
      rShoulderX = -0.95 * waveEnv - 0.12;
      rShoulderZ = 0.42 * waveEnv + 0.18;
      rElbowX = -0.65 * waveEnv;
      rHandZ = Math.sin(gProg * Math.PI * 5) * 0.35 * waveEnv;
    } else if (gestureName === "shock") {
      const sEnv = Math.sin(Math.min(1, gProg * 1.25) * Math.PI);
      lShoulderX = -0.72 * sEnv - 0.12;
      rShoulderX = -0.72 * sEnv - 0.12;
      lShoulderZ = -0.58 * sEnv - 0.14;
      rShoulderZ = 0.58 * sEnv + 0.14;
      lElbowX = -0.45 * sEnv;
      rElbowX = -0.45 * sEnv;
    }

    leftArm.shoulder.rotation.x += (lShoulderX - leftArm.shoulder.rotation.x) * lerp(9.5);
    rightArm.shoulder.rotation.x += (rShoulderX - rightArm.shoulder.rotation.x) * lerp(9.5);
    leftArm.shoulder.rotation.z += (lShoulderZ - leftArm.shoulder.rotation.z) * lerp(9.5);
    rightArm.shoulder.rotation.z += (rShoulderZ - rightArm.shoulder.rotation.z) * lerp(9.5);
    leftArm.elbow.rotation.x += (lElbowX - leftArm.elbow.rotation.x) * lerp(9.5);
    rightArm.elbow.rotation.x += (rElbowX - rightArm.elbow.rotation.x) * lerp(9.5);
    rightArm.hand.rotation.z += (rHandZ - rightArm.hand.rotation.z) * lerp(11.0);

    for (const [armIdx, arm] of [leftArm, rightArm].entries()) {
      if (arm.wristLed) {
        arm.wristLed.material.emissive.setHex(eyeColorHex);
        arm.wristLed.material.emissiveIntensity = isSleep ? 0.15 : ledPower * 0.72;
      }
      (arm.fingers || []).forEach((fg, fIdx) => {
        const curl = isSleep ? 0.35
          : gestureName === "shock" ? -0.36
          : fingerGrip ? fingerGrip
          : (gestureName === "greet" && armIdx === 1) ? -0.18
          : Math.sin(tPhase * 1.4 + fIdx * 0.7 + armIdx) * 0.10;
        fg.rotation.x = (fg.userData.baseRotX || 0) + curl;
        if (fg.userData.midPivot) {
          const midCurl = gestureName === "shock" ? -0.25 : fingerGrip ? fingerGrip * 0.75 : curl * 0.65;
          fg.userData.midPivot.rotation.x = (fg.userData.midPivot.userData.baseDistalX || 0) + midCurl;
        }
      });
    }

    renderer.render(scene, camera);
  }
  animate(performance.now());

  return {
    setState,
    playGesture,
    setTyping,
    homeNow,
    resize,
    destroy() {
      cancelAnimationFrame(rafId);
      if (ro) ro.disconnect();
      window.removeEventListener("resize", resize);
      renderer.dispose();
    },
  };
}
