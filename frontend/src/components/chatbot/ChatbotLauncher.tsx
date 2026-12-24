import { Bot, X } from 'lucide-react'

interface ChatbotLauncherProps {
  isOpen: boolean
  unreadCount: number
  isGenerating: boolean
  bottomOffsetPx?: number
  onToggle: () => void
}

export function ChatbotLauncher({
  isOpen,
  unreadCount,
  isGenerating,
  bottomOffsetPx = 20,
  onToggle,
}: ChatbotLauncherProps) {
  return (
    <button
      type="button"
      data-testid="chatbot-launcher"
      onClick={onToggle}
      style={{ bottom: `${bottomOffsetPx}px` }}
      aria-label={isOpen ? 'Minimize RETURN SHIELD AI Assistant' : 'Open RETURN SHIELD AI Assistant'}
      aria-expanded={isOpen}
      className="no-print fixed right-4 sm:right-5 z-40 inline-flex items-center gap-2 rounded-full bg-sidebar text-on-sidebar border border-sidebar-border px-3.5 py-2.5 sm:px-4 sm:py-3 shadow-lg hover:bg-primary hover:text-on-primary transition-all duration-200 focus:outline-none focus:ring-2 focus:ring-primary focus:ring-offset-2 focus:ring-offset-background"
    >
      <span className="relative flex items-center justify-center w-6 h-6 rounded-full bg-primary text-on-primary">
        {isOpen ? <X className="w-4 h-4" /> : <Bot className="w-4 h-4" />}
        {!isOpen && unreadCount > 0 && (
          <span
            data-testid="chatbot-unread-badge"
            className="absolute -top-1 -right-1 min-w-[16px] h-4 px-1 rounded-full bg-risk-critical text-on-risk-critical text-[10px] font-semibold flex items-center justify-center"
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
