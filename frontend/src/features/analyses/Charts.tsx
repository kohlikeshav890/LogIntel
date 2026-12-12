import { Bar, BarChart, Pie, PieChart, ResponsiveContainer, XAxis, YAxis } from 'recharts'
import type { AnalysisDiagnostics } from '../../api/types'
import { formatCount } from '../../components/ui'

const colors = { normal: '#43c4a7', anomaly: '#f47e88', unscorable: '#eab768', eligible: '#6299fa', parse: '#f47e88', noBlock: '#919fb8', multiBlock: '#eab768' }
type Segment = { name: string; value: number; fill: string }

function Legend({ segments }: { segments: Segment[] }) {
  return <dl className="chart-legend">{segments.map(({ name, value, fill }) => <div key={name}>
    <dt><span style={{ background: fill }} aria-hidden="true" />{name}</dt><dd>{formatCount(value)}</dd>
  </div>)}</dl>
}

function drawable(segments: Segment[], total: number) {
  return total > 0 && segments.reduce((sum, entry) => sum + entry.value, 0) === total
}

export function ClassificationChart({ data }: { data: AnalysisDiagnostics }) {
  const segments = [
    { name: 'Predicted normal', value: data.predicted_normal, fill: colors.normal },
    { name: 'Predicted anomalous', value: data.predicted_anomalous, fill: colors.anomaly },
    { name: 'Unscorable', value: data.unscorable_sessions, fill: colors.unscorable },
  ]
  return <div className="chart-body classification-body">
    {drawable(segments, data.observed_sessions) ? <div className="donut" aria-hidden="true">
      <ResponsiveContainer width="100%" height="100%" initialDimension={{ width: 156, height: 156 }}>
        <PieChart accessibilityLayer={false}><Pie data={segments} dataKey="value" nameKey="name" innerRadius="72%" outerRadius="96%" stroke="none" startAngle={90} endAngle={-270} isAnimationActive={false} /></PieChart>
      </ResponsiveContainer>
      <div className="donut-label"><strong>{formatCount(data.observed_sessions)}</strong><span>Observed</span></div>
    </div> : <p className="chart-empty">{data.observed_sessions ? 'Session counts could not be reconciled.' : 'No block sessions observed.'}</p>}
    <Legend segments={segments} />
  </div>
}

export function EligibilityChart({ data }: { data: AnalysisDiagnostics }) {
  const segments = [
    { name: 'Eligible predictive events', value: data.eligible_events, fill: colors.eligible },
    { name: 'Parse failures', value: data.parse_failures, fill: colors.parse },
    { name: 'No block', value: data.no_block_records, fill: colors.noBlock },
    { name: 'Multiple blocks', value: data.multi_block_records, fill: colors.multiBlock },
  ]
  const chartData = [Object.fromEntries(segments.map(({ name, value }) => [name, value]))]
  return <div className="chart-body eligibility-body">
    {drawable(segments, data.physical_lines) ? <div className="stacked-bar" aria-hidden="true">
      <ResponsiveContainer width="100%" height="100%" initialDimension={{ width: 320, height: 26 }}>
        <BarChart accessibilityLayer={false} data={chartData} layout="vertical" margin={{ top: 0, bottom: 0, left: 0, right: 0 }}>
          <XAxis hide type="number" scale="linear" domain={[0, data.physical_lines]} allowDataOverflow />
          <YAxis hide type="category" />
          {segments.map(({ name, fill }) => <Bar key={name} dataKey={name} stackId="records" fill={fill} isAnimationActive={false} />)}
        </BarChart>
      </ResponsiveContainer>
    </div> : <p className="chart-empty">{data.physical_lines ? 'Physical record counts could not be reconciled.' : 'No physical records to chart.'}</p>}
    <Legend segments={segments} />
  </div>
}
