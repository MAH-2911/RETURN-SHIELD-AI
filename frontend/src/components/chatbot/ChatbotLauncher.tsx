import { Bot, X } from 'lucide-react'

interface ChatbotLauncherProps {
  isOpen: boolean
  unreadCount: number
  isGenerating: boolean
  onToggle: () => void
}

export function ChatbotLauncher({
  isOpen,
  unreadCount,
  isGenerating,
  onToggle,
}: ChatbotLauncherProps) {
  return (
    <button
      type="button"
      data-testid="chatbot-launcher"
      onClick={onToggle}
      aria-label={isOpen ? 'Minimize RETURN SHIELD AI Assistant' : 'Open RETURN SHIELD AI Assistant'}
      aria-expanded={isOpen}
      className="no-print fixed bottom-5 right-5 z-50 inline-flex items-center gap-2.5 rounded-full bg-sidebar text-on-sidebar border border-sidebar-border px-4 py-3 shadow-lg hover:bg-primary transition-all duration-200 focus:outline-none focus:ring-2 focus:ring-primary focus:ring-offset-2"
    >
      <span className="relative flex items-center justify-center w-6 h-6 rounded-full bg-primary text-on-primary">
        {isOpen ? <X className="w-4 h-4" /> : <Bot className="w-4 h-4" />}
        {!isOpen && unreadCount > 0 && (
          <span
            data-testid="chatbot-unread-badge"
            className="absolute -top-1 -right-1 min-w-[16px] h-4 px-1 rounded-full bg-risk-critical text-white text-[10px] font-semibold flex items-center justify-center"
          >
            {unreadCount}
          </span>
        )}
      </span>
      <span className="hidden sm:inline font-label text-label-md">
        {isOpen ? 'Minimize AI' : isGenerating ? 'Thinking...' : 'AI Assistant'}
      </span>
    </button>
  )
}
