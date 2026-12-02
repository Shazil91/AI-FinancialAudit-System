
import { useEffect, useState, type FormEvent } from 'react'
import {
  Upload, FileText, Download, Play, MessageCircle,
  LoaderCircle, CheckCircle2, AlertCircle, FileUp,
} from 'lucide-react'

type Props = {
  token: string
  organizationId: string
}

type DocumentRecord = {
  id: string
  original_filename: string
  document_type: string
  status: string
  description?: string | null
  file_size_bytes: number
  uploaded_at?: string
  processingResult?: string
}

type QuestionSource = {
  filename: string
  page_number: number | null
  chunk_index: number
  similarity_score: number
}

const API = '/api/v1'

async function readError(response: Response) {
  try {
    const data = await response.json()
    return data.detail || data.message || 'Request failed'
  } catch {
    return `Request failed (${response.status})`
  }
}

async function fetchDocuments(token: string, organizationId: string) {
  const response = await fetch(
    `${API}/documents?organization_id=${encodeURIComponent(organizationId)}`,
    {
      headers: {
        Authorization: `Bearer ${token}`,
      },
    }
  )

  if (!response.ok) {
    throw new Error(await readError(response))
  }

  return (await response.json()) as DocumentRecord[]
}

export default function DocumentsPage({ token, organizationId }: Props) {
  const [documents, setDocuments] = useState<DocumentRecord[]>([])
  const [loadingDocuments, setLoadingDocuments] = useState(true)

  const [file, setFile] = useState<File | null>(null)
  const [documentType, setDocumentType] = useState('other')
  const [description, setDescription] = useState('')
  const [uploading, setUploading] = useState(false)
  const [processingId, setProcessingId] = useState('')
  const [downloadingId, setDownloadingId] = useState('')
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')

  const [question, setQuestion] = useState('')
  const [answer, setAnswer] = useState('')
  const [sources, setSources] = useState<QuestionSource[]>([])
  const [asking, setAsking] = useState(false)

  // Load existing documents whenever the organization or token changes.
  useEffect(() => {
    let cancelled = false

    async function loadDocuments() {
      setLoadingDocuments(true)
      setError('')

      try {
        const data = await fetchDocuments(token, organizationId)

        if (!cancelled) {
          setDocuments(data)
        }
      } catch (err) {
        if (!cancelled) {
          setError(
            err instanceof Error
              ? err.message
              : 'Could not load documents.'
          )
          setDocuments([])
        }
      } finally {
        if (!cancelled) {
          setLoadingDocuments(false)
        }
      }
    }

    if (token && organizationId) {
      setDocuments([])
      loadDocuments()
    } else {
      setDocuments([])
      setLoadingDocuments(false)
    }

    return () => {
      cancelled = true
    }
  }, [token, organizationId])

  async function refreshDocuments() {
    const data = await fetchDocuments(token, organizationId)
    setDocuments(data)
  }

  async function uploadDocument(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    setSuccess('')

    if (!organizationId) {
      setError('Select an organization before uploading.')
      return
    }

    if (!file) {
      setError('Please select a file.')
      return
    }

    if (file.size > 25 * 1024 * 1024) {
      setError('The file exceeds the 25 MB limit.')
      return
    }

    const formData = new FormData()
    formData.append('organization_id', organizationId)
    formData.append('document_type', documentType)
    formData.append('description', description)
    formData.append('file', file)

    setUploading(true)

    try {
      const response = await fetch(`${API}/documents/upload`, {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${token}`,
        },
        body: formData,
      })

      if (!response.ok) {
        throw new Error(await readError(response))
      }

      const document: DocumentRecord = await response.json()

      setDocuments((current) => [
        document,
        ...current.filter((item) => item.id !== document.id),
      ])

      setFile(null)
      setDescription('')
      setSuccess('Document uploaded successfully.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Upload failed.')
    } finally {
      setUploading(false)
    }
  }

  async function processDocument(document: DocumentRecord) {
    setError('')
    setSuccess('')
    setProcessingId(document.id)

    try {
      const response = await fetch(
        `${API}/documents/${document.id}/process?organization_id=${encodeURIComponent(organizationId)}`,
        {
          method: 'POST',
          headers: {
            Authorization: `Bearer ${token}`,
          },
        }
      )

      if (!response.ok) {
        throw new Error(await readError(response))
      }

      const result = await response.json()

      // Refresh from the backend to get the actual saved status.
      await refreshDocuments()

      setSuccess(`Processing finished. Status: ${result.status}`)
    } catch (err) {
      // Refresh because the backend may have marked the document as failed.
      try {
        await refreshDocuments()
      } catch {
        // Keep the original processing error.
      }

      setError(
        err instanceof Error ? err.message : 'Processing failed.'
      )
    } finally {
      setProcessingId('')
    }
  }

  async function downloadDocument(document: DocumentRecord) {
    setError('')
    setDownloadingId(document.id)

    try {
      const response = await fetch(
        `${API}/documents/${document.id}/download?organization_id=${encodeURIComponent(organizationId)}`,
        {
          headers: {
            Authorization: `Bearer ${token}`,
          },
        }
      )

      if (!response.ok) {
        throw new Error(await readError(response))
      }

      const blob = await response.blob()
      const url = URL.createObjectURL(blob)
      const link = window.document.createElement('a')

      link.href = url
      link.download = document.original_filename

      window.document.body.appendChild(link)
      link.click()
      link.remove()

      URL.revokeObjectURL(url)
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Download failed.'
      )
    } finally {
      setDownloadingId('')
    }
  }

  async function askQuestion(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    setSuccess('')
    setAnswer('')
    setSources([])

    if (!organizationId) {
      setError('Select an organization first.')
      return
    }

    if (question.trim().length < 3) {
      setError('Please enter a question with at least 3 characters.')
      return
    }

    setAsking(true)

    try {
      const response = await fetch(`${API}/documents/ask`, {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${token}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          organization_id: organizationId,
          question: question.trim(),
          limit: 5,
        }),
      })

      if (!response.ok) {
        throw new Error(await readError(response))
      }

      const result = await response.json()

      setAnswer(result.answer)
      setSources(result.sources || [])
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Question failed.'
      )
    } finally {
      setAsking(false)
    }
  }

  const canProcess = (status: string) =>
    ['uploaded', 'pending', 'failed'].includes(status)

  function formatSize(bytes: number) {
    if (bytes < 1024 * 1024) {
      return `${(bytes / 1024).toFixed(1)} KB`
    }

    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
  }

  return (
    <div className="documents-page">
      <div className="documents-intro">
        <div>
          <h2>Document management</h2>
          <p>
            Upload financial documents, process them with AI, and ask
            questions about their contents.
          </p>
        </div>

        <div className="document-limit">
          <FileText size={17} />
          <span>Maximum file size: 25 MB</span>
        </div>
      </div>

      {error && (
        <div className="document-alert error">
          <AlertCircle size={17} />
          <span>{error}</span>
        </div>
      )}

      {success && (
        <div className="document-alert success">
          <CheckCircle2 size={17} />
          <span>{success}</span>
        </div>
      )}

      <div className="documents-layout">
        <section className="panel document-upload-panel">
          <div className="panel-heading">
            <div>
              <h3>Upload a document</h3>
              <p>Add a financial document to your organization</p>
            </div>

            <span className="panel-icon">
              <Upload size={18} />
            </span>
          </div>

          <form className="document-form" onSubmit={uploadDocument}>
            <label className="document-dropzone">
              <FileUp size={30} />

              <strong>
                {file ? file.name : 'Choose a document'}
              </strong>

              <span>
                {file
                  ? formatSize(file.size)
                  : 'Select a file from your computer'}
              </span>

              <input
                type="file"
                accept=".pdf,.csv,.xlsx,.xls,.docx,.doc,.png,.jpg,.jpeg"
                onChange={(event) =>
                  setFile(event.target.files?.[0] || null)
                }
              />
            </label>

            <label>Document type</label>

            <select
              value={documentType}
              onChange={(event) => setDocumentType(event.target.value)}
            >
              <option value="other">Other</option>
              <option value="invoice">Invoice</option>
              <option value="bank_statement">Bank statement</option>
              <option value="receipt">Receipt</option>
            </select>

            <label>
              Description <span className="optional-label">(optional)</span>
            </label>

            <textarea
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              placeholder="Add a short description..."
              rows={3}
            />

            <button
              className="primary-button document-submit"
              disabled={uploading || !file}
            >
              {uploading ? (
                <>
                  <LoaderCircle className="spin" size={17} />
                  Uploading...
                </>
              ) : (
                <>
                  <Upload size={17} />
                  Upload document
                </>
              )}
            </button>
          </form>
        </section>

        <section className="panel document-list-panel">
          <div className="panel-heading">
            <div>
              <h3>Uploaded documents</h3>
              <p>All documents uploaded to this organization</p>
            </div>

            <span className="document-count">
              {loadingDocuments ? '...' : documents.length}
            </span>
          </div>

          {loadingDocuments ? (
            <div className="empty-state document-empty">
              <LoaderCircle className="spin" size={29} />
              <strong>Loading documents...</strong>
              <span>Please wait while your documents are retrieved.</span>
            </div>
          ) : documents.length === 0 ? (
            <div className="empty-state document-empty">
              <FileText size={29} />
              <strong>No documents uploaded yet</strong>
              <span>
                Upload a document to see it listed here.
              </span>
            </div>
          ) : (
            <div className="document-list">
              {documents.map((document) => (
                <div className="document-item" key={document.id}>
                  <div className="document-file-icon">
                    <FileText size={20} />
                  </div>

                  <div className="document-info">
                    <strong title={document.original_filename}>
                      {document.original_filename}
                    </strong>

                    <span>
                      {document.document_type} ·{' '}
                      {formatSize(document.file_size_bytes)}
                    </span>

                    {document.uploaded_at && (
                      <span>
                        Uploaded:{' '}
                        {new Date(document.uploaded_at).toLocaleString()}
                      </span>
                    )}

                    <span className={`document-status ${document.status}`}>
                      {document.status.replaceAll('_', ' ')}
                    </span>

                    {document.processingResult && (
                      <span className="classification-text">
                        {document.processingResult}
                      </span>
                    )}
                  </div>

                  <div className="document-actions">
                    {canProcess(document.status) && (
                      <button
                        className="small-action process-action"
                        onClick={() => processDocument(document)}
                        disabled={processingId === document.id}
                        title="Process document"
                      >
                        {processingId === document.id ? (
                          <LoaderCircle className="spin" size={16} />
                        ) : (
                          <Play size={16} />
                        )}

                        <span>
                          {processingId === document.id
                            ? 'Processing'
                            : 'Process'}
                        </span>
                      </button>
                    )}

                    <button
                      className="small-action"
                      onClick={() => downloadDocument(document)}
                      disabled={downloadingId === document.id}
                      title="Download original document"
                    >
                      {downloadingId === document.id ? (
                        <LoaderCircle className="spin" size={16} />
                      ) : (
                        <Download size={16} />
                      )}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>

      <section className="panel document-qa-panel">
        <div className="panel-heading">
          <div>
            <h3>Ask your documents</h3>
            <p>
              Ask questions about the financial documents processed
              for this organization
            </p>
          </div>

          <span className="panel-icon">
            <MessageCircle size={18} />
          </span>
        </div>

        <form className="question-form" onSubmit={askQuestion}>
          <textarea
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            placeholder="Example: What is the total amount shown in the latest invoice?"
            rows={3}
            maxLength={4000}
          />

          <button
            className="primary-button ask-button"
            disabled={asking || question.trim().length < 3}
          >
            {asking ? (
              <>
                <LoaderCircle className="spin" size={17} />
                Thinking...
              </>
            ) : (
              <>
                <MessageCircle size={17} />
                Ask question
              </>
            )}
          </button>
        </form>

        {answer && (
          <div className="answer-area">
            <div className="answer-heading">
              <CheckCircle2 size={17} />
              AI answer
            </div>

            <p className="ai-answer">{answer}</p>

            {sources.length > 0 && (
              <div className="source-list">
                <strong>Sources</strong>

                {sources.map((source, index) => (
                  <div
                    className="source-item"
                    key={`${source.filename}-${source.chunk_index}-${index}`}
                  >
                    <FileText size={15} />
                    <span>{source.filename}</span>

                    <span>
                      {source.page_number == null
                        ? 'Page not specified'
                        : `Page ${source.page_number}`}
                    </span>

                    <span>
                      {Math.round(source.similarity_score * 100)}% match
                    </span>
                  </div>
                ))}
              </div>
            )}

            {sources.length === 0 && (
              <p className="no-sources">
                The API did not return source references for this answer.
              </p>
            )}
          </div>
        )}
      </section>
    </div>
  )
}
