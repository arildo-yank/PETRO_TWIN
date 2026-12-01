/** Reference case study used as the engineering benchmark for the YANKCO demo.
 * This tab is deliberately explicit about provenance and intellectual property:
 * the linked PDFs are public Halliburton case studies cited nominatively as a
 * benchmark; YANKCO is an original, independent implementation. */

const RESULTS = [
  { value: "97%", label: "of the 8½\" hole drilled with autonomous steering", src: "Dulang" },
  { value: "32%", label: "faster on-bottom ROP vs. offset wells", src: "Dulang" },
  { value: "84", label: "closed-loop steering commands executed on-bottom", src: "Dulang" },
  { value: "14 h", label: "of rig time saved (USD 122,500)", src: "Dulang" },
  { value: "33%", label: "ROP increase in the Colombia AI benchmark case", src: "Colombia" },
  { value: "15–45%", label: "casing & liner running-speed improvement", src: "Colombia" },
];

const STACK = [
  {
    name: "LOGIX™ Autonomous Drilling Platform",
    desc: "AI-driven autonomous drilling platform with physics-based ML algorithms. It references digital twins from a global database to compute the directional tendency ahead of the bit, adapting in real time to the formation, bit interaction, and BHA forces.",
  },
  {
    name: "Geo-Span™ Downlinking System",
    desc: "Downlinking system that generates and sends commands downhole in real time, giving additional 3D steering control without stopping drilling.",
  },
  {
    name: "iCruise™ Intelligent RSS",
    desc: "Intelligent rotary steerable system that precisely executes the autonomous closed-loop on-bottom steering.",
  },
];

const ATTRIBUTION = [
  {
    h: "Trademarks",
    p: "LOGIX™, iCruise™, Geo-Span™ and Halliburton® are trademarks of Halliburton Energy Services, Inc. They are used here nominatively — only to identify the referenced technology. No ownership, affiliation, or trademark right is claimed by YANKCO.",
  },
  {
    h: "Source material & fair use",
    p: "The linked documents are Halliburton's own publicly published case studies. They are cited as an engineering benchmark for learning and portfolio demonstration. They are not resold, re-branded, or presented as original YANKCO work.",
  },
  {
    h: "Independent implementation",
    p: "YANKCO's simulator, physics engine, AI memory and PyTorch model are original code written from scratch. No Halliburton proprietary source code, software, algorithm or confidential data was used, reverse-engineered, or reproduced.",
  },
  {
    h: "Attribution of figures",
    p: "Every performance figure on this page (97%, 32%, 84 commands, 33%, 15–45%, USD 122,500…) is as reported in the cited public case studies and is credited to Halliburton — never claimed as a YANKCO result.",
  },
];

const SOURCES = [
  {
    n: "01",
    title: "Using Artificial Intelligence to Redevelop a Declining Brownfield",
    meta: "Halliburton · Petronas Dulang field · LOGIX autonomous steering · Case study H014371",
    href: "/logix_case_study.pdf",
    cta: "Open Dulang PDF",
  },
  {
    n: "02",
    title: "Autonomous Drilling — Colombia AI benchmark case",
    meta: "Halliburton · reports 33% ROP increase and 15–45% casing/liner running-speed improvement",
    href: "/colombia_ai_case_study.pdf",
    cta: "Open Colombia AI PDF",
  },
  {
    n: "03",
    title: "RTTS Packer — product datasheet",
    meta: "Halliburton · ref. H08344 · used to parametrize the simulated packer envelope (MWP, tensile rating)",
    href: "/rtts_packer_datasheet.pdf",
    cta: "Open RTTS datasheet",
  },
];

export function YankcoCaseStudy() {
  return (
    <div className="case-study">
      <div className="cs-hero panel">
        <div className="cs-hero-top">
          <div className="cs-kicker">REFERENCE CASE STUDY · BENCHMARK SOURCE</div>
          <span className="cs-seal">PUBLIC · H014371</span>
        </div>
        <h1>Using Artificial Intelligence to Redevelop a Declining Brownfield</h1>
        <p className="cs-sub">
          This page documents the <b>engineering basis</b> for the YANKCO portfolio
          simulator. The performance figures and technology below come from
          Halliburton's <b>public</b> LOGIX case-study material, cited here as a
          benchmark. YANKCO is an <b>independent demo implementation</b> — not
          affiliated with, sponsored by, or endorsed by Halliburton, and it
          reproduces none of Halliburton's proprietary software.
        </p>
        <div className="cs-actions">
          <a className="btn" href="/logix_case_study.pdf" target="_blank" rel="noreferrer">Open Dulang PDF ↗</a>
          <a className="btn" href="/colombia_ai_case_study.pdf" target="_blank" rel="noreferrer">Open Colombia AI PDF ↗</a>
          <button className="btn accent" onClick={() => window.print()}>Export PDF Report</button>
        </div>
      </div>

      <div className="cs-block-title">Reported outcomes <span>— as published in the cited Halliburton case studies</span></div>
      <div className="cs-results">
        {RESULTS.map((r) => (
          <div key={r.label} className="kpi ok cs-kpi">
            <span className="cs-kpi-src">{r.src}</span>
            <div className="value" style={{ fontSize: 26 }}>{r.value}</div>
            <div className="label" style={{ marginTop: 4, textTransform: "none", letterSpacing: 0 }}>{r.label}</div>
          </div>
        ))}
      </div>

      <div className="cs-columns">
        <div className="panel">
          <div className="head"><span><i className="cs-num">01</i> Challenge</span></div>
          <div className="body cs-text">
            <ul>
              <li>Redevelop underperforming brownfield oil wells efficiently and at minimal cost — two producers and one water injector, on a whipstock sidetrack from the donor well's casing.</li>
              <li>Follow a complex 3D well plan with a high directional difficulty index (DDI) to reach multi-stacked reservoir sands.</li>
              <li>Avoid neighboring wells in close proximity on a congested multi-well pad.</li>
            </ul>
          </div>
        </div>

        <div className="panel">
          <div className="head"><span><i className="cs-num">02</i> Solution — Engineering AI</span></div>
          <div className="body cs-text">
            {STACK.map((s) => (
              <div key={s.name} className="cs-tech">
                <b>{s.name}</b>
                <p>{s.desc}</p>
              </div>
            ))}
          </div>
        </div>

        <div className="panel">
          <div className="head"><span><i className="cs-num">03</i> Execution &amp; Outcome</span></div>
          <div className="body cs-text">
            <ul>
              <li>The well tracked the plan precisely — positioned <b>1.01 m below</b> and <b>0.24 m left</b> of plan, "practically painting over" the trajectory.</li>
              <li><b>97%</b> of the section steered by the LOGIX platform, <b>80% fully autonomously</b>; after the manual kick-off at 843 m, no human intervention through to TD at 2,159 m.</li>
              <li><b>86 closed-loop commands</b> sent through Geo-Span to the iCruise RSS, with <b>84 executed on-bottom cleanly</b>.</li>
              <li>On-bottom ROP <b>32% faster</b> than the campaign's two previous wells; <b>14 rig hours</b> (USD 122,500) saved.</li>
              <li>Pre-drill well engineering and BHA analysis surfaced risks from offset data, securing iCruise directional performance in the 8½" hole.</li>
            </ul>
          </div>
        </div>
      </div>

      <div className="cs-lower">
        <div className="panel cs-attribution">
          <div className="head"><span>⚖ Attribution, Trademarks &amp; Fair Use</span></div>
          <div className="body">
            <div className="cs-attr-grid">
              {ATTRIBUTION.map((a) => (
                <div key={a.h} className="cs-attr">
                  <b>{a.h}</b>
                  <p>{a.p}</p>
                </div>
              ))}
            </div>
          </div>
        </div>

        <div className="panel cs-sources-panel">
          <div className="head"><span>Source documents</span></div>
          <div className="body">
            {SOURCES.map((s) => (
              <div key={s.n} className="cs-source">
                <span className="cs-source-n">{s.n}</span>
                <div className="cs-source-body">
                  <b>{s.title}</b>
                  <span className="cs-source-meta">{s.meta}</span>
                  <a className="cs-source-link" href={s.href} target="_blank" rel="noreferrer">{s.cta} ↗</a>
                </div>
              </div>
            ))}
            <p className="cs-source-note">
              Documents are the copyright of their respective owners and are linked for reference only.
            </p>
          </div>
        </div>
      </div>

      <div className="cs-legal">
        YANKCO Packer · Digital Twin Control Room is a personal, non-commercial portfolio project.
        It summarizes public Halliburton LOGIX / autonomous-drilling case studies (including the Colombia AI case)
        strictly for learning and benchmarking. All other functionality — the simulated workflow, physics engine,
        AI memory, PyTorch success model, CSV loading, drilling forecast, geo relief and PDF export — is original YANKCO work.
      </div>
    </div>
  );
}
