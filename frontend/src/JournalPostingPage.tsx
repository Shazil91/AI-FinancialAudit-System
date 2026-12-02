
import { useCallback, useEffect, useState } from 'react'
import {
  BookOpen,
  CheckCircle2,
  FileText,
  LoaderCircle,
  RefreshCw,
  Send,
} from 'lucide-react'

interface Props {
  token: string
  organizationId: string
}

interface Account {
  id: string
  code: string
  name: string
  account_type: string
}

interface Period {
  id: string
  name: string
  start_date: string
  end_date: string
  is_closed: boolean
}

interface Candidate {
  id: string
  description: string
  transaction_date: string
  counterparty?: string | null
  amount: number
  currency: string
  direction: string
  suggested_account_name?: string | null
  suggested_account_code?: string | null
  source_document?: { original_filename: string } | null
}

interface Draft {
  journal_entry_id: string
  reference: string
  entry_date: string
  description: string
  status: string
  debit_total: number
  credit_total: number
  message: string
}

export default function JournalPostingPage({ token, organizationId }: Props) {
  const [accounts, setAccounts] = useState<Account[]>([])
  const [periods, setPeriods] = useState<Period[]>([])
  const [candidates, setCandidates] = useState<Candidate[]>([])
  const [selectedCandidate, setSelectedCandidate] = useState('')
  const [periodId, setPeriodId] = useState('')
  const [debitAccountId, setDebitAccountId] = useState('')
  const [creditAccountId, setCreditAccountId] = useState('')
  const [draft, setDraft] = useState<Draft | null>(null)
  const [loading, setLoading] = useState(true)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')

  const headers = { Authorization: `Bearer ${token}` }

  const loadData = useCallback(async () => {
    setLoading(true)
    setError('')

    try {
      const [accountRes, periodRes, candidateRes] = await Promise.all([
        fetch(`/api/v1/organizations/${organizationId}/accounts`, { headers }),
        fetch(`/api/v1/organizations/${organizationId}/periods`, { headers }),
        fetch(
          `/api/v1/transaction-review?organization_id=${organizationId}&review_status=approved&limit=100`,
          { headers },
        ),
      ])

      const responses = [accountRes, periodRes, candidateRes]
      for (const response of responses) {
        if (!response.ok) {
          const data = await response.json().catch(() => ({}))
          throw new Error(data.detail || 'Unable to load journal posting data.')
        }
      }

      const [accountData, periodData, candidateData] = await Promise.all(
        responses.map((response) => response.json()),
      )

      setAccounts(accountData)
      setPeriods(periodData)
      setCandidates(candidateData.items || [])

      if (!periodId) {
        const openPeriod = periodData.find((p: Period) => !p.is_closed)
        if (openPeriod) setPeriodId(openPeriod.id)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Something went wrong.')
    } finally {
      setLoading(false)
    }
  }, [organizationId, token])

  useEffect(() => {
    loadData()
  }, [loadData])

  const candidate = candidates.find((item) => item.id === selectedCandidate)

  async function createDraft() {
    if (!candidate || !periodId || !debitAccountId || !creditAccountId) {
      setError('Select a transaction, period, debit account and credit account.')
      return
    }

    if (debitAccountId === creditAccountId) {
      setError('Debit and credit accounts must be different.')
      return
    }

    setSubmitting(true)
    setError('')
    setSuccess('')

    try {
      const response = await fetch(
        `/api/v1/transaction-journal/${candidate.id}/create-draft?organization_id=${organizationId}`,
        {
          method: 'POST',
          headers: { ...headers, 'Content-Type': 'application/json' },
          body: JSON.stringify({
            organization_id: organizationId,
            period_id: periodId,
            debit_account_id: debitAccountId,
            credit_account_id: creditAccountId,
            is_simulated: false,
          }),
        },
      )

      const data = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(data.detail || 'Could not create draft.')

      setDraft(data)
      setSuccess('Draft journal entry created successfully.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not create draft.')
    } finally {
      setSubmitting(false)
    }
  }

  async function postDraft() {
    if (!draft) return
    if (!window.confirm('Post this journal entry? This will affect the General Ledger.')) return

    setSubmitting(true)
    setError('')
    setSuccess('')

    try {
      const response = await fetch(
        `/api/v1/transaction-journal/${draft.journal_entry_id}/post?organization_id=${organizationId}`,
        { method: 'POST', headers },
      )

      const data = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(data.detail || 'Could not post journal entry.')

      setSuccess(data.message || 'Journal entry posted successfully.')
      setDraft(null)
      setSelectedCandidate('')
      await loadData()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not post journal entry.')
    } finally {
      setSubmitting(false)
    }
  }

  const money = (amount: number, currency = 'PKR') =>
    new Intl.NumberFormat('en-US', {
      style: 'currency',
      currency,
      maximumFractionDigits: 2,
    }).format(amount)

  if (loading) {
    return <div className="journal-loading"><LoaderCircle className="spin" /> Loading journal data...</div>
  }

  return (
    <div className="journal-page">
      <div className="journal-header">
        <div>
          <span className="journal-eyebrow">ACCOUNTING WORKSPACE</span>
          <h1>Journal Posting</h1>
          <p>Convert approved transactions into accounting journal entries.</p>
        </div>
        <button className="journal-secondary-btn" onClick={loadData}>
          <RefreshCw size={15} /> Refresh
        </button>
      </div>

      {error && <div className="journal-alert journal-error">{error}</div>}
      {success && <div className="journal-alert journal-success"><CheckCircle2 size={17} /> {success}</div>}

      <div className="journal-stats">
        <div><strong>{candidates.length}</strong><span>Approved transactions</span></div>
        <div><strong>{periods.filter(p => !p.is_closed).length}</strong><span>Open accounting periods</span></div>
        <div><strong>{accounts.length}</strong><span>Available accounts</span></div>
      </div>

      <section className="journal-card">
        <h2><FileText size={19} /> Select approved transaction</h2>
        {candidates.length === 0 ? (
          <p className="journal-empty">No approved transactions are currently available for journal creation.</p>
        ) : (
          <select value={selectedCandidate} onChange={e => { setSelectedCandidate(e.target.value); setDraft(null) }}>
            <option value="">Choose a transaction...</option>
            {candidates.map(item => (
              <option key={item.id} value={item.id}>
                {item.transaction_date} — {item.description} — {money(item.amount, item.currency)}
              </option>
            ))}
          </select>
        )}

        {candidate && (
          <div className="journal-transaction-detail">
            <div><span>Description</span><strong>{candidate.description}</strong></div>
            <div><span>Date</span><strong>{candidate.transaction_date}</strong></div>
            <div><span>Counterparty</span><strong>{candidate.counterparty || 'Not provided'}</strong></div>
            <div><span>Amount</span><strong>{money(candidate.amount, candidate.currency)}</strong></div>
            <div><span>Direction</span><strong>{candidate.direction}</strong></div>
            <div><span>Suggested account</span><strong>{candidate.suggested_account_code || ''} {candidate.suggested_account_name || 'Not provided'}</strong></div>
            <div><span>Source document</span><strong>{candidate.source_document?.original_filename || 'Not available'}</strong></div>
          </div>
        )}
      </section>

      <section className="journal-card">
        <h2><BookOpen size={19} /> Journal configuration</h2>
        <div className="journal-form-grid">
          <label>
            Accounting period
            <select value={periodId} onChange={e => setPeriodId(e.target.value)}>
              <option value="">Select period...</option>
              {periods.filter(p => !p.is_closed).map(p => (
                <option key={p.id} value={p.id}>{p.name} ({p.start_date} – {p.end_date})</option>
              ))}
            </select>
          </label>
          <label>
            Debit account
            <select value={debitAccountId} onChange={e => setDebitAccountId(e.target.value)}>
              <option value="">Select debit account...</option>
              {accounts.filter(a => a.id !== creditAccountId).map(a => (
                <option key={a.id} value={a.id}>{a.code} — {a.name}</option>
              ))}
            </select>
          </label>
          <label>
            Credit account
            <select value={creditAccountId} onChange={e => setCreditAccountId(e.target.value)}>
              <option value="">Select credit account...</option>
              {accounts.filter(a => a.id !== debitAccountId).map(a => (
                <option key={a.id} value={a.id}>{a.code} — {a.name}</option>
              ))}
            </select>
          </label>
        </div>

        <button className="journal-primary-btn" onClick={createDraft} disabled={submitting || !candidate || !!draft}>
          {submitting ? <LoaderCircle className="spin" size={16} /> : <FileText size={16} />}
          Create Draft Journal Entry
        </button>
      </section>

      {draft && (
        <section className="journal-card journal-draft-card">
          <h2><CheckCircle2 size={19} /> Draft created</h2>
          <div className="journal-transaction-detail">
            <div><span>Reference</span><strong>{draft.reference}</strong></div>
            <div><span>Date</span><strong>{draft.entry_date}</strong></div>
            <div><span>Description</span><strong>{draft.description}</strong></div>
            <div><span>Status</span><strong>{draft.status}</strong></div>
            <div><span>Debit total</span><strong>{money(draft.debit_total, candidate?.currency || 'PKR')}</strong></div>
<div><span>Credit total</span><strong>{money(draft.credit_total, candidate?.currency || 'PKR')}</strong></div>
          </div>
          <p className="journal-warning">Review the entry carefully. Posting will add it to the General Ledger.</p>
          <button className="journal-primary-btn" onClick={postDraft} disabled={submitting}>
            {submitting ? <LoaderCircle className="spin" size={16} /> : <Send size={16} />}
            Post to General Ledger
          </button>
        </section>
      )}
    </div>
  )
}

