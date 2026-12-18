import { Sparkles } from 'lucide-react'

interface SuggestedQuestionsProps {
  questions: string[]
  disabled?: boolean
  darkMode?: boolean
  onSelect: (question: string) => void
}

export function SuggestedQuestions({
  questions,
  disabled = false,
  darkMode = false,
  onSelect,
}: SuggestedQuestionsProps) {
  if (!questions.length) return null

  return (
    <div data-testid="chatbot-suggested-questions" className="flex flex-col gap-1.5">
      <div className={`flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide ${darkMode ? 'text-on-sidebar-muted' : 'text-text-secondary'}`}>
        <Sparkles className="w-3.5 h-3.5 text-primary" />
        <span>Suggested Questions</span>
      </div>
      <div className="flex flex-wrap gap-1.5">
        {questions.map((q) => (
          <button
            key={q}
            type="button"
            disabled={disabled}
            onClick={() => onSelect(q)}
            className={`text-left text-[12px] px-2.5 py-1.5 rounded-sm border transition-colors ${
              darkMode
                ? 'bg-sidebar-muted/70 border-sidebar-border text-on-sidebar hover:bg-sidebar-muted'
                : 'bg-background border-border text-text-primary hover:bg-surface-secondary hover:border-primary/40'
            } disabled:opacity-50`}
          >
            {q}
          </button>
        ))}
      </div>
    </div>
  )
}
