
import { useCallback, useEffect, useState } from 'react'
import {
  Activity,
  AlertCircle,
  Calendar,
  ChevronLeft,
  ChevronRight,
  Clock,
  Filter,
  RefreshCw,
  ShieldCheck,
  User,
} from 'lucide-react'

interface Props {
  token: string
  organizationId: string
}

interface AuditEvent {
  id: string
  organization_id: string
  user_id: string | null
  user_email: string | null
  action: string
  entity_type: string
  entity_id: string | null
  description: string
  event_metadata: Record<string, unknown>
  created_at: string
}



const PAGE_SIZE = 50

const ACTIONS = [
  'organization_created',
  'accounting_period_created',
  'accounting_period_closed',
  'document_uploaded',
  'document_processed',
  'document_processing_failed',
  'transaction_approved',
  'transaction_rejected',
  'transaction_needs_information',
  'journal_draft_created',
  'journal_entry_posted',
]

const ENTITY_TYPES = [
  'organization',
  'accounting_period',
  'source_document',
  'transaction_candidate',
  'journal_entry',
]

function readable(value: string) {
  return value
    .replaceAll('_', ' ')
    .replace(/\b\w/g, (letter) => letter.toUpperCase())
}

function formatDate(value: string) {
  const date = new Date(value)

  if (Number.isNaN(date.getTime())) return value

  return new Intl.DateTimeFormat('en-PK', {
    dateStyle: 'medium',
    timeStyle: 'medium',
  }).format(date)
}

export default function AuditTrailPage({ token, organizationId }: Props) {
  const [events, setEvents] = useState<AuditEvent[]>([])
  const [total, setTotal] = useState(0)
  const [offset, setOffset] = useState(0)

  const [action, setAction] = useState('')
  const [entityType, setEntityType] = useState('')
  const [startDate, setStartDate] = useState('')
  const [endDate, setEndDate] = useState('')

  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const loadEvents = useCallback(async () => {
    if (!organizationId || !token) {
      setEvents([])
      setTotal(0)
      return
    }

    setLoading(true)
    setError('')

    try {
      const params = new URLSearchParams({
        limit: String(PAGE_SIZE),
        offset: String(offset),
      })

      if (action) params.set('action', action)
      if (entityType) params.set('entity_type', entityType)
      if (startDate) params.set('start_date', `${startDate}T00:00:00`)
      if (endDate) params.set('end_date', `${endDate}T23:59:59`)

      const response = await fetch(
        `/api/v1/audit-trail/${organizationId}?${params.toString()}`,
        {
          headers: {
            Authorization: `Bearer ${token}`,
          },
        },
      )

      const data = await response.json().catch(() => ({}))

      if (!response.ok) {
        throw new Error(
          data.detail || 'Unable to load audit trail.',
        )
      }

      setEvents(data.items || [])
      setTotal(data.total || 0)
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Unable to load audit trail.',
      )
    } finally {
      setLoading(false)
    }
  }, [
    organizationId,
    token,
    offset,
    action,
    entityType,
    startDate,
    endDate,
  ])

  useEffect(() => {
    loadEvents()
  }, [loadEvents])

  function applyFilters() {
    setOffset(0)
    // The effect reloads the data when the filters or offset change.
  }

  function clearFilters() {
    setAction('')
    setEntityType('')
    setStartDate('')
    setEndDate('')
    setOffset(0)
  }

  const currentPage = Math.floor(offset / PAGE_SIZE) + 1
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE))

  return (
    <div className="audit-trail-page">
      <div className="audit-trail-header">
        <div>
          <span className="audit-trail-eyebrow">
            ACCOUNTABILITY & COMPLIANCE
          </span>
          <h2>Audit Trail</h2>
          <p>
            A chronological record of actions performed in this organization.
          </p>
        </div>

        <button
          className="secondary-button"
          onClick={loadEvents}
          disabled={loading}
        >
          <RefreshCw size={16} className={loading ? 'audit-trail-spin' : ''} />
          Refresh
        </button>
      </div>

      <div className="audit-trail-stats">
        <div className="audit-trail-stat">
          <div className="audit-trail-stat-icon">
            <Activity size={20} />
          </div>
          <div>
            <span>Total recorded events</span>
            <strong>{total.toLocaleString()}</strong>
          </div>
        </div>

        <div className="audit-trail-stat">
          <div className="audit-trail-stat-icon">
            <ShieldCheck size={20} />
          </div>
          <div>
            <span>Organization scope</span>
            <strong>{organizationId ? 'Active' : 'Not selected'}</strong>
          </div>
        </div>
      </div>

      <section className="audit-trail-filters">
        <div className="audit-trail-filter-heading">
          <div>
            <Filter size={17} />
            <strong>Filter activity</strong>
          </div>

          <button onClick={clearFilters} className="audit-trail-clear">
            Clear filters
          </button>
        </div>

        <div className="audit-trail-filter-grid">
          <label>
            Action
            <select
              value={action}
              onChange={(event) => {
                setAction(event.target.value)
                setOffset(0)
              }}
            >
              <option value="">All actions</option>
              {ACTIONS.map((item) => (
                <option key={item} value={item}>
                  {readable(item)}
                </option>
              ))}
            </select>
          </label>

          <label>
            Entity type
            <select
              value={entityType}
              onChange={(event) => {
                setEntityType(event.target.value)
                setOffset(0)
              }}
            >
              <option value="">All entity types</option>
              {ENTITY_TYPES.map((item) => (
                <option key={item} value={item}>
                  {readable(item)}
                </option>
              ))}
            </select>
          </label>

          <label>
            <span><Calendar size={14} /> From date</span>
            <input
              type="date"
              value={startDate}
              max={endDate || undefined}
              onChange={(event) => {
                setStartDate(event.target.value)
                setOffset(0)
              }}
            />
          </label>

          <label>
            <span><Calendar size={14} /> To date</span>
            <input
              type="date"
              value={endDate}
              min={startDate || undefined}
              onChange={(event) => {
                setEndDate(event.target.value)
                setOffset(0)
              }}
            />
          </label>
        </div>

        <button
          className="audit-trail-apply"
          onClick={applyFilters}
          disabled={loading}
        >
          Apply filters
        </button>
      </section>

      {error && (
        <div className="audit-trail-error">
          <AlertCircle size={18} />
          <span>{error}</span>
          <button onClick={loadEvents}>Retry</button>
        </div>
      )}

      <section className="audit-trail-activity">
        <div className="audit-trail-activity-heading">
          <div>
            <h3>Activity history</h3>
            <p>
              {total.toLocaleString()} event(s) found
            </p>
          </div>
          <span className="audit-trail-live">
            <span />
            Organization records
          </span>
        </div>

        {loading ? (
          <div className="audit-trail-state">
            <RefreshCw size={23} className="audit-trail-spin" />
            <strong>Loading audit events...</strong>
            <p>Retrieving recorded organization activity.</p>
          </div>
        ) : events.length === 0 ? (
          <div className="audit-trail-state">
            <ShieldCheck size={30} />
            <strong>No audit events found</strong>
            <p>
              No recorded activity matches the selected filters.
              New business actions will appear here when recorded.
            </p>
          </div>
        ) : (
          <div className="audit-trail-list">
            {events.map((event) => (
              <article className="audit-trail-event" key={event.id}>
                <div className="audit-trail-event-marker">
                  <Activity size={17} />
                </div>

                <div className="audit-trail-event-content">
                  <div className="audit-trail-event-top">
                    <div>
                      <span className="audit-trail-action">
                        {readable(event.action)}
                      </span>
                      <h4>{event.description}</h4>
                    </div>

                    <span className="audit-trail-entity">
                      {readable(event.entity_type)}
                    </span>
                  </div>

                  <div className="audit-trail-event-meta">
                    <span>
                      <User size={14} />
                      {event.user_email || 'System / Unknown user'}
                    </span>

                    <span>
                      <Clock size={14} />
                      {formatDate(event.created_at)}
                    </span>
                  </div>

                  {event.entity_id && (
                    <div className="audit-trail-entity-id">
                      <span>Entity ID</span>
                      <code>{event.entity_id}</code>
                    </div>
                  )}

                  {Object.keys(event.event_metadata || {}).length > 0 && (
                    <details className="audit-trail-metadata">
                      <summary>View event details</summary>
                      <pre>
                        {JSON.stringify(event.event_metadata, null, 2)}
                      </pre>
                    </details>
                  )}
                </div>
              </article>
            ))}
          </div>
        )}

        <div className="audit-trail-pagination">
          <span>
            Showing {total === 0 ? 0 : offset + 1}–{Math.min(offset + events.length, total)} of {total}
          </span>

          <div>
            <button
              onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
              disabled={offset === 0 || loading}
              aria-label="Previous page"
            >
              <ChevronLeft size={17} />
            </button>

            <span>Page {currentPage} of {totalPages}</span>

            <button
              onClick={() => setOffset(offset + PAGE_SIZE)}
              disabled={offset + PAGE_SIZE >= total || loading}
              aria-label="Next page"
            >
              <ChevronRight size={17} />
            </button>
          </div>
        </div>
      </section>

      <p className="audit-trail-disclaimer">
        Audit events are recorded by the application when supported business
        operations are performed. This history does not imply that every
        possible system action is currently logged.
      </p>
    </div>
  )
}
