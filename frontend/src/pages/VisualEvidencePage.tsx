import React, { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertCircle, Upload } from 'lucide-react'
import { apiFetch } from '@/api/client'
import { AuthImage } from '@/components/AuthImage'
import { ErrorBanner, LoadingPanel } from '@/components/RiskBadge'
import { formatDateTimeIST } from '@/utils/format'
import type { EvidenceRecord, ReturnClaim } from '@/types/api'

export function VisualEvidencePage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const queryClient = useQueryClient()
  const selectedClaim = searchParams.get('claim') || 'CLM-2085'
  const selectedEvidenceParam = searchParams.get('evidence') || ''

  const [showOverlay, setShowOverlay] = useState(false)
  const [uploadCategory, setUploadCategory] = useState('auto')
  const [uploadError, setUploadError] = useState<string | null>(null)
  const [noteText, setNoteText] = useState('')
  const [noteSavedMsg, setNoteSavedMsg] = useState<string | null>(null)

  const { data: claimsData } = useQuery({
    queryKey: ['claims-ev-list'],
    queryFn: () => apiFetch<{ items: ReturnClaim[] }>('/claims?page_size=50'),
  })

  const { data, isLoading, error } = useQuery({
    queryKey: ['evidence-claim', selectedClaim],
    queryFn: () => apiFetch<{ claim_id: string; product_sku?: string; items: EvidenceRecord[] }>(`/evidence/${selectedClaim}`),
  })

  const uploadMutation = useMutation({
    mutationFn: async (file: File) => {
      const formData = new FormData()
      formData.append('claim_id', selectedClaim)
      formData.append('evidence_category', uploadCategory)
      formData.append('analyst_note', 'Uploaded via Visual Evidence Inspector')
      formData.append('file', file)
      return apiFetch<EvidenceRecord>('/evidence/upload', {
        method: 'POST',
        body: formData,
      })
    },
    onSuccess: () => {
      setUploadError(null)
      queryClient.invalidateQueries({ queryKey: ['evidence-claim', selectedClaim] })
      queryClient.invalidateQueries({ queryKey: ['claim-detail', selectedClaim] })
    },
    onError: (err) => setUploadError(err instanceof Error ? err.message : 'Upload failed'),
  })

  const saveNoteMutation = useMutation({
    mutationFn: ({ evId, note }: { evId: string; note: string }) =>
      apiFetch(`/evidence/${evId}/note`, {
        method: 'PATCH',
        body: JSON.stringify({ analyst_note: note }),
      }),
    onSuccess: () => {
      setNoteSavedMsg('Evidence inspection note saved to MongoDB and audit log.')
      queryClient.invalidateQueries({ queryKey: ['evidence-claim', selectedClaim] })
    },
  })

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    if (file.size > 10 * 1024 * 1024) {
      setUploadError('File exceeds 10 MB limit.')
      return
    }
    uploadMutation.mutate(file)
  }

  const evidenceItems = data?.items || []
  const activeEvidence =
    evidenceItems.find((e) => e.evidence_id === selectedEvidenceParam) || evidenceItems[0]
  const sku = data?.product_sku || 'WH-400BLK'
  const activeSourceLabel = activeEvidence
    ? activeEvidence.evidence_category === 'customer_submitted_evidence' ||
      activeEvidence.evidence_source === 'customer_submitted_bulk_import'
      ? 'Customer-Submitted Evidence'
      : activeEvidence.uploaded_by_role === 'Delivery Agent' ||
          activeEvidence.evidence_category === 'delivery_inspection_evidence'
        ? 'Delivery Agent Inspection'
        : 'Analyst Evidence Upload'
    : null

  return (
    <>
      <div role="note" className="p-gutter-md rounded bg-risk-medium-bg border border-border flex items-start gap-gutter-md">
        <AlertCircle className="w-4 h-4 text-risk-medium-text shrink-0 mt-0.5" />
        <p className="font-body text-body-sm text-risk-medium-text">
          <strong>Evidentiary Notice:</strong> Automated image comparison, perceptual hashing (pHash/dHash), and OCR extraction provide supporting signals only. They cannot independently prove fraud, physical product identity, an empty box, or deliberate damage. Missing EXIF metadata never increases risk.
        </p>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-gutter-md">
        <div>
          <h1 className="font-headline text-headline-lg text-text-primary">Visual Evidence Inspector</h1>
          <p className="font-body text-body-md text-text-secondary">
            Upload, validate, hash, compare, and inspect return evidence images for Claim{' '}
            <span className="font-mono">{selectedClaim}</span>.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-gutter-sm">
          <select
            aria-label="Select claim"
            value={selectedClaim}
            onChange={(e) => setSearchParams({ claim: e.target.value })}
            className="rounded-sm border-border bg-surface text-body-md py-gutter-xs px-gutter-md"
          >
            {(claimsData?.items || []).map((c) => (
              <option key={c.claim_id} value={c.claim_id}>
                {c.claim_id} · {c.product_name}
              </option>
            ))}
          </select>

          <select
            aria-label="Evidence document type"
            value={uploadCategory}
            onChange={(e) => setUploadCategory(e.target.value)}
            className="rounded-sm border-border bg-surface text-body-md py-gutter-xs px-gutter-md"
          >
            <option value="auto">Auto-Detect Evidence Type</option>
            <option value="product_evidence">Product Photo</option>
            <option value="receipt_invoice">Receipt / Invoice</option>
            <option value="shipping_label">Shipping Label</option>
          </select>

          <label className="cursor-pointer inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-sm bg-primary text-on-primary text-label-md font-label hover:bg-primary-hover">
            <Upload className="w-4 h-4" />
            <span>{uploadMutation.isPending ? 'Analyzing...' : 'Upload Evidence Image'}</span>
            <input type="file" accept=".png,.jpg,.jpeg,.webp,.bmp" onChange={handleFileChange} className="hidden" />
          </label>

          <button
            type="button"
            onClick={() => setShowOverlay((v) => !v)}
            className="px-gutter-md py-gutter-xs rounded-sm border border-border bg-surface text-label-md font-label text-text-primary hover:bg-surface-secondary"
          >
            {showOverlay ? 'Hide Difference Overlay' : 'Toggle Difference Overlay'}
          </button>
        </div>
      </div>

      {uploadError && <ErrorBanner message={uploadError} />}

      {isLoading ? (
        <LoadingPanel label="Loading image evidence and perceptual hashes..." />
      ) : error ? (
        <ErrorBanner message={error instanceof Error ? error.message : 'Failed to load evidence'} />
      ) : (
        <>
          {evidenceItems.length > 0 && (
            <section className="bg-surface border border-border rounded p-gutter-md flex flex-col gap-gutter-sm">
              <div className="flex items-center justify-between text-label-md font-label text-text-primary">
                <span>All Attached Claim Evidence ({evidenceItems.length})</span>
                <span className="text-[11px] font-normal text-text-secondary">
                  Select an image to inspect OCR, perceptual hashes, and audit metadata
                </span>
              </div>
              <div className="flex flex-wrap gap-gutter-sm">
                {evidenceItems.map((ev) => {
                  const isSel = activeEvidence?.evidence_id === ev.evidence_id
                  const srcBadge =
                    ev.evidence_category === 'customer_submitted_evidence' ||
                    ev.evidence_source === 'customer_submitted_bulk_import'
                      ? 'Customer Submitted'
                      : ev.uploaded_by_role === 'Delivery Agent' ||
                          ev.evidence_category === 'delivery_inspection_evidence'
                        ? 'Delivery Inspection'
                        : 'Analyst Upload'
                  return (
                    <button
                      key={ev.evidence_id}
                      type="button"
                      onClick={() =>
                        setSearchParams({ claim: selectedClaim, evidence: ev.evidence_id })
                      }
                      className={`p-2 rounded-sm border text-left flex items-center gap-2 transition-colors ${
                        isSel
                          ? 'border-primary bg-primary-container/25'
                          : 'border-border bg-surface-secondary hover:bg-surface-hover'
                      }`}
                    >
                      <AuthImage
                        path={`/evidence/file/${ev.evidence_id}`}
                        alt={ev.filename}
                        className="w-10 h-10 object-cover rounded-xs shrink-0"
                      />
                      <div className="text-[11px]">
                        <div className="font-mono text-text-primary max-w-[140px] truncate">
                          {ev.original_filename || ev.filename}
                        </div>
                        <div className="text-primary font-medium">{srcBadge}</div>
                      </div>
                    </button>
                  )
                })}
              </div>
            </section>
          )}

          <section className="grid grid-cols-1 lg:grid-cols-2 gap-gutter-lg">
            <article className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-md">
              <header className="flex items-center justify-between border-b border-border pb-gutter-sm">
                <div>
                  <h2 className="font-title text-title-md text-text-primary">
                    {activeSourceLabel || 'Submitted Evidence Image'}
                  </h2>
                  <span className="font-body text-body-sm text-text-secondary">
                    {activeEvidence
                      ? `${activeEvidence.original_filename || activeEvidence.filename} · ${formatDateTimeIST(activeEvidence.uploaded_at)}`
                      : 'No image uploaded yet for this claim'}
                  </span>
                  {activeEvidence?.evidence_description && (
                    <div className="text-[12px] text-text-primary mt-0.5">
                      Description: {activeEvidence.evidence_description}
                    </div>
                  )}
                </div>
                {activeEvidence && (
                  <span className="px-gutter-sm py-0.5 rounded-xs bg-primary-container text-on-primary-container text-label-sm font-label">
                    {activeEvidence.evidence_id}
                  </span>
                )}
              </header>

              <div className="relative rounded-sm overflow-hidden border border-border bg-surface-secondary h-72 flex items-center justify-center">
                {activeEvidence ? (
                  <>
                    <AuthImage
                      path={`/evidence/file/${activeEvidence.evidence_id}`}
                      alt={activeEvidence.filename}
                      className="w-full h-full object-contain"
                    />
                    {showOverlay && (
                      <div className="absolute inset-0 bg-risk-high/20 border-2 border-risk-high flex items-end p-gutter-sm">
                        <span className="px-gutter-sm py-0.5 rounded-xs bg-surface text-risk-high-text text-label-sm font-label">
                          {activeEvidence.analysis.diff_regions?.[0] ||
                            `pHash similarity ${activeEvidence.analysis.phash_similarity_pct ?? 'N/A'}% vs ${sku}`}
                        </span>
                      </div>
                    )}
                  </>
                ) : (
                  <span className="text-body-sm text-text-secondary">Upload a PNG/JPG photo above to run pHash &amp; OpenCV analysis.</span>
                )}
              </div>

              {activeEvidence && (
                <dl className="grid grid-cols-2 gap-gutter-sm text-body-sm pt-gutter-xs">
                  <div>
                    <dt className="text-text-secondary">Resolution / Sharpness</dt>
                    <dd className="text-text-primary tabular-nums">
                      {activeEvidence.analysis.width} × {activeEvidence.analysis.height} · {activeEvidence.analysis.sharpness_score}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-text-secondary">EXIF Metadata (Neutral)</dt>
                    <dd className="text-text-primary font-mono text-mono-sm">
                      {activeEvidence.analysis.exif_present
                        ? JSON.stringify(activeEvidence.analysis.exif_metadata)
                        : 'Absent / Stripped (0 risk penalty)'}
                    </dd>
                  </div>
                  <div className="col-span-2">
                    <dt className="text-text-secondary">SHA-256 Digest</dt>
                    <dd className="text-text-primary font-mono text-mono-sm break-all">{activeEvidence.sha256}</dd>
                  </div>
                  <div className="col-span-2">
                    <dt className="text-text-secondary">Cross-Claim Duplicate Check</dt>
                    <dd className="text-text-primary">
                      {activeEvidence.duplicate_matches && activeEvidence.duplicate_matches.length > 0 ? (
                        <span className="text-risk-high-text font-medium">
                          Duplicate/near-duplicate match found on{' '}
                          {activeEvidence.duplicate_matches.map((m) => `${m.claim_id} (${m.match_type})`).join(', ')}
                        </span>
                      ) : (
                        <span className="text-risk-low-text">No duplicate image found across other claims</span>
                      )}
                    </dd>
                  </div>
                </dl>
              )}
            </article>

            <article className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-md">
              <header className="flex items-center justify-between border-b border-border pb-gutter-sm">
                <div>
                  <h2 className="font-title text-title-md text-text-primary">Catalog Reference Baseline</h2>
                  <span className="font-body text-body-sm text-text-secondary">SKU {sku} · Reference Baseline</span>
                </div>
                <span className="px-gutter-sm py-0.5 rounded-xs bg-risk-low-bg text-risk-low-text text-label-sm font-label">
                  Reference Frame
                </span>
              </header>
              <div className="rounded-sm overflow-hidden border border-border bg-surface-secondary h-72 flex items-center justify-center">
                <AuthImage
                  path={`/products/${sku}/reference-image`}
                  alt={`Reference catalog image for ${sku}`}
                  className="w-full h-full object-contain"
                />
              </div>
              {activeEvidence && (
                <dl className="grid grid-cols-2 gap-gutter-sm text-body-sm pt-gutter-xs">
                  <div>
                    <dt className="text-text-secondary">pHash Similarity</dt>
                    <dd className="text-text-primary font-mono tabular-nums">
                      {activeEvidence.analysis.phash_similarity_pct ?? 'N/A'}%
                    </dd>
                  </div>
                  <div>
                    <dt className="text-text-secondary">Histogram Similarity</dt>
                    <dd className="text-text-primary font-mono tabular-nums">
                      {activeEvidence.analysis.histogram_similarity_pct ?? 'N/A'}%
                    </dd>
                  </div>
                  <div>
                    <dt className="text-text-secondary">pHash Hex</dt>
                    <dd className="font-mono text-mono-sm text-text-secondary">{activeEvidence.analysis.phash}</dd>
                  </div>
                  <div>
                    <dt className="text-text-secondary">dHash Hex</dt>
                    <dd className="font-mono text-mono-sm text-text-secondary">{activeEvidence.analysis.dhash}</dd>
                  </div>
                </dl>
              )}
            </article>
          </section>

          <section className="grid grid-cols-1 lg:grid-cols-2 gap-gutter-lg">
            <article className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-md">
              <header className="flex items-center justify-between">
                <h2 className="font-title text-title-md text-text-primary">OCR-Extracted Text &amp; Labels</h2>
                {activeEvidence?.analysis.ocr_metadata?.tesseract_version && (
                  <span className="font-mono text-mono-sm text-text-secondary">
                    Tesseract v{activeEvidence.analysis.ocr_metadata.tesseract_version}
                  </span>
                )}
              </header>
              <div className="p-gutter-md rounded-sm bg-surface-secondary border border-border font-mono text-mono-sm text-text-primary whitespace-pre-wrap">
                {activeEvidence
                  ? `OCR_STATUS: ${activeEvidence.analysis.ocr_status} (${activeEvidence.analysis.ocr_metadata?.ocr_quality || 'unknown'})\nDOC_TYPE: ${
                      activeEvidence.analysis.ocr_metadata?.detected_document_type || 'general'
                    } · WORDS: ${activeEvidence.analysis.ocr_metadata?.ocr_word_count ?? 0} · CONF: ${
                      activeEvidence.analysis.ocr_metadata?.ocr_mean_confidence ?? 0
                    }% · ROTATION: ${activeEvidence.analysis.ocr_metadata?.ocr_rotation_corrected_deg ?? 0}°\nEXTRACTED_TEXT:\n${
                      activeEvidence.analysis.ocr_text || '(No legible text extracted)'
                    }`
                  : 'Upload an evidence image to inspect OCR extraction output.'}
              </div>
              {activeEvidence?.analysis.ocr_metadata && (
                <dl className="grid grid-cols-2 gap-gutter-xs text-body-sm">
                  <div>
                    <dt className="text-text-secondary">Detected Order IDs</dt>
                    <dd className="font-mono text-text-primary">
                      {activeEvidence.analysis.ocr_metadata.detected_order_ids?.join(', ') || 'None'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-text-secondary">Detected Amounts (INR)</dt>
                    <dd className="font-mono text-text-primary">
                      {activeEvidence.analysis.ocr_metadata.detected_amounts_inr?.length
                        ? activeEvidence.analysis.ocr_metadata.detected_amounts_inr.map((a) => `₹${a}`).join(', ')
                        : 'None'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-text-secondary">Detected Weights (g)</dt>
                    <dd className="font-mono text-text-primary">
                      {activeEvidence.analysis.ocr_metadata.detected_weights_grams?.length
                        ? activeEvidence.analysis.ocr_metadata.detected_weights_grams.map((w) => `${w}g`).join(', ')
                        : 'None'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-text-secondary">Detected Serials / SKUs</dt>
                    <dd className="font-mono text-text-primary">
                      {[
                        ...(activeEvidence.analysis.ocr_metadata.detected_skus || []),
                        ...(activeEvidence.analysis.ocr_metadata.detected_serials || []),
                      ].join(', ') || 'None'}
                    </dd>
                  </div>
                </dl>
              )}
            </article>

            <article className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-md">
              <h2 className="font-title text-title-md text-text-primary">Analyst Visual Inspection Notes</h2>
              <textarea
                rows={3}
                value={noteText || activeEvidence?.analyst_note || ''}
                onChange={(e) => setNoteText(e.target.value)}
                placeholder="Record visual verification notes..."
                className="w-full rounded-sm border-border text-body-sm text-text-primary"
              />
              {noteSavedMsg && (
                <div className="p-gutter-xs rounded-sm bg-risk-low-bg text-risk-low-text text-body-sm">
                  {noteSavedMsg}
                </div>
              )}
              <div className="flex justify-end">
                <button
                  type="button"
                  disabled={!activeEvidence || saveNoteMutation.isPending}
                  onClick={() =>
                    activeEvidence &&
                    saveNoteMutation.mutate({
                      evId: activeEvidence.evidence_id,
                      note: noteText || activeEvidence.analyst_note || 'Reviewed',
                    })
                  }
                  className="px-gutter-lg py-gutter-sm rounded-sm bg-primary text-on-primary text-label-md font-label hover:bg-primary-hover disabled:opacity-50"
                >
                  Save Evidence Note
                </button>
              </div>
            </article>
          </section>
        </>
      )}
    </>
  )
}
