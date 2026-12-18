import React, { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  Database,
  FileUp,
  RefreshCw,
  Trash2,
} from 'lucide-react'
import {
  deleteKnowledgeDocument,
  fetchChatbotHealth,
  listKnowledgeDocuments,
  listKnowledgeJobs,
  reindexKnowledgeDocument,
  syncKnowledgeBase,
  uploadKnowledgeDocument,
} from '@/api/chatbot'
import { ErrorBanner, LoadingPanel } from '@/components/RiskBadge'
import { useAuth } from '@/context/AuthContext'
import { formatDateTimeIST } from '@/utils/format'

const CLASSIFICATION_OPTIONS = [
  { value: 'public_employee', label: 'All Employees (Public Employee)' },
  { value: 'delivery_agent', label: 'Delivery Agents + Supervisors + Admin' },
  { value: 'investigator', label: 'Investigators + Supervisors + Admin' },
  { value: 'supervisor', label: 'Supervisors + Admin Only' },
  { value: 'admin', label: 'Admin Only' },
]

export function KnowledgeBasePage() {
  const { user } = useAuth()
  const queryClient = useQueryClient()

  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const [title, setTitle] = useState('')
  const [sourceType, setSourceType] = useState('documentation')
  const [classification, setClassification] = useState('investigator')
  const [statusMsg, setStatusMsg] = useState<string | null>(null)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)

  const isStrictAdmin = user?.role === 'admin'

  const { data: healthData } = useQuery({
    queryKey: ['chatbot-health', user?.user_code],
    queryFn: fetchChatbotHealth,
    enabled: isStrictAdmin,
  })

  const { data: docsData, isLoading: docsLoading, error: docsError } = useQuery({
    queryKey: ['kb-documents'],
    queryFn: listKnowledgeDocuments,
    enabled: isStrictAdmin,
    refetchInterval: 8000,
  })

  const { data: jobsData } = useQuery({
    queryKey: ['kb-jobs'],
    queryFn: () => listKnowledgeJobs(30),
    enabled: isStrictAdmin,
    refetchInterval: 8000,
  })

  const refreshAll = () => {
    queryClient.invalidateQueries({ queryKey: ['kb-documents'] })
    queryClient.invalidateQueries({ queryKey: ['kb-jobs'] })
    queryClient.invalidateQueries({ queryKey: ['chatbot-health'] })
  }

  const uploadMutation = useMutation({
    mutationFn: async () => {
      if (!selectedFile) throw new Error('Select a PDF, DOCX, TXT, or Markdown file first.')
      const fd = new FormData()
      fd.append('file', selectedFile)
      if (title.trim()) fd.append('title', title.trim())
      fd.append('source_type', sourceType)
      fd.append('classification', classification)
      return uploadKnowledgeDocument(fd)
    },
    onSuccess: (res) => {
      setErrorMsg(null)
      setStatusMsg(`Document "${res.title}" queued for RAG chunking & embedding (Job ${res.job_id}).`)
      setSelectedFile(null)
      setTitle('')
      refreshAll()
    },
    onError: (err) => {
      setStatusMsg(null)
      setErrorMsg(err instanceof Error ? err.message : 'Upload failed.')
    },
  })

  const syncMutation = useMutation({
    mutationFn: (force: boolean) => syncKnowledgeBase(force),
    onSuccess: (res) => {
      setErrorMsg(null)
      setStatusMsg(`Sync finished: ${res.indexed} indexed, ${res.unchanged} unchanged, ${res.failed} failed.`)
      refreshAll()
    },
    onError: (err) => {
      setStatusMsg(null)
      setErrorMsg(err instanceof Error ? err.message : 'Sync failed.')
    },
  })

  const reindexMutation = useMutation({
    mutationFn: (docId: string) => reindexKnowledgeDocument(docId),
    onSuccess: () => {
      setErrorMsg(null)
      setStatusMsg('Document re-indexed successfully.')
      refreshAll()
    },
    onError: (err) => {
      setStatusMsg(null)
      setErrorMsg(err instanceof Error ? err.message : 'Re-index failed.')
    },
  })

  const deleteMutation = useMutation({
    mutationFn: (docId: string) => deleteKnowledgeDocument(docId),
    onSuccess: () => {
      setErrorMsg(null)
      setStatusMsg('Document and its indexed chunks were deleted.')
      refreshAll()
    },
    onError: (err) => {
      setStatusMsg(null)
      setErrorMsg(err instanceof Error ? err.message : 'Delete failed.')
    },
  })

  if (!isStrictAdmin) {
    return (
      <ErrorBanner
        message="Access Restricted: Only the designated Platform Admin (role: admin) can manage the RAG Knowledge Base."
      />
    )
  }

  if (docsLoading) {
    return <LoadingPanel label="Loading chatbot knowledge base & ingestion jobs..." />
  }

  const docs = docsData?.items || []
  const jobs = jobsData?.items || []
  const failedJobs = jobs.filter((j) => j.status === 'failed')

  return (
    <div className="flex flex-col gap-gutter-xl">
      {/* Header & Metrics */}
      <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-gutter-md">
        <div>
          <h1 className="font-headline text-headline-lg text-text-primary flex items-center gap-2">
            <BookOpen className="w-6 h-6 text-primary" />
            <span>Chatbot RAG Knowledge Base Management</span>
          </h1>
          <p className="text-body-sm text-text-secondary mt-1">
            Upload permitted project manuals, SOPs, and policy documents with strict role classification. Secret files (`.env`, private keys, credentials) are blocked automatically.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => syncMutation.mutate(false)}
            disabled={syncMutation.isPending}
            className="inline-flex items-center gap-2 px-3 py-2 rounded-sm border border-border bg-surface text-label-md text-text-primary hover:bg-surface-secondary disabled:opacity-50"
          >
            <RefreshCw className={`w-4 h-4 ${syncMutation.isPending ? 'animate-spin' : ''}`} />
            <span>Incremental Sync</span>
          </button>
          <button
            type="button"
            onClick={() => syncMutation.mutate(true)}
            disabled={syncMutation.isPending}
            className="inline-flex items-center gap-2 px-3 py-2 rounded-sm bg-primary text-on-primary text-label-md hover:bg-primary-hover disabled:opacity-50"
          >
            <Database className="w-4 h-4" />
            <span>Force Re-Index System Docs</span>
          </button>
        </div>
      </div>

      {docsError && (
        <ErrorBanner message={docsError instanceof Error ? docsError.message : 'Unable to load documents.'} />
      )}
      {statusMsg && (
        <div className="p-3 rounded-sm border border-risk-low/40 bg-risk-low-bg text-risk-low-text text-body-sm flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>{statusMsg}</span>
        </div>
      )}
      {errorMsg && (
        <div className="p-3 rounded-sm border border-risk-critical/40 bg-risk-critical-bg text-risk-critical-text text-body-sm flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}

      {/* RAG Health Summary */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-gutter-md">
        <div className="p-4 rounded bg-surface border border-border">
          <div className="text-label-sm text-text-secondary uppercase">Vector Storage</div>
          <div className="text-title-md text-text-primary mt-1 font-mono">{healthData?.vector_backend || 'local_mongodb_hybrid'}</div>
          <div className="text-body-sm text-text-secondary mt-0.5">MongoDB chunks + $text hybrid</div>
        </div>
        <div className="p-4 rounded bg-surface border border-border">
          <div className="text-label-sm text-text-secondary uppercase">Embedding Model</div>
          <div className="text-title-md text-text-primary mt-1 font-mono">{healthData?.embedding_model || 'gemini-embedding-001'}</div>
          <div className="text-body-sm text-text-secondary mt-0.5">{healthData?.embedding_dimensions || 768} dims · {healthData?.api_key_configured ? 'Gemini Key Active' : 'Fallback Mode'}</div>
        </div>
        <div className="p-4 rounded bg-surface border border-border">
          <div className="text-label-sm text-text-secondary uppercase">Indexed Knowledge</div>
          <div className="text-headline-md text-text-primary mt-1 tabular-nums">{docs.filter((d) => d.status === 'indexed').length} Docs</div>
          <div className="text-body-sm text-text-secondary mt-0.5 tabular-nums">{healthData?.indexed_chunks ?? 0} total vector chunks</div>
        </div>
        <div className="p-4 rounded bg-surface border border-border">
          <div className="text-label-sm text-text-secondary uppercase">Failed Jobs</div>
          <div className={`text-headline-md mt-1 tabular-nums ${failedJobs.length > 0 ? 'text-risk-critical-text' : 'text-risk-low-text'}`}>
            {failedJobs.length}
          </div>
          <div className="text-body-sm text-text-secondary mt-0.5">{jobs.length} recent ingestion jobs</div>
        </div>
      </div>

      {/* Upload Form */}
      <section className="p-gutter-lg rounded bg-surface border border-border flex flex-col gap-gutter-md">
        <h2 className="font-title text-title-lg text-text-primary flex items-center gap-2">
          <FileUp className="w-4 h-4 text-primary" />
          <span>Upload & Index Knowledge Document</span>
        </h2>

        <form
          onSubmit={(e) => {
            e.preventDefault()
            uploadMutation.mutate()
          }}
          className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-gutter-md items-end"
        >
          <div className="flex flex-col gap-1">
            <label className="text-label-md text-text-primary" htmlFor="kb-file-input">
              Document File (PDF, DOCX, TXT, MD)
            </label>
            <input
              id="kb-file-input"
              data-testid="kb-file-input"
              type="file"
              accept=".pdf,.docx,.txt,.md"
              onChange={(e) => setSelectedFile(e.target.files?.[0] || null)}
              className="text-body-sm border border-border rounded-sm p-1.5 bg-background"
            />
          </div>

          <div className="flex flex-col gap-1">
            <label className="text-label-md text-text-primary" htmlFor="kb-title-input">
              Document Title (optional)
            </label>
            <input
              id="kb-title-input"
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g., Return Inspection SOP v2"
              className="rounded-sm border-border bg-background text-body-sm"
            />
          </div>

          <div className="flex flex-col gap-1">
            <label className="text-label-md text-text-primary" htmlFor="kb-source-type">
              Source Type & Access Scope
            </label>
            <div className="grid grid-cols-2 gap-2">
              <select
                id="kb-source-type"
                value={sourceType}
                onChange={(e) => setSourceType(e.target.value)}
                className="rounded-sm border-border bg-background text-body-sm"
              >
                <option value="documentation">Documentation</option>
                <option value="manual">User Manual</option>
                <option value="policy">Policy</option>
                <option value="faq">FAQ / Troubleshooting</option>
                <option value="uploaded">Uploaded Guide</option>
              </select>
              <select
                aria-label="Access classification"
                value={classification}
                onChange={(e) => setClassification(e.target.value)}
                className="rounded-sm border-border bg-background text-body-sm"
              >
                {CLASSIFICATION_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <button
            type="submit"
            data-testid="kb-upload-btn"
            disabled={!selectedFile || uploadMutation.isPending}
            className="h-10 px-4 rounded-sm bg-primary text-on-primary text-label-md hover:bg-primary-hover disabled:opacity-50"
          >
            {uploadMutation.isPending ? 'Uploading & Queueing...' : 'Upload & Index'}
          </button>
        </form>
      </section>

      {/* Indexed Documents Table */}
      <section className="rounded bg-surface border border-border overflow-hidden">
        <div className="px-gutter-lg py-gutter-md border-b border-border flex items-center justify-between">
          <h2 className="font-title text-title-md text-text-primary">Indexed Knowledge Documents ({docs.length})</h2>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-border bg-surface-secondary text-label-sm text-text-secondary uppercase">
                <th className="py-2.5 px-4">Title</th>
                <th className="py-2.5 px-4">Type</th>
                <th className="py-2.5 px-4">Classification</th>
                <th className="py-2.5 px-4">Chunks</th>
                <th className="py-2.5 px-4">Status</th>
                <th className="py-2.5 px-4">Last Indexed</th>
                <th className="py-2.5 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border text-body-sm">
              {docs.map((doc) => (
                <tr key={doc.document_id} className="hover:bg-surface-hover/50">
                  <td className="py-3 px-4">
                    <div className="font-medium text-text-primary">{doc.title}</div>
                    <div className="text-[11px] font-mono text-text-secondary">{doc.document_id} · {doc.source_path}</div>
                  </td>
                  <td className="py-3 px-4 capitalize">{doc.source_type}</td>
                  <td className="py-3 px-4">
                    <span className="px-2 py-0.5 rounded-xs bg-surface-secondary border border-border text-[11px] font-mono">
                      {doc.classification}
                    </span>
                  </td>
                  <td className="py-3 px-4 tabular-nums font-mono">{doc.chunk_count}</td>
                  <td className="py-3 px-4">
                    <span
                      className={`px-2 py-0.5 rounded-xs text-[11px] font-medium ${
                        doc.status === 'indexed'
                          ? 'bg-risk-low-bg text-risk-low-text'
                          : doc.status === 'failed'
                            ? 'bg-risk-critical-bg text-risk-critical-text'
                            : 'bg-risk-medium-bg text-risk-medium-text'
                      }`}
                    >
                      {doc.status}
                    </span>
                  </td>
                  <td className="py-3 px-4 text-text-secondary tabular-nums">
                    {doc.last_indexed_at ? formatDateTimeIST(doc.last_indexed_at) : 'Pending'}
                  </td>
                  <td className="py-3 px-4 text-right">
                    <div className="inline-flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => reindexMutation.mutate(doc.document_id)}
                        disabled={reindexMutation.isPending}
                        className="px-2 py-1 rounded-xs border border-border text-[12px] hover:bg-surface-secondary"
                      >
                        Re-index
                      </button>
                      <button
                        type="button"
                        onClick={() => deleteMutation.mutate(doc.document_id)}
                        disabled={deleteMutation.isPending}
                        aria-label={`Delete ${doc.title}`}
                        className="p-1.5 rounded-xs border border-border text-risk-critical-text hover:bg-risk-critical-bg"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Ingestion Jobs Table */}
      <section className="rounded bg-surface border border-border overflow-hidden">
        <div className="px-gutter-lg py-gutter-md border-b border-border">
          <h2 className="font-title text-title-md text-text-primary">Recent Ingestion & Re-Indexing Jobs</h2>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-border bg-surface-secondary text-label-sm text-text-secondary uppercase">
                <th className="py-2 px-4">Job ID</th>
                <th className="py-2 px-4">Document</th>
                <th className="py-2 px-4">Trigger</th>
                <th className="py-2 px-4">Status</th>
                <th className="py-2 px-4">Chunks</th>
                <th className="py-2 px-4">Notes</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border text-body-sm">
              {jobs.slice(0, 12).map((job) => (
                <tr key={job.job_id}>
                  <td className="py-2 px-4 font-mono text-[12px]">{job.job_id}</td>
                  <td className="py-2 px-4">{job.doc_title}</td>
                  <td className="py-2 px-4 font-mono text-[12px]">{job.trigger}</td>
                  <td className="py-2 px-4 capitalize">{job.status}</td>
                  <td className="py-2 px-4 tabular-nums">{job.chunk_count}</td>
                  <td className="py-2 px-4 text-text-secondary">{job.error_message || 'OK'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  )
}
