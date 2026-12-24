import React, { useState } from 'react'
import { Check, Copy, ShieldAlert, ThumbsDown, ThumbsUp } from 'lucide-react'
import { ChatSources } from '@/components/chatbot/ChatSources'
import type { ChatMessageItem } from '@/types/api'
import { formatDateTimeIST } from '@/utils/format'

interface ChatMessageProps {
  message: ChatMessageItem
  isStreaming?: boolean
  darkMode?: boolean
  onFeedback: (messageId: string, rating: 'helpful' | 'unhelpful') => void
}

function renderInlineFormatting(text: string, darkMode: boolean): React.ReactNode[] {
  // Tokenize `inline code` and **bold** safely without dangerouslySetInnerHTML
  const tokens = text.split(/(`[^`]+`|\*\*[^*]+\*\*)/g)
  return tokens.map((tok, i) => {
    if (tok.startsWith('`') && tok.endsWith('`') && tok.length >= 2) {
      return (
        <code
          key={i}
          className={`px-1 py-0.5 rounded-xs font-mono text-[11px] ${
            darkMode ? 'bg-background text-on-sidebar' : 'bg-surface-secondary text-text-primary'
          }`}
        >
          {tok.slice(1, -1)}
        </code>
      )
    }
    if (tok.startsWith('**') && tok.endsWith('**') && tok.length >= 4) {
      return <strong key={i}>{tok.slice(2, -2)}</strong>
    }
    return <React.Fragment key={i}>{tok}</React.Fragment>
  })
}

function SafeMarkdown({ content, darkMode }: { content: string; darkMode: boolean }) {
  const blocks = content.split(/(```[\s\S]*?```)/g)
  return (
    <div className="flex flex-col gap-1.5 text-body-sm leading-relaxed break-words">
      {blocks.map((block, bIdx) => {
        if (block.startsWith('```') && block.endsWith('```')) {
          const inner = block.slice(3, -3).replace(/^[a-zA-Z0-9_-]+\n/, '')
          return (
            <pre
              key={bIdx}
              className={`p-2 rounded-xs font-mono text-[11px] overflow-x-auto border ${
                darkMode ? 'bg-black/40 border-sidebar-border text-on-sidebar' : 'bg-surface-secondary border-border text-text-primary'
              }`}
            >
              <code>{inner}</code>
            </pre>
          )
        }
        const lines = block.split('\n')
        return (
          <div key={bIdx} className="flex flex-col gap-1">
            {lines.map((line, lIdx) => {
              const trimmed = line.trim()
              if (!trimmed) return <div key={lIdx} className="h-1" />
              if (/^#{1,3}\s+/.test(trimmed)) {
                return (
                  <div key={lIdx} className="font-semibold text-title-sm mt-1">
                    {renderInlineFormatting(trimmed.replace(/^#{1,3}\s+/, ''), darkMode)}
                  </div>
                )
              }
              if (/^[-*]\s+/.test(trimmed)) {
                return (
                  <div key={lIdx} className="flex items-start gap-1.5 pl-1">
                    <span className="mt-1.5 w-1.5 h-1.5 rounded-full bg-primary shrink-0" />
                    <span>{renderInlineFormatting(trimmed.replace(/^[-*]\s+/, ''), darkMode)}</span>
                  </div>
                )
              }
              if (/^\d+\.\s+/.test(trimmed)) {
                const match = trimmed.match(/^(\d+\.)\s+(.*)$/)
                return (
                  <div key={lIdx} className="flex items-start gap-1.5 pl-1">
                    <span className="font-semibold text-primary shrink-0">{match?.[1]}</span>
                    <span>{renderInlineFormatting(match?.[2] || trimmed, darkMode)}</span>
                  </div>
                )
              }
              return <p key={lIdx}>{renderInlineFormatting(trimmed, darkMode)}</p>
            })}
          </div>
        )
      })}
    </div>
  )
}

export function ChatMessage({
  message,
  isStreaming = false,
  darkMode = false,
  onFeedback,
}: ChatMessageProps) {
  const [copied, setCopied] = useState(false)
  const isUser = message.role === 'user'

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(message.content)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1800)
    } catch {
      // Clipboard API unavailable in restricted headless context
    }
  }

  return (
    <div
      data-testid={`chat-message-${message.role}`}
      className={`flex flex-col ${isUser ? 'items-end' : 'items-start'}`}
    >
      <div
        className={`max-w-[92%] rounded-md px-3 py-2.5 border ${
          isUser
            ? 'bg-primary text-on-primary border-primary'
            : darkMode
              ? 'bg-sidebar-muted text-on-sidebar border-sidebar-border'
              : 'bg-surface text-text-primary border-border shadow-xs'
        }`}
      >
        {isUser ? (
          <p className="text-body-sm whitespace-pre-wrap break-words">{message.content}</p>
        ) : (
          <>
            {message.retrieval_meta?.prompt_injection_flagged && (
              <div className="mb-2 inline-flex items-center gap-1 px-1.5 py-0.5 rounded-xs bg-risk-medium-bg text-risk-medium-text text-[10px] font-medium">
                <ShieldAlert className="w-3 h-3" />
                Security guardrail active
              </div>
            )}
            <SafeMarkdown content={message.content || (isStreaming ? '...' : '')} darkMode={darkMode} />
            {!isStreaming && <ChatSources sources={message.sources || []} darkMode={darkMode} />}
          </>
        )}
      </div>

      <div
        className={`mt-1 flex items-center gap-2 text-[10px] ${
          darkMode ? 'text-on-sidebar-muted' : 'text-text-secondary'
        }`}
      >
        <span>{formatDateTimeIST(message.created_at)}</span>
        {!isUser && !isStreaming && message.retrieval_meta?.provider && (
          <span className="font-mono">
            {message.retrieval_meta.provider}
            {message.retrieval_meta.grounded ? ' · RAG grounded' : ''}
          </span>
        )}
        {!isUser && !isStreaming && (
          <div className="inline-flex items-center gap-1 ml-1">
            <button
              type="button"
              onClick={handleCopy}
              aria-label="Copy response"
              title="Copy response"
              className="p-0.5 rounded hover:text-primary"
            >
              {copied ? <Check className="w-3 h-3 text-risk-low" /> : <Copy className="w-3 h-3" />}
            </button>
            {message.message_id && !message.message_id.startsWith('STREAM-') && (
              <>
                <button
                  type="button"
                  onClick={() => onFeedback(message.message_id, 'helpful')}
                  aria-label="Mark helpful"
                  className={`p-0.5 rounded hover:text-risk-low ${
                    message.feedback?.rating === 'helpful' ? 'text-risk-low' : ''
                  }`}
                >
                  <ThumbsUp className="w-3 h-3" />
                </button>
                <button
                  type="button"
                  onClick={() => onFeedback(message.message_id, 'unhelpful')}
                  aria-label="Mark unhelpful"
                  className={`p-0.5 rounded hover:text-risk-critical ${
                    message.feedback?.rating === 'unhelpful' ? 'text-risk-critical' : ''
                  }`}
                >
                  <ThumbsDown className="w-3 h-3" />
                </button>
              </>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
