import { useState } from 'react'
import { ChevronDown, ChevronRight, Database, FileText, Sparkles } from 'lucide-react'
import type { ChatSourceItem } from '@/types/api'

interface ChatSourcesProps {
  sources: ChatSourceItem[]
  darkMode?: boolean
}

export function ChatSources({ sources, darkMode = false }: ChatSourcesProps) {
  const [expanded, setExpanded] = useState(false)
  if (!sources || sources.length === 0) return null

  const badgeForOrigin = (kind: ChatSourceItem['origin_kind']) => {
    if (kind === 'live_operational_data') {
      return { label: 'Live DB', icon: Database, cls: 'bg-risk-low-bg text-risk-low-text border-risk-low/30' }
    }
    if (kind === 'ai_explanation') {
      return { label: 'AI Synthesis', icon: Sparkles, cls: 'bg-primary-container text-on-primary-container border-primary/30' }
    }
    return { label: 'Project Docs', icon: FileText, cls: 'bg-surface-secondary text-text-primary border-border' }
  }

  return (
    <div
      data-testid="chatbot-sources"
      className={`mt-2 pt-2 border-t ${darkMode ? 'border-sidebar-border' : 'border-border'}`}
    >
      <button
        type="button"
        onClick={() => setExpanded((e) => !e)}
        className={`flex items-center gap-1.5 text-[11px] font-medium ${
          darkMode ? 'text-on-sidebar-muted hover:text-on-sidebar' : 'text-text-secondary hover:text-primary'
        }`}
      >
        {expanded ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
        <span>Sources & Grounding ({sources.length})</span>
      </button>

      {expanded && (
        <div className="mt-1.5 flex flex-col gap-1.5">
          {sources.map((src, idx) => {
            const meta = badgeForOrigin(src.origin_kind)
            const Icon = meta.icon
            return (
              <div
                key={`${src.title}-${src.section}-${idx}`}
                className={`p-2 rounded-xs border text-[11px] ${
                  darkMode ? 'bg-sidebar/60 border-sidebar-border text-on-sidebar' : 'bg-background border-border text-text-primary'
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold truncate">{src.title}</span>
                  <span className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded-xs border text-[10px] shrink-0 ${meta.cls}`}>
                    <Icon className="w-2.5 h-2.5" />
                    {meta.label}
                  </span>
                </div>
                <div className={`mt-0.5 flex flex-wrap gap-x-2 text-[10px] ${darkMode ? 'text-on-sidebar-muted' : 'text-text-secondary'}`}>
                  <span>Section: {src.section}</span>
                  <span>Ref: {src.reference}</span>
                  {typeof src.relevance === 'number' && (
                    <span className="font-mono">Score: {src.relevance.toFixed(2)}</span>
                  )}
                </div>
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
