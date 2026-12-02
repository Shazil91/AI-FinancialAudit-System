
import { useEffect, useMemo, useState } from 'react'
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Download,
  FileSearch,
  Loader2,
  RefreshCw,
  ShieldAlert,
  Sparkles,
} from 'lucide-react'

type Finding = {
  finding_id: string
  check_name: string
  severity: 'high' | 'medium' | 'low' | string
  title: string
  description: string
  recommendation: string
  evidence: Record<string, unknown>
}

type FindingExplanation = {
  finding_id: string
  explanation: string
  risk_context: string
  recommended_actions: string[]
  limitations: string
}

type AuditResult = {
  organization_id: string
  period_id: string
  period_start: string
  period_end: string
  entries_reviewed: number
  posted_entries_reviewed: number
  findings: Finding[]
  summary: {
    total: number
    high: number
    medium: number
    low: number
  }
  ai_explanation_status?: string
  ai_explanations?: FindingExplanation[]
}

type Props = {
  token: string
  organizationId: string
  periodId: string
  periodName?: string
}

const API = '/api/v1'

function severityClass(severity: string) {
  if (severity === 'high') return 'audit-severity audit-severity-high'
  if (severity === 'medium') return 'audit-severity audit-severity-medium'
  return 'audit-severity audit-severity-low'
}

function formatDate(value: string) {
  if (!value) return '—'
  return new Date(`${value}T00:00:00`).toLocaleDateString()
}

function formatEvidence(value: unknown) {
  if (value === null || value === undefined) return '—'
  if (typeof value === 'object') return JSON.stringify(value, null, 2)
  return String(value)
}

export default function AuditCenterPage({
  token,
  organizationId,
  periodId,
  periodName,
}: Props) {
  const [data, setData] = useState<AuditResult | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [expanded, setExpanded] = useState<string | null>(null)
  const [downloading, setDownloading] = useState(false)
  const [downloadError, setDownloadError] = useState('')
  const [severityFilter, setSeverityFilter] = useState('all')

  const loadAudit = async () => {
    if (!periodId || !organizationId) {
      setData(null)
      return
    }

    setLoading(true)
    setError('')

    try {
      const response = await fetch(
        `${API}/audit-analysis/${periodId}?organization_id=${encodeURIComponent(organizationId)}`,
        {
          headers: { Authorization: `Bearer ${token}` },
        },
      )

      if (!response.ok) {
        const body = await response.json().catch(() => null)
        throw new Error(
          body?.detail || `Unable to load audit analysis (${response.status}).`,
        )
      }

      const result: AuditResult = await response.json()
      setData(result)
      setExpanded(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load audit analysis.')
      setData(null)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void loadAudit()
    // Reload when the selected organization, period, or login token changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token, organizationId, periodId])

  const explanationMap = useMemo(() => {
    const map = new Map<string, FindingExplanation>()
    for (const item of data?.ai_explanations ?? []) {
      map.set(item.finding_id, item)
    }
    return map
  }, [data])

  const filteredFindings = useMemo(() => {
    const findings = data?.findings ?? []
    if (severityFilter === 'all') return findings
    return findings.filter((item) => item.severity === severityFilter)
  }, [data, severityFilter])

  const downloadReport = async () => {
    if (!periodId || !organizationId) return

    setDownloading(true)
    setDownloadError('')

    try {
      const response = await fetch(
        `${API}/audit-reports/${periodId}?organization_id=${encodeURIComponent(organizationId)}`,
        {
          headers: { Authorization: `Bearer ${token}` },
        },
      )

      if (!response.ok) {
        const body = await response.json().catch(() => null)
        throw new Error(
          body?.detail || `Report download failed (${response.status}).`,
        )
      }

      const blob = await response.blob()
      const url = window.URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = `audit-report-${periodId}.pdf`
      document.body.appendChild(link)
      link.click()
      link.remove()
      window.URL.revokeObjectURL(url)
    } catch (err) {
      setDownloadError(
        err instanceof Error ? err.message : 'Unable to download the report.',
      )
    } finally {
      setDownloading(false)
    }
  }

  if (!periodId) {
    return (
      <div className="audit-page">
        <div className="audit-empty">
          <FileSearch size={36} />
          <h2>Select an accounting period</h2>
          <p>Choose an accounting period to run its audit analysis.</p>
        </div>
      </div>
    )
  }

  return (
    <div className="audit-page">
      <div className="audit-header">
        <div>
          <div className="audit-eyebrow">FINANCIAL CONTROL</div>
          <h1>AI Audit Center</h1>
          <p>
            Review potential accounting issues and supporting evidence.
          </p>
          {periodName && <span className="audit-period">{periodName}</span>}
          {data && (
            <span className="audit-period">
              {formatDate(data.period_start)} – {formatDate(data.period_end)}
            </span>
          )}
        </div>

        <div className="audit-header-actions">
          <button
            className="audit-button audit-button-secondary"
            onClick={() => void loadAudit()}
            disabled={loading}
          >
            {loading ? <Loader2 size={16} className="audit-spin" /> : <RefreshCw size={16} />}
            Refresh
          </button>
          <button
            className="audit-button audit-button-primary"
            onClick={() => void downloadReport()}
            disabled={downloading || loading}
          >
            {downloading ? (
              <Loader2 size={16} className="audit-spin" />
            ) : (
              <Download size={16} />
            )}
            Download PDF Report
          </button>
        </div>
      </div>

      {downloadError && (
        <div className="audit-alert audit-alert-error">
          <AlertCircle size={18} />
          {downloadError}
        </div>
      )}

      {loading && !data && (
        <div className="audit-loading">
          <Loader2 size={28} className="audit-spin" />
          <p>Analyzing accounting records...</p>
        </div>
      )}

      {error && (
        <div className="audit-alert audit-alert-error">
          <AlertCircle size={18} />
          <span>{error}</span>
          <button onClick={() => void loadAudit()}>Try again</button>
        </div>
      )}

      {data && (
        <>
          <div className="audit-disclaimer">
            <ShieldAlert size={19} />
            <div>
              <strong>Decision-support analysis, not an audit opinion</strong>
              <p>
                These automated checks identify potential issues for human
                review. Findings do not establish fraud, misconduct, or
                financial statement misstatement.
              </p>
            </div>
          </div>

          <div className="audit-stats-grid">
            <div className="audit-stat-card">
              <div className="audit-stat-label">Total findings</div>
              <div className="audit-stat-value">{data.summary.total}</div>
              <div className="audit-stat-foot">Potential issues identified</div>
            </div>
            <div className="audit-stat-card audit-stat-high">
              <div className="audit-stat-label">High severity</div>
              <div className="audit-stat-value">{data.summary.high}</div>
              <div className="audit-stat-foot">Requires close attention</div>
            </div>
            <div className="audit-stat-card audit-stat-medium">
              <div className="audit-stat-label">Medium severity</div>
              <div className="audit-stat-value">{data.summary.medium}</div>
              <div className="audit-stat-foot">Requires review</div>
            </div>
            <div className="audit-stat-card audit-stat-low">
              <div className="audit-stat-label">Low severity</div>
              <div className="audit-stat-value">{data.summary.low}</div>
              <div className="audit-stat-foot">Routine follow-up</div>
            </div>
          </div>

          <div className="audit-review-strip">
            <div>
              <span className="audit-review-number">{data.entries_reviewed}</span>
              <span>Entries examined in this period</span>
            </div>
            <div>
              <span className="audit-review-number">{data.posted_entries_reviewed}</span>
              <span>Posted entries reviewed</span>
            </div>
          </div>

          <div className="audit-section-heading">
            <div>
              <h2>Audit findings</h2>
              <p>Deterministic checks performed by your Python audit engine.</p>
            </div>
            <select
              className="audit-filter"
              value={severityFilter}
              onChange={(event) => setSeverityFilter(event.target.value)}
            >
              <option value="all">All severities</option>
              <option value="high">High severity</option>
              <option value="medium">Medium severity</option>
              <option value="low">Low severity</option>
            </select>
          </div>

          {filteredFindings.length === 0 ? (
            <div className="audit-empty audit-findings-empty">
              <CheckCircle2 size={34} />
              <h3>
                {data.findings.length === 0
                  ? 'No findings identified'
                  : 'No findings in this category'}
              </h3>
              <p>
                {data.findings.length === 0
                  ? 'The configured checks did not identify potential issues in the available records for this period.'
                  : 'Try selecting another severity filter.'}
              </p>
            </div>
          ) : (
            <div className="audit-findings-list">
              {filteredFindings.map((finding) => {
                const isOpen = expanded === finding.finding_id
                const explanation = explanationMap.get(finding.finding_id)

                return (
                  <article className="audit-finding-card" key={finding.finding_id}>
                    <button
                      className="audit-finding-toggle"
                      onClick={() => setExpanded(isOpen ? null : finding.finding_id)}
                      aria-expanded={isOpen}
                    >
                      <div className="audit-finding-main">
                        <div className="audit-finding-icon">
                          {finding.severity === 'high' ? (
                            <AlertCircle size={19} />
                          ) : finding.severity === 'medium' ? (
                            <AlertTriangle size={19} />
                          ) : (
                            <FileSearch size={19} />
                          )}
                        </div>
                        <div className="audit-finding-title-wrap">
                          <div className="audit-finding-tags">
                            <span className={severityClass(finding.severity)}>
                              {finding.severity}
                            </span>
                            <span className="audit-check-name">
                              {finding.check_name.replaceAll('_', ' ')}
                            </span>
                          </div>
                          <h3>{finding.title}</h3>
                          <p>{finding.description}</p>
                        </div>
                      </div>
                      {isOpen ? <ChevronUp size={20} /> : <ChevronDown size={20} />}
                    </button>

                    {isOpen && (
                      <div className="audit-finding-details">
                        <div className="audit-detail-section">
                          <h4>Python recommendation</h4>
                          <p>{finding.recommendation}</p>
                        </div>

                        <div className="audit-detail-section">
                          <h4>Evidence returned by the audit engine</h4>
                          <pre className="audit-evidence">
                            {formatEvidence(finding.evidence)}
                          </pre>
                        </div>

                        <div className="audit-ai-panel">
                          <div className="audit-ai-heading">
                            <Sparkles size={18} />
                            <h4>Gemini explanation</h4>
                          </div>

                          {explanation ? (
                            <>
                              <div className="audit-detail-section">
                                <h5>Why this may matter</h5>
                                <p>{explanation.explanation}</p>
                              </div>
                              <div className="audit-detail-section">
                                <h5>Risk context</h5>
                                <p>{explanation.risk_context}</p>
                              </div>
                              <div className="audit-detail-section">
                                <h5>Recommended actions</h5>
                                <ul>
                                  {explanation.recommended_actions.map((action, index) => (
                                    <li key={index}>{action}</li>
                                  ))}
                                </ul>
                              </div>
                              <div className="audit-limitations">
                                <strong>Limitations</strong>
                                <p>{explanation.limitations}</p>
                              </div>
                            </>
                          ) : (
                            <p className="audit-ai-unavailable">
                              {data.ai_explanation_status === 'unavailable'
                                ? 'Gemini explanations are currently unavailable. The deterministic finding and Python recommendation are still available above.'
                                : 'No AI explanation was returned for this finding.'}
                            </p>
                          )}
                        </div>
                      </div>
                    )}
                  </article>
                )
              })}
            </div>
          )}

          <div className="audit-footer-note">
            <ShieldAlert size={16} />
            Review findings with appropriate supporting records and qualified
            accounting or audit personnel before taking action.
          </div>
        </>
      )}
    </div>
  )
}
