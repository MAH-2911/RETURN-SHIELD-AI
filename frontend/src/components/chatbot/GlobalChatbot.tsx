import { useCallback, useEffect, useRef, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  createChatbotConversation,
  deleteChatbotConversation,
  fetchChatbotHealth,
  fetchSuggestedQuestions,
  getChatbotConversation,
  listChatbotConversations,
  renameChatbotConversation,
  streamChatbotMessage,
  submitChatbotFeedback,
} from '@/api/chatbot'
import { ChatbotLauncher } from '@/components/chatbot/ChatbotLauncher'
import { ChatbotPanel } from '@/components/chatbot/ChatbotPanel'
import { useAuth } from '@/context/AuthContext'
import type { ChatMessageItem } from '@/types/api'

export function GlobalChatbot() {
  const { user } = useAuth()
  const location = useLocation()
  const queryClient = useQueryClient()

  const [isOpen, setIsOpen] = useState(false)
  const [unreadCount, setUnreadCount] = useState(0)
  const [bottomOffsetPx, setBottomOffsetPx] = useState(20)
  const [activeConversationId, setActiveConversationId] = useState<string | null>(null)
  const [messages, setMessages] = useState<ChatMessageItem[]>([])
  const [streamingText, setStreamingText] = useState('')
  const [isGenerating, setIsGenerating] = useState(false)
  const [isLoadingMessages, setIsLoadingMessages] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [lastSubmittedPrompt, setLastSubmittedPrompt] = useState<string | null>(null)
  const abortRef = useRef<AbortController | null>(null)
  const isOpenRef = useRef(isOpen)

  useEffect(() => {
    isOpenRef.current = isOpen
    if (isOpen) setUnreadCount(0)
  }, [isOpen])

  // Dynamically keep the floating launcher above bottom-right pagination/footer controls
  useEffect(() => {
    if (!user || typeof window === 'undefined') return
    let rafId = 0
    const computeSafeBottomOffset = () => {
      cancelAnimationFrame(rafId)
      rafId = window.requestAnimationFrame(() => {
        const vw = window.innerWidth
        const vh = window.innerHeight
        const launcherLeft = vw - (vw < 640 ? 78 : 196)
        const launcherRight = vw - 12
        const defaultTop = vh - 74
        const defaultBottom = vh - 16
        let requiredLift = 20

        const candidates = document.querySelectorAll(
          'main footer, [data-testid="claims-pagination-controls"], [data-chatbot-avoid="true"]'
        )
        candidates.forEach((el) => {
          const rect = el.getBoundingClientRect()
          if (rect.width <= 0 || rect.height <= 0) return
          const horizOverlap = rect.right >= launcherLeft && rect.left <= launcherRight
          const vertOverlap = rect.bottom >= defaultTop - 8 && rect.top <= defaultBottom + 8
          if (horizOverlap && vertOverlap) {
            const liftAbove = Math.ceil(vh - rect.top + 14)
            if (liftAbove > requiredLift && liftAbove <= Math.max(96, vh - 140)) {
              requiredLift = liftAbove
            }
          }
        })
        setBottomOffsetPx(requiredLift)
      })
    }

    computeSafeBottomOffset()
    window.addEventListener('resize', computeSafeBottomOffset)
    window.addEventListener('scroll', computeSafeBottomOffset, { passive: true })
    const observer = new MutationObserver(computeSafeBottomOffset)
    const mainEl = document.querySelector('main')
    if (mainEl) {
      observer.observe(mainEl, { childList: true, subtree: true })
    }
    return () => {
      cancelAnimationFrame(rafId)
      window.removeEventListener('resize', computeSafeBottomOffset)
      window.removeEventListener('scroll', computeSafeBottomOffset)
      observer.disconnect()
    }
  }, [user, location.pathname, isOpen])

  // Reset conversation UI state cleanly when authenticated user changes
  useEffect(() => {
    setActiveConversationId(null)
    setMessages([])
    setStreamingText('')
    setError(null)
    setUnreadCount(0)
  }, [user?.user_code])

  const { data: health } = useQuery({
    queryKey: ['chatbot-health', user?.user_code],
    queryFn: fetchChatbotHealth,
    enabled: Boolean(user),
    staleTime: 30000,
  })

  const { data: suggestionsData } = useQuery({
    queryKey: ['chatbot-suggestions', user?.role],
    queryFn: fetchSuggestedQuestions,
    enabled: Boolean(user),
    staleTime: 60000,
  })

  const { data: convListData } = useQuery({
    queryKey: ['chatbot-conversations', user?.user_code],
    queryFn: () => listChatbotConversations(1, 30),
    enabled: Boolean(user),
  })

  const loadConversation = useCallback(async (conversationId: string) => {
    setIsLoadingMessages(true)
    setError(null)
    try {
      const res = await getChatbotConversation(conversationId)
      setActiveConversationId(conversationId)
      setMessages(res.messages || [])
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load conversation.')
    } finally {
      setIsLoadingMessages(false)
    }
  }, [])

  const handleNewChat = () => {
    abortRef.current?.abort()
    setIsGenerating(false)
    setStreamingText('')
    setActiveConversationId(null)
    setMessages([])
    setError(null)
  }

  const handleClearChat = async () => {
    abortRef.current?.abort()
    setIsGenerating(false)
    setStreamingText('')
    if (activeConversationId) {
      try {
        await deleteChatbotConversation(activeConversationId)
        queryClient.invalidateQueries({ queryKey: ['chatbot-conversations'] })
      } catch {
        // ignore if already removed
      }
    }
    setActiveConversationId(null)
    setMessages([])
    setError(null)
  }

  const handleSend = async (text: string) => {
    if (!user) return
    setError(null)
    setLastSubmittedPrompt(text)
    setIsGenerating(true)
    setStreamingText('')

    const optimisticUserMsg: ChatMessageItem = {
      message_id: `LOCAL-${Date.now()}`,
      conversation_id: activeConversationId || 'pending',
      user_code: user.user_code,
      role: 'user',
      content: text,
      sources: [],
      created_at: new Date().toISOString(),
    }
    setMessages((prev) => [...prev, optimisticUserMsg])

    const controller = new AbortController()
    abortRef.current = controller

    try {
      let convId = activeConversationId
      if (!convId) {
        const created = await createChatbotConversation()
        convId = created.conversation_id
        setActiveConversationId(convId)
        queryClient.invalidateQueries({ queryKey: ['chatbot-conversations'] })
      }

      let resolvedDone = false
      await streamChatbotMessage(convId, text, {
        signal: controller.signal,
        onUserMessage: (persistedUser) => {
          setMessages((prev) =>
            prev.map((m) => (m.message_id === optimisticUserMsg.message_id ? persistedUser : m))
          )
        },
        onToken: (tok) => {
          setStreamingText((prev) => prev + tok)
        },
        onDone: (payload) => {
          resolvedDone = true
          setMessages((prev) => {
            const withoutOptimistic = prev.filter(
              (m) =>
                m.message_id !== optimisticUserMsg.message_id &&
                m.message_id !== payload.user_message?.message_id
            )
            const next = [...withoutOptimistic]
            if (payload.user_message) next.push(payload.user_message)
            if (payload.assistant_message) next.push(payload.assistant_message)
            return next
          })
          setStreamingText('')
          if (!isOpenRef.current) {
            setUnreadCount((c) => c + 1)
          }
          queryClient.invalidateQueries({ queryKey: ['chatbot-conversations'] })
        },
      })

      if (!resolvedDone && convId) {
        await loadConversation(convId)
      }
    } catch (err) {
      if ((err as Error)?.name === 'AbortError') {
        setStreamingText('')
      } else {
        setError(err instanceof Error ? err.message : 'Failed to reach chatbot service.')
      }
    } finally {
      setIsGenerating(false)
      abortRef.current = null
    }
  }

  const handleStop = () => {
    abortRef.current?.abort()
    setIsGenerating(false)
    setStreamingText('')
  }

  const handleRenameConversation = async (conversationId: string, title: string) => {
    try {
      await renameChatbotConversation(conversationId, title)
      queryClient.invalidateQueries({ queryKey: ['chatbot-conversations'] })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Rename failed.')
    }
  }

  const handleDeleteConversation = async (conversationId: string) => {
    try {
      await deleteChatbotConversation(conversationId)
      if (conversationId === activeConversationId) {
        setActiveConversationId(null)
        setMessages([])
      }
      queryClient.invalidateQueries({ queryKey: ['chatbot-conversations'] })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Delete failed.')
    }
  }

  const handleFeedback = async (messageId: string, rating: 'helpful' | 'unhelpful') => {
    try {
      await submitChatbotFeedback(messageId, rating)
      setMessages((prev) =>
        prev.map((m) =>
          m.message_id === messageId
            ? { ...m, feedback: { rating, updated_at: new Date().toISOString() } }
            : m
        )
      )
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to save feedback.')
    }
  }

  if (!user) return null

  return (
    <>
      <ChatbotPanel
        isOpen={isOpen}
        userRole={user.role === 'admin' ? 'Admin' : user.role}
        bottomOffsetPx={bottomOffsetPx}
        health={health}
        conversations={convListData?.items || []}
        activeConversationId={activeConversationId}
        messages={messages}
        streamingText={streamingText}
        isGenerating={isGenerating}
        isLoadingMessages={isLoadingMessages}
        error={error}
        suggestedQuestions={suggestionsData?.questions || []}
        onMinimize={() => setIsOpen(false)}
        onNewChat={handleNewChat}
        onClearChat={handleClearChat}
        onSelectConversation={loadConversation}
        onRenameConversation={handleRenameConversation}
        onDeleteConversation={handleDeleteConversation}
        onSend={handleSend}
        onStop={handleStop}
        onRetryLast={() => {
          if (lastSubmittedPrompt && !isGenerating) {
            handleSend(lastSubmittedPrompt)
          }
        }}
        onFeedback={handleFeedback}
      />
      <ChatbotLauncher
        isOpen={isOpen}
        unreadCount={unreadCount}
        isGenerating={isGenerating}
        bottomOffsetPx={bottomOffsetPx}
        onToggle={() => setIsOpen((o) => !o)}
      />
    </>
  )
}
