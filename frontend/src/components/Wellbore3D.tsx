import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import type { DepthProfiles, Snapshot } from "../lib/types";
import { api } from "../lib/api";

/** Full-screen 3D wellbore with a live, colored fluid-particle flow driven by
 *  the twin telemetry. Opens on double-click of the 2D schematic. */
export function Wellbore3D({
  snapRef,
  onClose,
}: {
  snapRef: React.MutableRefObject<Snapshot | null>;
  onClose: () => void;
}) {
  const mountRef = useRef<HTMLDivElement>(null);
  const [hud, setHud] = useState<Snapshot | null>(snapRef.current);
  const [events, setEvents] = useState<TLEvent[]>([]);
  const [whatif, setWhatif] = useState<number | null>(null); // tubing surface psi override

  // Event timeline: derive phase / AI / alarm events from the live snapshot
  const seen = useRef({ phase: "", aiT: -1, alarms: new Set<string>() });
  useEffect(() => {
    const push = (e: TLEvent) => setEvents((prev) => [e, ...prev].slice(0, 40));
    const id = setInterval(() => {
      const s = snapRef.current;
      if (!s) return;
      if (s.phase !== seen.current.phase) {
        if (seen.current.phase) push({ t: s.t, kind: "phase", text: `Phase → ${s.phase}`, color: "#4fc3f7" });
        seen.current.phase = s.phase;
      }
      for (const l of s.ai?.log ?? []) {
        if (l.t > seen.current.aiT) {
          seen.current.aiT = l.t;
          push({ t: l.t, kind: "ai", text: l.msg, color: "#d4a373" });
        }
      }
      const now = new Set<string>();
      for (const a of s.alarms) {
        now.add(a.code);
        if (!seen.current.alarms.has(a.code) && a.level !== "info") {
          push({ t: s.t, kind: "alarm", text: a.msg, color: a.level === "critical" ? "#ff1744" : "#ff9800" });
        }
      }
      seen.current.alarms = now;
    }, 700);
    return () => clearInterval(id);
  }, [snapRef]);

  const Y_TOP = 6.5;
  const Y_PACK = -4.5;
  const Y_BOT = -7.5;
  const CASING_R = 1.35;
  const TUBING_R = 0.5;
  const N_TUB = 1800;
  const N_FORM = 700;

  useEffect(() => {
    const mount = mountRef.current!;
    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0x070a10);
    scene.fog = new THREE.FogExp2(0x070a10, 0.018);

    const camera = new THREE.PerspectiveCamera(
      50, mount.clientWidth / mount.clientHeight, 0.1, 200
    );
    camera.position.set(6, 3, 12);

    const renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setSize(mount.clientWidth, mount.clientHeight);
    renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
    mount.appendChild(renderer.domElement);

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.target.set(0, -0.5, 0);

    scene.add(new THREE.AmbientLight(0x8899aa, 0.8));
    const key = new THREE.DirectionalLight(0xffffff, 1.0);
    key.position.set(10, 15, 10);
    scene.add(key);
    // pulsing light at the packer — makes the tool read as "alive"
    const packerLight = new THREE.PointLight(0x21c07a, 0, 8);
    packerLight.position.set(0, Y_PACK, 0);
    scene.add(packerLight);

    // ---- casing (transparent) ----
    const casing = new THREE.Mesh(
      new THREE.CylinderGeometry(CASING_R, CASING_R, Y_TOP - Y_BOT, 48, 1, true),
      new THREE.MeshStandardMaterial({
        color: 0x4a5a6e, metalness: 0.6, roughness: 0.4,
        transparent: true, opacity: 0.16, side: THREE.DoubleSide,
      })
    );
    casing.position.y = (Y_TOP + Y_BOT) / 2;
    scene.add(casing);

    // ---- buckling offset helper (shared by tube mesh + particles) ----
    const bucklePhase = { amp: 0, npFrac: 1 };
    const off = new THREE.Vector2();
    const buckleOffset = (yFrac: number, out: THREE.Vector2) => {
      const below = Math.max(0, (yFrac - bucklePhase.npFrac) / (1 - bucklePhase.npFrac + 1e-6));
      const a = bucklePhase.amp * below * below;
      const ph = yFrac * 34;
      out.set(a * Math.cos(ph), a * Math.sin(ph));
      return out;
    };

    // ---- tubing (buckled metallic tube + additive utilization glow) ----
    const tubMat = new THREE.MeshStandardMaterial({
      color: 0xaebccb, metalness: 0.85, roughness: 0.3, transparent: true, opacity: 0.4,
    });
    // Envelope-utilization glow overlaid on the tube. utilization = |Δp| / MWP
    // (tubing−annulus differential ÷ MWP) — the exact metric the physics engine
    // (pressure_utilization) and the AI Guardian use. Additive blending reads
    // against the dark bore; near-black at low util so it stays invisible, amber
    // at the Guardian's 90% watch line, red at/over the 100% envelope.
    const glowMat = new THREE.MeshBasicMaterial({
      vertexColors: true, transparent: true, opacity: 0.85,
      blending: THREE.AdditiveBlending, depthWrite: false, side: THREE.DoubleSide,
    });
    const tubAmber = new THREE.Color(0xffb020);
    const tubHot = new THREE.Color(0xff2a3a);
    const glowCol = new THREE.Color();
    const TUB_SEG = 80, RAD_SEG = 16;
    const overState = { any: false };
    let tubMesh: THREE.Mesh | null = null;
    let glowMesh: THREE.Mesh | null = null;
    const buildTubing = () => {
      const pts: THREE.Vector3[] = [];
      const N = 60;
      for (let i = 0; i <= N; i++) {
        const t = i / N;
        const y = Y_TOP + t * (Y_PACK - Y_TOP);
        buckleOffset(t, off);
        pts.push(new THREE.Vector3(off.x, y, off.y));
      }
      const curve = new THREE.CatmullRomCurve3(pts);
      const geo = new THREE.TubeGeometry(curve, TUB_SEG, TUBING_R, RAD_SEG, false);
      const glowGeo = new THREE.TubeGeometry(curve, TUB_SEG, TUBING_R * 1.14, RAD_SEG, false);

      const s = snapRef.current;
      const tubP = s?.physics?.pressure_tubing_psi;
      const annP = s?.physics?.pressure_annulus_psi;
      const mwp = s?.envelope.max_working_pressure_psi ?? 0;
      const interp = (arr: number[], t: number) => {
        const idx = t * (arr.length - 1);
        const i0 = Math.floor(idx), i1 = Math.min(i0 + 1, arr.length - 1);
        return arr[i0] + (arr[i1] - arr[i0]) * (idx - i0);
      };
      const perRing = RAD_SEG + 1;
      const gcolors = new Float32Array((TUB_SEG + 1) * perRing * 3);
      let over = false;
      for (let ri = 0; ri <= TUB_SEG; ri++) {
        let util = 0;
        if (tubP && annP && tubP.length && annP.length && mwp > 0) {
          const t = ri / TUB_SEG;
          util = Math.abs(interp(tubP, t) - interp(annP, t)) / mwp;
        }
        // intensity ramps in from ~55% so routine operation shows a soft amber;
        // colour shifts amber→red across the Guardian's 90%→100% band
        const inten = Math.min(Math.max((util - 0.55) / 0.45, 0), 1);
        const redMix = Math.min(Math.max((util - 0.9) / 0.1, 0), 1);
        glowCol.copy(tubAmber).lerp(tubHot, redMix).multiplyScalar(inten);
        if (util >= 1) over = true;
        for (let k = 0; k < perRing; k++) {
          const vi = (ri * perRing + k) * 3;
          gcolors[vi] = glowCol.r; gcolors[vi + 1] = glowCol.g; gcolors[vi + 2] = glowCol.b;
        }
      }
      glowGeo.setAttribute("color", new THREE.BufferAttribute(gcolors, 3));
      overState.any = over;

      if (tubMesh) { tubMesh.geometry.dispose(); tubMesh.geometry = geo; }
      else { tubMesh = new THREE.Mesh(geo, tubMat); scene.add(tubMesh); }
      if (glowMesh) { glowMesh.geometry.dispose(); glowMesh.geometry = glowGeo; }
      else { glowMesh = new THREE.Mesh(glowGeo, glowMat); scene.add(glowMesh); }
    };
    buildTubing();

    // ---- packer body + element + slips + glow ring ----
    const packerGrp = new THREE.Group();
    packerGrp.position.y = Y_PACK;
    const body = new THREE.Mesh(
      new THREE.CylinderGeometry(0.75, 0.75, 1.6, 32),
      new THREE.MeshStandardMaterial({ color: 0x2a3441, metalness: 0.75, roughness: 0.35 })
    );
    packerGrp.add(body);
    const elementMat = new THREE.MeshStandardMaterial({
      color: 0x556677, emissive: 0x000000, emissiveIntensity: 1.0,
      metalness: 0.2, roughness: 0.6,
    });
    const element = new THREE.Mesh(new THREE.CylinderGeometry(0.8, 0.8, 0.5, 32), elementMat);
    packerGrp.add(element);
    // pulsing glow ring at the seal
    const ringMat = new THREE.MeshBasicMaterial({
      color: 0x21c07a, transparent: true, opacity: 0.0,
      blending: THREE.AdditiveBlending, depthWrite: false,
    });
    const ring = new THREE.Mesh(new THREE.TorusGeometry(0.95, 0.07, 12, 40), ringMat);
    ring.rotation.x = Math.PI / 2;
    packerGrp.add(ring);
    const slipMat = new THREE.MeshStandardMaterial({ color: 0x556677, metalness: 0.5, roughness: 0.6 });
    const slips: THREE.Mesh[] = [];
    for (let k = 0; k < 8; k++) {
      const s = new THREE.Mesh(new THREE.ConeGeometry(0.14, 0.4, 6), slipMat.clone());
      const ang = (k / 8) * Math.PI * 2;
      s.position.set(Math.cos(ang) * 0.8, k % 2 ? 0.5 : -0.5, Math.sin(ang) * 0.8);
      s.lookAt(0, s.position.y, 0);
      packerGrp.add(s); slips.push(s);
    }
    scene.add(packerGrp);

    // ---- fluid particles ----
    const mkPoints = (n: number, size: number) => {
      const g = new THREE.BufferGeometry();
      g.setAttribute("position", new THREE.BufferAttribute(new Float32Array(n * 3), 3));
      g.setAttribute("color", new THREE.BufferAttribute(new Float32Array(n * 3), 3));
      const m = new THREE.PointsMaterial({
        size, vertexColors: true, transparent: true, opacity: 0.95,
        blending: THREE.AdditiveBlending, depthWrite: false,
        map: sprite(), sizeAttenuation: true,
      });
      return new THREE.Points(g, m);
    };
    const tub = mkPoints(N_TUB, 0.18);
    const form = mkPoints(N_FORM, 0.24);
    scene.add(tub, form);

    // particle state (with per-particle speed variation)
    const tubT = new Float32Array(N_TUB), tubR = new Float32Array(N_TUB),
      tubA = new Float32Array(N_TUB), tubSpd = new Float32Array(N_TUB);
    for (let i = 0; i < N_TUB; i++) {
      tubT[i] = Math.random(); tubR[i] = Math.sqrt(Math.random()) * 0.85;
      tubA[i] = Math.random() * 6.28; tubSpd[i] = 0.6 + Math.random() * 1.0;
    }
    const fY = new Float32Array(N_FORM), fR = new Float32Array(N_FORM),
      fA = new Float32Array(N_FORM), fSpd = new Float32Array(N_FORM);
    for (let i = 0; i < N_FORM; i++) {
      fY[i] = Math.random(); fR[i] = Math.random();
      fA[i] = Math.random() * 6.28; fSpd[i] = 0.6 + Math.random() * 0.9;
    }

    // fluid color ramp: cold(cyan) -> hot(orange); fast particles glow white-hot
    const cCold = new THREE.Color(0x22c7ff);
    const cHot = new THREE.Color(0xff5a1e);
    const cWhite = new THREE.Color(0xffffd0);
    const tmp = new THREE.Color();
    const fluidColor = (temp: number, speed01: number, out: THREE.Color) => {
      const x = Math.min(Math.max((temp - 60) / 150, 0), 1);
      out.copy(cCold).lerp(cHot, x);
      out.lerp(cWhite, Math.min(speed01, 1) * 0.55);
      return out;
    };

    let frame = 0, raf = 0;
    const t0 = performance.now();
    let lastT = t0;

    const animate = () => {
      raf = requestAnimationFrame(animate);
      const nowT = performance.now();
      const dt = Math.min((nowT - lastT) / 1000, 0.05);
      lastT = nowT;
      const time = (nowT - t0) / 1000;
      const s = snapRef.current;
      frame++;

      const diff = s ? s.downhole.differential_psi : 0;
      const energized = s ? s.packer.energized : false;
      const sealing = s ? s.packer.sealing : false;
      const temp = s ? s.downhole.tubing_temp_avg_f : 120;
      const fict = s ? s.tubing.fictitious_force_lbf : 0;
      const np = s ? s.tubing.neutral_point_ft : 0;
      const tvd = s ? s.downhole.tvd_ft : 9500;

      bucklePhase.amp = fict > 0 && energized ? Math.min(fict / 30000, 1) * (CASING_R - TUBING_R) : 0;
      bucklePhase.npFrac = 1 - Math.min(np / tvd, 1);
      if (frame % 12 === 0) buildTubing();
      // pulse the utilization glow when any section breaches the envelope
      glowMat.opacity = overState.any ? 0.68 + 0.32 * Math.abs(Math.sin(time * 5)) : 0.85;

      // --- packer "alive": pulsing element glow + light + ring ---
      const pulse = 0.55 + 0.45 * Math.sin(time * 4.0);
      const setHex = energized ? (sealing ? 0x21c07a : 0xff4d4f) : 0x445366;
      elementMat.color.setHex(energized ? (sealing ? 0x123f28 : 0x3f1212) : 0x445366);
      (elementMat as any).emissive.setHex(setHex);
      elementMat.emissiveIntensity = energized ? 0.4 + 0.8 * pulse : 0.0;
      const elemR = energized ? CASING_R : 0.8;
      element.scale.set(elemR / 0.8, 1, elemR / 0.8);
      ringMat.color.setHex(setHex);
      ringMat.opacity = energized ? 0.35 + 0.5 * pulse : 0.0;
      ring.scale.setScalar(elemR / 0.95 * (1 + 0.04 * Math.sin(time * 6)));
      packerLight.color.setHex(setHex);
      packerLight.intensity = energized ? 1.5 + 1.5 * pulse : 0.0;
      slips.forEach((sl) => (sl.material as THREE.MeshStandardMaterial).color.setHex(energized ? 0xc9a13a : 0x556677));

      const flow = 0.05 + Math.min(Math.abs(diff) / 8000, 1) * 1.1;

      // --- tubing particles: downward flow, turbulence, venturi at packer ---
      const tp = tub.geometry.attributes.position.array as Float32Array;
      const tc = tub.geometry.attributes.color.array as Float32Array;
      for (let i = 0; i < N_TUB; i++) {
        const t0 = tubT[i];
        // venturi: accelerate near the packer bore
        const venturi = 1 + Math.max(0, t0 - 0.72) * 4.0;
        const localSpeed = flow * tubSpd[i] * venturi;
        tubT[i] += localSpeed * dt * 0.32;
        if (tubT[i] > 1) { tubT[i] -= 1; tubR[i] = Math.sqrt(Math.random()) * 0.85; }
        const t = tubT[i];
        const y = Y_TOP + t * (Y_PACK - Y_TOP);
        buckleOffset(t, off);
        // turbulent swirl + radial churn (time-varying)
        const swirl = t * 9 + time * 1.5 + tubSpd[i] * 3;
        const churn = 1 + 0.18 * Math.sin(time * 3 + i * 0.3);
        const rr = tubR[i] * TUBING_R * (t > 0.72 ? 0.5 : churn); // necks down through bore
        tp[i * 3] = off.x + Math.cos(tubA[i] + swirl) * rr;
        tp[i * 3 + 1] = y;
        tp[i * 3 + 2] = off.y + Math.sin(tubA[i] + swirl) * rr;
        // color by temperature + local speed (fast => white-hot)
        const sp01 = Math.min((localSpeed / flow - 0.6) / 3, 1);
        fluidColor(temp, sp01, tmp);
        const bright = 0.55 + 0.45 * (1 - t) + 0.3 * sp01;
        tc[i * 3] = tmp.r * bright; tc[i * 3 + 1] = tmp.g * bright; tc[i * 3 + 2] = tmp.b * bright;
      }
      tub.geometry.attributes.position.needsUpdate = true;
      tub.geometry.attributes.color.needsUpdate = true;

      // --- formation particles: colorful dispersing jet when sealing squeeze ---
      const squeeze = energized && sealing && diff > 200;
      const fp = form.geometry.attributes.position.array as Float32Array;
      const fc = form.geometry.attributes.color.array as Float32Array;
      for (let i = 0; i < N_FORM; i++) {
        if (squeeze) {
          fY[i] += flow * fSpd[i] * dt * 0.5;
          if (fY[i] > 1) { fY[i] = 0; fR[i] = Math.random(); }
        }
        const yy = fY[i];
        const y = Y_PACK - 0.9 - yy * (Y_PACK - 0.9 - Y_BOT);
        const spread = 0.15 + yy * (CASING_R + 0.7);
        const ang = fA[i] + yy * 3 + time * 0.6;
        fp[i * 3] = Math.cos(ang) * fR[i] * spread;
        fp[i * 3 + 1] = y;
        fp[i * 3 + 2] = Math.sin(ang) * fR[i] * spread;
        fluidColor(temp, squeeze ? (1 - yy) * 0.6 : 0, tmp);
        const a = squeeze ? (1 - yy) * 1.1 : 0.06;
        fc[i * 3] = tmp.r * a; fc[i * 3 + 1] = tmp.g * a; fc[i * 3 + 2] = tmp.b * a;
      }
      form.geometry.attributes.position.needsUpdate = true;
      form.geometry.attributes.color.needsUpdate = true;

      controls.update();
      renderer.render(scene, camera);
      if (frame % 15 === 0) setHud(snapRef.current);
    };
    animate();

    const onResize = () => {
      camera.aspect = mount.clientWidth / mount.clientHeight;
      camera.updateProjectionMatrix();
      renderer.setSize(mount.clientWidth, mount.clientHeight);
    };
    window.addEventListener("resize", onResize);
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);

    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("resize", onResize);
      window.removeEventListener("keydown", onKey);
      controls.dispose();
      renderer.dispose();
      mount.removeChild(renderer.domElement);
    };
  }, []);

  const s = hud;
  const wiPsi = whatif ?? Math.round(s?.surface.tubing_surface_psi ?? 0);
  const setWi = (v: number) => { setWhatif(v); api.setpoints({ tubing_surface_psi: v }); };
  return (
    <div className="modal3d">
      <div className="modal3d-canvas" ref={mountRef} />
      <div className="modal3d-hud">
        <div className="hud-title">YANKCO 3D · FLUID DYNAMICS</div>
        {s && (
          <>
            <HudRow k="Phase" v={s.phase} />
            <HudRow k="Differential" v={`${s.downhole.differential_psi.toFixed(0)} psi`} />
            <HudRow k="Tubing P" v={`${s.downhole.tubing_pressure_psi.toFixed(0)} psi`} />
            <HudRow k="Tubing temp" v={`${s.downhole.tubing_temp_avg_f.toFixed(0)} °F`} />
            <HudRow k="Element" v={s.packer.energized ? (s.packer.sealing ? "SEALING" : "SEAL LOSS") : "not set"}
              c={s.packer.energized ? (s.packer.sealing ? "#21c07a" : "#ff4d4f") : "#7c8b9c"} />
            <HudRow k="Buckling NP" v={s.tubing.fictitious_force_lbf > 0 ? `${s.tubing.neutral_point_ft.toFixed(0)} ft` : "none"} />
            <HudRow k="Axial load" v={`${s.tubing.packer_axial_force_lbf.toFixed(0)} lbf`} />
            <HudRow k="Envelope util" v={`${(s.packer.pressure_utilization * 100).toFixed(0)}% of MWP`}
              c={s.packer.pressure_utilization >= 1 ? "#ff5470" : s.packer.pressure_utilization > 0.9 ? "#ff9800" : "#21c07a"} />
          </>
        )}
        <div className="hud-whatif">
          <div className="wi-top"><span>What-if · Tubing surface P</span><b>{wiPsi.toLocaleString()} psi</b></div>
          <input type="range" min={0} max={12000} step={100} value={wiPsi}
            onChange={(e) => setWi(Number(e.target.value))} />
          <div className="wi-hint">drag to drive the twin — watch the flow, profiles & AI Guardian react</div>
          <div className="wi-hint">tube glows red where the differential (Δp) exceeds the packer MWP envelope</div>
        </div>
        <div className="hud-hint">drag to orbit · scroll to zoom · Esc / ✕ to close</div>
      </div>

      {s?.physics && <Profiler p={s.physics} mwp={s.envelope.max_working_pressure_psi} />}

      <div className="modal3d-timeline">
        <div className="tl-title">◷ Event Timeline</div>
        <div className="tl-list">
          {events.length === 0 && <div className="tl-empty">watching for events…</div>}
          {events.map((e, i) => (
            <div key={i} className="tl-row">
              <span className="tl-dot" style={{ background: e.color }} />
              <span className="tl-t">{e.t.toFixed(0)}s</span>
              <span className="tl-txt">{e.text}</span>
            </div>
          ))}
        </div>
      </div>

      <button className="modal3d-close" onClick={onClose}>✕</button>
    </div>
  );
}

interface TLEvent { t: number; kind: "phase" | "ai" | "alarm" | "info"; text: string; color: string }

// ---- depth profiler: pressure / temperature / axial-load vs depth ----------
function Profiler({ p, mwp }: { p: DepthProfiles; mwp: number }) {
  return (
    <div className="modal3d-profiler">
      <div className="prof-title">DEPTH PROFILER · 0 → {p.tvd_ft.toFixed(0)} ft</div>
      <VProfile label="Pressure" unit="psi" depth={p.depth_ft}
        series={[
          { data: p.pressure_tubing_psi, color: "#4fc3f7", name: "Tubing" },
          { data: p.pressure_annulus_psi, color: "#7c8b9c", name: "Annulus" },
        ]}
        diffEnvelope={{ limit: mwp, label: "MWP" }} />
      <VProfile label="Temperature" unit="°F" depth={p.depth_ft}
        series={[
          { data: p.temp_fluid_f, color: "#d4a373", name: "Fluid" },
          { data: p.temp_geothermal_f, color: "#5a6a7e", name: "Geotherm" },
        ]} />
      <VProfile label="Axial load" unit="lbf" depth={p.depth_ft}
        series={[{ data: p.axial_force_lbf, color: "#4caf50", name: "Axial" }]}
        markerDepth={p.neutral_point_ft > 0 ? p.tvd_ft - p.neutral_point_ft : undefined} />
    </div>
  );
}

function VProfile({ label, unit, depth, series, diffEnvelope, markerDepth }: {
  label: string; unit: string; depth: number[];
  series: { data: number[]; color: string; name: string }[];
  diffEnvelope?: { limit: number; label: string };
  markerDepth?: number;
}) {
  const W = 150, H = 120, PAD = 4;
  const allV = series.flatMap((s) => s.data);
  let lo = Math.min(...allV), hi = Math.max(...allV);
  if (hi - lo < 1e-6) hi = lo + 1;
  const maxD = depth[depth.length - 1] || 1;
  const xOf = (v: number) => PAD + ((v - lo) / (hi - lo)) * (W - 2 * PAD);
  const yOf = (d: number) => PAD + (d / maxD) * (H - 2 * PAD);
  const path = (data: number[]) =>
    data.map((v, i) => `${i ? "L" : "M"}${xOf(v).toFixed(1)},${yOf(depth[i]).toFixed(1)}`).join("");

  // depth intervals where |tubing − annulus| exceeds the packer MWP envelope —
  // the same |Δp|/MWP utilization the physics engine and AI Guardian use.
  const overBands: { d0: number; d1: number }[] = [];
  if (diffEnvelope && series.length >= 2) {
    const a = series[0].data, b = series[1].data;
    let start = -1;
    for (let i = 0; i < depth.length; i++) {
      const over = Math.abs((a[i] ?? 0) - (b[i] ?? 0)) > diffEnvelope.limit;
      if (over && start < 0) start = i;
      if (start >= 0 && (!over || i === depth.length - 1)) {
        overBands.push({ d0: depth[start], d1: depth[over ? i : i - 1] });
        start = -1;
      }
    }
  }
  const overFrac = diffEnvelope
    ? Math.round((overBands.reduce((a, b) => a + (b.d1 - b.d0), 0) / maxD) * 100)
    : 0;

  return (
    <div className="vprof">
      <div className="vp-head">
        <span>{label}{overBands.length > 0 && <span className="vp-warn"> ⚠ {overFrac}% Δp&gt;{diffEnvelope!.label}</span>}</span>
        <span className="vp-unit">{unit}</span>
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} className="vp-svg">
        {overBands.map((b, i) => (
          <rect key={`ob${i}`} x={PAD} y={yOf(b.d0)} width={W - 2 * PAD}
            height={Math.max(1, yOf(b.d1) - yOf(b.d0))} fill="rgba(255,23,68,0.16)" />
        ))}
        {markerDepth !== undefined && markerDepth >= 0 && markerDepth <= maxD && (
          <line x1={PAD} y1={yOf(markerDepth)} x2={W - PAD} y2={yOf(markerDepth)}
            stroke="#ff9800" strokeWidth="1" strokeDasharray="2 2" opacity="0.8" />
        )}
        {series.map((s, i) => (
          <path key={i} d={path(s.data)} fill="none" stroke={s.color} strokeWidth="1.6" />
        ))}
      </svg>
      <div className="vp-legend">
        {series.map((s) => (
          <span key={s.name}><i style={{ background: s.color }} />{s.name}</span>
        ))}
        {markerDepth !== undefined && <span><i style={{ background: "#ff9800" }} />neutral pt</span>}
        {overBands.length > 0 && <span><i style={{ background: "rgba(255,23,68,0.6)" }} />Δp&gt;{diffEnvelope!.label}</span>}
      </div>
    </div>
  );
}

function HudRow({ k, v, c }: { k: string; v: string; c?: string }) {
  return (
    <div className="hud-row">
      <span>{k}</span>
      <b style={{ color: c || "#d6e0ea" }}>{v}</b>
    </div>
  );
}

let _sprite: THREE.Texture | null = null;
function sprite(): THREE.Texture {
  if (_sprite) return _sprite;
  const c = document.createElement("canvas");
  c.width = c.height = 64;
  const g = c.getContext("2d")!;
  const grad = g.createRadialGradient(32, 32, 0, 32, 32, 32);
  grad.addColorStop(0, "rgba(255,255,255,1)");
  grad.addColorStop(0.35, "rgba(255,255,255,0.7)");
  grad.addColorStop(1, "rgba(255,255,255,0)");
  g.fillStyle = grad;
  g.fillRect(0, 0, 64, 64);
  _sprite = new THREE.CanvasTexture(c);
  return _sprite;
}
