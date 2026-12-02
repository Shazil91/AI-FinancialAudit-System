
import { useCallback, useEffect, useState } from 'react'
import {
  RefreshCw,
  Search,
  CheckCircle2,
  XCircle,
  MessageSquare,
  ChevronLeft,
  ChevronRight,
  FileText,
  Eye,
  X,
  AlertCircle,
  Save,
} from 'lucide-react'

const API = '/api/v1'
const PAGE_SIZE = 20

type ReviewStatus =
  | 'pending_review'
  | 'approved'
  | 'rejected'
  | 'needs_information'

type SourceDocument = {
  id: string
  original_filename: string
  document_type: string
  status: string
  uploaded_at: string
}

type Transaction = {
  id: string
  organization_id: string
  source_document_id: string
  source_locator: string
  source_page_number: number | null
  source_row_number: number | null
  evidence_text: string
  transaction_date: string | null
  description: string
  counterparty: string | null
  reference: string | null
  amount: number | string
  currency: string | null
  direction: string
  suggested_account_code: string | null
  suggested_account_name: string | null
  extraction_confidence: number | string
  classification_confidence: number | string | null
  validation_issues: unknown[]
  review_status: ReviewStatus
  reviewed_by: string | null
  reviewed_at: string | null
  review_note: string | null
  created_at: string
  updated_at: string
  source_document: SourceDocument
}

type Account = {
  id: string
  code: string
  name: string
  account_type?: string
  is_active?: boolean
}

type TransactionList = {
  items: Transaction[]
  total: number
  limit: number
  offset: number
}

type Props = {
  token: string
  organizationId: string
  currency?: string
}

const statusLabels: Record<ReviewStatus, string> = {
  pending_review: 'Pending review',
  approved: 'Approved',
  rejected: 'Rejected',
  needs_information: 'Needs information',
}

function formatAmount(amount: number | string, currency?: string) {
  const value = Number(amount)

  if (!Number.isFinite(value)) return String(amount)

  try {
    return new Intl.NumberFormat('en-US', {
      style: 'currency',
      currency: currency || 'USD',
      maximumFractionDigits: 2,
    }).format(value)
  } catch {
    return `${currency || ''} ${value.toFixed(2)}`
  }
}

function formatDate(value: string | null) {
  if (!value) return '—'

  const date = new Date(value + (value.length === 10 ? 'T00:00:00' : ''))

  return Number.isNaN(date.getTime())
    ? value
    : date.toLocaleDateString()
}

function getErrorMessage(message: string) {
  try {
    const parsed = JSON.parse(message)
    return parsed.detail || parsed.message || message
  } catch {
    return message
  }
}

export default function TransactionReviewPage({
  token,
  organizationId,
  currency = 'USD',
}: Props) {
  const [transactions, setTransactions] = useState<Transaction[]>([])
  const [total, setTotal] = useState(0)
  const [offset, setOffset] = useState(0)

  const [status, setStatus] = useState<ReviewStatus>('pending_review')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')

  const [selected, setSelected] = useState<Transaction | null>(null)
  const [detailsLoading, setDetailsLoading] = useState(false)

  const [accounts, setAccounts] = useState<Account[]>([])
  const [accountsLoading, setAccountsLoading] = useState(false)

  const [direction, setDirection] = useState<'debit' | 'credit'>('debit')
  const [accountCode, setAccountCode] = useState('')
  const [correctionNote, setCorrectionNote] = useState('')
  const [correctionLoading, setCorrectionLoading] = useState(false)

  const [action, setAction] = useState<
    'approve' | 'reject' | 'request-information' | null
  >(null)

  const [note, setNote] = useState('')
  const [actionLoading, setActionLoading] = useState(false)

  const loadTransactions = useCallback(async () => {
    if (!token || !organizationId) {
      setTransactions([])
      setTotal(0)
      return
    }

    setLoading(true)
    setError('')

    try {
      const params = new URLSearchParams({
        organization_id: organizationId,
        review_status: status,
        limit: String(PAGE_SIZE),
        offset: String(offset),
      })

      const response = await fetch(
        `${API}/transaction-review?${params.toString()}`,
        {
          headers: {
            Authorization: `Bearer ${token}`,
          },
        },
      )

      if (!response.ok) {
        throw new Error(getErrorMessage(await response.text()))
      }

      const data: TransactionList = await response.json()

      setTransactions(data.items)
      setTotal(data.total)
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Unable to load transactions.',
      )
    } finally {
      setLoading(false)
    }
  }, [token, organizationId, status, offset])

  const loadAccounts = useCallback(async () => {
    if (!token || !organizationId) {
      setAccounts([])
      return
    }

    setAccountsLoading(true)

    try {
      const response = await fetch(
        `${API}/organizations/${organizationId}/accounts?include_inactive=false`,
        {
          headers: {
            Authorization: `Bearer ${token}`,
          },
        },
      )

      if (!response.ok) {
        throw new Error(getErrorMessage(await response.text()))
      }

      const data = await response.json()

      // Support either a plain list or a response containing an items list.
      const accountList: Account[] = Array.isArray(data)
        ? data
        : Array.isArray(data.items)
          ? data.items
          : []

      setAccounts(accountList.filter(
        (account) => account.is_active !== false,
      ))
    } catch (err) {
      setAccounts([])
      setError(
        err instanceof Error
          ? `Unable to load Chart of Accounts: ${err.message}`
          : 'Unable to load Chart of Accounts.',
      )
    } finally {
      setAccountsLoading(false)
    }
  }, [token, organizationId])

  useEffect(() => {
    setSelected(null)
    setOffset(0)
    setSuccess('')
  }, [organizationId, status])

  useEffect(() => {
    loadTransactions()
  }, [loadTransactions])

  useEffect(() => {
    loadAccounts()
  }, [loadAccounts])

  async function viewDetails(transaction: Transaction) {
    setSelected(transaction)
    setAction(null)
    setNote('')
    setCorrectionNote('')
    setError('')
    setSuccess('')
    setDetailsLoading(true)

    setDirection(
      transaction.direction === 'credit' ? 'credit' : 'debit',
    )
    setAccountCode(transaction.suggested_account_code || '')

    try {
      const params = new URLSearchParams({
        organization_id: organizationId,
      })

      const response = await fetch(
        `${API}/transaction-review/${transaction.id}?${params.toString()}`,
        {
          headers: {
            Authorization: `Bearer ${token}`,
          },
        },
      )

      if (!response.ok) {
        throw new Error(getErrorMessage(await response.text()))
      }

      const data: Transaction = await response.json()

      setSelected(data)
      setDirection(
        data.direction === 'credit' ? 'credit' : 'debit',
      )
      setAccountCode(data.suggested_account_code || '')
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Unable to load transaction details.',
      )
    } finally {
      setDetailsLoading(false)
    }
  }

  async function saveCorrection() {
    if (!selected) return

    setCorrectionLoading(true)
    setError('')
    setSuccess('')

    try {
      const params = new URLSearchParams({
        organization_id: organizationId,
      })

      const response = await fetch(
        `${API}/transaction-review/${selected.id}/correction?${params.toString()}`,
        {
          method: 'PUT',
          headers: {
            Authorization: `Bearer ${token}`,
            'Content-Type': 'application/json',
          },
          body: JSON.stringify({
            direction,
            suggested_account_code: accountCode || null,
            note: correctionNote.trim() || null,
          }),
        },
      )

      if (!response.ok) {
        throw new Error(getErrorMessage(await response.text()))
      }

      const updated: Transaction = await response.json()

      setSelected(updated)
      setDirection(
        updated.direction === 'credit' ? 'credit' : 'debit',
      )
      setAccountCode(updated.suggested_account_code || '')
      setCorrectionNote('')
      setSuccess('Transaction corrections saved successfully.')

      await loadTransactions()
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Unable to save transaction corrections.',
      )
    } finally {
      setCorrectionLoading(false)
    }
  }

  async function submitAction() {
    if (!selected || !action) return

    if (
      (action === 'reject' || action === 'request-information') &&
      !note.trim()
    ) {
      setError('Please enter a note for this action.')
      return
    }

    if (action === 'approve' && !['debit', 'credit'].includes(selected.direction)) {
      setError('Please correct the transaction direction before approving.')
      return
    }

    setActionLoading(true)
    setError('')
    setSuccess('')

    try {
      const params = new URLSearchParams({
        organization_id: organizationId,
      })

      const response = await fetch(
        `${API}/transaction-review/${selected.id}/${action}?${params.toString()}`,
        {
          method: 'POST',
          headers: {
            Authorization: `Bearer ${token}`,
            'Content-Type': 'application/json',
          },
          body: JSON.stringify({
            note: note.trim() || null,
          }),
        },
      )

      if (!response.ok) {
        throw new Error(getErrorMessage(await response.text()))
      }

      const data = await response.json()

      setSuccess(data.message || 'Review action completed.')
      setSelected(null)
      setAction(null)
      setNote('')

      await loadTransactions()
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Unable to complete review action.',
      )
    } finally {
      setActionLoading(false)
    }
  }

  const currentStart = total === 0 ? 0 : offset + 1
  const currentEnd = Math.min(offset + PAGE_SIZE, total)
  const canGoBack = offset > 0
  const canGoForward = offset + PAGE_SIZE < total

  const canEdit =
    selected?.review_status === 'pending_review' ||
    selected?.review_status === 'needs_information'

  return (
    <div className="transaction-review-page">
      <div className="review-summary">
        <div>
          <span className="review-summary-label">
            Transactions in this view
          </span>
          <strong>{total}</strong>
          <span className="muted">{statusLabels[status]}</span>
        </div>

        <button
          className="secondary-button"
          onClick={loadTransactions}
          disabled={loading}
        >
          <RefreshCw size={16} />
          Refresh
        </button>
      </div>

      <div className="review-toolbar">
        <div className="review-filters">
          {(
            [
              'pending_review',
              'needs_information',
              'approved',
              'rejected',
            ] as ReviewStatus[]
          ).map((item) => (
            <button
              key={item}
              className={`review-filter ${status === item ? 'active' : ''}`}
              onClick={() => setStatus(item)}
            >
              {statusLabels[item]}
            </button>
          ))}
        </div>
      </div>

      {error && (
        <div className="error-banner">
          <AlertCircle size={17} />
          {error}
        </div>
      )}

      {success && (
        <div className="success-banner">
          <CheckCircle2 size={17} />
          {success}
        </div>
      )}

      <div className="panel transaction-table-panel">
        <div className="panel-heading">
          <div>
            <h2>Transaction review queue</h2>
            <p className="muted">
              Review transactions extracted from your uploaded documents.
            </p>
          </div>
          <Search size={20} />
        </div>

        {loading ? (
          <div className="review-empty">
            <RefreshCw className="review-spinner" size={25} />
            <p>Loading transactions...</p>
          </div>
        ) : transactions.length === 0 ? (
          <div className="review-empty">
            <FileText size={35} />
            <h3>No transactions found</h3>
            <p>
              There are no transactions with this review status
              for the selected organization.
            </p>
          </div>
        ) : (
          <div className="transaction-table-wrap">
            <table className="transaction-table">
              <thead>
                <tr>
                  <th>Date</th>
                  <th>Description</th>
                  <th>Counterparty</th>
                  <th>Amount</th>
                  <th>Suggested account</th>
                  <th>Status</th>
                  <th>Details</th>
                </tr>
              </thead>

              <tbody>
                {transactions.map((item) => (
                  <tr key={item.id}>
                    <td>{formatDate(item.transaction_date)}</td>
                    <td>
                      <strong>{item.description}</strong>
                      <small>
                        {item.source_document.original_filename}
                      </small>
                    </td>
                    <td>{item.counterparty || '—'}</td>
                    <td className="amount-cell">
                      {formatAmount(item.amount, item.currency || currency)}
                      <small>{item.direction}</small>
                    </td>
                    <td>
                      {item.suggested_account_name || '—'}
                      {item.suggested_account_code && (
                        <small>{item.suggested_account_code}</small>
                      )}
                    </td>
                    <td>
                      <span className={`review-status ${item.review_status}`}>
                        {statusLabels[item.review_status]}
                      </span>
                    </td>
                    <td>
                      <button
                        className="table-action"
                        onClick={() => viewDetails(item)}
                      >
                        <Eye size={16} />
                        View
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <div className="review-pagination">
          <span>
            Showing {currentStart}–{currentEnd} of {total}
          </span>

          <div>
            <button
              className="pagination-button"
              disabled={!canGoBack || loading}
              onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
            >
              <ChevronLeft size={17} />
            </button>
            <button
              className="pagination-button"
              disabled={!canGoForward || loading}
              onClick={() => setOffset(offset + PAGE_SIZE)}
            >
              <ChevronRight size={17} />
            </button>
          </div>
        </div>
      </div>

      {selected && (
        <div
          className="review-modal-overlay"
          onClick={() => {
            if (!actionLoading && !correctionLoading) {
              setSelected(null)
            }
          }}
        >
          <div
            className="review-modal"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="review-modal-header">
              <div>
                <p className="eyebrow">TRANSACTION DETAILS</p>
                <h2>{selected.description}</h2>
              </div>

              <button
                className="icon-button"
                onClick={() => setSelected(null)}
                disabled={actionLoading || correctionLoading}
              >
                <X size={20} />
              </button>
            </div>

            {detailsLoading ? (
              <p>Loading details...</p>
            ) : (
              <>
                <div className="review-detail-grid">
                  <Detail
                    label="Transaction date"
                    value={formatDate(selected.transaction_date)}
                  />
                  <Detail
                    label="Amount"
                    value={formatAmount(
                      selected.amount,
                      selected.currency || currency,
                    )}
                  />
                  <Detail
                    label="Direction"
                    value={selected.direction}
                  />
                  <Detail
                    label="Counterparty"
                    value={selected.counterparty || '—'}
                  />
                  <Detail
                    label="Reference"
                    value={selected.reference || '—'}
                  />
                  <Detail
                    label="Review status"
                    value={statusLabels[selected.review_status]}
                  />
                  <Detail
                    label="Extraction confidence"
                    value={`${(Number(selected.extraction_confidence) * 100).toFixed(1)}%`}
                  />
                  <Detail
                    label="Classification confidence"
                    value={
                      selected.classification_confidence == null
                        ? '—'
                        : `${(Number(selected.classification_confidence) * 100).toFixed(1)}%`
                    }
                  />
                  <Detail
                    label="Suggested account"
                    value={
                      selected.suggested_account_name || 'Not assigned'
                    }
                  />
                  <Detail
                    label="Source document"
                    value={selected.source_document.original_filename}
                  />
                  <Detail
                    label="Source location"
                    value={selected.source_locator}
                  />
                  <Detail
                    label="Source page"
                    value={selected.source_page_number?.toString() || '—'}
                  />
                </div>

                <div className="review-evidence">
                  <h3>Source evidence</h3>
                  <p>
                    {selected.evidence_text || 'No evidence text provided.'}
                  </p>
                </div>

                {selected.validation_issues.length > 0 && (
                  <div className="review-validation">
                    <h3>Validation issues</h3>
                    <ul>
                      {selected.validation_issues.map((issue, index) => (
                        <li key={index}>
                          {typeof issue === 'string'
                            ? issue
                            : JSON.stringify(issue)}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                {selected.review_note && (
                  <div className="review-evidence">
                    <h3>Previous review note</h3>
                    <p>{selected.review_note}</p>
                  </div>
                )}

                {canEdit && (
                  <>
                    <div className="review-actions correction-panel">
                      <h3>Correct transaction details</h3>
                      <p className="muted">
                        Confirm the transaction direction and assign the
                        appropriate account before approval.
                      </p>

                      <label htmlFor="correction-direction">
                        Transaction direction
                      </label>
                      <select
                        id="correction-direction"
                        value={direction}
                        onChange={(e) =>
                          setDirection(e.target.value as 'debit' | 'credit')
                        }
                        disabled={correctionLoading}
                      >
                        <option value="debit">Debit</option>
                        <option value="credit">Credit</option>
                      </select>

                      <label htmlFor="correction-account">
                        Chart of Accounts
                      </label>
                      <select
                        id="correction-account"
                        value={accountCode}
                        onChange={(e) => setAccountCode(e.target.value)}
                        disabled={accountsLoading || correctionLoading}
                      >
                        <option value="">No account selected</option>
                        {accounts.map((account) => (
                          <option
                            key={account.id}
                            value={account.code}
                          >
                            {account.code} — {account.name}
                            {account.account_type
                              ? ` (${account.account_type})`
                              : ''}
                          </option>
                        ))}
                      </select>

                      {accountsLoading && (
                        <p className="muted">Loading accounts...</p>
                      )}

                      {!accountsLoading && accounts.length === 0 && (
                        <p className="muted">
                          No active accounts were returned. Check your
                          Chart of Accounts.
                        </p>
                      )}

                      <label htmlFor="correction-note">
                        Correction note
                      </label>
                      <textarea
                        id="correction-note"
                        value={correctionNote}
                        onChange={(e) => setCorrectionNote(e.target.value)}
                        placeholder="Explain why this correction is needed..."
                        rows={3}
                        disabled={correctionLoading}
                      />

                      <button
                        className="primary-button"
                        onClick={saveCorrection}
                        disabled={correctionLoading || accountsLoading}
                      >
                        <Save size={16} />
                        {correctionLoading
                          ? 'Saving corrections...'
                          : 'Save Corrections'}
                      </button>
                    </div>

                    <div className="review-actions">
                      <h3>Review this transaction</h3>

                      <div className="review-action-buttons">
                        <button
                          className="review-approve-button"
                          disabled={
                            selected.direction === 'unknown' ||
                            correctionLoading
                          }
                          onClick={() => {
                            setAction('approve')
                            setNote('')
                            setError('')
                          }}
                        >
                          <CheckCircle2 size={17} />
                          Approve
                        </button>

                        <button
                          className="review-reject-button"
                          onClick={() => {
                            setAction('reject')
                            setNote('')
                            setError('')
                          }}
                        >
                          <XCircle size={17} />
                          Reject
                        </button>

                        <button
                          className="review-info-button"
                          onClick={() => {
                            setAction('request-information')
                            setNote('')
                            setError('')
                          }}
                        >
                          <MessageSquare size={17} />
                          Request information
                        </button>
                      </div>

                      {action && (
                        <div className="review-action-form">
                          <label>
                            {action === 'approve'
                              ? 'Optional review note'
                              : 'Review note (required)'}
                          </label>

                          <textarea
                            value={note}
                            onChange={(e) => setNote(e.target.value)}
                            placeholder="Explain your review decision..."
                            rows={3}
                          />

                          <div className="review-action-confirm">
                            <button
                              className="secondary-button"
                              disabled={actionLoading}
                              onClick={() => setAction(null)}
                            >
                              Cancel
                            </button>

                            <button
                              className="primary-button"
                              disabled={actionLoading}
                              onClick={submitAction}
                            >
                              {actionLoading
                                ? 'Submitting...'
                                : 'Confirm action'}
                            </button>
                          </div>
                        </div>
                      )}
                    </div>
                  </>
                )}
              </>
            )}
          </div>
        </div>
      )}
    </div>
  )
}

function Detail({
  label,
  value,
}: {
  label: string
  value: string
}) {
  return (
    <div className="review-detail-item">
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  )
}
