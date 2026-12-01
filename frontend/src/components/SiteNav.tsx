type SiteNavProps = { current: "home" | "operations" | "reservoir" };

export function SiteNav({ current }: SiteNavProps) {
  return (
    <nav className="site-nav" aria-label="Main navigation">
      <a className="site-logo" href="/">
        <span className="site-logo-mark">Y</span>
        <span><b>YANKCO</b><small>Digital Energy Systems</small></span>
      </a>
      <div className="site-links">
        <a className={current === "home" ? "active" : ""} href="/">Overview</a>
        <a className={current === "operations" ? "active" : ""} href="/operations">Operations Twin</a>
        <a className={current === "reservoir" ? "active" : ""} href="/reservoir">Reservoir Intelligence</a>
      </div>
      <a className="site-launch" href="/operations">Launch platform <span>↗</span></a>
    </nav>
  );
}
