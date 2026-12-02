
import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import {
  BookOpen,
  Plus,
  RefreshCw,
  Search,
  Wallet,
  CalendarDays,
  ChevronDown,
  X,
} from 'lucide-react'

type Account = {
  id: string
  organization_id: string
  code: string
  name: string
  account_type: 'asset' | 'liability' | 'equity' | 'revenue' | 'expense'
  is_active: boolean
  is_cash_equivalent: boolean
  cash_flow_category: 'operating' | 'investing' | 'financing' | null
  description: string | null
}

type LedgerRow = {
  entry_id: string
  entry_date: string
  reference: string | null
  description: string
  line_no: number
  debit: number | string
  credit: number | string
  running_balance: number | string
  balance_side: string
}

type LedgerReport = {
  organization_id: string
  account_id: string
  account_code: string
  account_name: string
  period_start: string
  period_end: string
  opening_balance: number | string
  rows: LedgerRow[]
  total_debits: number | string
  total_credits: number | string
  closing_balance: number | string
}

type Props = {
  token: string
  organizationId: string
  currency: string
}

const today = () => new Date().toISOString().slice(0, 10)
const monthStart = () => `${today().slice(0, 7)}-01`

const accountTypes = ['asset', 'liability', 'equity', 'revenue', 'expense'] as const

function money(value: number | string | null | undefined, currency: string) {
  const amount = Number(value ?? 0)
  return new Intl.NumberFormat(undefined, {
    style: 'currency',
    currency: currency || 'USD',
    maximumFractionDigits: 2,
  }).format(Number.isFinite(amount) ? amount : 0)
}

function dateLabel(value: string) {
  if (!value) return '—'
  return new Date(`${value.slice(0, 10)}T00:00:00`).toLocaleDateString()
}

async function readError(response: Response) {
  try {
    const data = await response.json()
    if (typeof data.detail === 'string') return data.detail
    return JSON.stringify(data.detail ?? data)
  } catch {
    return `Request failed (${response.status})`
  }
}

export default function AccountingPage({ token, organizationId, currency }: Props) {
  const [activeTab, setActiveTab] = useState<'accounts' | 'ledger'>('accounts')
  const [accounts, setAccounts] = useState<Account[]>([])
  const [includeInactive, setIncludeInactive] = useState(false)
  const [accountSearch, setAccountSearch] = useState('')
  const [loadingAccounts, setLoadingAccounts] = useState(true)
  const [accountsError, setAccountsError] = useState('')
  const [showCreate, setShowCreate] = useState(false)
  const [creating, setCreating] = useState(false)
  const [createError, setCreateError] = useState('')
  const [createSuccess, setCreateSuccess] = useState('')

  const [form, setForm] = useState({
    code: '',
    name: '',
    account_type: 'asset',
    is_cash_equivalent: false,
    cash_flow_category: '',
    description: '',
  })

  const [selectedAccountId, setSelectedAccountId] = useState('')
  const [startDate, setStartDate] = useState(monthStart())
  const [endDate, setEndDate] = useState(today())
  const [ledger, setLedger] = useState<LedgerReport | null>(null)
  const [loadingLedger, setLoadingLedger] = useState(false)
  const [ledgerError, setLedgerError] = useState('')
  const [ledgerSearch, setLedgerSearch] = useState('')

  const headers = useMemo(
    () => ({ Authorization: `Bearer ${token}` }),
    [token],
  )

  const loadAccounts = useCallback(async () => {
    setLoadingAccounts(true)
    setAccountsError('')
    try {
      const query = includeInactive ? '?include_inactive=true' : ''
      const response = await fetch(
        `/api/v1/organizations/${organizationId}/accounts${query}`,
        { headers },
      )
      if (!response.ok) throw new Error(await readError(response))
      const data: Account[] = await response.json()
      setAccounts(data)
      setSelectedAccountId((current) =>
        current && data.some((account) => account.id === current)
          ? current
          : data.find((account) => account.is_active)?.id ?? data[0]?.id ?? '',
      )
    } catch (error) {
      setAccountsError(error instanceof Error ? error.message : 'Could not load accounts.')
    } finally {
      setLoadingAccounts(false)
    }
  }, [organizationId, headers, includeInactive])

  useEffect(() => {
    void loadAccounts()
  }, [loadAccounts])

  const loadLedger = useCallback(async () => {
    if (!selectedAccountId) {
      setLedger(null)
      setLedgerError('Select an account to view its General Ledger.')
      return
    }
    if (!startDate || !endDate || startDate > endDate) {
      setLedger(null)
      setLedgerError('Please select a valid date range.')
      return
    }

    setLoadingLedger(true)
    setLedgerError('')
    try {
      const params = new URLSearchParams({
        organization_id: organizationId,
        start_date: startDate,
        end_date: endDate,
      })
      const response = await fetch(
        `/api/v1/general-ledger/${selectedAccountId}?${params.toString()}`,
        { headers },
      )
      if (!response.ok) throw new Error(await readError(response))
      setLedger(await response.json())
    } catch (error) {
      setLedger(null)
      setLedgerError(error instanceof Error ? error.message : 'Could not load the General Ledger.')
    } finally {
      setLoadingLedger(false)
    }
  }, [selectedAccountId, organizationId, startDate, endDate, headers])

  useEffect(() => {
    if (activeTab === 'ledger' && selectedAccountId) void loadLedger()
  }, [activeTab, selectedAccountId, loadLedger])

  async function createAccount(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setCreating(true)
    setCreateError('')
    setCreateSuccess('')

    const payload = {
      code: form.code.trim(),
      name: form.name.trim(),
      account_type: form.account_type,
      is_cash_equivalent: form.is_cash_equivalent,
      cash_flow_category: form.cash_flow_category || null,
      description: form.description.trim() || null,
    }

    try {
      const response = await fetch(
        `/api/v1/organizations/${organizationId}/accounts`,
        {
          method: 'POST',
          headers: { ...headers, 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        },
      )
      if (!response.ok) throw new Error(await readError(response))
      const created: Account = await response.json()
      setAccounts((current) => [...current, created].sort((a, b) => a.code.localeCompare(b.code)))
      setSelectedAccountId(created.id)
      setForm({
        code: '',
        name: '',
        account_type: 'asset',
        is_cash_equivalent: false,
        cash_flow_category: '',
        description: '',
      })
      setCreateSuccess(`Account ${created.code} — ${created.name} created successfully.`)
      setShowCreate(false)
    } catch (error) {
      setCreateError(error instanceof Error ? error.message : 'Could not create account.')
    } finally {
      setCreating(false)
    }
  }

  const filteredAccounts = accounts.filter((account) => {
    const search = accountSearch.toLowerCase()
    return (
      account.code.toLowerCase().includes(search) ||
      account.name.toLowerCase().includes(search) ||
      account.account_type.toLowerCase().includes(search)
    )
  })

  const filteredRows = (ledger?.rows ?? []).filter((row) => {
    const search = ledgerSearch.toLowerCase()
    return (
      (row.description ?? '').toLowerCase().includes(search) ||
      (row.reference ?? '').toLowerCase().includes(search) ||
      row.entry_date.includes(search)
    )
  })

  const selectedAccount = accounts.find((account) => account.id === selectedAccountId)

  return (
    <div className="accounting-page">
      <div className="accounting-heading">
        <div>
          <div className="accounting-eyebrow">ACCOUNTING WORKSPACE</div>
          <h1>Accounting</h1>
          <p>Manage your chart of accounts and inspect posted ledger activity.</p>
        </div>
        <button className="accounting-refresh" onClick={() => void loadAccounts()} disabled={loadingAccounts}>
          <RefreshCw size={15} className={loadingAccounts ? 'accounting-spin' : ''} />
          Refresh
        </button>
      </div>

      <div className="accounting-tabs">
        <button
          className={activeTab === 'accounts' ? 'active' : ''}
          onClick={() => setActiveTab('accounts')}
        >
          <Wallet size={16} /> Chart of Accounts
        </button>
        <button
          className={activeTab === 'ledger' ? 'active' : ''}
          onClick={() => setActiveTab('ledger')}
        >
          <BookOpen size={16} /> General Ledger
        </button>
      </div>

      {createSuccess && <div className="accounting-alert success">{createSuccess}</div>}
      {createError && <div className="accounting-alert error">{createError}</div>}

      {activeTab === 'accounts' && (
        <section className="accounting-panel">
          <div className="accounting-panel-heading">
            <div>
              <h2>Chart of Accounts</h2>
              <p>{accounts.length} account{accounts.length === 1 ? '' : 's'} loaded for this organization</p>
            </div>
            <button className="accounting-primary" onClick={() => { setShowCreate(true); setCreateError('') }}>
              <Plus size={16} /> Add Account
            </button>
          </div>

          <div className="accounting-toolbar">
            <div className="accounting-search">
              <Search size={16} />
              <input
                value={accountSearch}
                onChange={(event) => setAccountSearch(event.target.value)}
                placeholder="Search by code, name or type..."
              />
            </div>
            <label className="accounting-checkbox">
              <input
                type="checkbox"
                checked={includeInactive}
                onChange={(event) => setIncludeInactive(event.target.checked)}
              />
              Include inactive accounts
            </label>
          </div>

          {accountsError && <div className="accounting-alert error">{accountsError}</div>}
          {loadingAccounts ? (
            <div className="accounting-empty">Loading accounts...</div>
          ) : filteredAccounts.length === 0 ? (
            <div className="accounting-empty">No accounts found. Try another search or create an account.</div>
          ) : (
            <div className="accounting-table-wrap">
              <table className="accounting-table">
                <thead>
                  <tr>
                    <th>Account Code</th>
                    <th>Account Name</th>
                    <th>Type</th>
                    <th>Cash Equivalent</th>
                    <th>Cash Flow</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredAccounts.map((account) => (
                    <tr key={account.id}>
                      <td className="accounting-code">{account.code}</td>
                      <td>
                        <strong>{account.name}</strong>
                        {account.description && <small>{account.description}</small>}
                      </td>
                      <td><span className={`accounting-type ${account.account_type}`}>{account.account_type}</span></td>
                      <td>{account.is_cash_equivalent ? 'Yes' : 'No'}</td>
                      <td>{account.cash_flow_category || '—'}</td>
                      <td>
                        <span className={`accounting-status ${account.is_active ? 'active' : 'inactive'}`}>
                          {account.is_active ? 'Active' : 'Inactive'}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {activeTab === 'ledger' && (
        <section className="accounting-panel">
          <div className="accounting-panel-heading">
            <div>
              <h2>General Ledger</h2>
              <p>Review posted, non-simulated journal activity for an account.</p>
            </div>
            <button className="accounting-refresh" onClick={() => void loadLedger()} disabled={loadingLedger}>
              <RefreshCw size={15} className={loadingLedger ? 'accounting-spin' : ''} />
              Refresh Ledger
            </button>
          </div>

          <div className="accounting-ledger-filters">
            <label>
              Account
              <div className="accounting-select-wrap">
                <select value={selectedAccountId} onChange={(event) => setSelectedAccountId(event.target.value)}>
                  <option value="">Select an account</option>
                  {accounts.map((account) => (
                    <option key={account.id} value={account.id}>
                      {account.code} — {account.name}{account.is_active ? '' : ' (Inactive)'}
                    </option>
                  ))}
                </select>
                <ChevronDown size={15} />
              </div>
            </label>
            <label>
              Start date
              <input type="date" value={startDate} max={endDate} onChange={(event) => setStartDate(event.target.value)} />
            </label>
            <label>
              End date
              <input type="date" value={endDate} min={startDate} onChange={(event) => setEndDate(event.target.value)} />
            </label>
            <button className="accounting-primary" onClick={() => void loadLedger()} disabled={loadingLedger || !selectedAccountId || startDate > endDate}>
              <CalendarDays size={15} /> Generate
            </button>
          </div>

          {ledgerError && <div className="accounting-alert error">{ledgerError}</div>}

          {loadingLedger ? (
            <div className="accounting-empty">Generating General Ledger...</div>
          ) : ledger ? (
            <>
              <div className="accounting-ledger-title">
                <div>
                  <strong>{ledger.account_code} — {ledger.account_name}</strong>
                  <span>{dateLabel(ledger.period_start)} to {dateLabel(ledger.period_end)}</span>
                </div>
                <span className="accounting-ledger-count">{ledger.rows.length} ledger rows</span>
              </div>

              <div className="accounting-metrics">
                <div><span>Opening Balance</span><strong>{money(ledger.opening_balance, currency)}</strong></div>
                <div><span>Total Debits</span><strong>{money(ledger.total_debits, currency)}</strong></div>
                <div><span>Total Credits</span><strong>{money(ledger.total_credits, currency)}</strong></div>
                <div><span>Closing Balance</span><strong>{money(ledger.closing_balance, currency)}</strong></div>
              </div>

              <div className="accounting-toolbar">
                <div className="accounting-search">
                  <Search size={16} />
                  <input
                    value={ledgerSearch}
                    onChange={(event) => setLedgerSearch(event.target.value)}
                    placeholder="Search description, reference or date..."
                  />
                </div>
              </div>

              {filteredRows.length === 0 ? (
                <div className="accounting-empty">No posted ledger entries found for this date range.</div>
              ) : (
                <div className="accounting-table-wrap">
                  <table className="accounting-table">
                    <thead>
                      <tr>
                        <th>Date</th>
                        <th>Reference</th>
                        <th>Description</th>
                        <th>Line</th>
                        <th className="numeric">Debit</th>
                        <th className="numeric">Credit</th>
                        <th className="numeric">Running Balance</th>
                      </tr>
                    </thead>
                    <tbody>
                      {filteredRows.map((row, index) => (
                        <tr key={`${row.entry_id}-${row.line_no}-${index}`}>
                          <td>{dateLabel(row.entry_date)}</td>
                          <td className="accounting-code">{row.reference || '—'}</td>
                          <td>{row.description || '—'}</td>
                          <td>{row.line_no}</td>
                          <td className="numeric">{money(row.debit, currency)}</td>
                          <td className="numeric">{money(row.credit, currency)}</td>
                          <td className="numeric"><strong>{money(row.running_balance, currency)}</strong><small>{row.balance_side}</small></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              <p className="accounting-footnote">
                This ledger includes posted entries only and excludes simulated entries. It does not include draft journal entries.
              </p>
            </>
          ) : (
            <div className="accounting-empty">
              {selectedAccount
                ? 'Choose a date range and select Generate to view this account’s ledger.'
                : 'No accounts are available. Create or load accounts first.'}
            </div>
          )}
        </section>
      )}

      {showCreate && (
        <div className="accounting-modal-backdrop" onMouseDown={(event) => {
          if (event.target === event.currentTarget) setShowCreate(false)
        }}>
          <div className="accounting-modal">
            <div className="accounting-modal-heading">
              <div>
                <h2>Create Account</h2>
                <p>Add an account to this organization’s chart of accounts.</p>
              </div>
              <button className="accounting-icon-button" onClick={() => setShowCreate(false)} aria-label="Close">
                <X size={18} />
              </button>
            </div>

            <form onSubmit={createAccount}>
              <div className="accounting-form-grid">
                <label>
                  Account code *
                  <input required maxLength={30} value={form.code} onChange={(event) => setForm({ ...form, code: event.target.value })} placeholder="e.g. 1001" />
                </label>
                <label>
                  Account name *
                  <input required maxLength={200} value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} placeholder="e.g. Cash at Bank" />
                </label>
                <label>
                  Account type *
                  <select value={form.account_type} onChange={(event) => setForm({ ...form, account_type: event.target.value })}>
                    {accountTypes.map((type) => <option key={type} value={type}>{type.charAt(0).toUpperCase() + type.slice(1)}</option>)}
                  </select>
                </label>
                <label>
                  Cash-flow category
                  <select value={form.cash_flow_category} onChange={(event) => setForm({ ...form, cash_flow_category: event.target.value })}>
                    <option value="">Not specified</option>
                    <option value="operating">Operating</option>
                    <option value="investing">Investing</option>
                    <option value="financing">Financing</option>
                  </select>
                </label>
              </div>

              <label className="accounting-checkbox accounting-cash-check">
                <input type="checkbox" checked={form.is_cash_equivalent} onChange={(event) => setForm({ ...form, is_cash_equivalent: event.target.checked })} />
                This account is a cash equivalent
              </label>

              <label className="accounting-description-label">
                Description
                <textarea maxLength={5000} rows={3} value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} placeholder="Optional account description..." />
              </label>

              {createError && <div className="accounting-alert error">{createError}</div>}

              <div className="accounting-modal-actions">
                <button type="button" className="accounting-secondary" onClick={() => setShowCreate(false)}>Cancel</button>
                <button type="submit" className="accounting-primary" disabled={creating}>
                  {creating ? 'Creating...' : 'Create Account'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  )
}
