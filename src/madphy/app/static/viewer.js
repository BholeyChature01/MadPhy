// 3D preview built from the geometry builder's parts and cuts (mm), not from the built mesh.
// Axis = +x. Parts are lathes of r_in/r_out; channels are annular-sector tubes of angular width
// phi(x) = 2 pi / N - rib / r_in (madphy.geometry.parts); holes are cylinders.
import * as THREE from "three";
import { OrbitControls } from "three/addons/OrbitControls.js";

const SEG = 128;
// Sequential single-hue ramp (dataviz reference blue, dark mode: low = dark, high = light).
const RAMP = ["#0e3d7e", "#1757ac", "#2370cd", "#338ced", "#6aabf1", "#9dc8f7", "#cce3fd"].map((c) => new THREE.Color(c));
const ramp = (t) => {
  const u = Math.min(1, Math.max(0, t)) * (RAMP.length - 1), i = Math.min(RAMP.length - 2, Math.floor(u));
  return RAMP[i].clone().lerp(RAMP[i + 1], u - i);
};
const interp = (xs, ys, x) => {
  if (x <= xs[0]) return ys[0];
  if (x >= xs[xs.length - 1]) return ys[ys.length - 1];
  let lo = 0, hi = xs.length - 1;
  while (hi - lo > 1) { const m = (lo + hi) >> 1; if (xs[m] <= x) lo = m; else hi = m; }
  return ys[lo] + ((ys[hi] - ys[lo]) * (x - xs[lo])) / (xs[hi] - xs[lo]);
};
const thin = (n, max) => { const s = Math.max(1, Math.ceil(n / max)), out = []; for (let i = 0; i < n; i += s) out.push(i); if (out[out.length - 1] !== n - 1) out.push(n - 1); return out; };

// Lathe angle phi puts a point at (y, z) = (-r sin phi, r cos phi) after the axis rotation.
// The cut-away removes a 90 degree wedge facing the default camera.
const WEDGE_MID = -0.35, WEDGE_HALF = Math.PI / 4;
const PHI0 = WEDGE_MID + WEDGE_HALF, PHI_LEN = 2 * Math.PI - 2 * WEDGE_HALF;
const inWedge = (y, z) => {
  const my = -Math.sin(WEDGE_MID), mz = Math.cos(WEDGE_MID), r = Math.hypot(y, z) || 1;
  return (y * my + z * mz) / r > Math.cos(WEDGE_HALF);
};

function lathe(xs, rs, cut) {
  const pts = xs.map((x, i) => new THREE.Vector2(Math.max(rs[i], 1e-4), x));
  const g = cut ? new THREE.LatheGeometry(pts, SEG, PHI0, PHI_LEN) : new THREE.LatheGeometry(pts, SEG);
  g.rotateZ(-Math.PI / 2); // lathe axis (y) -> x
  return g;
}

function section(part, angle) {
  // The part's (x, r) profile as a flat face in the plane at lathe angle `angle`.
  const shape = new THREE.Shape();
  const n = part.x.length;
  shape.moveTo(part.x[0], part.r_out[0]);
  for (let i = 1; i < n; i++) shape.lineTo(part.x[i], part.r_out[i]);
  for (let i = n - 1; i >= 0; i--) shape.lineTo(part.x[i], part.r_in[i]);
  const g = new THREE.ShapeGeometry(shape);
  g.rotateX(angle + Math.PI / 2);
  return g;
}

function channelsGeometry(c, cut) {
  const idx = thin(c.x.length, 140), pos = [];
  const step = (2 * Math.PI) / c.count;
  for (let k = 0; k < c.count; k++) {
    const th = c.theta0 + k * step;
    if (cut && inWedge(Math.cos(th), Math.sin(th))) continue;
    const ring = idx.map((i) => {
      const half = (step - c.rib_width / c.r_in[i]) / 2, x = c.x[i];
      const p = (r, a) => [x, r * Math.cos(a), r * Math.sin(a)];
      return [p(c.r_in[i], th - half), p(c.r_in[i], th + half), p(c.r_out[i], th + half), p(c.r_out[i], th - half)];
    });
    for (let s = 0; s + 1 < ring.length; s++) {
      const a = ring[s], b = ring[s + 1];
      for (let e = 0; e < 4; e++) {
        const f = (e + 1) % 4;
        pos.push(...a[e], ...b[e], ...b[f], ...a[e], ...b[f], ...a[f]);
      }
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  g.computeVertexNormals();
  return g;
}

function colorBy(geom, overlay, range) {
  const p = geom.attributes.position, col = new Float32Array(p.count * 3);
  for (let i = 0; i < p.count; i++) {
    const x = p.getX(i);
    const inside = x >= overlay.x[0] && x <= overlay.x[overlay.x.length - 1];
    const c = inside ? ramp((interp(overlay.x, overlay.values, x) - range[0]) / (range[1] - range[0] || 1)) : new THREE.Color("#4a4a4a");
    col.set([c.r, c.g, c.b], i * 3);
  }
  geom.setAttribute("color", new THREE.BufferAttribute(col, 3));
}

export function createViewer(host) {
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  host.appendChild(renderer.domElement);
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(35, 1, 1, 1e5);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  scene.add(new THREE.HemisphereLight(0xdde8ff, 0x202018, 1.6));
  const key = new THREE.DirectionalLight(0xffffff, 2.2); key.position.set(1, 2, 3); scene.add(key);
  const rim = new THREE.DirectionalLight(0x88aaff, 1.0); rim.position.set(-3, -1, -2); scene.add(rim);
  let group = new THREE.Group(); scene.add(group);
  let fit = null;
  const tip = host.querySelector(".v-tip"), legend = host.querySelector(".v-legend");

  const resize = () => {
    const w = host.clientWidth, h = host.clientHeight;
    if (!w || !h) return;
    renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix();
  };
  new ResizeObserver(resize).observe(host);
  renderer.setAnimationLoop(() => { if (host.offsetParent !== null) { controls.update(); renderer.render(scene, camera); } });

  function reset() {
    if (!fit) return;
    const { center, size } = fit;
    camera.position.set(center.x - size * 0.12, center.y + size * 0.32, center.z + size * 0.88);
    controls.target.copy(center); controls.update();
  }

  function show(data, opt) {
    scene.remove(group);
    group.traverse((o) => { o.geometry?.dispose(); o.material?.dispose?.(); });
    group = new THREE.Group();
    const cut = opt.mode === "cut", xray = opt.mode === "xray";
    const overlay = opt.color ? data.overlays[opt.color] : null;
    const range = overlay ? [Math.min(...overlay.values), Math.max(...overlay.values)] : null;
    const body = new THREE.MeshStandardMaterial({
      color: overlay ? 0xffffff : 0xc8794a, metalness: overlay ? 0.1 : 0.65, roughness: 0.38,
      side: THREE.DoubleSide, vertexColors: !!overlay,
      transparent: xray, opacity: xray ? 0.22 : 1, depthWrite: !xray,
    });
    const face = new THREE.MeshStandardMaterial({ color: 0xe0a07a, metalness: 0.3, roughness: 0.55, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1 });
    for (const p of data.parts) {
      const sides = [lathe(p.x, p.r_out, cut), lathe(p.x, p.r_in, cut),
        lathe([p.x[0], p.x[0] + 1e-3], [p.r_in[0], p.r_out[0]], cut), lathe([p.x.at(-1) - 1e-3, p.x.at(-1)], [p.r_out.at(-1), p.r_in.at(-1)], cut)];
      for (const g of sides) { if (overlay) colorBy(g, overlay, range); group.add(new THREE.Mesh(g, body)); }
      if (cut) for (const a of [PHI0, PHI0 + PHI_LEN]) {
        const g = section(p, a);
        if (overlay) { colorBy(g, overlay, range); }
        group.add(new THREE.Mesh(g, overlay ? body.clone() : face));
      }
    }
    const coolant = new THREE.MeshStandardMaterial({ color: 0x00b894, emissive: 0x00382c, metalness: 0.1, roughness: 0.4, side: THREE.DoubleSide });
    const ringMat = new THREE.MeshStandardMaterial({ color: 0x9887ef, emissive: 0x1e1640, transparent: true, opacity: 0.55, side: THREE.DoubleSide, depthWrite: false });
    const holeMat = new THREE.MeshStandardMaterial({ color: 0xf2a600, emissive: 0x3a2800, roughness: 0.5 });
    let channelCount = 0, holeCount = 0;
    for (const c of data.cuts) {
      if (c.kind === "channels" && opt.channels) {
        group.add(new THREE.Mesh(channelsGeometry(c, cut), coolant)); channelCount += c.count;
      } else if (c.kind === "revolved" && opt.rings) {
        const g = new THREE.Group();
        for (const r of [c.r_in, c.r_out]) g.add(new THREE.Mesh(lathe(c.x, r, cut), ringMat));
        group.add(g);
      } else if (c.kind === "hole" && opt.holes) {
        const a = new THREE.Vector3(...c.start), b = new THREE.Vector3(...c.end);
        const mid = a.clone().add(b).multiplyScalar(0.5);
        if (cut && inWedge(mid.y, mid.z) && Math.hypot(mid.y, mid.z) > 1) continue;
        const m = new THREE.Mesh(new THREE.CylinderGeometry(c.diameter / 2, c.diameter / 2, a.distanceTo(b), 14), holeMat);
        m.position.copy(mid);
        m.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), b.clone().sub(a).normalize());
        group.add(m); holeCount++;
      }
    }
    scene.add(group);
    const box = new THREE.Box3().setFromObject(group);
    const first = !fit;
    fit = { center: box.getCenter(new THREE.Vector3()), size: box.getSize(new THREE.Vector3()).length() };
    camera.near = fit.size / 1000; camera.far = fit.size * 20; camera.updateProjectionMatrix();
    resize();
    if (first) reset();
    legend.hidden = !overlay;
    if (overlay) {
      const stops = RAMP.map((c, i) => `#${c.getHexString()} ${(100 * i) / (RAMP.length - 1)}%`).join(",");
      legend.innerHTML = `${opt.color.replace(/_/g, " ")}<div class="bar" style="background:linear-gradient(90deg,${stops})"></div>` +
        `<div class="ends"><span>${range[0].toPrecision(4)}</span><span>${overlay.unit}</span><span>${range[1].toPrecision(4)}</span></div>` +
        `<div class="ends"><span>grey: outside the computed stations</span></div>`;
    }
    tip.hidden = false;
    tip.style.left = "12px"; tip.style.bottom = "12px"; tip.style.top = "auto";
    tip.textContent = `${data.parts.length} parts · ${channelCount} channels · ${holeCount} holes shown · drag to orbit, scroll to zoom`;
  }

  return { show, reset };
}
