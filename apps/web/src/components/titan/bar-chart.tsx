// Single-series column chart rendered as SVG on the server. One hue (identity
// is the title, so no legend), 4px rounded tops anchored to the baseline, a
// recessive grid, per-bar hover tooltips with large hit targets, and a table
// view so values never depend on reading the marks.

export type BarDatum = { label: string; value: number; detail?: string };

function niceMax(max: number) {
  if (max <= 0) return 1;
  const pow = 10 ** Math.floor(Math.log10(max));
  for (const step of [1, 2, 2.5, 5, 10]) if (step * pow >= max) return step * pow;
  return 10 * pow;
}

const fmt = (v: number) => new Intl.NumberFormat("en", { notation: v >= 10000 ? "compact" : "standard" }).format(v);

export function BarChart({ data, unit, height = 180 }: { data: BarDatum[]; unit: string; height?: number }) {
  if (data.length === 0) return <p className="py-10 text-center text-[13px] text-muted">No data in this range.</p>;
  const width = 640;
  const pad = { top: 8, right: 8, bottom: 22, left: 40 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;
  const max = niceMax(Math.max(...data.map((d) => d.value)));
  const slot = plotW / data.length;
  const barW = Math.max(2, Math.min(28, slot - 2));
  const ticks = [0, max / 2, max];
  const labelEvery = Math.ceil(data.length / 8);

  return (
    <div>
      <svg viewBox={`0 0 ${width} ${height}`} className="w-full" role="img" aria-label={`${unit} per day`}>
        {ticks.map((t) => {
          const y = pad.top + plotH - (t / max) * plotH;
          return (
            <g key={t}>
              <line x1={pad.left} x2={width - pad.right} y1={y} y2={y} stroke="var(--color-line)" strokeWidth={1} />
              <text x={pad.left - 6} y={y + 3.5} textAnchor="end" className="fill-subtle text-[10px] tabular-nums">
                {fmt(t)}
              </text>
            </g>
          );
        })}
        {data.map((d, i) => {
          const h = (d.value / max) * plotH;
          const x = pad.left + i * slot + (slot - barW) / 2;
          const y = pad.top + plotH - h;
          const r = Math.min(4, barW / 2, h);
          const path =
            h <= 0
              ? ""
              : `M${x},${pad.top + plotH} V${y + r} Q${x},${y} ${x + r},${y} H${x + barW - r} Q${x + barW},${y} ${x + barW},${y + r} V${pad.top + plotH} Z`;
          return (
            <g key={d.label} className="group">
              <title>{`${d.label}: ${fmt(d.value)} ${unit}${d.detail ? ` (${d.detail})` : ""}`}</title>
              <rect x={pad.left + i * slot} y={pad.top} width={slot} height={plotH} fill="transparent" className="group-hover:fill-[rgb(148_163_184/0.06)]" />
              {path ? <path d={path} fill="var(--color-accent)" className="opacity-85 group-hover:opacity-100" /> : null}
              {i % labelEvery === 0 ? (
                <text x={pad.left + i * slot + slot / 2} y={height - 6} textAnchor="middle" className="fill-subtle text-[10px]">
                  {d.label}
                </text>
              ) : null}
            </g>
          );
        })}
      </svg>
      <details className="mt-1 text-[12px] text-muted">
        <summary className="cursor-pointer text-subtle hover:text-muted">Show table</summary>
        <table className="mt-2 w-full">
          <tbody>
            {data.map((d) => (
              <tr key={d.label} className="border-b border-line">
                <td className="py-1">{d.label}</td>
                <td className="py-1 text-right tabular-nums">{fmt(d.value)}</td>
                <td className="py-1 pl-3 text-subtle">{d.detail}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </div>
  );
}
