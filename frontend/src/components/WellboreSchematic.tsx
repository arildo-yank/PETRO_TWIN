import type { Snapshot } from "../lib/types";

/** Live cross-section of the RTTS packer in casing. Physically honest: fluid
 *  circulates (down tubing, up annulus) while the packer is OPEN and stops /
 *  isolates the lower annulus once the element SEALS. Reacts to phase, seal,
 *  slip engagement, differential, envelope utilisation, rotation and buckling. */
export function WellboreSchematic({ s }: { s: Snapshot }) {
  const W = 260;
  const H = 520;
  const cx = W / 2;
  const casingL = cx - 70;
  const casingR = cx + 70;
  const tubR = 22;

  const energized = s.packer.energized;
  const sealing = s.packer.sealing;
  const buckling = s.tubing.fictitious_force_lbf > 0 && energized;
  const diff = s.downhole.differential_psi;
  const rpm = s.surface.rotation_rpm;
  const util = s.packer.pressure_utilization ?? 0;

  const packerY = 350;
  const yTop = 44;
  const yBot = H - 40;             // 480
  const packBot = packerY + 70;    // 420

  // element expands to casing wall when energized
  const elemW = energized ? 72 : 30;

  // Fluid circulates only while the packer is NOT sealing (open path).
  const circulating = !sealing;
  const flowDur = `${Math.max(0.55, 2.2 - rpm / 55).toFixed(2)}s`;

  // Seal-state colour, keyed to envelope utilisation (matches the 3D view / HUD).
  let glow = "#21c07a";
  let sealCls = "ok";
  if (energized && sealing) {
    if (util >= 1) { glow = "#ff4d4f"; sealCls = "crit"; }
    else if (util >= 0.9) { glow = "#f5a623"; sealCls = "warn"; }
  } else if (energized && !sealing) {
    glow = "#ff4d4f"; sealCls = "crit";
  } else { glow = "#5a6a7d"; sealCls = "idle"; }

  const elemFill = !energized ? "#333c48" : sealing ? "#123a24" : "#3a1414";

  // buckling wiggle path for the tubing between neutral point and packer
  const wig = (x0: number) => {
    if (!buckling) return `M ${x0} 60 L ${x0} ${packerY}`;
    let d = `M ${x0} 60 L ${x0} 210`;
    for (let y = 210; y <= packerY; y += 20) {
      const amp = ((y - 210) / (packerY - 210)) * 10;
      const off = Math.sin(y / 14) * amp;
      d += ` L ${x0 + off} ${y}`;
    }
    return d;
  };

  const pressColor = (p: number, max: number) => {
    const f = Math.min(p / max, 1);
    return `rgba(${Math.round(40 + f * 180)}, ${Math.round(90 - f * 40)}, ${Math.round(60 - f * 30)}, 0.22)`;
  };

  // joint depths for the tubing string (visual scale / depth cue)
  const tubJoints = [100, 160, 220, 280];
  const casJoints = [70, 140, 210, 280, 350, 430];

  // flow streams
  const tubStreams = [cx - 11, cx, cx + 11];
  const annStreams = [cx - 46, cx + 46];

  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="wellbore" preserveAspectRatio="xMidYMid meet">
      <defs>
        <linearGradient id="wbSteel" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" stopColor="#3a4757" />
          <stop offset="0.5" stopColor="#8ea2b6" />
          <stop offset="1" stopColor="#33404e" />
        </linearGradient>
        <linearGradient id="wbTubSteel" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" stopColor="#6b7c8f" />
          <stop offset="0.5" stopColor="#cdd9e5" />
          <stop offset="1" stopColor="#5a6b7d" />
        </linearGradient>
        <linearGradient id="wbDepth" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#0b1119" />
          <stop offset="1" stopColor="#05080d" />
        </linearGradient>
        <radialGradient id="wbVign" cx="0.5" cy="0.42" r="0.75">
          <stop offset="0.6" stopColor="#000" stopOpacity="0" />
          <stop offset="1" stopColor="#000" stopOpacity="0.45" />
        </radialGradient>
        <pattern id="wbForm" width="9" height="9" patternTransform="rotate(45)" patternUnits="userSpaceOnUse">
          <rect width="9" height="9" fill="#171009" />
          <line x1="0" y1="0" x2="0" y2="9" stroke="#3c2c19" strokeWidth="1.6" />
        </pattern>
        <filter id="wbGlow" x="-60%" y="-60%" width="220%" height="220%">
          <feGaussianBlur stdDeviation="3.4" />
        </filter>
        <marker id="arrowD" markerWidth="7" markerHeight="7" refX="3.5" refY="3.5" orient="auto">
          <path d="M0,0 L7,3.5 L0,7 Z" fill="#ff8a80" />
        </marker>
        <marker id="arrowU" markerWidth="7" markerHeight="7" refX="3.5" refY="3.5" orient="auto">
          <path d="M0,0 L7,3.5 L0,7 Z" fill="#82b1ff" />
        </marker>
      </defs>

      {/* depth background + vignette */}
      <rect x="0" y="0" width={W} height={H} fill="url(#wbDepth)" />

      {/* formation below the packer (reservoir) */}
      <rect x={casingL} y={packBot} width={casingR - casingL} height={yBot - packBot} fill="url(#wbForm)" opacity="0.9" />
      {/* perforations into the formation */}
      {[packBot + 18, packBot + 34, packBot + 50].map((py) => (
        <g key={py} stroke={sealing ? "#c79a6b" : "#6a5030"} strokeWidth="1.6">
          <line x1={casingL} y1={py} x2={casingL + 12} y2={py} />
          <line x1={casingR} y1={py} x2={casingR - 12} y2={py} />
        </g>
      ))}

      {/* annulus fluid column (pressure-tinted) */}
      <rect x={casingL} y={yTop} width={casingR - casingL} height={yBot - yTop}
        fill={pressColor(s.downhole.annulus_pressure_psi, 15000)} />
      {/* isolated lower-annulus band when sealing (trapped pressure) */}
      {sealing && (
        <rect x={casingL} y={packBot} width={casingR - casingL} height={yBot - packBot}
          fill={util >= 1 ? "rgba(255,77,79,.16)" : "rgba(245,166,35,.12)"} />
      )}

      {/* animated annulus flow (UP) — only while circulating */}
      {circulating && annStreams.map((x) => (
        <line key={"a" + x} x1={x} y1={packBot} x2={x} y2={yTop}
          className="wb-flow up" style={{ animationDuration: flowDur }}
          stroke="#caa16a" strokeWidth="2.6" strokeLinecap="round" />
      ))}

      {/* casing walls (steel) + collars */}
      <rect x={casingL - 4} y={30} width={4} height={H - 60} fill="url(#wbSteel)" />
      <rect x={casingR} y={30} width={4} height={H - 60} fill="url(#wbSteel)" />
      {casJoints.map((jy) => (
        <g key={"cj" + jy} stroke="#212c38" strokeWidth="2">
          <line x1={casingL - 4} y1={30 + jy} x2={casingL} y2={30 + jy} />
          <line x1={casingR} y1={30 + jy} x2={casingR + 4} y2={30 + jy} />
        </g>
      ))}

      {/* tubing bore fluid (pressure-tinted) */}
      <rect x={cx - tubR + 3} y={yTop} width={2 * tubR - 6} height={packerY - yTop}
        fill={pressColor(s.downhole.tubing_pressure_psi, 15000)} />

      {/* animated tubing flow (DOWN while circulating; static shimmer when sealed/testing) */}
      {tubStreams.map((x) => (
        <line key={"t" + x} x1={x} y1={yTop} x2={x} y2={packerY - 6}
          className={circulating ? "wb-flow" : "wb-flow static"}
          style={{ animationDuration: flowDur }}
          stroke="#4fc3f7" strokeWidth="2.4" strokeLinecap="round" />
      ))}

      {/* tubing string walls (buckled if applicable) */}
      <path d={wig(cx - tubR)} fill="none" stroke="url(#wbTubSteel)" strokeWidth={3.4} />
      <path d={wig(cx + tubR)} fill="none" stroke="url(#wbTubSteel)" strokeWidth={3.4} />
      {/* tubing collars */}
      {!buckling && tubJoints.map((jy) => (
        <rect key={"tj" + jy} x={cx - tubR - 2} y={jy} width={2 * tubR + 4} height={4} rx={1}
          fill="#7c8da0" fillOpacity="0.9" />
      ))}

      {/* seal contact glow to casing wall (when sealing) */}
      {energized && sealing && (
        <rect x={cx - elemW / 2} y={packerY + 24} width={elemW} height={22} rx={4}
          fill={glow} filter="url(#wbGlow)"
          className={`wb-seal ${sealCls}`} />
      )}

      {/* packer body */}
      <rect x={cx - 26} y={packerY} width={52} height={70} rx={4} fill="#2a3441" stroke="#5a6e84" strokeWidth={1.5} />
      <rect x={cx - 26} y={packerY} width={6} height={70} fill="#3d4a5a" opacity="0.7" />
      {/* through bore */}
      <rect x={cx - 8} y={packerY} width={16} height={70} fill="#0a0e14" />

      {/* upper slips */}
      {[0, 1].map((i) => (
        <polygon key={i}
          points={
            i === 0
              ? `${cx - 26},${packerY + 6} ${cx - 26 - (energized ? 18 : 4)},${packerY + 14} ${cx - 26},${packerY + 22}`
              : `${cx + 26},${packerY + 6} ${cx + 26 + (energized ? 18 : 4)},${packerY + 14} ${cx + 26},${packerY + 22}`
          }
          fill={energized ? "#d8b24a" : "#556"} stroke="#000" strokeWidth={0.5} />
      ))}

      {/* packing element */}
      <rect x={cx - elemW / 2} y={packerY + 26} width={elemW} height={18} rx={3}
        fill={elemFill} stroke={glow} strokeWidth={1.8} />

      {/* lower hydraulic holddown slips */}
      {[0, 1].map((i) => (
        <polygon key={"h" + i}
          points={
            i === 0
              ? `${cx - 26},${packerY + 48} ${cx - 26 - (energized ? 18 : 4)},${packerY + 56} ${cx - 26},${packerY + 64}`
              : `${cx + 26},${packerY + 48} ${cx + 26 + (energized ? 18 : 4)},${packerY + 56} ${cx + 26},${packerY + 64}`
          }
          fill={energized ? "#d8b24a" : "#556"} stroke="#000" strokeWidth={0.5} />
      ))}

      {/* differential arrow (pump-up when diff>0) */}
      {energized && Math.abs(diff) > 200 && (
        <g>
          <line x1={cx} y1={packerY + 92} x2={cx} y2={packerY + (diff > 0 ? 74 : 110)}
            stroke={diff > 0 ? "#ff8a80" : "#82b1ff"} strokeWidth={2.6}
            markerEnd={diff > 0 ? "url(#arrowD)" : "url(#arrowU)"} />
          <text x={cx + 12} y={packerY + 94} fill={diff > 0 ? "#ff8a80" : "#82b1ff"}
            fontSize={9} fontFamily="monospace">{Math.abs(diff).toFixed(0)} psi</text>
        </g>
      )}

      <rect x="0" y="0" width={W} height={H} fill="url(#wbVign)" pointerEvents="none" />

      {/* rotation indicator + torque ring */}
      {rpm > 1 && (
        <g>
          <g className="wb-rotor" style={{ transformOrigin: `${cx}px 20px` }}>
            <circle cx={cx} cy={20} r={12} fill="none" stroke="#f5a623" strokeWidth="2"
              strokeDasharray="4 6" opacity="0.8" />
          </g>
          <text x={cx} y={44} textAnchor="middle" fill="#f5a623" fontSize={10} fontFamily="monospace">
            {rpm.toFixed(0)} rpm · {s.surface.accumulated_turns.toFixed(1)} turns
          </text>
        </g>
      )}

      {/* seal status pill */}
      <g>
        <rect x={cx - 34} y={packerY + 78} width={68} height={15} rx={7.5}
          fill={sealing ? (util >= 1 ? "rgba(255,77,79,.18)" : util >= 0.9 ? "rgba(245,166,35,.18)" : "rgba(33,192,122,.16)") : "rgba(90,106,125,.16)"}
          stroke={glow} strokeWidth="1" opacity={energized ? 1 : 0.6} />
        <text x={cx} y={packerY + 88} textAnchor="middle" fill={glow} fontSize={8.5} fontFamily="monospace">
          {!energized ? "OPEN" : sealing ? `SEAL ${(util * 100).toFixed(0)}%` : "NO SEAL"}
        </text>
      </g>

      {/* labels */}
      <text x={8} y={70} fill="#7c8b9c" fontSize={9} fontFamily="monospace">Annulus</text>
      <text x={8} y={packerY - 8} fill="#7c8b9c" fontSize={9} fontFamily="monospace">Tubing</text>
      <text x={casingR - 50} y={packerY + 40} fill="#8ea2b6" fontSize={9} fontFamily="monospace">YANKCO</text>
      <text x={casingL + 4} y={packBot + 14} fill="#6a5030" fontSize={8} fontFamily="monospace">Formation</text>
      <text x={cx} y={H - 12} textAnchor="middle" fill="#7c8b9c" fontSize={9} fontFamily="monospace">
        {s.downhole.tvd_ft.toFixed(0)} ft · {s.downhole.bht_f.toFixed(0)}°F BHT
      </text>
      {buckling && (
        <text x={cx - 60} y={205} fill="#f5a623" fontSize={8} fontFamily="monospace">
          NP {s.tubing.neutral_point_ft.toFixed(0)} ft
        </text>
      )}
    </svg>
  );
}
