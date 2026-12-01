import { SiteNav } from "./SiteNav";

const capabilities = [
  ["01", "Physics-based operations", "A live well and packer twin grounded in hydrostatics, tubing mechanics and operating envelopes."],
  ["02", "Reservoir intelligence", "Connect core, logs and seismic to predict properties from pore scale to the full field."],
  ["03", "Explainable industrial AI", "AI advisors reason over engineering context, expose evidence and keep deterministic safety gates in control."],
];

export function LandingPage() {
  return (
    <main className="marketing-page">
      <SiteNav current="home" />
      <section className="hero">
        <div className="hero-copy">
          <div className="eyebrow"><span /> RESERVOIR-TO-WELL DIGITAL TWIN</div>
          <h1>See the subsurface.<br /><em>Steer the operation.</em></h1>
          <p>One industrial intelligence layer connecting reservoir characterization, real-time well physics and decision-grade AI.</p>
          <div className="hero-actions">
            <a className="primary-action" href="/operations">Open Operations Twin <span>→</span></a>
            <a className="secondary-action" href="/reservoir">Explore Reservoir Intelligence</a>
          </div>
          <div className="proof-row">
            <div><strong>4 Hz</strong><span>Live telemetry</span></div>
            <div><strong>5 scales</strong><span>Integrated geology</span></div>
            <div><strong>24/7</strong><span>AI surveillance</span></div>
          </div>
        </div>
        <div className="hero-visual" aria-label="Reservoir to well system visualization">
          <div className="visual-status"><span /> SYSTEM ONLINE <b>FIELD 07</b></div>
          <div className="earth-layer layer-1" /><div className="earth-layer layer-2" /><div className="earth-layer layer-3" />
          <div className="well-line"><i /><i /><i /></div>
          <div className="scan-ring r1" /><div className="scan-ring r2" />
          <div className="visual-card vc-a"><small>POROSITY MODEL</small><b>23.8%</b><span>▲ 1.4%</span></div>
          <div className="visual-card vc-b"><small>PACKER STATUS</small><b>NOMINAL</b><span>8,420 psi</span></div>
          <div className="depth-scale"><span>0 m</span><span>2,400 m</span><span>4,800 m</span></div>
          <div className="visual-caption">LIVE ASSET MODEL <b>06 AUG 2026 · 14:32:08</b></div>
        </div>
      </section>

      <section className="capabilities">
        <div className="section-kicker">A CONNECTED DECISION SYSTEM</div>
        <div className="section-title"><h2>From seismic signal<br />to operational action.</h2><p>The platform closes the loop between what the reservoir is, what the well is doing and what the team should do next.</p></div>
        <div className="cap-grid">
          {capabilities.map(([n, title, body]) => <article key={n}><span>{n}</span><div className="cap-icon">{n === "01" ? "⌁" : n === "02" ? "◫" : "✦"}</div><h3>{title}</h3><p>{body}</p><a href={n === "02" ? "/reservoir" : "/operations"}>Explore capability →</a></article>)}
        </div>
      </section>

      <section className="workflow-strip">
        <span>CORE & CT</span><i>→</i><span>WELL LOGS</span><i>→</i><span>SEISMIC</span><i>→</i><span>DIGITAL TWIN</span><i>→</i><span>DECISION AI</span>
      </section>
      <footer className="site-footer"><b>YANKCO</b><span>Built for complex assets and consequential decisions.</span><small>Digital Energy Systems · 2026</small></footer>
    </main>
  );
}
