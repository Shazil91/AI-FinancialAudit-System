
import { useCallback, useEffect, useState, type FormEvent } from 'react'
import {
  Building2,
  CalendarDays,
  CheckCircle2,
  Clock3,
  Coins,
  Plus,
  RefreshCw,
  ShieldCheck,
  X,
  AlertCircle,
  Loader2,
} from 'lucide-react'

type Organization = {
  id: string
  name: string
  functional_currency: string
  created_at: string
}

type AccountingPeriod = {
  id: string
  organization_id: string
  name: string
  start_date: string
  end_date: string
  is_closed: boolean
}

type Props = {
  token: string
  organizationId: string
}

const API = '/api/v1'

export default function SettingsPage({ token, organizationId }: Props) {
  const [organization, setOrganization] = useState<Organization | null>(null)
  const [periods, setPeriods] = useState<AccountingPeriod[]>([])
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [closingId, setClosingId] = useState<string | null>(null)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const [showCreateForm, setShowCreateForm] = useState(false)
  const [periodName, setPeriodName] = useState('')
  const [startDate, setStartDate] = useState('')
  const [endDate, setEndDate] = useState('')

  const headers = {
    Authorization: `Bearer ${token}`,
    'Content-Type': 'application/json',
  }

  const loadSettings = useCallback(async () => {
    if (!organizationId) return

    setLoading(true)
    setError('')

    try {
      const [organizationResponse, periodsResponse] = await Promise.all([
        fetch(`${API}/organizations/${organizationId}`, {
          headers: { Authorization: `Bearer ${token}` },
        }),
        fetch(`${API}/organizations/${organizationId}/periods`, {
          headers: { Authorization: `Bearer ${token}` },
        }),
      ])

      if (!organizationResponse.ok) {
        const body = await organizationResponse.json().catch(() => null)
        throw new Error(body?.detail || 'Unable to load organization details.')
      }

      if (!periodsResponse.ok) {
        const body = await periodsResponse.json().catch(() => null)
        throw new Error(body?.detail || 'Unable to load accounting periods.')
      }

      const organizationData: Organization = await organizationResponse.json()
      const periodsData: AccountingPeriod[] = await periodsResponse.json()

      setOrganization(organizationData)
      setPeriods(periodsData)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load settings.')
    } finally {
      setLoading(false)
    }
  }, [organizationId, token])

  useEffect(() => {
    void loadSettings()
  }, [loadSettings])

  const createPeriod = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setError('')
    setSuccess('')

    if (!periodName.trim()) {
      setError('Please enter an accounting period name.')
      return
    }

    if (!startDate || !endDate) {
      setError('Please select both start and end dates.')
      return
    }

    if (startDate > endDate) {
      setError('The start date cannot be after the end date.')
      return
    }

    setSaving(true)

    try {
      const response = await fetch(
        `${API}/organizations/${organizationId}/periods`,
        {
          method: 'POST',
          headers,
          body: JSON.stringify({
            name: periodName.trim(),
            start_date: startDate,
            end_date: endDate,
          }),
        },
      )

      if (!response.ok) {
        const body = await response.json().catch(() => null)
        throw new Error(body?.detail || 'Unable to create accounting period.')
      }

      setPeriodName('')
      setStartDate('')
      setEndDate('')
      setShowCreateForm(false)
      setSuccess('Accounting period created successfully.')
      await loadSettings()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to create period.')
    } finally {
      setSaving(false)
    }
  }

  const closePeriod = async (period: AccountingPeriod) => {
    const confirmed = window.confirm(
      `Are you sure you want to close "${period.name}"? This action may prevent further accounting activity in this period.`,
    )

    if (!confirmed) return

    setError('')
    setSuccess('')
    setClosingId(period.id)

    try {
      const response = await fetch(
        `${API}/organizations/${organizationId}/periods/${period.id}/close`,
        {
          method: 'POST',
          headers: { Authorization: `Bearer ${token}` },
        },
      )

      if (!response.ok) {
        const body = await response.json().catch(() => null)
        throw new Error(body?.detail || 'Unable to close accounting period.')
      }

      setSuccess(`"${period.name}" has been closed.`)
      await loadSettings()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to close period.')
    } finally {
      setClosingId(null)
    }
  }

  const formatDate = (value: string) =>
    new Date(`${value}T00:00:00`).toLocaleDateString(undefined, {
      day: 'numeric',
      month: 'short',
      year: 'numeric',
    })

  const formatCreatedAt = (value: string) =>
    new Date(value).toLocaleDateString(undefined, {
      day: 'numeric',
      month: 'long',
      year: 'numeric',
    })

  const openPeriods = periods.filter((period) => !period.is_closed).length
  const closedPeriods = periods.filter((period) => period.is_closed).length

  if (loading) {
    return (
      <div className="settings-loading">
        <Loader2 className="settings-spin" size={27} />
        <p>Loading organization settings...</p>
      </div>
    )
  }

  return (
    <div className="settings-page">
      <div className="settings-header">
        <div>
          <div className="settings-eyebrow">WORKSPACE CONFIGURATION</div>
          <h1>Settings</h1>
          <p>Manage your organization information and accounting periods.</p>
        </div>
        <button
          className="settings-button settings-button-secondary"
          onClick={() => void loadSettings()}
        >
          <RefreshCw size={16} />
          Refresh
        </button>
      </div>

      {error && (
        <div className="settings-alert settings-alert-error">
          <AlertCircle size={18} />
          <span>{error}</span>
          <button onClick={() => setError('')} aria-label="Dismiss error">
            <X size={16} />
          </button>
        </div>
      )}

      {success && (
        <div className="settings-alert settings-alert-success">
          <CheckCircle2 size={18} />
          <span>{success}</span>
          <button onClick={() => setSuccess('')} aria-label="Dismiss message">
            <X size={16} />
          </button>
        </div>
      )}

      {organization && (
        <>
          <section className="settings-section">
            <div className="settings-section-heading">
              <div className="settings-section-icon">
                <Building2 size={19} />
              </div>
              <div>
                <h2>Organization Profile</h2>
                <p>Your current organization information.</p>
              </div>
            </div>

            <div className="settings-profile-card">
              <div className="settings-org-avatar">
                <Building2 size={27} />
              </div>
              <div className="settings-org-identity">
                <h3>{organization.name}</h3>
                <p>Organization workspace</p>
              </div>
              <span className="settings-readonly-badge">
                <ShieldCheck size={13} />
                Read only
              </span>

              <div className="settings-profile-grid">
                <div className="settings-field">
                  <label>Organization name</label>
                  <div className="settings-field-value">{organization.name}</div>
                </div>
                <div className="settings-field">
                  <label>Functional currency</label>
                  <div className="settings-field-value">
                    <Coins size={15} />
                    {organization.functional_currency}
                  </div>
                </div>
                <div className="settings-field">
                  <label>Organization ID</label>
                  <div className="settings-field-value settings-id">
                    {organization.id}
                  </div>
                </div>
                <div className="settings-field">
                  <label>Created on</label>
                  <div className="settings-field-value">
                    {formatCreatedAt(organization.created_at)}
                  </div>
                </div>
              </div>
              <p className="settings-readonly-note">
                Organization details are read-only because the current backend
                does not provide an organization update endpoint.
              </p>
            </div>
          </section>

          <section className="settings-section">
            <div className="settings-section-heading settings-period-heading">
              <div className="settings-section-title">
                <div className="settings-section-icon">
                  <CalendarDays size={19} />
                </div>
                <div>
                  <h2>Accounting Periods</h2>
                  <p>Create, review, and close your accounting periods.</p>
                </div>
              </div>

              <button
                className="settings-button settings-button-primary"
                onClick={() => {
                  setShowCreateForm((current) => !current)
                  setError('')
                  setSuccess('')
                }}
              >
                {showCreateForm ? <X size={16} /> : <Plus size={16} />}
                {showCreateForm ? 'Cancel' : 'New Period'}
              </button>
            </div>

            <div className="settings-period-stats">
              <div>
                <span className="settings-period-stat-number">{periods.length}</span>
                <span>Total periods</span>
              </div>
              <div>
                <span className="settings-period-stat-number">{openPeriods}</span>
                <span>Open periods</span>
              </div>
              <div>
                <span className="settings-period-stat-number">{closedPeriods}</span>
                <span>Closed periods</span>
              </div>
            </div>

            {showCreateForm && (
              <form className="settings-create-form" onSubmit={createPeriod}>
                <div className="settings-form-heading">
                  <h3>Create accounting period</h3>
                  <p>Enter the name and date range for the new period.</p>
                </div>

                <div className="settings-form-grid">
                  <div className="settings-form-field settings-form-full">
                    <label htmlFor="settings-period-name">Period name</label>
                    <input
                      id="settings-period-name"
                      value={periodName}
                      onChange={(event) => setPeriodName(event.target.value)}
                      placeholder="e.g. FY 2027"
                      maxLength={100}
                      required
                    />
                  </div>
                  <div className="settings-form-field">
                    <label htmlFor="settings-start-date">Start date</label>
                    <input
                      id="settings-start-date"
                      type="date"
                      value={startDate}
                      onChange={(event) => setStartDate(event.target.value)}
                      required
                    />
                  </div>
                  <div className="settings-form-field">
                    <label htmlFor="settings-end-date">End date</label>
                    <input
                      id="settings-end-date"
                      type="date"
                      min={startDate || undefined}
                      value={endDate}
                      onChange={(event) => setEndDate(event.target.value)}
                      required
                    />
                  </div>
                </div>

                <div className="settings-form-actions">
                  <button
                    type="button"
                    className="settings-button settings-button-secondary"
                    onClick={() => setShowCreateForm(false)}
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    className="settings-button settings-button-primary"
                    disabled={saving}
                  >
                    {saving ? (
                      <Loader2 size={16} className="settings-spin" />
                    ) : (
                      <Plus size={16} />
                    )}
                    Create Period
                  </button>
                </div>
              </form>
            )}

            {periods.length === 0 ? (
              <div className="settings-empty">
                <CalendarDays size={30} />
                <h3>No accounting periods</h3>
                <p>Create your first accounting period to organize financial activity.</p>
              </div>
            ) : (
              <div className="settings-period-list">
                {periods.map((period) => (
                  <div className="settings-period-card" key={period.id}>
                    <div className="settings-period-icon">
                      <CalendarDays size={19} />
                    </div>
                    <div className="settings-period-info">
                      <h3>{period.name}</h3>
                      <p>
                        {formatDate(period.start_date)} – {formatDate(period.end_date)}
                      </p>
                    </div>
                    <span
                      className={
                        period.is_closed
                          ? 'settings-status settings-status-closed'
                          : 'settings-status settings-status-open'
                      }
                    >
                      {period.is_closed ? (
                        <ShieldCheck size={13} />
                      ) : (
                        <Clock3 size={13} />
                      )}
                      {period.is_closed ? 'Closed' : 'Open'}
                    </span>
                    {!period.is_closed && (
                      <button
                        className="settings-close-period"
                        onClick={() => void closePeriod(period)}
                        disabled={closingId !== null}
                      >
                        {closingId === period.id ? (
                          <Loader2 size={15} className="settings-spin" />
                        ) : (
                          'Close period'
                        )}
                      </button>
                    )}
                  </div>
                ))}
              </div>
            )}
          </section>
        </>
      )}
    </div>
  )
}
