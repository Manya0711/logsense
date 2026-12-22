/** Minimal accessible table primitives with consistent spacing. */
export function Table({ children, className = '' }) {
  return (
    <div className="overflow-x-auto">
      <table className={`w-full border-collapse text-left text-sm ${className}`}>{children}</table>
    </div>
  )
}

export function Th({ children, className = '', ...rest }) {
  return (
    <th scope="col" className={`whitespace-nowrap border-b border-line px-4 py-2.5 text-[11px] font-semibold uppercase tracking-wide text-faint ${className}`} {...rest}>
      {children}
    </th>
  )
}

export function Td({ children, className = '', ...rest }) {
  return (
    <td className={`border-b border-line/60 px-4 py-2.5 align-top ${className}`} {...rest}>
      {children}
    </td>
  )
}
