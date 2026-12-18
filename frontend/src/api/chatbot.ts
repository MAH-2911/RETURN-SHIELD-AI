import { apiFetch, getApiBase, getStoredToken } from '@/api/client'
import type {
  ChatbotHealthResponse,
  ChatConversationItem,
  ChatMessageItem,
  KnowledgeDocumentItem,
  KnowledgeIngestionJobItem,
} from '@/types/api'

export async function fetchChatbotHealth(): Promise<ChatbotHealthResponse> {
  return apiFetch<ChatbotHealthResponse>('/chatbot/health')
}

export async function fetchSuggestedQuestions(): Promise<{ role: string; questions: string[] }> {
  return apiFetch<{ role: string; questions: string[] }>('/chatbot/suggestions')
}

export async function listChatbotConversations(page = 1, pageSize = 25): Promise<{
  items: ChatConversationItem[]
  total: number
  page: number
  page_size: number
}> {
  return apiFetch(`/chatbot/conversations?page=${page}&page_size=${pageSize}`)
}

export async function createChatbotConversation(title?: string): Promise<ChatConversationItem> {
  return apiFetch('/chatbot/conversations', {
    method: 'POST',
    body: JSON.stringify(title ? { title } : {}),
  })
}

export async function getChatbotConversation(conversationId: string): Promise<{
  conversation: ChatConversationItem
  messages: ChatMessageItem[]
}> {
  return apiFetch(`/chatbot/conversations/${encodeURIComponent(conversationId)}`)
}

export async function renameChatbotConversation(
  conversationId: string,
  title: string
): Promise<ChatConversationItem> {
  return apiFetch(`/chatbot/conversations/${encodeURIComponent(conversationId)}`, {
    method: 'PATCH',
    body: JSON.stringify({ title }),
  })
}

export async function deleteChatbotConversation(
  conversationId: string
): Promise<{ deleted: boolean; conversation_id: string }> {
  return apiFetch(`/chatbot/conversations/${encodeURIComponent(conversationId)}`, {
    method: 'DELETE',
  })
}

export async function sendChatbotMessage(
  conversationId: string,
  content: string
): Promise<{
  user_message: ChatMessageItem
  assistant_message: ChatMessageItem
  conversation_title?: string
}> {
  return apiFetch(`/chatbot/conversations/${encodeURIComponent(conversationId)}/messages`, {
    method: 'POST',
    body: JSON.stringify({ content }),
  })
}

export async function streamChatbotMessage(
  conversationId: string,
  content: string,
  callbacks: {
    signal?: AbortSignal
    onUserMessage?: (msg: ChatMessageItem) => void
    onToken?: (text: string) => void
    onDone?: (payload: {
      user_message: ChatMessageItem
      assistant_message: ChatMessageItem
      conversation_title?: string
    }) => void
  }
): Promise<void> {
  const token = getStoredToken()
  const headers = new Headers({ 'Content-Type': 'application/json' })
  if (token) {
    headers.set('Authorization', `Bearer ${token}`)
  }

  const resp = await fetch(
    `${getApiBase()}/chatbot/conversations/${encodeURIComponent(conversationId)}/messages/stream`,
    {
      method: 'POST',
      headers,
      body: JSON.stringify({ content }),
      signal: callbacks.signal,
    }
  )

  if (!resp.ok) {
    let detail = `Request failed (${resp.status})`
    try {
      const data = await resp.json()
      if (data?.detail) detail = String(data.detail)
    } catch {
      // ignore json parse failure
    }
    if (
      typeof window !== 'undefined' &&
      (resp.status === 401 ||
        (resp.status === 403 && detail.toLowerCase().includes('access has been revoked')))
    ) {
      window.dispatchEvent(new CustomEvent('rs:auth-revoked', { detail }))
    }
    throw new Error(detail)
  }

  if (!resp.body) {
    const fallback = await sendChatbotMessage(conversationId, content)
    callbacks.onUserMessage?.(fallback.user_message)
    callbacks.onDone?.(fallback)
    return
  }

  const reader = resp.body.getReader()
  const decoder = new TextDecoder('utf-8')
  let buffer = ''

  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const parts = buffer.split('\n\n')
    buffer = parts.pop() || ''
    for (const part of parts) {
      for (const line of part.split('\n')) {
        if (!line.startsWith('data:')) continue
        const jsonStr = line.slice(5).trim()
        if (!jsonStr) continue
        try {
          const ev = JSON.parse(jsonStr)
          if (ev.type === 'user_message' && ev.message) {
            callbacks.onUserMessage?.(ev.message)
          } else if (ev.type === 'token' && typeof ev.text === 'string') {
            callbacks.onToken?.(ev.text)
          } else if (ev.type === 'done') {
            callbacks.onDone?.(ev)
          }
        } catch {
          // ignore malformed SSE chunk
        }
      }
    }
  }
}

export async function submitChatbotFeedback(
  messageId: string,
  rating: 'helpful' | 'unhelpful',
  comment?: string
): Promise<unknown> {
  return apiFetch(`/chatbot/messages/${encodeURIComponent(messageId)}/feedback`, {
    method: 'POST',
    body: JSON.stringify({ rating, comment }),
  })
}

export async function listKnowledgeDocuments(): Promise<{ items: KnowledgeDocumentItem[] }> {
  return apiFetch('/chatbot/knowledge/documents')
}

export async function uploadKnowledgeDocument(formData: FormData): Promise<{
  document_id: string
  job_id: string
  title: string
  classification: string
  allowed_roles: string[]
  status: string
}> {
  return apiFetch('/chatbot/knowledge/documents', {
    method: 'POST',
    body: formData,
  })
}

export async function reindexKnowledgeDocument(documentId: string): Promise<unknown> {
  return apiFetch(`/chatbot/knowledge/documents/${encodeURIComponent(documentId)}/reindex`, {
    method: 'POST',
  })
}

export async function deleteKnowledgeDocument(documentId: string): Promise<unknown> {
  return apiFetch(`/chatbot/knowledge/documents/${encodeURIComponent(documentId)}`, {
    method: 'DELETE',
  })
}

export async function syncKnowledgeBase(force = false): Promise<{
  total: number
  indexed: number
  unchanged: number
  failed: number
}> {
  return apiFetch(`/chatbot/knowledge/sync?force=${force ? 'true' : 'false'}`, {
    method: 'POST',
  })
}

export async function listKnowledgeJobs(limit = 30): Promise<{ items: KnowledgeIngestionJobItem[] }> {
  return apiFetch(`/chatbot/knowledge/jobs?limit=${limit}`)
}
