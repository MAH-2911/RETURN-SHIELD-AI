import React, { useCallback, useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  FileSpreadsheet,
  History,
  RefreshCw,
  Trash2,
  Upload,
  X,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import { apiDownloadBlob, apiFetch } from '@/api/client'
import { AuthImage } from '@/components/AuthImage'
import { ErrorBanner } from '@/components/RiskBadge'
import { useAuth } from '@/context/AuthContext'
import { invalidateAllWorkflowQueries } from '@/hooks/useRealtimeSync'
import type { BulkImportPreviewResponse, BulkImportRecord } from '@/types/api'
import { formatDateTimeIST, formatINR } from '@/utils/format'

interface BulkImportModalProps {
  open: boolean
  onClose: () => void
  onImportSuccess?: (record: BulkImportRecord) => void
}

function triggerBlobDownload(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  URL.revokeObjectURL(url)
}

export function BulkImportModal({ open, onClose, onImportSuccess }: BulkImportModalProps) {
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const isAdmin = user?.role === 'admin' || user?.role === 'System Administrator'

  const [tab, setTab] = useState<'upload' | 'history'>('upload')
  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const [dragOver, setDragOver] = useState(false)
  const [preview, setPreview] = useState<BulkImportPreviewResponse | null>(null)
  const [result, setResult] = useState<BulkImportRecord | null>(null)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const [isValidating, setIsValidating] = useState(false)
  const [isConfirming, setIsConfirming] = useState(false)
  const [downloading, setDownloading] = useState(false)

  const uploadSessionIdRef = useRef(0)
  const confirmSessionIdRef = useRef(0)
  const abortControllerRef = useRef<AbortController | null>(null)
  const fileInputRef = useRef<HTMLInputElement | null>(null)

  const { data: historyData, refetch: refetchHistory } = useQuery({
    queryKey: ['bulk-import-history'],
    queryFn: () => apiFetch<{ items: BulkImportRecord[] }>('/claims/bulk-import/history'),
    enabled: open,
  })

  const resetUploadSession = useCallback((clearInput = true) => {
    uploadSessionIdRef.current += 1
    confirmSessionIdRef.current += 1
    if (abortControllerRef.current) {
      abortControllerRef.current.abort()
      abortControllerRef.current = null
    }
    setSelectedFile(null)
    setPreview(null)
    setResult(null)
    setErrorMsg(null)
    setIsValidating(false)
    setIsConfirming(false)
    setDragOver(false)
    if (clearInput && fileInputRef.current) {
      fileInputRef.current.value = ''
    }
  }, [])

  // Ensure every modal close or reopen starts a completely fresh upload session (Import History stays intact).
  useEffect(() => {
    if (!open) {
      resetUploadSession(true)
      setTab('upload')
    }
  }, [open, resetUploadSession])

  useEffect(() => {
    return () => {
      abortControllerRef.current?.abort()
    }
  }, [])

  const retryEmailsMutation = useMutation({
    mutationFn: (importId: string) =>
      apiFetch<{ queued: number; import_id: string }>(`/claims/bulk-import/${importId}/retry-emails`, {
        method: 'POST',
      }),
    onSuccess: () => {
      refetchHistory()
    },
  })

  if (!open) return null

  const handleClose = () => {
    resetUploadSession(true)
    setTab('upload')
    onClose()
  }

  const handleFileChosen = async (file: File | null) => {
    if (!file) return

    // Immediately terminate any previous pending request and clear all prior session state.
    const nextSessionId = uploadSessionIdRef.current + 1
    uploadSessionIdRef.current = nextSessionId
    confirmSessionIdRef.current += 1
    if (abortControllerRef.current) {
      abortControllerRef.current.abort()
    }
    const controller = new AbortController()
    abortControllerRef.current = controller

    setTab('upload')
    setSelectedFile(file)
    setPreview(null)
    setResult(null)
    setErrorMsg(null)
    setIsConfirming(false)
    setIsValidating(true)
    setDragOver(false)

    // Clear native input value so the user can re-pick the exact same file after removal or error.
    if (fileInputRef.current) {
      fileInputRef.current.value = ''
    }

    try {
      const fd = new FormData()
      fd.append('file', file)
      const data = await apiFetch<BulkImportPreviewResponse>('/claims/bulk-import/preview', {
        method: 'POST',
        body: fd,
        signal: controller.signal,
      })
      if (uploadSessionIdRef.current !== nextSessionId) return
      setPreview(data)
      setErrorMsg(null)
      setResult(null)
    } catch (err) {
      if ((err as Error)?.name === 'AbortError') return
      if (uploadSessionIdRef.current !== nextSessionId) return
      setPreview(null)
      setResult(null)
      setErrorMsg(err instanceof Error ? err.message : 'Unable to validate uploaded file.')
    } finally {
      if (uploadSessionIdRef.current === nextSessionId) {
        abortControllerRef.current = null
        setIsValidating(false)
      }
    }
  }

  const handleConfirmImport = async (previewId: string) => {
    if (!preview || !preview.can_confirm || isValidating || isConfirming) return
    const activeSessionId = uploadSessionIdRef.current
    const nextConfirmId = confirmSessionIdRef.current + 1
    confirmSessionIdRef.current = nextConfirmId
    setIsConfirming(true)
    setErrorMsg(null)
    try {
      const imp = await apiFetch<BulkImportRecord>('/claims/bulk-import/confirm', {
        method: 'POST',
        body: JSON.stringify({
          preview_id: previewId,
          idempotency_key: previewId,
        }),
      })
      if (uploadSessionIdRef.current !== activeSessionId || confirmSessionIdRef.current !== nextConfirmId) {
        return
      }
      setResult(imp)
      invalidateAllWorkflowQueries(queryClient)
      refetchHistory()
      onImportSuccess?.(imp)
    } catch (err) {
      if (uploadSessionIdRef.current !== activeSessionId || confirmSessionIdRef.current !== nextConfirmId) {
        return
      }
      setErrorMsg(err instanceof Error ? err.message : 'Bulk import failed.')
    } finally {
      if (confirmSessionIdRef.current === nextConfirmId) {
        setIsConfirming(false)
      }
    }
  }

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault()
    setDragOver(false)
    const dropped = e.dataTransfer.files?.[0] || null
    handleFileChosen(dropped)
  }

  const handleDownloadTemplate = async () => {
    setDownloading(true)
    setErrorMsg(null)
    try {
      const blob = await apiDownloadBlob('/claims/bulk-import/template')
      triggerBlobDownload(blob, 'Return_Shield_AI_Claims_Template.xlsx')
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to download template.')
    } finally {
      setDownloading(false)
    }
  }

  const handleDownloadZipTemplate = async () => {
    setDownloading(true)
    setErrorMsg(null)
    try {
      const blob = await apiDownloadBlob('/claims/bulk-import/zip-template')
      triggerBlobDownload(blob, 'return_claims_import_template.zip')
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to download ZIP template.')
    } finally {
      setDownloading(false)
    }
  }

  const handleDownloadErrorReport = async () => {
    if (!preview) return
    setDownloading(true)
    try {
      const blob = await apiDownloadBlob(`/claims/bulk-import/preview/${preview.preview_id}/error-report`)
      triggerBlobDownload(blob, `Bulk_Import_Errors_${preview.preview_id}.xlsx`)
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to download error report.')
    } finally {
      setDownloading(false)
    }
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="bulk-import-title"
      data-testid="bulk-import-modal"
      className="fixed inset-0 z-50 bg-sidebar/60 flex items-center justify-center p-gutter-lg overflow-y-auto"
    >
      <div className="w-full max-w-5xl max-h-[90vh] bg-surface border border-border rounded shadow-xl flex flex-col overflow-hidden">
        {/* Header */}
        <header className="px-gutter-xl py-gutter-md bg-sidebar text-on-sidebar border-b border-sidebar-border flex items-center justify-between gap-gutter-md shrink-0">
          <div className="flex items-center gap-gutter-sm min-w-0">
            <FileSpreadsheet className="w-5 h-5 text-primary shrink-0" />
            <div>
              <h2 id="bulk-import-title" className="font-title text-title-lg truncate">
                Bulk Return Claim Import (.xlsx / .zip with Evidence)
              </h2>
              <p className="text-[11px] text-on-sidebar-muted">
                Supports Excel-only workbooks or ZIP packages with customer evidence images. Assigns Delivery Agents automatically.
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              data-testid="bulk-tab-history"
              aria-pressed={tab === 'history'}
              onClick={() => {
                if (tab === 'history') {
                  setTab('upload')
                } else {
                  setTab('history')
                  refetchHistory()
                }
              }}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-sm text-label-md transition-colors ${
                tab === 'history'
                  ? 'bg-primary text-on-primary'
                  : 'bg-sidebar-muted text-on-sidebar-muted hover:text-on-sidebar'
              }`}
            >
              <History className="w-3.5 h-3.5" />
              <span>{tab === 'history' ? 'Back to Importer' : `Import History (${historyData?.items?.length || 0})`}</span>
            </button>
            <button
              type="button"
              data-testid="bulk-modal-close-btn"
              onClick={handleClose}
              aria-label="Close bulk import dialog"
              className="p-1.5 rounded-xs text-on-sidebar-muted hover:bg-sidebar-muted hover:text-on-sidebar"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </header>

        {/* Body */}
        <div className="flex-1 min-h-0 overflow-y-auto p-gutter-xl flex flex-col gap-gutter-lg">
          {errorMsg && <ErrorBanner message={errorMsg} />}

          {tab === 'upload' ? (
            <>
              {/* Template bar + Dropzone */}
              <div className="flex flex-wrap items-center justify-between gap-gutter-md p-gutter-md rounded-sm bg-surface-secondary border border-border">
                <div className="text-body-sm text-text-primary">
                  <div className="font-medium">Download Official Schema Templates (.xlsx or .zip Package)</div>
                  <div className="text-text-secondary">
                    Upload a standalone <code>.xlsx</code> workbook (10 MB max) or a <code>.zip</code> archive (50 MB max) containing{' '}
                    <code>return_claims.xlsx</code> + <code>evidence/</code> customer images.
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-2 shrink-0">
                  <button
                    type="button"
                    data-testid="bulk-download-template-btn"
                    disabled={downloading}
                    onClick={handleDownloadTemplate}
                    className="inline-flex items-center gap-2 px-gutter-md py-gutter-sm rounded-sm bg-surface border border-border text-text-primary hover:bg-surface-hover text-label-md font-label shrink-0"
                  >
                    <Download className="w-4 h-4 text-primary" />
                    <span>Excel Template (.xlsx)</span>
                  </button>
                  <button
                    type="button"
                    data-testid="bulk-download-zip-template-btn"
                    disabled={downloading}
                    onClick={handleDownloadZipTemplate}
                    className="inline-flex items-center gap-2 px-gutter-md py-gutter-sm rounded-sm bg-surface border border-border text-text-primary hover:bg-surface-hover text-label-md font-label shrink-0"
                  >
                    <Download className="w-4 h-4 text-primary" />
                    <span>ZIP + Evidence Template (.zip)</span>
                  </button>
                </div>
              </div>

              <div
                onDragOver={(e) => {
                  e.preventDefault()
                  setDragOver(true)
                }}
                onDragLeave={() => setDragOver(false)}
                onDrop={handleDrop}
                data-testid="bulk-dropzone"
                className={`p-6 rounded border-2 border-dashed flex flex-col items-center justify-center text-center gap-2 transition-colors ${
                  dragOver ? 'border-primary bg-primary-container/30' : 'border-border-strong bg-background'
                }`}
              >
                <Upload className="w-7 h-7 text-primary" />
                <div className="font-title text-title-md text-text-primary">
                  Drag and drop your `.xlsx` Excel workbook or `.zip` evidence package here
                </div>
                <p className="text-body-sm text-text-secondary">
                  {selectedFile ? (
                    <>
                      Selected file: <strong data-testid="bulk-selected-filename">{selectedFile.name}</strong> ({(selectedFile.size / 1024).toFixed(1)} KB)
                    </>
                  ) : (
                    'Choose an .xlsx workbook or .zip archive with evidence/ images to validate and preview before importing.'
                  )}
                </p>
                <div className="flex flex-wrap items-center justify-center gap-2 mt-1">
                  <label className="inline-flex items-center gap-2 px-4 py-2 rounded-sm bg-primary text-on-primary text-label-md cursor-pointer hover:bg-primary-hover">
                    <Upload className="w-4 h-4" />
                    <span>
                      {isValidating
                        ? 'Validating Package...'
                        : selectedFile
                          ? 'Replace File (.xlsx / .zip)'
                          : 'Choose Excel (.xlsx) or ZIP (.zip)'}
                    </span>
                    <input
                      ref={fileInputRef}
                      data-testid="bulk-file-input"
                      type="file"
                      accept=".xlsx,.zip"
                      className="sr-only"
                      onChange={(e) => {
                        const chosen = e.target.files?.[0] || null
                        void handleFileChosen(chosen)
                      }}
                    />
                  </label>

                  {(selectedFile || preview || errorMsg || result) && (
                    <button
                      type="button"
                      data-testid="bulk-remove-file-btn"
                      onClick={() => resetUploadSession(true)}
                      className="inline-flex items-center gap-1.5 px-3 py-2 rounded-sm border border-border bg-surface text-text-primary hover:bg-surface-hover text-label-md"
                    >
                      <Trash2 className="w-3.5 h-3.5 text-risk-critical-text" />
                      <span>Remove File</span>
                    </button>
                  )}
                </div>
              </div>

              {/* Validation Progress */}
              {(isValidating || isConfirming) && (
                <div
                  data-testid="bulk-validating-banner"
                  className="p-gutter-md rounded-sm bg-primary-container border border-primary/20 text-on-primary-container text-body-sm flex items-center gap-2"
                >
                  <RefreshCw className="w-4 h-4 animate-spin shrink-0" />
                  <span>
                    {isValidating
                      ? `Validating "${selectedFile?.name || 'uploaded file'}": parsing workbook, checking duplicates, and verifying ZIP evidence images...`
                      : 'Creating claims in MongoDB, running random eligible Delivery Agent assignments, recording audit logs, and queuing email notifications...'}
                  </span>
                </div>
              )}

              {/* Import Final Summary */}
              {!isValidating && result && (
                <div
                  data-testid="bulk-import-result-banner"
                  className="p-gutter-lg rounded-sm border border-risk-low/40 bg-risk-low-bg flex flex-col gap-3"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex items-start gap-2 text-risk-low-text">
                      <CheckCircle2 className="w-5 h-5 shrink-0 mt-0.5" />
                      <div>
                        <div className="font-title text-title-md">
                          Bulk Import Completed ({result.import_id}) — Status: {result.status}
                        </div>
                        <div className="text-body-sm mt-0.5">
                          Created <strong>{result.successful_count}</strong> claim(s) ·{' '}
                          <strong>{result.images_imported_count || 0}</strong> customer evidence image(s) attached ·{' '}
                          <strong>{result.assignments_completed}</strong> Delivery Agent assignment(s) completed ·{' '}
                          <strong>{result.assignments_pending}</strong> assignment(s) pending ·{' '}
                          <strong>{result.failed_count}</strong> failed · <strong>{result.duplicate_rows}</strong> duplicates skipped.
                        </div>
                      </div>
                    </div>
                  </div>

                  {result.created_claim_summaries && result.created_claim_summaries.length > 0 && (
                    <div className="bg-surface rounded-sm border border-border overflow-x-auto">
                      <table className="w-full text-left border-collapse text-body-sm">
                        <thead>
                          <tr className="border-b border-border bg-surface-secondary text-label-sm text-text-secondary uppercase">
                            <th className="py-2 px-3">Claim ID</th>
                            <th className="py-2 px-3">Order ID</th>
                            <th className="py-2 px-3">SKU</th>
                            <th className="py-2 px-3">Status</th>
                            <th className="py-2 px-3">Assigned Delivery Agent</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-border">
                          {result.created_claim_summaries.map((item) => (
                            <tr key={item.claim_id}>
                              <td className="py-2 px-3 font-mono">
                                <Link to={`/workstation/${item.claim_id}`} onClick={handleClose} className="text-primary hover:underline">
                                  {item.claim_id}
                                </Link>
                              </td>
                              <td className="py-2 px-3 font-mono">{item.order_id}</td>
                              <td className="py-2 px-3 font-mono">{item.product_sku}</td>
                              <td className="py-2 px-3">{item.status}</td>
                              <td className="py-2 px-3">
                                {item.delivery_agent_name
                                  ? `${item.delivery_agent_name} (${item.assigned_delivery_agent_id})`
                                  : item.assignment_status}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              )}

              {/* Validation Preview (strictly scoped to the current non-stale upload session) */}
              {!isValidating && preview && (
                <section key={preview.preview_id} data-testid="bulk-preview-section" className="flex flex-col gap-gutter-md">
                  <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 rounded-sm bg-surface-secondary border border-border text-body-sm">
                    <span className="font-medium text-text-primary">
                      Active Preview File:{' '}
                      <code data-testid="preview-active-filename" className="font-mono text-primary">
                        {preview.filename}
                      </code>
                    </span>
                    <span className="text-label-sm font-label uppercase text-text-secondary">
                      {preview.is_zip_package ? 'ZIP + Evidence Package' : 'Standalone Excel (.xlsx)'}
                    </span>
                  </div>
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-gutter-md">
                    <div className="p-3 rounded-sm bg-background border border-border">
                      <div className="text-label-sm text-text-secondary uppercase">Total Rows</div>
                      <div data-testid="preview-total-rows" className="text-headline-md text-text-primary tabular-nums">{preview.total_rows}</div>
                    </div>
                    <div className="p-3 rounded-sm bg-risk-low-bg border border-risk-low/30">
                      <div className="text-label-sm text-risk-low-text uppercase">Valid Rows</div>
                      <div data-testid="preview-valid-rows" className="text-headline-md text-risk-low-text tabular-nums">{preview.valid_rows}</div>
                    </div>
                    <div className="p-3 rounded-sm bg-risk-critical-bg border border-risk-critical/30">
                      <div className="text-label-sm text-risk-critical-text uppercase">Invalid Rows</div>
                      <div data-testid="preview-invalid-rows" className="text-headline-md text-risk-critical-text tabular-nums">{preview.invalid_rows}</div>
                    </div>
                    <div className="p-3 rounded-sm bg-risk-medium-bg border border-risk-medium/30">
                      <div className="text-label-sm text-risk-medium-text uppercase">Duplicate Rows</div>
                      <div data-testid="preview-duplicate-rows" className="text-headline-md text-risk-medium-text tabular-nums">{preview.duplicate_rows}</div>
                    </div>
                  </div>

                  {preview.is_zip_package && (
                    <div
                      data-testid="zip-evidence-summary"
                      className="p-gutter-md rounded-sm bg-surface-secondary border border-border flex flex-col gap-2"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2 text-body-sm">
                        <span className="font-medium text-text-primary">
                          ZIP Evidence Package Validation (<code className="font-mono">{preview.workbook_name || 'return_claims.xlsx'}</code>)
                        </span>
                        <div className="flex flex-wrap gap-3 font-mono text-[12px]">
                          <span data-testid="zip-total-images">Total Images: {preview.total_evidence_images ?? 0}</span>
                          <span data-testid="zip-matched-images" className="text-risk-low-text">Matched: {preview.matched_evidence_images ?? 0}</span>
                          <span data-testid="zip-missing-images" className="text-risk-critical-text">Missing Refs: {preview.missing_image_references ?? 0}</span>
                          <span data-testid="zip-unreferenced-images" className="text-risk-medium-text">Unreferenced: {preview.unreferenced_image_files?.length ?? 0}</span>
                          <span data-testid="zip-invalid-images" className="text-risk-critical-text">Invalid/Corrupted: {preview.invalid_or_corrupted_images ?? 0}</span>
                        </div>
                      </div>
                      {preview.unreferenced_image_files && preview.unreferenced_image_files.length > 0 && (
                        <div className="text-[12px] text-risk-medium-text">
                          Unreferenced files in <code>evidence/</code> (will not be imported):{' '}
                          <span className="font-mono">{preview.unreferenced_image_files.join(', ')}</span>
                        </div>
                      )}
                      {preview.invalid_image_details && preview.invalid_image_details.length > 0 && (
                        <div className="text-[12px] text-risk-critical-text">
                          Invalid/Corrupted images in <code>evidence/</code>:{' '}
                          {preview.invalid_image_details.map((d) => `${d.filename} (${d.error})`).join('; ')}
                        </div>
                      )}
                      <div className="text-[11px] text-text-secondary">
                        Note: Bulk-imported images are stored strictly as <strong>Customer-Submitted Evidence</strong> and never substitute for Delivery Agent mandatory inspection photos.
                      </div>
                    </div>
                  )}

                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-body-sm text-text-secondary">
                      Preview ID: <code className="font-mono">{preview.preview_id}</code>
                    </span>
                    <div className="flex flex-wrap items-center gap-2">
                      {preview.error_report_available && (
                        <button
                          type="button"
                          data-testid="bulk-error-report-btn"
                          onClick={handleDownloadErrorReport}
                          disabled={downloading}
                          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-sm border border-risk-critical/40 bg-risk-critical-bg text-risk-critical-text text-label-md hover:opacity-90"
                        >
                          <AlertTriangle className="w-4 h-4" />
                          <span>Download Error Report (.xlsx)</span>
                        </button>
                      )}
                      {!result && (
                        <button
                          type="button"
                          data-testid="bulk-confirm-import-btn"
                          disabled={!preview.can_confirm || isValidating || isConfirming}
                          onClick={() => void handleConfirmImport(preview.preview_id)}
                          className="inline-flex items-center gap-2 px-4 py-2 rounded-sm bg-primary text-on-primary text-label-md hover:bg-primary-hover disabled:opacity-50"
                        >
                          <CheckCircle2 className="w-4 h-4" />
                          <span>
                            {isConfirming
                              ? 'Importing...'
                              : `Confirm & Import ${preview.valid_rows} Valid Claim(s)`}
                          </span>
                        </button>
                      )}
                    </div>
                  </div>

                  <div className="rounded-sm border border-border overflow-x-auto max-h-72 overflow-y-auto">
                    <table className="w-full text-left border-collapse text-body-sm">
                      <thead className="sticky top-0 bg-surface-secondary border-b border-border text-label-sm text-text-secondary uppercase">
                        <tr>
                          <th className="py-2 px-3">Row</th>
                          <th className="py-2 px-3">Validation</th>
                          <th className="py-2 px-3">Customer</th>
                          <th className="py-2 px-3">Order / SKU</th>
                          <th className="py-2 px-3">Customer Evidence</th>
                          <th className="py-2 px-3">Refund</th>
                          <th className="py-2 px-3">Issues / Missing Fields</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border bg-surface">
                        {preview.rows.map((r) => (
                          <tr key={r.row_number}>
                            <td className="py-2 px-3 font-mono">{r.row_number}</td>
                            <td className="py-2 px-3">
                              <span
                                className={`px-2 py-0.5 rounded-xs text-[11px] font-medium uppercase ${
                                  r.status === 'valid'
                                    ? 'bg-risk-low-bg text-risk-low-text'
                                    : r.status === 'duplicate'
                                      ? 'bg-risk-medium-bg text-risk-medium-text'
                                      : 'bg-risk-critical-bg text-risk-critical-text'
                                }`}
                              >
                                {r.status}
                              </span>
                              {r.existing_claim_id && (
                                <div className="mt-1 font-mono text-[11px] text-risk-medium-text">
                                  Existing: {r.existing_claim_id}
                                </div>
                              )}
                            </td>
                            <td className="py-2 px-3">
                              <div className="font-medium">{r.customer_name}</div>
                              <div className="text-[11px] text-text-secondary">{r.customer_email || '-'}</div>
                            </td>
                            <td className="py-2 px-3 font-mono text-[12px]">
                              {r.order_id} · {r.product_sku}
                            </td>
                            <td className="py-2 px-3">
                              {r.evidence_items && r.evidence_items.length > 0 ? (
                                <div className="flex flex-col gap-1">
                                  <div className="flex flex-wrap gap-1.5">
                                    {r.evidence_items.map((ev) => (
                                      <div
                                        key={`${preview.preview_id}-${r.row_number}-${ev.filename}`}
                                        className="flex items-center gap-1.5 p-1 rounded-xs border border-border bg-surface-secondary"
                                      >
                                        {ev.valid && ev.image_key ? (
                                          <AuthImage
                                            path={`/claims/bulk-import/preview/${preview.preview_id}/image/${ev.image_key}`}
                                            alt={ev.filename}
                                            className="w-8 h-8 object-cover rounded-xs shrink-0"
                                          />
                                        ) : null}
                                        <div className="text-[11px] leading-tight">
                                          <div className="font-mono max-w-[140px] truncate">{ev.filename}</div>
                                          <div className={ev.valid ? 'text-risk-low-text' : 'text-risk-critical-text'}>
                                            {ev.valid ? `${ev.format} ${ev.width}x${ev.height}` : ev.error}
                                          </div>
                                        </div>
                                      </div>
                                    ))}
                                  </div>
                                </div>
                              ) : (
                                <span className="text-[11px] text-text-secondary">No images</span>
                              )}
                            </td>
                            <td className="py-2 px-3 tabular-nums">
                              {typeof r.refund_amount_inr === 'number' ? formatINR(r.refund_amount_inr) : '-'}
                            </td>
                            <td className="py-2 px-3 text-[12px]">
                              {r.errors.length === 0 ? (
                                <span className="text-risk-low-text">Ready to import</span>
                              ) : (
                                <ul className="list-disc pl-4 text-risk-critical-text">
                                  {r.errors.map((err, i) => (
                                    <li key={i}>{err}</li>
                                  ))}
                                </ul>
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </section>
              )}
            </>
          ) : (
            <section data-testid="bulk-history-section" className="flex flex-col gap-gutter-md">
              <div className="flex items-center justify-between">
                <h3 className="font-title text-title-md text-text-primary">
                  {isAdmin ? 'Platform Bulk Import History' : 'Your Bulk Import History'}
                </h3>
                <button
                  type="button"
                  onClick={() => refetchHistory()}
                  className="inline-flex items-center gap-1.5 px-3 py-1 rounded-sm border border-border text-label-sm hover:bg-surface-secondary"
                >
                  <RefreshCw className="w-3.5 h-3.5" />
                  <span>Refresh</span>
                </button>
              </div>
              <div className="rounded-sm border border-border overflow-x-auto">
                <table className="w-full text-left border-collapse text-body-sm">
                  <thead>
                    <tr className="border-b border-border bg-surface-secondary text-label-sm text-text-secondary uppercase">
                      <th className="py-2.5 px-3">Import ID</th>
                      <th className="py-2.5 px-3">File & Uploader</th>
                      <th className="py-2.5 px-3">Rows (OK / Fail / Dup)</th>
                      <th className="py-2.5 px-3">Assignments (OK / Pending)</th>
                      <th className="py-2.5 px-3">Status</th>
                      <th className="py-2.5 px-3">Uploaded</th>
                      {isAdmin && <th className="py-2.5 px-3 text-right">Email Recovery</th>}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border bg-surface">
                    {(historyData?.items || []).length === 0 ? (
                      <tr>
                        <td colSpan={isAdmin ? 7 : 6} className="py-6 px-4 text-center text-text-secondary">
                          No Excel bulk imports recorded yet.
                        </td>
                      </tr>
                    ) : (
                      (historyData?.items || []).map((imp) => (
                        <tr key={imp.import_id}>
                          <td className="py-2.5 px-3 font-mono text-[12px]">{imp.import_id}</td>
                          <td className="py-2.5 px-3">
                            <div className="font-medium">{imp.filename}</div>
                            <div className="text-[11px] text-text-secondary">
                              {imp.uploaded_by_user_code} ({imp.uploaded_by_email})
                            </div>
                          </td>
                          <td className="py-2.5 px-3 tabular-nums font-mono">
                            {imp.total_rows} ({imp.successful_count} / {imp.failed_count} / {imp.duplicate_rows})
                          </td>
                          <td className="py-2.5 px-3 tabular-nums font-mono">
                            {imp.assignments_completed} / {imp.assignments_pending}
                          </td>
                          <td className="py-2.5 px-3 capitalize">{imp.status.replace(/_/g, ' ')}</td>
                          <td className="py-2.5 px-3 text-text-secondary tabular-nums">
                            {formatDateTimeIST(imp.created_at)}
                          </td>
                          {isAdmin && (
                            <td className="py-2.5 px-3 text-right">
                              <button
                                type="button"
                                onClick={() => retryEmailsMutation.mutate(imp.import_id)}
                                disabled={retryEmailsMutation.isPending}
                                className="px-2 py-1 rounded-xs border border-border text-[11px] hover:bg-surface-secondary"
                              >
                                Retry Pending Emails
                              </button>
                            </td>
                          )}
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </section>
          )}
        </div>
      </div>
    </div>
  )
}
