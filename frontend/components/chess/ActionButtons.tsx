'use client'

export type ActionType = 'show' | 'best' | 'hint'

export default function ActionButtons({
  onAction,
  available,
  hintIsRetry,
}: {
  onAction: (action: ActionType) => void
  available: { show: boolean; best: boolean; hint: boolean }
  hintIsRetry?: boolean
}) {
  const btn = (label: string, action: ActionType, active: boolean) => (
    <button
      className={`px-4 py-2 rounded transition-colors ${
        active 
          ? 'bg-green-500 text-white hover:bg-green-600' 
          : 'bg-gray-300 text-gray-600 cursor-not-allowed'
      }`}
      onClick={active ? () => onAction(action) : undefined}
      disabled={!active}
      aria-label={`${label} action`}
    >
      {label}
    </button>
  )

  return (
    <div className="flex justify-center gap-4 mt-4" role="group" aria-label="Chess analysis actions">
      {btn('Show', 'show', available.show)}
      {btn('Best', 'best', available.best)}
      {btn(hintIsRetry ? 'Retry' : 'Hint', 'hint', available.hint)}
    </div>
  )
}
