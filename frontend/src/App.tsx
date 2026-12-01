import { useState } from "react";
import { useTelemetry } from "./lib/useTelemetry";
import { useDemo } from "./lib/useDemo";
import { api, setLlmConfig } from "./lib/api";
import { LlmSettings, providerLabel } from "./components/LlmSettings";
import { useCamposData } from "./lib/camposStore";
import { CommandPanel } from "./components/CommandPanel";
import { KPIStrip } from "./components/KPIStrip";
import { TrendChart } from "./components/TrendChart";
import { WellboreSchematic } from "./components/WellboreSchematic";
import { PackerIntegrity } from "./components/PackerIntegrity";
import { AlarmPanel } from "./components/AlarmPanel";
import { Copilot } from "./components/Copilot";
import { Wellbore3D } from "./components/Wellbore3D";
import { PressureTestModal } from "./components/PressureTestModal";
import { YankcoCaseStudy } from "./components/YankcoCaseStudy";
import { YankcoDrilling } from "./components/YankcoDrilling";
import { AiAdvisor } from "./components/AiAdvisor";
import { AiCouncil } from "./components/AiCouncil";
import { AiMemory } from "./components/AiMemory";
import { PhoenixInversion } from "./components/PhoenixInversion";
import { PrintReport } from "./components/PrintReport";
import { LandingPage } from "./components/LandingPage";
import { ReservoirIntelligence } from "./components/ReservoirIntelligence";

type View = "control" | "yankco" | "yankcolive" | "advisor" | "council" | "memory" | "phoenix";

const TABS: { id: View; label: string }[] = [
  { id: "control", label: "Control Room" },
  { id: "yankcolive", label: "YANKCO Drilling" },
  { id: "advisor", label: "AI Advisor" },
  { id: "council", label: "AI Council" },
  { id: "memory", label: "AI Memory" },
  { id: "phoenix", label: "Phoenix Inversion" },
  { id: "yankco", label: "LOGIX Case Study" },
];

function OperationsApp() {
  const { snap, connected, history, snapRef } = useTelemetry();
  const campos = useCamposData();
  const [copilotMode, setCopilotMode] = useState("offline");
  const [showLlm, setShowLlm] = useState(false);
  const [show3d, setShow3d] = useState(false);
  const [view, setView] = useState<View>("control");
  const [demo, setDemo] = useState(false);
  const [demoStep, setDemoStep] = useState("");
  const [showTest, setShowTest] = useState(false);

  useDemo(snapRef, demo, setDemoStep);



  const critical = snap?.alarms.some((a) => a.level === "critical");
  const exportReport = () => {
    document.title = `YANKCO-drilling-report-${new Date().toISOString().slice(0, 10)}`;
    window.print();
  };

  return (
    <div className="app">
      <header className="header">
        <div className="brand">
          <span className="mark">YANKCO</span>
          <span className="sub">YANKCO Packer · Digital Twin Control Room</span>
        </div>
        <nav className="tabs">
          {TABS.map((t) => (
            <button key={t.id} className={`tab ${view === t.id ? "active" : ""}`}
              onClick={() => setView(t.id)}>
              {t.label}
            </button>
          ))}
          <a className="tab" href="/manual.html" target="_blank" rel="noreferrer"
            title="Guided tour: where each capability is and what proves it">
            User Manual ↗
          </a>
          <button className="tab report-btn" onClick={exportReport}
            title="Export the current telemetry and loaded CSV context as a PDF report.">
            Export PDF
          </button>
          <button className={`tab demo-btn ${demo ? "on" : ""}`}
            onClick={() => { setDemo((d) => !d); setDemoStep(""); }}
            title="Auto-pilot: run the full YANKCO packer workflow + AI Guardian. Off = manual control.">
            {demo ? "◼ DEMO ON" : "▶ DEMO"}
          </button>
        </nav>
        <div className="spacer" />
        <div className="pill">
          <span className={`dot ${connected ? "on" : "off"}`} />
          {connected ? "Live telemetry" : "Reconnecting…"}
        </div>
        <div className="pill" style={{ borderColor: critical ? "var(--crit)" : "var(--border-hi)" }}>
          <span className={`dot ${critical ? "off" : "on"}`} />
          {critical ? "CRITICAL" : "Nominal"}
        </div>
        <button className="pill" type="button" onClick={() => setShowLlm(true)}
          title="Configure your model provider">
          <span className="dot ai" /> Copilot: {providerLabel(copilotMode)} ⚙
        </button>
      </header>

      {showLlm && <LlmSettings currentProvider={copilotMode}
        onClose={() => setShowLlm(false)}
        onApply={(config) => {
          setLlmConfig(config);
          setCopilotMode(config?.provider ?? "offline");
          setShowLlm(false);
        }} />}

      {view === "yankco" && <YankcoCaseStudy />}
      {view === "yankcolive" && <YankcoDrilling />}
      {view === "advisor" && <AiAdvisor />}
      {view === "council" && <AiCouncil />}
      {view === "memory" && <AiMemory />}
      {view === "phoenix" && <PhoenixInversion />}

      {view === "control" && (snap ? (
        <div className="grid">
          <div className="col">
            <CommandPanel s={snap} onPressureTest={() => setShowTest(true)} />
            <PackerIntegrity s={snap} />
          </div>

          <div className="center">
            {demo && (
              <div className="demo-banner">
                <span className="spin">◐</span>
                <span className="tag">DEMO · AUTO-PILOT</span>
                <span className="step">{demoStep || "Starting…"}</span>
                <button className="demo-stop" onClick={() => { setDemo(false); setDemoStep(""); }}>■ Stop</button>
              </div>
            )}
            {snap.ai?.active && (
              <div className="ai-takeover">
                <div className="ai-takeover-row">
                  <span className="robot">🤖</span>
                  <span className="tag">AI CONTROL ENGAGED</span>
                  <span className="thought">{snap.ai.thought}</span>
                  <button className="ai-return" onClick={() => api.releaseAi()}>↩ Return control</button>
                </div>
                {snap.ai.log && snap.ai.log.length > 0 && (
                  <div className="ai-log">
                    {snap.ai.log.slice(-3).map((e, i) => (
                      <div key={i} className="ai-log-line"><span className="mono">t={e.t}s</span> {e.msg}</div>
                    ))}
                  </div>
                )}
              </div>
            )}
            <KPIStrip s={snap} />
            <div className="panel" style={{ minHeight: 0 }}>
              <div className="head"><span>Real-time Trends</span><span className="mono">4 Hz stream</span></div>
              <div className="body" style={{ flex: 1, minHeight: 0 }}>
                <TrendChart h={history} />
              </div>
            </div>
            <div className="panel" style={{ height: 300 }} onDoubleClick={() => setShow3d(true)}
              title="Double-click for 3D fluid-dynamics view">
              <div className="head">
                <span>Wellbore Section</span>
                <span className="mono" style={{ color: "var(--accent-2)", cursor: "pointer" }}
                  onClick={() => setShow3d(true)}>⤢ 3D view</span>
              </div>
              <div className="body" style={{ flex: 1, minHeight: 0 }}>
                <WellboreSchematic s={snap} />
              </div>
            </div>
          </div>

          <div className="col">
            <AlarmPanel alarms={snap.alarms} />
            <Copilot mode={copilotMode} />
          </div>

          {show3d && <Wellbore3D snapRef={snapRef} onClose={() => setShow3d(false)} />}
          {showTest && <PressureTestModal snapRef={snapRef} onClose={() => setShowTest(false)} />}
        </div>
      ) : (
        <div style={{ flex: 1, display: "grid", placeItems: "center", color: "var(--text-dim)" }}>
          Connecting to digital twin…
        </div>
      ))}
      <PrintReport snap={snap} campos={campos} />
    </div>
  );
}

export default function App() {
  const path = window.location.pathname.replace(/\/$/, "") || "/";
  if (path === "/reservoir") return <ReservoirIntelligence />;
  if (path === "/operations" || path === "/app") return <OperationsApp />;
  return <LandingPage />;
}
