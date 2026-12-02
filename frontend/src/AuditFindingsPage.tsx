
import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  ClipboardList,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  LoaderCircle,
} from 'lucide-react'

interface Props {
  token: string
  organizationId: string
}

interface Period {
  id: string
  name: string
  start_date: string
  end_date: string
  is_closed: boolean
}

interface Finding {
  finding_id: string
  check_name: string
  severity: string
  title: string
  description: string
  recommendation: string
  evidence: unknown
}

interface AIExplanation {
  finding_id: string
  explanation: string
  risk_context: string
  recommended_actions: string[]
  limitations: string
}

interface Analysis {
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
  ai_explanations?: AIExplanation[]
}

type Filter = 'all' | 'high' | 'medium' | 'low'

export default function AuditFindingsPage({ token, organizationId }: Props) {
  const [periods, setPeriods] = useState<Period[]>([])
  const [periodId, setPeriodId] = useState('')
  const [analysis, setAnalysis] = useState<Analysis | null>(null)
  const [filter, setFilter] = useState<Filter>('all')
  const [expanded, setExpanded] = useState<string | null>(null)
  const [loadingPeriods, setLoadingPeriods] = useState(true)
  const [loadingAnalysis, setLoadingAnalysis] = useState(false)
  const [error, setError] = useState('')

  const headers = { Authorization: `Bearer ${token}` }

  const loadPeriods = useCallback(async () => {
    setLoadingPeriods(true)
    setError('')

    try {
      const response = await fetch(
        `/api/v1/organizations/${organizationId}/periods`,
        { headers },
      )
      const data = await response.json().catch(() => ({}))
      if (!response.ok) {
        throw new Error(data.detail || 'Could not load accounting periods.')
      }

      setPeriods(data)
      if (data.length > 0) {
        setPeriodId((current: string) =>
          current && data.some((p: Period) => p.id === current)
            ? current
            : data[0].id,
        )
      } else {
        setPeriodId('')
        setAnalysis(null)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load periods.')
    } finally {
      setLoadingPeriods(false)
    }
  }, [organizationId, token])

  const loadAnalysis = useCallback(async () => {
    if (!periodId) return

    setLoadingAnalysis(true)
    setError('')
    setAnalysis(null)
    setExpanded(null)

    try {
      const response = await fetch(
        `/api/v1/audit-analysis/${periodId}?organization_id=${organizationId}`,
        { headers },
      )
      const data = await response.json().catch(() => ({}))
      if (!response.ok) {
        throw new Error(data.detail || 'Could not load audit analysis.')
      }
      setAnalysis(data)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load analysis.')
    } finally {
      setLoadingAnalysis(false)
    }
  }, [organizationId, periodId, token])

  useEffect(() => {
    loadPeriods()
  }, [loadPeriods])

  useEffect(() => {
    if (periodId) loadAnalysis()
  }, [periodId, loadAnalysis])

  const findings = analysis?.findings || []
  const summary = analysis?.summary || { total: 0, high: 0, medium: 0, low: 0 }

  const filteredFindings = useMemo(
    () => findings.filter((finding) =>
      filter === 'all' || finding.severity.toLowerCase() === filter,
    ),
    [findings, filter],
  )

  const explanations = analysis?.ai_explanations || []
  const explanationMap = new Map(
    explanations.map((item) => [item.finding_id, item]),
  )

  const severityClass = (severity: string) => {
    const value = severity.toLowerCase()
    if (value === 'high') return 'audit-severity-high'
    if (value === 'medium') return 'audit-severity-medium'
    return 'audit-severity-low'
  }

  if (loadingPeriods) {
    return <div className="audit-findings-loading"><LoaderCircle className="audit-spin" /> Loading accounting periods...</div>
  }

  return (
    <div className="audit-findings-page">
      <div className="audit-findings-header">
        <div>
          <span className="audit-findings-eyebrow">INTELLIGENT AUDIT WORKSPACE</span>
          <h1>AI Audit Findings</h1>
          <p>Review potential accounting issues, supporting evidence and AI explanations.</p>
        </div>
        <button className="audit-findings-refresh" onClick={loadAnalysis} disabled={!periodId || loadingAnalysis}>
          <RefreshCw size={15} /> Refresh
        </button>
      </div>

      <section className="audit-findings-period">
        <label htmlFor="audit-period-select">Accounting period</label>
        <select
          id="audit-period-select"
          value={periodId}
          onChange={(event) => setPeriodId(event.target.value)}
        >
          <option value="">Select an accounting period</option>
          {periods.map((period) => (
            <option key={period.id} value={period.id}>
              {period.name} ({period.start_date} – {period.end_date})
              {period.is_closed ? ' · Closed' : ''}
            </option>
          ))}
        </select>
      </section>

      {error && <div className="audit-findings-error"><AlertCircle size={17} /> {error}</div>}

      {!periodId && !error && (
        <div className="audit-findings-empty">
          <ClipboardList size={28} />
          <h3>No accounting periods found</h3>
          <p>Create an accounting period in Settings before running an audit analysis.</p>
        </div>
      )}

      {loadingAnalysis && (
        <div className="audit-findings-loading"><LoaderCircle className="audit-spin" /> Analyzing accounting records...</div>
      )}

      {analysis && !loadingAnalysis && (
        <>
          <div className="audit-findings-stats">
            <div className="audit-findings-stat">
              <span>Total findings</span>
              <strong>{summary.total}</strong>
              <small>Potential issues identified</small>
            </div>
            <div className="audit-findings-stat audit-stat-high">
              <span>High severity</span>
              <strong>{summary.high}</strong>
              <small>Require priority attention</small>
            </div>
            <div className="audit-findings-stat audit-stat-medium">
              <span>Medium severity</span>
              <strong>{summary.medium}</strong>
              <small>Require investigation</small>
            </div>
            <div className="audit-findings-stat audit-stat-low">
              <span>Low severity</span>
              <strong>{summary.low}</strong>
              <small>Review and monitor</small>
            </div>
          </div>

          <div className="audit-findings-overview">
            <div>
              <ShieldCheck size={19} />
              <div>
                <strong>Audit coverage</strong>
                <p>{analysis.entries_reviewed} entries reviewed · {analysis.posted_entries_reviewed} posted entries reviewed</p>
              </div>
            </div>
            <div className={`audit-ai-status ${analysis.ai_explanation_status === 'unavailable' ? 'audit-ai-unavailable' : ''}`}>
              <Sparkles size={16} />
              AI explanations: {analysis.ai_explanation_status || 'Not specified'}
            </div>
          </div>

          <div className="audit-findings-list-header">
            <div>
              <h2>Findings</h2>
              <p>{filteredFindings.length} finding(s) displayed</p>
            </div>
            <div className="audit-findings-filters">
              {(['all', 'high', 'medium', 'low'] as Filter[]).map((value) => (
                <button
                  key={value}
                  className={filter === value ? 'active' : ''}
                  onClick={() => setFilter(value)}
                >
                  {value === 'all' ? 'All' : value.charAt(0).toUpperCase() + value.slice(1)}
                </button>
              ))}
            </div>
          </div>

          {filteredFindings.length === 0 ? (
            <div className="audit-findings-empty">
              <CheckCircle2 size={28} />
              <h3>{findings.length === 0 ? 'No findings identified' : 'No findings in this category'}</h3>
              <p>
                {findings.length === 0
                  ? 'The automated checks did not identify potential issues in this accounting period.'
                  : 'Choose another severity filter to see other findings.'}
              </p>
            </div>
          ) : (
            <div className="audit-findings-list">
              {filteredFindings.map((finding) => {
                const isExpanded = expanded === finding.finding_id
                const ai = explanationMap.get(finding.finding_id)

                return (
                  <article className="audit-finding-card" key={finding.finding_id}>
                    <button
                      className="audit-finding-toggle"
                      onClick={() => setExpanded(isExpanded ? null : finding.finding_id)}
                    >
                      <div className="audit-finding-icon">
                        {finding.severity.toLowerCase() === 'high'
                          ? <AlertTriangle size={19} />
                          : finding.severity.toLowerCase() === 'medium'
                            ? <AlertCircle size={19} />
                            : <ShieldCheck size={19} />}
                      </div>
                      <div className="audit-finding-main">
                        <div className="audit-finding-tags">
                          <span className={severityClass(finding.severity)}>{finding.severity}</span>
                          <span className="audit-finding-check">{finding.check_name.replaceAll('_', ' ')}</span>
                        </div>
                        <strong>{finding.title}</strong>
                        <p>{finding.description}</p>
                      </div>
                      {isExpanded ? <ChevronUp size={18} /> : <ChevronDown size={18} />}
                    </button>

                    {isExpanded && (
                      <div className="audit-finding-details">
                        <div>
                          <h4>Recommendation</h4>
                          <p>{finding.recommendation}</p>
                        </div>
                        <div>
                          <h4>Evidence</h4>
                          <pre>{typeof finding.evidence === 'string'
                            ? finding.evidence
                            : JSON.stringify(finding.evidence, null, 2)}</pre>
                        </div>

                        <div className="audit-ai-explanation">
                          <h4><Sparkles size={16} /> AI explanation</h4>
                          {ai ? (
                            <>
                              <p>{ai.explanation}</p>
                              <h4>Risk context</h4>
                              <p>{ai.risk_context}</p>
                              <h4>Recommended actions</h4>
                              <ul>
                                {ai.recommended_actions.map((action, index) => (
                                  <li key={index}>{action}</li>
                                ))}
                              </ul>
                              {ai.limitations && <p className="audit-ai-limitations">{ai.limitations}</p>}
                            </>
                          ) : (
                            <p>AI explanation is not available for this finding. The deterministic finding and recommendation are still available above.</p>
                          )}
                        </div>
                      </div>
                    )}
                  </article>
                )
              })}
            </div>
          )}

          <p className="audit-findings-disclaimer">
            These automated findings identify potential issues for human review. They are not an audit opinion, certification or proof of fraud.
          </p>
        </>
      )}
    </div>
  )
}
