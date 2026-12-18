import { useState } from 'react'
import { Check, MessageSquare, Pencil, Trash2, X } from 'lucide-react'
import type { ChatConversationItem } from '@/types/api'
import { formatDateTimeIST } from '@/utils/format'

interface ChatHistoryProps {
  conversations: ChatConversationItem[]
  activeConversationId: string | null
  darkMode?: boolean
  onSelect: (conversationId: string) => void
  onRename: (conversationId: string, title: string) => void
  onDelete: (conversationId: string) => void
  onClose: () => void
}

export function ChatHistory({
  conversations,
  activeConversationId,
  darkMode = false,
  onSelect,
  onRename,
  onDelete,
  onClose,
}: ChatHistoryProps) {
  const [editingId, setEditingId] = useState<string | null>(null)
  const [draftTitle, setDraftTitle] = useState('')

  return (
    <div
      data-testid="chatbot-history-drawer"
      className={`flex-1 min-h-0 overflow-y-auto p-3 flex flex-col gap-2 ${
        darkMode ? 'bg-sidebar text-on-sidebar' : 'bg-background text-text-primary'
      }`}
    >
      <div className="flex items-center justify-between pb-1">
        <span className="font-title text-title-sm">Your Conversations ({conversations.length})</span>
        <button
          type="button"
          onClick={onClose}
          className="text-[11px] font-medium text-primary hover:underline"
        >
          Back to chat
        </button>
      </div>

      {conversations.length === 0 ? (
        <div className={`p-4 text-center rounded-sm border text-body-sm ${darkMode ? 'border-sidebar-border text-on-sidebar-muted' : 'border-border bg-surface text-text-secondary'}`}>
          No saved conversations yet. Ask a question to start a persistent thread.
        </div>
      ) : (
        conversations.map((conv) => {
          const isActive = conv.conversation_id === activeConversationId
          const isEditing = editingId === conv.conversation_id
          return (
            <div
              key={conv.conversation_id}
              className={`p-2.5 rounded-sm border flex flex-col gap-1 transition-colors ${
                isActive
                  ? darkMode
                    ? 'border-primary bg-sidebar-muted'
                    : 'border-primary bg-primary-container/50'
                  : darkMode
                    ? 'border-sidebar-border bg-sidebar-muted/40 hover:bg-sidebar-muted'
                    : 'border-border bg-surface hover:bg-surface-secondary'
              }`}
            >
              {isEditing ? (
                <div className="flex items-center gap-1.5">
                  <input
                    type="text"
                    value={draftTitle}
                    onChange={(e) => setDraftTitle(e.target.value)}
                    aria-label="Conversation title"
                    className={`flex-1 px-2 py-1 text-body-sm rounded-xs border ${
                      darkMode ? 'bg-sidebar border-sidebar-border text-on-sidebar' : 'bg-background border-border text-text-primary'
                    }`}
                  />
                  <button
                    type="button"
                    aria-label="Save title"
                    onClick={() => {
                      if (draftTitle.trim()) onRename(conv.conversation_id, draftTitle.trim())
                      setEditingId(null)
                    }}
                    className="p-1 text-risk-low hover:opacity-80"
                  >
                    <Check className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    aria-label="Cancel rename"
                    onClick={() => setEditingId(null)}
                    className="p-1 text-text-secondary hover:opacity-80"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                </div>
              ) : (
                <div className="flex items-start justify-between gap-2">
                  <button
                    type="button"
                    onClick={() => {
                      onSelect(conv.conversation_id)
                      onClose()
                    }}
                    className="flex-1 text-left min-w-0"
                  >
                    <div className="flex items-center gap-1.5 font-medium text-body-sm truncate">
                      <MessageSquare className="w-3.5 h-3.5 text-primary shrink-0" />
                      <span className="truncate">{conv.title}</span>
                    </div>
                    <div className={`text-[11px] mt-0.5 ${darkMode ? 'text-on-sidebar-muted' : 'text-text-secondary'}`}>
                      {conv.message_count} messages · {formatDateTimeIST(conv.updated_at)}
                    </div>
                  </button>
                  <div className="flex items-center gap-1 shrink-0">
                    <button
                      type="button"
                      aria-label={`Rename ${conv.title}`}
                      onClick={() => {
                        setEditingId(conv.conversation_id)
                        setDraftTitle(conv.title)
                      }}
                      className="p-1 rounded-xs hover:bg-surface-secondary text-text-secondary hover:text-text-primary"
                    >
                      <Pencil className="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      aria-label={`Delete ${conv.title}`}
                      onClick={() => onDelete(conv.conversation_id)}
                      className="p-1 rounded-xs hover:bg-risk-critical-bg text-text-secondary hover:text-risk-critical-text"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              )}
            </div>
          )
        })
      )}
    </div>
  )
}
