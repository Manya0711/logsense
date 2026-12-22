/** Shared tooltip: title + rows of (swatch, label, value) in text inks, not series colours. */
export function ChartTooltip({ active, payload, label, title, rows }) {
  if (!active || !payload?.length) return null
  const datum = payload[0].payload
  const heading = title ? title(datum, label) : label
  const items = rows ? rows(datum) : payload.map((p) => ({ label: p.name, value: p.value, color: p.color }))
  return (
    <div className="min-w-40 rounded-lg border border-line-strong bg-sidebar px-3 py-2 text-xs shadow-xl">
      <p className="mb-1.5 font-semibold text-ink">{heading}</p>
      {items.map((item) => (
        <div key={item.label} className="flex items-center justify-between gap-4 py-0.5">
          <span className="flex items-center gap-1.5 text-muted">
            {item.color && <span className="size-2 rounded-sm" style={{ background: item.color }} />}
            {item.label}
          </span>
          <span className="tabular font-medium text-ink">{item.value}</span>
        </div>
      ))}
    </div>
  )
}
