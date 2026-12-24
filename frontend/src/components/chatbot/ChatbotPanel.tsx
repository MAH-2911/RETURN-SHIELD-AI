import { useEffect, useRef, useState } from 'react'
import {
  Bot,
  Eraser,
  History,
  Minus,
  Moon,
  Plus,
  RefreshCw,
  Sun,
} from 'lucide-react'
import { ChatHistory } from '@/components/chatbot/ChatHistory'
import { ChatInput } from '@/components/chatbot/ChatInput'
import { ChatMessage } from '@/components/chatbot/ChatMessage'
import { SuggestedQuestions } from '@/components/chatbot/SuggestedQuestions'
import { useTheme } from '@/context/ThemeContext'
import type {
  ChatbotHealthResponse,
  ChatConversationItem,
  ChatMessageItem,
} from '@/types/api'

interface ChatbotPanelProps {
  isOpen: boolean
  userRole: string
  bottomOffsetPx?: number
  health?: ChatbotHealthResponse
  conversations: ChatConversationItem[]
  activeConversationId: string | null
  messages: ChatMessageItem[]
  streamingText: string
  isGenerating: boolean
  isLoadingMessages: boolean
  error: string | null
  suggestedQuestions: string[]
  onMinimize: () => void
  onNewChat: () => void
  onClearChat: () => void
  onSelectConversation: (conversationId: string) => void
  onRenameConversation: (conversationId: string, title: string) => void
  onDeleteConversation: (conversationId: string) => void
  onSend: (text: string) => void
  onStop: () => void
  onRetryLast: () => void
  onFeedback: (messageId: string, rating: 'helpful' | 'unhelpful') => void
}

export function ChatbotPanel({
  isOpen,
  userRole,
  bottomOffsetPx = 20,
  health,
  conversations,
  activeConversationId,
  messages,
  streamingText,
  isGenerating,
  isLoadingMessages,
  error,
  suggestedQuestions,
  onMinimize,
  onNewChat,
  onClearChat,
  onSelectConversation,
  onRenameConversation,
  onDeleteConversation,
  onSend,
  onStop,
  onRetryLast,
  onFeedback,
}: ChatbotPanelProps) {
  const [showHistory, setShowHistory] = useState(false)
  const { isDark: darkMode, toggleTheme } = useTheme()
  const endRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    if (isOpen && !showHistory) {
      endRef.current?.scrollIntoView({ behavior: 'smooth' })
    }
  }, [isOpen, showHistory, messages.length, streamingText])

  useEffect(() => {
    if (!isOpen) return
    const handleEsc = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onMinimize()
    }
    window.addEventListener('keydown', handleEsc)
    return () => window.removeEventListener('keydown', handleEsc)
  }, [isOpen, onMinimize])

  const streamingPlaceholder: ChatMessageItem | null = isGenerating
    ? {
        message_id: 'STREAM-PENDING',
        conversation_id: activeConversationId || 'pending',
        user_code: 'me',
        role: 'assistant',
        content: streamingText || 'Retrieving authorized context and drafting response...',
        sources: [],
        created_at: new Date().toISOString(),
      }
    : null

  const panelBottomPx = bottomOffsetPx + 58

  return (
    <section
      data-testid="chatbot-panel"
      aria-label="RETURN SHIELD AI Assistant"
      aria-hidden={!isOpen}
      style={{
        bottom: `${panelBottomPx}px`,
        maxHeight: `calc(100vh - ${panelBottomPx + 20}px)`,
      }}
      className={`no-print fixed z-40 inset-x-2 top-14 sm:inset-auto sm:right-5 sm:w-[430px] sm:h-[580px] rounded-lg border shadow-xl flex flex-col overflow-hidden transition-all duration-200 origin-bottom-right ${
        isOpen
          ? 'opacity-100 scale-100 pointer-events-auto'
          : 'opacity-0 scale-95 pointer-events-none'
      } ${
        darkMode
          ? 'bg-sidebar border-sidebar-border text-on-sidebar'
          : 'bg-background border-border-strong text-text-primary'
      }`}
    >
      {/* Header */}
      <header className="px-3.5 py-2.5 bg-sidebar text-on-sidebar border-b border-sidebar-border flex items-center justify-between gap-2 shrink-0">
        <div className="flex items-center gap-2 min-w-0">
          <div className="w-7 h-7 rounded-sm bg-primary text-on-primary flex items-center justify-center shrink-0">
            <Bot className="w-4 h-4" />
          </div>
          <div className="min-w-0">
            <div className="font-title text-title-sm truncate">RETURN SHIELD AI Assistant</div>
            <div className="flex items-center gap-1.5 text-[10px] text-on-sidebar-muted">
              <span
                className={`w-2 h-2 rounded-full ${
                  health?.status === 'ready' ? 'bg-risk-low' : 'bg-risk-medium'
                }`}
              />
              <span className="truncate">
                {health?.status === 'ready' ? 'Online · RAG Ready' : 'Fallback Ready'} · {userRole}
              </span>
            </div>
          </div>
        </div>

        <div className="flex items-center gap-1 shrink-0">
          <button
            type="button"
            data-testid="chatbot-new-chat-btn"
            onClick={() => {
              setShowHistory(false)
              onNewChat()
            }}
            title="New Chat"
            aria-label="New Chat"
            className="p-1.5 rounded-xs text-on-sidebar-muted hover:bg-sidebar-muted hover:text-on-sidebar"
          >
            <Plus className="w-4 h-4" />
          </button>
          <button
            type="button"
            data-testid="chatbot-history-btn"
            onClick={() => setShowHistory((h) => !h)}
            title="Conversation History"
            aria-label="Conversation History"
            className={`p-1.5 rounded-xs hover:bg-sidebar-muted hover:text-on-sidebar ${
              showHistory ? 'bg-sidebar-muted text-on-sidebar' : 'text-on-sidebar-muted'
            }`}
          >
            <History className="w-4 h-4" />
          </button>
          <button
            type="button"
            data-testid="chatbot-clear-btn"
            onClick={onClearChat}
            title="Clear Conversation"
            aria-label="Clear Conversation"
            className="p-1.5 rounded-xs text-on-sidebar-muted hover:bg-sidebar-muted hover:text-on-sidebar"
          >
            <Eraser className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={() => void toggleTheme()}
            title={darkMode ? 'Switch to Light Mode' : 'Switch to Dark Mode'}
            aria-label={darkMode ? 'Switch to Light Mode' : 'Switch to Dark Mode'}
            className="p-1.5 rounded-xs text-on-sidebar-muted hover:bg-sidebar-muted hover:text-on-sidebar"
          >
            {darkMode ? <Sun className="w-3.5 h-3.5" /> : <Moon className="w-3.5 h-3.5" />}
          </button>
          <button
            type="button"
            data-testid="chatbot-minimize-btn"
            onClick={onMinimize}
            title="Minimize Assistant"
            aria-label="Minimize Assistant"
            className="p-1.5 rounded-xs text-on-sidebar-muted hover:bg-sidebar-muted hover:text-on-sidebar"
          >
            <Minus className="w-4 h-4" />
          </button>
        </div>
      </header>

      {/* Body */}
      {showHistory ? (
        <ChatHistory
          conversations={conversations}
          activeConversationId={activeConversationId}
          darkMode={darkMode}
          onSelect={onSelectConversation}
          onRename={onRenameConversation}
          onDelete={onDeleteConversation}
          onClose={() => setShowHistory(false)}
        />
      ) : (
        <>
          <div className="flex-1 min-h-0 overflow-y-auto p-3.5 flex flex-col gap-3">
            {isLoadingMessages ? (
              <div className="text-body-sm text-text-secondary py-6 text-center">
                Restoring conversation...
              </div>
            ) : messages.length === 0 && !streamingPlaceholder ? (
              <div className="flex flex-col gap-3 my-auto">
                <div
                  className={`p-3 rounded-sm border ${
                    darkMode
                      ? 'bg-sidebar-muted/60 border-sidebar-border text-on-sidebar'
                      : 'bg-surface border-border text-text-primary'
                  }`}
                >
                  <div className="font-title text-title-sm">Enterprise RAG Fraud Investigation Assistant</div>
                  <p className={`mt-1 text-body-sm ${darkMode ? 'text-on-sidebar-muted' : 'text-text-secondary'}`}>
                    Ask about Return Shield AI architecture, seven specialist agents (AG-01 to AG-07), strict role workflows, or authorized return claims. Answers are grounded strictly in indexed docs and RBAC-filtered data.
                  </p>
                </div>
                <SuggestedQuestions
                  questions={suggestedQuestions}
                  disabled={isGenerating}
                  darkMode={darkMode}
                  onSelect={onSend}
                />
              </div>
            ) : (
              <>
                {messages.map((msg) => (
                  <ChatMessage
                    key={msg.message_id}
                    message={msg}
                    darkMode={darkMode}
                    onFeedback={onFeedback}
                  />
                ))}
                {streamingPlaceholder && (
                  <ChatMessage
                    message={streamingPlaceholder}
                    isStreaming
                    darkMode={darkMode}
                    onFeedback={onFeedback}
                  />
                )}
              </>
            )}

            {error && (
              <div className="p-2.5 rounded-sm border border-risk-critical/40 bg-risk-critical-bg text-risk-critical-text text-body-sm flex items-center justify-between gap-2">
                <span>{error}</span>
                <button
                  type="button"
                  onClick={onRetryLast}
                  className="inline-flex items-center gap-1 text-[11px] font-semibold underline shrink-0"
                >
                  <RefreshCw className="w-3 h-3" />
                  Retry
                </button>
              </div>
            )}
            <div ref={endRef} />
          </div>

          <ChatInput
            isGenerating={isGenerating}
            darkMode={darkMode}
            onSend={onSend}
            onStop={onStop}
          />
        </>
      )}
    </section>
  )
}
