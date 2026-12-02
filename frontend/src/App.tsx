import DocumentsPage from './DocumentsPage'
import ReconciliationPage from './ReconciliationPage'
import TransactionReviewPage from './TransactionReviewPage'
import AccountingPage from './AccountingPage'
import AuditCenterPage from './AuditCenterPage'
import SettingsPage from './SettingsPage'
import JournalPostingPage from './JournalPostingPage'
import AuditFindingsPage from './AuditFindingsPage'
import FinancialAnalyticsPage from './FinancialAnalyticsPage'
import AuditTrailPage from './AuditTrailPage'
import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import {
  Activity,
  ArrowDownLeft,
  ArrowUpRight,
  Bell,
  BookOpen,
  Building2,
  CheckCircle2,
  ChevronDown,
  FileText,
  LayoutDashboard,
  LogOut,
  Menu,
  RefreshCw,
  Scale,
  Search,
  Settings,
  ShieldCheck,
  BarChart3,
  Wallet,
  X,
} from 'lucide-react'

const API = '/api/v1'

type Organization = {
  id: string
  name: string
  functional_currency?: string
}

type Period = {
  id: string
  name: string
  start_date: string
  end_date: string
  is_closed: boolean
}

type Statements = {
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

const navigation = [
  { name: 'Overview', icon: LayoutDashboard },
  { name: 'Financial Analytics', icon: BarChart3 },
  { name: 'Documents', icon: FileText },
  { name: 'Transactions', icon: ArrowDownLeft },
  { name: 'Reconciliation', icon: Scale },
  { name: 'Accounting', icon: BookOpen },
  { name: 'Journal Posting', icon: BookOpen },
  { name: 'AI Audit Center', icon: ShieldCheck },
  { name: 'Audit Findings', icon: ShieldCheck },
  { name: 'Audit Trail', icon: Activity },
  { name: 'Settings', icon: Settings },
]

function formatMoney(value?: number, currency = 'PKR') {
  if (value === undefined || value === null || !Number.isFinite(Number(value))) {
    return '—'
  }

  try {
    return new Intl.NumberFormat('en-US', {
      style: 'currency',
      currency,
      maximumFractionDigits: 2,
    }).format(Number(value))
  } catch {
    return `${currency} ${Number(value).toFixed(2)}`
  }
}

async function apiRequest<T>(
  path: string,
  token: string,
  options: RequestInit = {},
): Promise<T> {
  const response = await fetch(`${API}${path}`, {
    ...options,
    headers: {
      Authorization: `Bearer ${token}`,
      ...(options.body ? { 'Content-Type': 'application/json' } : {}),
      ...options.headers,
    },
  })

  if (!response.ok) {
    const message = await response.text()
    throw new Error(message || `Request failed (${response.status})`)
  }

  return response.json()
}

function App() {
  const [token, setToken] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [loginLoading, setLoginLoading] = useState(false)
  const [error, setError] = useState('')

  const [activePage, setActivePage] = useState('Overview')
  const [mobileMenu, setMobileMenu] = useState(false)

  const [organizations, setOrganizations] = useState<Organization[]>([])
  const [organizationId, setOrganizationId] = useState('')
  const [periods, setPeriods] = useState<Period[]>([])
  const [periodId, setPeriodId] = useState('')

  const [statements, setStatements] = useState<Statements | null>(null)
  const [loading, setLoading] = useState(false)
  const [dataError, setDataError] = useState('')

  const organization = organizations.find(
    (org) => org.id === organizationId,
  )

  const period = periods.find((item) => item.id === periodId)
  const currency = organization?.functional_currency || 'USD'

  async function handleLogin(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    setLoginLoading(true)

    try {
      const response = await fetch(`${API}/auth/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, password }),
      })

      if (!response.ok) {
        throw new Error('Login failed. Check your email and password.')
      }

      const data = await response.json()
      setToken(data.access_token)
      setPassword('')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to log in.')
    } finally {
      setLoginLoading(false)
    }
  }

  function logout() {
    setToken('')
    setOrganizations([])
    setPeriods([])
    setStatements(null)
    setOrganizationId('')
    setPeriodId('')
    setActivePage('Overview')
    setDataError('')
  }

  // Load organizations after login.
  useEffect(() => {
    if (!token) return

    setDataError('')

    apiRequest<Organization[]>('/organizations', token)
      .then((data) => {
        setOrganizations(data)
        setOrganizationId(data.length ? data[0].id : '')
      })
      .catch((err) => setDataError(err.message))
  }, [token])

  // Load accounting periods when the organization changes.
  useEffect(() => {
    if (!token || !organizationId) {
      setPeriods([])
      setPeriodId('')
      setStatements(null)
      return
    }

    setStatements(null)
    setDataError('')

    apiRequest<Period[]>(
      `/organizations/${organizationId}/periods`,
      token,
    )
      .then((data) => {
        setPeriods(data)
        setPeriodId(data.length ? data[0].id : '')
      })
      .catch((err) => setDataError(err.message))
  }, [token, organizationId])

  // Load financial statements when the accounting period changes.
  useEffect(() => {
    if (!token || !organizationId || !periodId) {
      setStatements(null)
      return
    }

    let cancelled = false

    setLoading(true)
    setDataError('')

    apiRequest<Statements>(
      `/financial-statements/${periodId}?organization_id=${organizationId}`,
      token,
    )
      .then((data) => {
        if (!cancelled) {
          setStatements(data)
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setDataError(err.message)
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false)
        }
      })

    return () => {
      cancelled = true
    }
  }, [token, organizationId, periodId])

  // Login screen.
  if (!token) {
    return (
      <div className="login-page">
        <div className="login-card">
          <div className="brand-mark">
            <ShieldCheck size={27} />
          </div>

          <p className="eyebrow">FINANCIAL INTELLIGENCE</p>
          <h1>Welcome back</h1>

          <p className="muted">
            Sign in to your AI Financial Audit workspace.
          </p>

          <form onSubmit={handleLogin} className="login-form">
            <label>Email address</label>
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@company.com"
              required
            />

            <label>Password</label>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Enter your password"
              required
            />

            {error && (
              <div className="error-message">{error}</div>
            )}

            <button
              className="primary-button"
              disabled={loginLoading}
            >
              {loginLoading ? 'Signing in...' : 'Sign in'}
            </button>
          </form>

          <p className="login-footnote">
            Secure access · JWT authentication
          </p>
        </div>
      </div>
    )
  }

  const income = statements?.income_statement
  const position = statements?.statement_of_financial_position

  return (
    <div className="app-shell">
      {mobileMenu && (
        <button
          className="mobile-overlay"
          onClick={() => setMobileMenu(false)}
          aria-label="Close menu"
        />
      )}

      <aside className={`sidebar ${mobileMenu ? 'sidebar-open' : ''}`}>
        <div className="brand">
          <div className="brand-mark">
            <ShieldCheck size={23} />
          </div>

          <div>
            <strong>FinAudit</strong>
            <span>INTELLIGENCE PLATFORM</span>
          </div>

          <button
            className="mobile-close"
            onClick={() => setMobileMenu(false)}
            aria-label="Close menu"
          >
            <X size={19} />
          </button>
        </div>

        <div className="workspace-label">WORKSPACE</div>

        <nav className="nav-list">
          {navigation.map((item) => {
            const Icon = item.icon

            return (
              <button
                key={item.name}
                className={`nav-item ${
                  activePage === item.name ? 'active' : ''
                }`}
                onClick={() => {
                  setActivePage(item.name)
                  setMobileMenu(false)
                }}
              >
                <Icon size={18} />
                <span>{item.name}</span>

                {item.name === 'AI Audit Center' && (
                  <span className="nav-dot" />
                )}
              </button>
            )
          })}
        </nav>

        <div className="sidebar-bottom">
          <div className="security-note">
            <ShieldCheck size={17} />
            <div>
              <strong>Secure workspace</strong>
              <span>Authenticated session</span>
            </div>
          </div>

          <button
            className="nav-item logout-button"
            onClick={logout}
          >
            <LogOut size={18} />
            <span>Sign out</span>
          </button>
        </div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <div className="topbar-left">
            <button
              className="mobile-menu-button"
              onClick={() => setMobileMenu(true)}
              aria-label="Open menu"
            >
              <Menu size={21} />
            </button>

            <div className="breadcrumb">
              Workspace <span>/</span> <strong>{activePage}</strong>
            </div>
          </div>

          <div className="topbar-right">
            <div className="status-pill">
              <span />
              API session active
            </div>

            <button
              className="icon-button"
              title="Notifications"
            >
              <Bell size={19} />
            </button>

            <div className="avatar">
              {email.charAt(0).toUpperCase()}
            </div>
          </div>
        </header>

        <div className="page-content">
          <section className="page-heading">
            <div>
              <p className="eyebrow">
                FINANCIAL OVERVIEW
              </p>

              <h1>
                {activePage === 'Overview' ? 'Dashboard' : activePage}
              </h1>

              <p className="muted">
                Monitor financial performance, accounting activity and audit insights.
              </p>
            </div>

            <button
              className="secondary-button"
              onClick={() => window.location.reload()}
            >
              <RefreshCw size={16} />
              Refresh
            </button>
          </section>

          <section className="filter-bar">
            <div className="filter-control">
              <Building2 size={17} />

              <select
                value={organizationId}
                onChange={(e) => setOrganizationId(e.target.value)}
              >
                {organizations.length === 0 && (
                  <option value="">No organizations</option>
                )}

                {organizations.map((org) => (
                  <option key={org.id} value={org.id}>
                    {org.name}
                  </option>
                ))}
              </select>

              <ChevronDown size={15} />
            </div>

            <div className="filter-control">
              <BookOpen size={17} />

              <select
                value={periodId}
                onChange={(e) => setPeriodId(e.target.value)}
              >
                {periods.length === 0 && (
                  <option value="">No accounting periods</option>
                )}

                {periods.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.name}
                    {item.is_closed ? ' (Closed)' : ''}
                  </option>
                ))}
              </select>

              <ChevronDown size={15} />
            </div>

            {period && (
              <span className="period-dates">
                {period.start_date} — {period.end_date}
              </span>
            )}
          </section>

          {dataError && (
            <div className="error-banner">{dataError}</div>
          )}

          {/* OVERVIEW PAGE */}
          {activePage === 'Overview' ? (
            <>
              <section className="overview-intro">
                <div>
                  <h2>Financial overview</h2>
                  <p className="muted">
                    Key financial figures for your selected accounting period.
                  </p>
                </div>

                {loading && (
                  <span className="loading-label">
                    <RefreshCw size={14} />
                    Loading financial data...
                  </span>
                )}
              </section>

              <section className="metrics-grid">
                <MetricCard
                  title="Total Revenue"
                  value={formatMoney(income?.total_revenue, currency)}
                  icon={<ArrowUpRight size={20} />}
                  tone="green"
                />

                <MetricCard
                  title="Total Expenses"
                  value={formatMoney(income?.total_expenses, currency)}
                  icon={<ArrowDownLeft size={20} />}
                  tone="red"
                />

                <MetricCard
                  title="Net Income"
                  value={formatMoney(income?.net_income, currency)}
                  icon={<Wallet size={20} />}
                  tone="blue"
                />

                <MetricCard
                  title="Total Assets"
                  value={formatMoney(position?.total_assets, currency)}
                  icon={<Building2 size={20} />}
                  tone="purple"
                />
              </section>

              <section className="overview-grid">
                <div className="panel statement-panel">
                  <div className="panel-heading">
                    <div>
                      <h2>Income statement</h2>
                      <p className="muted">
                        Revenue and expenses
                      </p>
                    </div>

                    <Activity size={20} />
                  </div>

                  <StatementRow
                    label="Total revenue"
                    value={formatMoney(income?.total_revenue, currency)}
                  />

                  <StatementRow
                    label="Total expenses"
                    value={formatMoney(income?.total_expenses, currency)}
                  />

                  <div className="statement-total">
                    <span>Net income</span>
                    <strong>
                      {formatMoney(income?.net_income, currency)}
                    </strong>
                  </div>

                  {!statements && !loading && (
                    <p className="empty-state">
                      No financial statement data is available for this period.
                    </p>
                  )}
                </div>

                <div className="panel statement-panel">
                  <div className="panel-heading">
                    <div>
                      <h2>Statement of financial position</h2>
                      <p className="muted">
                        Assets, liabilities and equity
                      </p>
                    </div>

                    <Scale size={20} />
                  </div>

                  <StatementRow
                    label="Total assets"
                    value={formatMoney(position?.total_assets, currency)}
                  />

                  <StatementRow
                    label="Total liabilities"
                    value={formatMoney(position?.total_liabilities, currency)}
                  />

                  <div className="statement-total">
                    <span>Total equity</span>
                    <strong>
                      {formatMoney(position?.total_equity, currency)}
                    </strong>
                  </div>

                  {!statements && !loading && (
                    <p className="empty-state">
                      No financial position data is available for this period.
                    </p>
                  )}
                </div>
              </section>

              <section className="panel workspace-panel">
                <div className="panel-heading">
                  <div>
                    <h2>Workspace status</h2>
                    <p className="muted">
                      Your current organization and accounting period
                    </p>
                  </div>

                  <CheckCircle2 size={20} />
                </div>

                <div className="workspace-details">
                  <div>
                    <span>Organization</span>
                    <strong>
                      {organization?.name || 'Not selected'}
                    </strong>
                  </div>

                  <div>
                    <span>Accounting period</span>
                    <strong>
                      {period?.name || 'Not selected'}
                    </strong>
                  </div>

                  <div>
                    <span>Period status</span>
                    <strong>
                      {period
                        ? period.is_closed
                          ? 'Closed'
                          : 'Open'
                        : '—'}
                    </strong>
                  </div>

                  <div>
                    <span>Functional currency</span>
                    <strong>{currency}</strong>
                  </div>
                </div>
              </section>
            </>
          
          ) : activePage === 'Financial Analytics' ? (
            <FinancialAnalyticsPage
              token={token}
              organizationId={organizationId}
              periodId={periodId}
              periodName={period?.name ?? ''}
              currency={currency}
            />

          
          ) : activePage === 'Documents' ? (
            <DocumentsPage
              token={token}
              organizationId={organizationId}
            />
          ) : activePage === 'Transactions' ? (
            <TransactionReviewPage
              token={token}
              organizationId={organizationId}
              currency={currency}
            />
          ) : activePage === 'Reconciliation' ? (
            <ReconciliationPage
              token={token}
              organizationId={organizationId}
            />
          ) : activePage === 'Accounting' ? (
            <AccountingPage
              token={token}
              organizationId={organizationId}
              currency={currency}
            />

          ) : activePage === 'AI Audit Center' ? (
            <AuditCenterPage
              token={token}
              organizationId={organizationId}
              periodId={periodId}
              periodName={period?.name ?? ''}
            />

          ) : activePage === 'Audit Findings' ? (
            <AuditFindingsPage
              token={token}
              organizationId={organizationId}
            />

          ) : activePage === 'Audit Trail' ? (
            <AuditTrailPage
              token={token}
              organizationId={organizationId}
            />


          ) : activePage === 'Settings' ? (
            <SettingsPage
              token={token}
              organizationId={organizationId}
            />
          
          ) : activePage === 'Journal Posting' ? (
            <JournalPostingPage
              token={token}
              organizationId={organizationId}
            />
          
          


          ) : (
            <section className="panel coming-soon">
              <div className="coming-icon">
                <Search size={24} />
              </div>

              <h2>{activePage}</h2>

              <p>
                This section is part of the dashboard build.
                We'll connect it to its backend endpoints next.
              </p>

              <span>
                Organization: {organization?.name || 'Not selected'}
              </span>
            </section>
          )}

          <footer className="footer">
            <span>FinAudit · AI Financial Audit Platform</span>
            <span>
              Financial data is retrieved from your connected backend.
            </span>
          </footer>
        </div>
      </main>
    </div>
  )
}

function MetricCard({
  title,
  value,
  icon,
  tone,
}: {
  title: string
  value: string
  icon: ReactNode
  tone: string
}) {
  return (
    <div className="metric-card">
      <div className={`metric-icon ${tone}`}>
        {icon}
      </div>

      <span className="metric-title">{title}</span>
      <strong className="metric-value">{value}</strong>
      <span className="metric-caption">
        Selected accounting period
      </span>
    </div>
  )
}

function StatementRow({
  label,
  value,
}: {
  label: string
  value: string
}) {
  return (
    <div className="statement-row">
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  )
}

export default App