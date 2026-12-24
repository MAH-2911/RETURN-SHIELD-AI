import React, { useState } from 'react'
import { Send, Square } from 'lucide-react'

interface ChatInputProps {
  isGenerating: boolean
  disabled?: boolean
  darkMode?: boolean
  onSend: (text: string) => void
  onStop: () => void
}

export function ChatInput({
  isGenerating,
  disabled = false,
  darkMode = false,
  onSend,
  onStop,
}: ChatInputProps) {
  const [value, setValue] = useState('')

  const submit = () => {
    const trimmed = value.trim()
    if (!trimmed || isGenerating || disabled) return
    onSend(trimmed)
    setValue('')
  }

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      submit()
    }
  }

  return (
    <div
      className={`p-3 border-t flex items-end gap-2 ${
        darkMode ? 'border-sidebar-border bg-sidebar' : 'border-border bg-surface'
      }`}
    >
      <textarea
        data-testid="chatbot-input"
        rows={2}
        value={value}
        onChange={(e) => setValue(e.target.value)}
        onKeyDown={handleKeyDown}
        disabled={disabled}
        placeholder="Ask about Return Shield AI workflows, agents, or an authorized claim..."
        aria-label="Chat message input"
        className={`flex-1 resize-none rounded-sm border px-3 py-2 text-body-sm focus:ring-1 focus:ring-primary focus:border-primary ${
          darkMode
            ? 'bg-sidebar-muted border-sidebar-border text-on-sidebar placeholder:text-on-sidebar-muted'
            : 'bg-background border-border text-text-primary placeholder:text-text-secondary'
        }`}
      />
      {isGenerating ? (
        <button
          type="button"
          data-testid="chatbot-stop-btn"
          onClick={onStop}
          aria-label="Stop generation"
          className="h-9 px-3 rounded-sm bg-risk-critical text-on-risk-critical hover:bg-risk-critical/90 inline-flex items-center gap-1.5 text-label-md shrink-0"
        >
          <Square className="w-3.5 h-3.5 fill-current" />
          <span>Stop</span>
        </button>
      ) : (
        <button
          type="button"
          data-testid="chatbot-send-btn"
          onClick={submit}
          disabled={!value.trim() || disabled}
          aria-label="Send message"
          className="h-9 px-3 rounded-sm bg-primary text-on-primary hover:bg-primary-hover disabled:opacity-50 inline-flex items-center gap-1.5 text-label-md shrink-0"
        >
          <Send className="w-3.5 h-3.5" />
          <span>Send</span>
        </button>
      )}
    </div>
  )
}
