import { useCallback, useEffect, useState } from 'react'
import {
  RefreshCw,
  Search,
  AlertTriangle,
  CheckCircle2,
  XCircle,
  Clock,
  ArrowLeftRight,
  FileText,
  ChevronDown,
  ChevronUp,
} from 'lucide-react'

type Props = {
  token: string
  organizationId: string
}

type Transaction = {
  candidate_id?: string
  transaction_date?: string | null
  description?: string | null
  counterparty?: string | null
  reference?: string | null
  amount?: string | number | null
  currency?: string | null
  direction?: string | null
  document_type?: string
  review_status?: string
  source_locator?: string | null
  source_page_number?: number | null
  source_row_number?: number | null
  evidence_text?: string | null
}

type ReconciliationResult = {
  status: string
  match_type?: string
  bank_transaction: Transaction
  comparison_transaction?: Transaction | null
  possible_matches?: Array<{
    comparison_transaction: Transaction
    matching_score?: number
    original_status?: string
    reason?: string
    evidence?: Record<string, unknown>
    invoice_amount?: string
    payment_group_amount?: string
    payment_count?: number
  }>
  partial_payment_group?: {
    invoice_amount: string
    total_paid: string
    payment_count: number
    fully_paid: boolean
  }
  evidence?: Record<string, unknown>
  reason?: string
}

type Report = {
  records_examined: number
  bank_transactions_examined: number
  comparison_transactions_examined: number
  tolerance_days: number
  summary: {
    matched: number
    unmatched: number
    amount_mismatch: number
    date_mismatch: number
    currency_mismatch: number
    possible_duplicate: number
    needs_review: number
  }
  results: ReconciliationResult[]
  unmatched_comparison_transactions: Transaction[]
  limitations: string[]
  date_range: {
    start_date: string | null
    end_date: string | null
  }
}

const API_URL = '/api/v1/transaction-reconciliation'

function formatStatus(value: string) {
  return value.replaceAll('_', ' ').replace(/\b\w/g, (c) => c.toUpperCase())
}

function formatAmount(transaction?: Transaction | null) {
  if (!transaction || transaction.amount == null) return '—'
  return `${transaction.currency || ''} ${Number(transaction.amount).toLocaleString(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`.trim()
}

function StatusBadge({ status }: { status: string }) {
  const classes: Record<string, string> = {
    matched: 'recon-status matched',
    unmatched: 'recon-status unmatched',
    amount_mismatch: 'recon-status warning',
    date_mismatch: 'recon-status warning',
    currency_mismatch: 'recon-status warning',
    possible_duplicate: 'recon-status duplicate',
    needs_review: 'recon-status review',
  }

  return (
    <span className={classes[status] || 'recon-status'}>
      {formatStatus(status)}
    </span>
  )
}

function TransactionInfo({
  title,
  transaction,
}: {
  title: string
  transaction?: Transaction | null
}) {
  if (!transaction) {
    return (
      <div className="recon-transaction-card">
        <h4>{title}</h4>
        <p className="recon-muted">No comparison transaction found.</p>
      </div>
    )
  }

  return (
    <div className="recon-transaction-card">
      <h4>{title}</h4>
      <div className="recon-info-grid">
        <div>
          <span>Date</span>
          <strong>{transaction.transaction_date || 'Not available'}</strong>
        </div>
        <div>
          <span>Amount</span>
          <strong>{formatAmount(transaction)}</strong>
        </div>
        <div>
          <span>Counterparty</span>
          <strong>{transaction.counterparty || 'Not available'}</strong>
        </div>
        <div>
          <span>Reference</span>
          <strong>{transaction.reference || 'Not available'}</strong>
        </div>
        <div>
          <span>Document type</span>
          <strong>{formatStatus(transaction.document_type || 'unknown')}</strong>
        </div>
        <div>
          <span>Direction</span>
          <strong>{formatStatus(transaction.direction || 'unknown')}</strong>
        </div>
      </div>
      {transaction.description && (
        <p className="recon-description">{transaction.description}</p>
      )}
      {transaction.evidence_text && (
        <div className="recon-evidence-text">
          <span>Source evidence</span>
          <p>{transaction.evidence_text}</p>
        </div>
      )}
    </div>
  )
}

export default function ReconciliationPage({
  token,
  organizationId,
}: Props) {
  const [report, setReport] = useState<Report | null>(null)
  const [startDate, setStartDate] = useState('')
  const [endDate, setEndDate] = useState('')
  const [tolerance, setTolerance] = useState(3)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [expanded, setExpanded] = useState<string | null>(null)
  const [activeFilter, setActiveFilter] = useState('all')
  const [showUnmatched, setShowUnmatched] = useState(false)
  const [showLimitations, setShowLimitations] = useState(false)

  const loadReport = useCallback(async () => {
    if (!organizationId) return

    setLoading(true)
    setError('')

    try {
      const params = new URLSearchParams({
        organization_id: organizationId,
        tolerance_days: String(tolerance),
        limit: '5000',
      })

      if (startDate) params.set('start_date', startDate)
      if (endDate) params.set('end_date', endDate)

      const response = await fetch(`${API_URL}?${params.toString()}`, {
        headers: {
          Authorization: `Bearer ${token}`,
        },
      })

      if (!response.ok) {
        const data = await response.json().catch(() => ({}))
        throw new Error(
          data.detail || `Unable to load reconciliation report (${response.status})`,
        )
      }

      const data: Report = await response.json()
      setReport(data)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Something went wrong.')
    } finally {
      setLoading(false)
    }
  }, [organizationId, token, startDate, endDate, tolerance])

  useEffect(() => {
    loadReport()
  }, [loadReport])

  const summary = report?.summary

  const filters = [
    { id: 'all', label: 'All Results', count: report?.results.length || 0 },
    { id: 'matched', label: 'Matched', count: summary?.matched || 0 },
    { id: 'unmatched', label: 'Unmatched', count: summary?.unmatched || 0 },
    { id: 'needs_review', label: 'Needs Review', count: summary?.needs_review || 0 },
    { id: 'amount_mismatch', label: 'Amount Mismatch', count: summary?.amount_mismatch || 0 },
    { id: 'date_mismatch', label: 'Date Mismatch', count: summary?.date_mismatch || 0 },
    { id: 'currency_mismatch', label: 'Currency Mismatch', count: summary?.currency_mismatch || 0 },
    { id: 'possible_duplicate', label: 'Possible Duplicates', count: summary?.possible_duplicate || 0 },
  ]

  const visibleResults = (report?.results || []).filter(
    (item) => activeFilter === 'all' || item.status === activeFilter,
  )

  const summaryCards = [
    { label: 'Matched', value: summary?.matched || 0, icon: CheckCircle2, color: 'green' },
    { label: 'Unmatched', value: summary?.unmatched || 0, icon: XCircle, color: 'red' },
    { label: 'Needs Review', value: summary?.needs_review || 0, icon: Clock, color: 'orange' },
    { label: 'Amount Mismatch', value: summary?.amount_mismatch || 0, icon: AlertTriangle, color: 'orange' },
    { label: 'Date Mismatch', value: summary?.date_mismatch || 0, icon: Clock, color: 'blue' },
    { label: 'Currency Mismatch', value: summary?.currency_mismatch || 0, icon: AlertTriangle, color: 'red' },
    { label: 'Possible Duplicates', value: summary?.possible_duplicate || 0, icon: AlertTriangle, color: 'purple' },
  ]

  return (
    <div className="recon-page">
      <div className="recon-header">
        <div>
          <div className="recon-eyebrow">ACCOUNTING WORKSPACE</div>
          <h2>Transaction Reconciliation</h2>
          <p>Compare bank transactions with invoices, receipts, and general ledger records.</p>
        </div>
        <button className="recon-refresh" onClick={loadReport} disabled={loading}>
          <RefreshCw size={16} className={loading ? 'recon-spinning' : ''} />
          Refresh
        </button>
      </div>

      <div className="recon-filter-panel">
        <div>
          <label>Start date</label>
          <input
            type="date"
            value={startDate}
            onChange={(e) => setStartDate(e.target.value)}
          />
        </div>
        <div>
          <label>End date</label>
          <input
            type="date"
            value={endDate}
            onChange={(e) => setEndDate(e.target.value)}
          />
        </div>
        <div>
          <label>Date tolerance (days)</label>
          <input
            type="number"
            min="0"
            max="365"
            value={tolerance}
            onChange={(e) => setTolerance(Math.min(365, Math.max(0, Number(e.target.value))))}
          />
        </div>
        <button onClick={loadReport} disabled={loading || (!!startDate && !!endDate && startDate > endDate)}>
          <Search size={16} />
          Run Reconciliation
        </button>
      </div>

      {error && <div className="recon-error">{error}</div>}

      {loading && !report ? (
        <div className="recon-loading">Loading reconciliation report...</div>
      ) : report ? (
        <>
          <div className="recon-overview">
            <div>
              <span>Records examined</span>
              <strong>{report.records_examined.toLocaleString()}</strong>
            </div>
            <div>
              <span>Bank transactions</span>
              <strong>{report.bank_transactions_examined.toLocaleString()}</strong>
            </div>
            <div>
              <span>Comparison transactions</span>
              <strong>{report.comparison_transactions_examined.toLocaleString()}</strong>
            </div>
            <div>
              <span>Date tolerance</span>
              <strong>{report.tolerance_days} days</strong>
            </div>
          </div>

          <div className="recon-section-heading">
            <div>
              <h3>Reconciliation Summary</h3>
              <p>Results calculated from the currently available source records.</p>
            </div>
          </div>

          <div className="recon-summary-grid">
            {summaryCards.map((card) => {
              const Icon = card.icon
              return (
                <div className="recon-summary-card" key={card.label}>
                  <div className={`recon-summary-icon ${card.color}`}>
                    <Icon size={19} />
                  </div>
                  <div>
                    <span>{card.label}</span>
                    <strong>{card.value}</strong>
                  </div>
                </div>
              )
            })}
          </div>

          <div className="recon-section-heading">
            <div>
              <h3>Reconciliation Results</h3>
              <p>Review the suggested matches and investigate exceptions.</p>
            </div>
            <span className="recon-result-count">{visibleResults.length} results</span>
          </div>

          <div className="recon-tabs">
            {filters.map((filter) => (
              <button
                key={filter.id}
                className={activeFilter === filter.id ? 'active' : ''}
                onClick={() => setActiveFilter(filter.id)}
              >
                {filter.label}
                <span>{filter.count}</span>
              </button>
            ))}
          </div>

          <div className="recon-results-list">
            {visibleResults.length === 0 ? (
              <div className="recon-empty">
                <ArrowLeftRight size={28} />
                <strong>No reconciliation results</strong>
                <p>There are no records for this filter and date range.</p>
              </div>
            ) : (
              visibleResults.map((item, index) => {
                const key = item.bank_transaction.candidate_id || String(index)
                const isExpanded = expanded === key

                return (
                  <div className="recon-result-card" key={key}>
                    <button
                      className="recon-result-top"
                      onClick={() => setExpanded(isExpanded ? null : key)}
                    >
                      <div className="recon-result-main">
                        <div className="recon-result-icon">
                          <ArrowLeftRight size={18} />
                        </div>
                        <div>
                          <strong>
                            {item.bank_transaction.counterparty ||
                              item.bank_transaction.description ||
                              'Bank transaction'}
                          </strong>
                          <span>
                            {item.bank_transaction.transaction_date || 'Date unavailable'}
                            {' · '}
                            {formatAmount(item.bank_transaction)}
                          </span>
                        </div>
                      </div>
                      <div className="recon-result-right">
                        <StatusBadge status={item.status} />
                        {isExpanded ? <ChevronUp size={18} /> : <ChevronDown size={18} />}
                      </div>
                    </button>

                    {item.reason && <p className="recon-reason">{item.reason}</p>}

                    {isExpanded && (
                      <div className="recon-expanded">
                        <div className="recon-transaction-columns">
                          <TransactionInfo
                            title="Bank Transaction"
                            transaction={item.bank_transaction}
                          />
                          <TransactionInfo
                            title="Comparison Transaction"
                            transaction={item.comparison_transaction}
                          />
                        </div>

                        {item.evidence && Object.keys(item.evidence).length > 0 && (
                          <div className="recon-evidence">
                            <h4>Matching Evidence</h4>
                            <div className="recon-evidence-grid">
                              {Object.entries(item.evidence).map(([name, value]) => (
                                <div key={name}>
                                  <span>{formatStatus(name)}</span>
                                  <strong>
                                    {typeof value === 'boolean'
                                      ? value ? 'Yes' : 'No'
                                      : value == null ? '—' : String(value)}
                                  </strong>
                                </div>
                              ))}
                            </div>
                          </div>
                        )}

                        {item.partial_payment_group && (
                          <div className="recon-partial-payment">
                            <h4>Partial Payment Group</h4>
                            <p>
                              {item.partial_payment_group.payment_count} bank payments
                              {' · '}Invoice: {item.partial_payment_group.invoice_amount}
                              {' · '}Total paid: {item.partial_payment_group.total_paid}
                            </p>
                            <strong>
                              {item.partial_payment_group.fully_paid
                                ? 'Invoice fully paid'
                                : 'Invoice not fully paid'}
                            </strong>
                          </div>
                        )}

                        {item.possible_matches && item.possible_matches.length > 0 && (
                          <div className="recon-possible-matches">
                            <h4>Possible Matches — Manual Review Required</h4>
                            {item.possible_matches.map((match, i) => (
                              <div className="recon-possible-match" key={i}>
                                <strong>
                                  {match.comparison_transaction.counterparty ||
                                    match.comparison_transaction.description ||
                                    'Possible comparison'}
                                </strong>
                                <span>
                                  {formatAmount(match.comparison_transaction)}
                                  {match.matching_score != null
                                    ? ` · Score: ${match.matching_score}`
                                    : ''}
                                </span>
                                {match.reason && <p>{match.reason}</p>}
                              </div>
                            ))}
                          </div>
                        )}

                        <div className="recon-disclaimer">
                          <AlertTriangle size={16} />
                          A suggested match is not an approval and does not create an accounting entry.
                        </div>
                      </div>
                    )}
                  </div>
                )
              })
            )}
          </div>

          <div className="recon-secondary-panel">
            <button onClick={() => setShowUnmatched(!showUnmatched)}>
              <span>
                <FileText size={17} />
                Unmatched Supporting Transactions
                <strong>{report.unmatched_comparison_transactions.length}</strong>
              </span>
              {showUnmatched ? <ChevronUp size={18} /> : <ChevronDown size={18} />}
            </button>

            {showUnmatched && (
              <div className="recon-unmatched-list">
                {report.unmatched_comparison_transactions.length === 0 ? (
                  <p className="recon-muted">No unmatched supporting transactions.</p>
                ) : (
                  report.unmatched_comparison_transactions.map((transaction, index) => (
                    <div className="recon-unmatched-item" key={transaction.candidate_id || index}>
                      <div>
                        <strong>{transaction.counterparty || transaction.description || 'Transaction'}</strong>
                        <span>{transaction.document_type || 'Unknown document'} · {transaction.transaction_date || 'No date'}</span>
                      </div>
                      <strong>{formatAmount(transaction)}</strong>
                    </div>
                  ))
                )}
              </div>
            )}
          </div>

          <div className="recon-secondary-panel">
            <button onClick={() => setShowLimitations(!showLimitations)}>
              <span>
                <AlertTriangle size={17} />
                Reconciliation Limitations
                <strong>{report.limitations.length}</strong>
              </span>
              {showLimitations ? <ChevronUp size={18} /> : <ChevronDown size={18} />}
            </button>

            {showLimitations && (
              <ul className="recon-limitations">
                {report.limitations.map((limitation, index) => (
                  <li key={index}>{limitation}</li>
                ))}
              </ul>
            )}
          </div>
        </>
      ) : null}
    </div>
  )
}