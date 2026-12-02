
import { useEffect, useState } from 'react'
import {
  Activity,
  ArrowDownRight,
  ArrowUpRight,
  BarChart3,
  RefreshCw,
  Wallet,
  LoaderCircle,
  AlertCircle,
} from 'lucide-react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

interface Props {
  token: string
  organizationId: string
  periodId: string
  periodName: string
  currency: string
}

interface Statements {
  income_statement?: {
    total_revenue?: number
    total_expenses?: number
    net_income?: number
  }
  statement_of_financial_position?: {
    total_assets?: number
    total_liabilities?: number
    total_equity?: number
  }
}

function numberValue(value?: number) {
  return Number.isFinite(Number(value)) ? Number(value) : 0
}

export default function FinancialAnalyticsPage({
  token,
  organizationId,
  periodId,
  periodName,
  currency,
}: Props) {
  const [statements, setStatements] = useState<Statements | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  async function loadAnalytics() {
    if (!organizationId || !periodId) {
      setStatements(null)
      return
    }

    setLoading(true)
    setError('')

    try {
      const response = await fetch(
        `/api/v1/financial-statements/${periodId}?organization_id=${organizationId}`,
        { headers: { Authorization: `Bearer ${token}` } },
      )

      const data = await response.json().catch(() => ({}))

      if (!response.ok) {
        throw new Error(data.detail || 'Unable to load financial analytics.')
      }

      setStatements(data)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load analytics.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadAnalytics()
    // loadAnalytics is intentionally triggered by the selected organization and period.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [organizationId, periodId, token])

  const income = statements?.income_statement
  const position = statements?.statement_of_financial_position

  const revenue = numberValue(income?.total_revenue)
  const expenses = numberValue(income?.total_expenses)
  const netIncome = numberValue(income?.net_income)
  const assets = numberValue(position?.total_assets)
  const liabilities = numberValue(position?.total_liabilities)
  const equity = numberValue(position?.total_equity)

  const hasIncomeData = income != null
  const hasPositionData = position != null

  const formatMoney = (value: number) => {
    try {
      return new Intl.NumberFormat('en-US', {
        style: 'currency',
        currency,
        maximumFractionDigits: 2,
      }).format(value)
    } catch {
      return `${currency} ${value.toFixed(2)}`
    }
  }

  const formatPercent = (value: number) =>
    `${value.toFixed(2)}%`

  const profitMargin = revenue !== 0 ? (netIncome / revenue) * 100 : null
  const debtToAssets = assets !== 0 ? (liabilities / assets) * 100 : null

  const incomeChartData = [
    { name: 'Revenue', amount: revenue },
    { name: 'Expenses', amount: expenses },
    { name: 'Net income', amount: netIncome },
  ]

  const positionChartData = [
    { name: 'Assets', value: assets },
    { name: 'Liabilities', value: liabilities },
    { name: 'Equity', value: equity },
  ].filter((item) => item.value > 0)

  const hasPositionValues = positionChartData.length > 0

  return (
    <div className="financial-analytics">
      <div className="analytics-heading">
        <div>
          <span className="analytics-eyebrow">FINANCIAL PERFORMANCE</span>
          <h1>Financial Analytics</h1>
          <p>Explore your organization's financial performance and position.</p>
          <span className="analytics-period">{periodName || 'No period selected'}</span>
        </div>

        <button
          className="analytics-refresh"
          onClick={loadAnalytics}
          disabled={loading || !periodId}
        >
          <RefreshCw size={15} />
          Refresh
        </button>
      </div>

      {error && (
        <div className="analytics-error">
          <AlertCircle size={17} />
          {error}
        </div>
      )}

      {!periodId && (
        <div className="analytics-empty">
          Select an accounting period to view financial analytics.
        </div>
      )}

      {loading && (
        <div className="analytics-loading">
          <LoaderCircle className="analytics-spin" size={20} />
          Loading financial data...
        </div>
      )}

      {!loading && statements && (
        <>
          <div className="analytics-metric-grid">
            <Metric
              title="Total Revenue"
              value={hasIncomeData ? formatMoney(revenue) : '—'}
              icon={<ArrowUpRight size={19} />}
              description="Income statement"
            />
            <Metric
              title="Total Expenses"
              value={hasIncomeData ? formatMoney(expenses) : '—'}
              icon={<ArrowDownRight size={19} />}
              description="Income statement"
            />
            <Metric
              title="Net Income"
              value={hasIncomeData ? formatMoney(netIncome) : '—'}
              icon={<Wallet size={19} />}
              description="Revenue less expenses"
            />
            <Metric
              title="Total Assets"
              value={hasPositionData ? formatMoney(assets) : '—'}
              icon={<BarChart3 size={19} />}
              description="Statement of financial position"
            />
          </div>

          <div className="analytics-chart-grid">
            <section className="analytics-card">
              <div className="analytics-card-heading">
                <div>
                  <h2>Income performance</h2>
                  <p>Revenue, expenses and net income</p>
                </div>
                <Activity size={19} />
              </div>

              {hasIncomeData ? (
                <ResponsiveContainer width="100%" height={290}>
                  <BarChart data={incomeChartData} margin={{ top: 15, right: 10, left: 5, bottom: 5 }}>
                    <CartesianGrid strokeDasharray="3 3" vertical={false} />
                    <XAxis dataKey="name" tick={{ fontSize: 11 }} />
                    <YAxis
                      tick={{ fontSize: 10 }}
                      tickFormatter={(value: number) =>
                        new Intl.NumberFormat('en-US', {
                          notation: 'compact',
                          maximumFractionDigits: 1,
                        }).format(value)
                      }
                    />
                    <Tooltip formatter={(value) => formatMoney(Number(value))} />
                    <Legend />
                    <Bar dataKey="amount" name="Amount" fill="#4568a9" radius={[5, 5, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              ) : (
                <ChartEmpty message="No income statement data is available for this period." />
              )}
            </section>

            <section className="analytics-card">
              <div className="analytics-card-heading">
                <div>
                  <h2>Financial position</h2>
                  <p>Assets, liabilities and equity</p>
                </div>
                <Wallet size={19} />
              </div>

              {hasPositionData && hasPositionValues ? (
                <ResponsiveContainer width="100%" height={290}>
                  <PieChart>
                    <Pie
                      data={positionChartData}
                      dataKey="value"
                      nameKey="name"
                      cx="50%"
                      cy="48%"
                      outerRadius={95}
                      label={({ name, percent }) =>
                        `${name} ${((percent || 0) * 100).toFixed(0)}%`
                      }
                    >
                      {positionChartData.map((_, index) => (
                        <Cell
                          key={index}
                          fill={['#4568a9', '#d49a45', '#469477'][index % 3]}
                        />
                      ))}
                    </Pie>
                    <Tooltip formatter={(value) => formatMoney(Number(value))} />
                    <Legend />
                  </PieChart>
                </ResponsiveContainer>
              ) : (
                <ChartEmpty message="No positive financial position values are available for this period." />
              )}
            </section>
          </div>

          <section className="analytics-card analytics-ratios">
            <div className="analytics-card-heading">
              <div>
                <h2>Financial indicators</h2>
                <p>Calculated from the selected period's financial statements</p>
              </div>
              <Activity size={19} />
            </div>

            <div className="analytics-ratio-grid">
              <div>
                <span>Net profit margin</span>
                <strong>{hasIncomeData && profitMargin !== null ? formatPercent(profitMargin) : '—'}</strong>
                <small>Net income ÷ revenue</small>
              </div>
              <div>
                <span>Debt-to-assets ratio</span>
                <strong>{hasPositionData && debtToAssets !== null ? formatPercent(debtToAssets) : '—'}</strong>
                <small>Liabilities ÷ assets</small>
              </div>
              <div>
                <span>Total liabilities</span>
                <strong>{hasPositionData ? formatMoney(liabilities) : '—'}</strong>
                <small>Reported liabilities</small>
              </div>
              <div>
                <span>Total equity</span>
                <strong>{hasPositionData ? formatMoney(equity) : '—'}</strong>
                <small>Reported equity</small>
              </div>
            </div>
          </section>

          {!hasIncomeData && !hasPositionData && (
            <div className="analytics-empty">
              No financial statement figures are available for this accounting period.
              Once eligible accounting entries are posted, the analytics will reflect them.
            </div>
          )}

          <p className="analytics-disclaimer">
            These indicators are calculated from the financial statement totals returned by your backend.
            They are decision-support information, not an audit opinion or assurance.
          </p>
        </>
      )}
    </div>
  )
}

function Metric({
  title,
  value,
  icon,
  description,
}: {
  title: string
  value: string
  icon: React.ReactNode
  description: string
}) {
  return (
    <div className="analytics-metric">
      <div className="analytics-metric-icon">{icon}</div>
      <span>{title}</span>
      <strong>{value}</strong>
      <small>{description}</small>
    </div>
  )
}

function ChartEmpty({ message }: { message: string }) {
  return <div className="analytics-chart-empty">{message}</div>
}
