import { BarChart3, Table2 } from 'lucide-react'
import { useState } from 'react'
import { Card, CardHeader } from '../ui/Card'
import { Table, Td, Th } from '../ui/Table'
import { EmptyState, Skeleton } from '../ui/States'

/**
 * Card wrapper for every chart: title, loading/empty states, and a table view
 * of the same data (accessibility: values are never available only as colour/shape).
 */
export function ChartCard({ title, subtitle, icon, table, loading, empty, emptyText = 'No data for this selection.', height = 260, children, actions }) {
  const [view, setView] = useState('chart')
  const toggle = table && !loading && !empty && (
    <div className="flex rounded-lg border border-line-strong p-0.5" role="group" aria-label="View">
      {[
        ['chart', BarChart3, 'Chart view'],
        ['table', Table2, 'Table view'],
      ].map(([key, Icon, label]) => (
        <button
          key={key}
          type="button"
          aria-pressed={view === key}
          aria-label={label}
          title={label}
          onClick={() => setView(key)}
          className={`rounded-md p-1 ${view === key ? 'bg-raised text-ink' : 'text-faint hover:text-ink'}`}
        >
          <Icon size={14} />
        </button>
      ))}
    </div>
  )
  return (
    <Card className="flex flex-col">
      <CardHeader title={title} subtitle={subtitle} icon={icon} actions={<>{actions}{toggle}</>} />
      <div className="flex-1 p-4">
        {loading ? (
          <Skeleton className="w-full" style={{ height }} />
        ) : empty ? (
          <EmptyState title={emptyText} />
        ) : view === 'table' ? (
          <div className="overflow-auto" style={{ maxHeight: height }}>
            <Table>
              <thead className="sticky top-0 bg-card">
                <tr>{table.columns.map((c) => <Th key={c.key} className={c.align === 'right' ? 'text-right' : ''}>{c.label}</Th>)}</tr>
              </thead>
              <tbody>
                {table.rows.map((row, i) => (
                  <tr key={i}>
                    {table.columns.map((c) => (
                      <Td key={c.key} className={`tabular text-xs ${c.align === 'right' ? 'text-right' : ''}`}>
                        {c.format ? c.format(row[c.key], row) : row[c.key]}
                      </Td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </Table>
          </div>
        ) : (
          <div style={{ height }}>{children}</div>
        )}
      </div>
    </Card>
  )
}
