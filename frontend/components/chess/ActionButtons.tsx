'use client'

export default function ActionButtons({
  onShow,
  onBest,
  onHint,
  available,
  hintIsRetry,
}: {
  onShow: () => void
  onBest: () => void
  onHint: () => void
  available: { show: boolean; best: boolean; hint: boolean }
  hintIsRetry?: boolean
}) {
  const btn = (label: string, onClick: () => void, active: boolean) => (
    <button
      className={`px-4 py-2 rounded ${
        active ? 'bg-green-500 text-white hover:bg-green-600' : 'bg-gray-300 text-gray-600 cursor-not-allowed'
      }`}
      onClick={active ? onClick : undefined}
    >
      {label}
    </button>
  )

  return (
    <div className="flex justify-center gap-4 mt-4">
      {btn('Show', onShow, available.show)}
      {btn('Best', onBest, available.best)}
      {btn(hintIsRetry ? 'Retry' : 'Hint', onHint, available.hint)}
    </div>
  )
}
