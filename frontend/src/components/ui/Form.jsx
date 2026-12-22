import { Search, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useDebounce } from '../../hooks/useDebounce'

const field = 'h-9 rounded-lg border border-line-strong bg-raised px-3 text-sm text-ink placeholder:text-faint focus:border-primary focus:outline-none'

/** Debounced search box; keeps its own text so typing stays responsive. */
export function SearchInput({ value, onChange, placeholder = 'Search…', className = '' }) {
  const [text, setText] = useState(value ?? '')
  const [synced, setSynced] = useState(value)
  if (value !== synced) {
    setSynced(value)
    setText(value ?? '')
  }
  const debounced = useDebounce(text, 350)
  useEffect(() => {
    if ((debounced ?? '') !== (value ?? '')) onChange(debounced)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [debounced])
  return (
    <label className={`relative block ${className}`}>
      <span className="sr-only">{placeholder}</span>
      <Search size={15} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-faint" aria-hidden />
      <input
        type="search"
        value={text}
        maxLength={200}
        onChange={(e) => setText(e.target.value)}
        placeholder={placeholder}
        className={`${field} w-full pl-9 pr-8`}
      />
      {text && (
        <button type="button" onClick={() => setText('')} className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-1 text-faint hover:text-ink" aria-label="Clear search">
          <X size={13} />
        </button>
      )}
    </label>
  )
}

export function Select({ label, value, onChange, options, className = '' }) {
  return (
    <label className={`flex items-center gap-2 text-xs text-muted ${className}`}>
      {label && <span className="whitespace-nowrap">{label}</span>}
      <select value={value ?? ''} onChange={(e) => onChange(e.target.value)} className={`${field} pr-8`}>
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </label>
  )
}

/** Multi-select as toggle chips (good for short fixed sets like severity levels). */
export function ChipToggleGroup({ label, options, selected, onChange }) {
  const toggle = (v) => onChange(selected.includes(v) ? selected.filter((s) => s !== v) : [...selected, v])
  return (
    <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label={label}>
      {label && <span className="mr-1 text-xs text-muted">{label}</span>}
      {options.map((o) => {
        const active = selected.includes(o.value)
        return (
          <button
            key={o.value}
            type="button"
            aria-pressed={active}
            onClick={() => toggle(o.value)}
            className={`h-7 rounded-md border px-2 text-[11px] font-semibold transition-colors ${
              active ? 'border-primary bg-primary/15 text-blue-200' : 'border-line-strong text-muted hover:bg-card-hover hover:text-ink'
            }`}
          >
            {o.label}
          </button>
        )
      })}
    </div>
  )
}

export function Switch({ label, checked, onChange }) {
  return (
    <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-muted">
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        onClick={() => onChange(!checked)}
        className={`relative h-5 w-9 rounded-full transition-colors ${checked ? 'bg-primary' : 'bg-line-strong'}`}
      >
        <span className={`absolute top-0.5 size-4 rounded-full bg-white transition-transform ${checked ? 'translate-x-4' : 'translate-x-0.5'}`} />
      </button>
      {label}
    </label>
  )
}
