import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  LabelList,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { CATEGORY_LABELS, CHART, LEVEL_COLORS, LEVELS } from '../../utils/constants'
import { formatBucket, formatCompact, formatDateTime, formatNumber } from '../../utils/format'
import { ChartTooltip } from './ChartTooltip'

const axisProps = {
  stroke: CHART.axis,
  tick: { fill: CHART.tick, fontSize: 11 },
  tickLine: false,
}
const gridProps = { stroke: CHART.grid, strokeDasharray: '0', vertical: false }
const cursorLine = { stroke: CHART.tick, strokeWidth: 1, strokeDasharray: '3 3' }
const cursorBand = { fill: 'rgba(148,163,184,0.08)' }

function bucketTitle(bucket) {
  return (d) => `${formatDateTime(d.bucket, { seconds: false })} UTC (per ${bucket})`
}

export function VolumeChart({ data, bucket }) {
  return (
    <ResponsiveContainer width="100%" height="100%">
      <AreaChart data={data} margin={{ top: 8, right: 8, left: -12, bottom: 0 }}>
        <defs>
          <linearGradient id="volumeFill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={CHART.primary} stopOpacity={0.28} />
            <stop offset="100%" stopColor={CHART.primary} stopOpacity={0.02} />
          </linearGradient>
        </defs>
        <CartesianGrid {...gridProps} />
        <XAxis dataKey="bucket" {...axisProps} tickFormatter={(v) => formatBucket(v, bucket)} minTickGap={32} />
        <YAxis {...axisProps} axisLine={false} tickFormatter={formatCompact} width={48} />
        <Tooltip
          cursor={cursorLine}
          content={
            <ChartTooltip
              title={bucketTitle(bucket)}
              rows={(d) => [
                { label: 'Events', value: formatNumber(d.total), color: CHART.primary },
                { label: 'Errors', value: formatNumber(d.errors) },
                { label: 'Anomalies', value: formatNumber(d.anomalies) },
              ]}
            />
          }
        />
        <Area type="linear" dataKey="total" name="Events" stroke={CHART.primary} strokeWidth={2} fill="url(#volumeFill)" activeDot={{ r: 4, strokeWidth: 2, stroke: CHART.surface }} />
      </AreaChart>
    </ResponsiveContainer>
  )
}

export function AnomalyTrendChart({ data, bucket }) {
  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={data} margin={{ top: 8, right: 8, left: -12, bottom: 0 }} barCategoryGap={1}>
        <CartesianGrid {...gridProps} />
        <XAxis dataKey="bucket" {...axisProps} tickFormatter={(v) => formatBucket(v, bucket)} minTickGap={32} />
        <YAxis {...axisProps} axisLine={false} allowDecimals={false} width={48} />
        <Tooltip
          cursor={cursorBand}
          content={
            <ChartTooltip
              title={bucketTitle(bucket)}
              rows={(d) => [
                { label: 'Anomalies', value: formatNumber(d.anomalies), color: CHART.danger },
                { label: 'of events', value: formatNumber(d.total) },
              ]}
            />
          }
        />
        <Bar dataKey="anomalies" name="Anomalies" fill={CHART.danger} radius={[3, 3, 0, 0]} maxBarSize={18} />
      </BarChart>
    </ResponsiveContainer>
  )
}

/** Horizontal bars: names on the axis + value labels, so colour is never the only cue. */
function HorizontalBars({ data, categoryKey, valueKey, colorFor, labelFor, tooltipRows, nameWidth = 110 }) {
  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={data} layout="vertical" margin={{ top: 4, right: 44, left: 0, bottom: 0 }} barCategoryGap={6}>
        <CartesianGrid {...gridProps} horizontal={false} vertical />
        <XAxis type="number" {...axisProps} axisLine={false} tickFormatter={formatCompact} allowDecimals={false} />
        <YAxis type="category" dataKey={categoryKey} {...axisProps} width={nameWidth} tickFormatter={labelFor} interval={0} />
        <Tooltip cursor={cursorBand} content={<ChartTooltip title={(d) => labelFor(d[categoryKey])} rows={tooltipRows} />} />
        <Bar dataKey={valueKey} radius={[0, 4, 4, 0]} maxBarSize={22}>
          {data.map((d) => (
            <Cell key={d[categoryKey]} fill={colorFor(d)} />
          ))}
          <LabelList dataKey={valueKey} position="right" fill={CHART.tick} fontSize={11} formatter={formatCompact} />
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  )
}

export function SeverityChart({ data: raw }) {
  // Severity is ordinal: keep DEBUG -> CRITICAL order instead of sorting by count.
  const data = [...raw].sort((a, b) => LEVELS.indexOf(a.level) - LEVELS.indexOf(b.level))
  const total = data.reduce((s, d) => s + d.count, 0)
  return (
    <HorizontalBars
      data={data}
      categoryKey="level"
      valueKey="count"
      nameWidth={80}
      labelFor={(v) => v}
      colorFor={(d) => LEVEL_COLORS[d.level] ?? LEVEL_COLORS.UNKNOWN}
      tooltipRows={(d) => [
        { label: 'Events', value: formatNumber(d.count), color: LEVEL_COLORS[d.level] },
        { label: 'Share', value: `${((d.count / Math.max(total, 1)) * 100).toFixed(1)}%` },
      ]}
    />
  )
}

export function ServiceAnomalyChart({ data }) {
  return (
    <HorizontalBars
      data={data}
      categoryKey="service"
      valueKey="anomalies"
      nameWidth={130}
      labelFor={(v) => (v?.length > 18 ? `${v.slice(0, 17)}…` : v)}
      colorFor={() => CHART.danger}
      tooltipRows={(d) => [
        { label: 'Anomalies', value: formatNumber(d.anomalies), color: CHART.danger },
        { label: 'Errors', value: formatNumber(d.errors) },
        { label: 'Events', value: formatNumber(d.total) },
        { label: 'Anomaly share', value: `${((d.anomalies / Math.max(d.total, 1)) * 100).toFixed(1)}%` },
      ]}
    />
  )
}

export function CategoryChart({ data }) {
  return (
    <HorizontalBars
      data={data}
      categoryKey="category"
      valueKey="occurrences"
      nameWidth={140}
      labelFor={(v) => CATEGORY_LABELS[v] ?? v}
      colorFor={() => CHART.primary}
      tooltipRows={(d) => [
        { label: 'Occurrences', value: formatNumber(d.occurrences), color: CHART.primary },
        { label: 'Distinct patterns', value: formatNumber(d.patterns) },
      ]}
    />
  )
}
