import type { Alarm } from "../lib/types";

export function AlarmPanel({ alarms }: { alarms: Alarm[] }) {
  const order = { critical: 0, warning: 1, info: 2 } as const;
  const sorted = [...alarms].sort((a, b) => order[a.level] - order[b.level]);
  return (
    <div className="panel">
      <div className="head">
        <span>Alarms &amp; Events</span>
        <span className="mono" style={{ color: sorted.some((a) => a.level === "critical") ? "var(--crit)" : "var(--text-dim)" }}>
          {sorted.length} active
        </span>
      </div>
      <div className="body" style={{ overflow: "auto" }}>
        {sorted.length === 0 ? (
          <div className="no-alarms">✓ All parameters within envelope</div>
        ) : (
          sorted.map((a, i) => (
            <div key={i} className={`alarm ${a.level}`}>
              <div className="code">{a.code}</div>
              <div className="msg">{a.msg}</div>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
