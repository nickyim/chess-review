'use client'

import { useCallback, useEffect, useRef, useState } from 'react'

export type Orientation = 'white' | 'black'

/** Green used for "engine's best move" arrows and highlights. */
export const BEST_MOVE_ARROW_COLOR = 'rgb(34, 197, 94)'

const ORIENTATION_KEY = 'chess-review:boardOrientation'
const SHOW_BEST_KEY = 'chess-review:showBestMoves'

/**
 * State mirrored to localStorage. Starts at `initial` on both server and client
 * (so hydration matches) and loads the saved value after mount.
 */
function usePersistentState<T>(key: string, initial: T, isValid: (v: unknown) => v is T) {
  const [value, setValue] = useState<T>(initial)

  useEffect(() => {
    try {
      const raw = window.localStorage.getItem(key)
      if (raw !== null) {
        const parsed: unknown = JSON.parse(raw)
        if (isValid(parsed)) setValue(parsed)
      }
    } catch {
      // Storage unavailable (private mode, blocked) — keep the default.
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key])

  const update = useCallback((next: T | ((prev: T) => T)) => {
    setValue(prev => {
      const resolved = typeof next === 'function' ? (next as (p: T) => T)(prev) : next
      try {
        window.localStorage.setItem(key, JSON.stringify(resolved))
      } catch {
        // Ignore: the setting just won't persist.
      }
      return resolved
    })
  }, [key])

  return [value, update] as const
}

const isOrientation = (v: unknown): v is Orientation => v === 'white' || v === 'black'
const isBoolean = (v: unknown): v is boolean => typeof v === 'boolean'

/** Board orientation, remembered across games. */
export function useBoardOrientation() {
  const [orientation, setOrientation] = usePersistentState<Orientation>(ORIENTATION_KEY, 'white', isOrientation)
  const flip = useCallback(
    () => setOrientation(prev => (prev === 'white' ? 'black' : 'white')),
    [setOrientation]
  )
  return { orientation, flip }
}

/** "Show best moves" toggle, off by default so stepping through a game has no spoilers. */
export function useShowBestMoves() {
  return usePersistentState<boolean>(SHOW_BEST_KEY, false, isBoolean)
}

function isTypingTarget(el: EventTarget | null): boolean {
  if (!(el instanceof HTMLElement)) return false
  const tag = el.tagName
  return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || el.isContentEditable
}

/**
 * ← / → step one move, Home / End jump to the start / end.
 * Ignored while typing in a form field or when a modifier key is held.
 */
export function useMoveKeyboardNav(handlers: {
  onPrev: () => void
  onNext: () => void
  onFirst?: () => void
  onLast?: () => void
}) {
  // Keep the latest handlers without re-binding the listener on every render.
  const ref = useRef(handlers)
  useEffect(() => {
    ref.current = handlers
  })

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return
      if (isTypingTarget(e.target)) return
      const h = ref.current
      const action =
        e.key === 'ArrowLeft' ? h.onPrev :
        e.key === 'ArrowRight' ? h.onNext :
        e.key === 'Home' ? h.onFirst :
        e.key === 'End' ? h.onLast :
        undefined
      if (!action) return
      e.preventDefault()
      action()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [])
}

/** Flip-board button + "Show best moves" switch, shown above the board. */
export function BoardControls({
  orientation,
  onFlip,
  showBestMoves,
  onToggleBestMoves,
}: {
  orientation: Orientation
  onFlip: () => void
  showBestMoves: boolean
  onToggleBestMoves: (next: boolean) => void
}) {
  return (
    <div className="flex items-center gap-3">
      <label
        className="flex items-center gap-2 text-sm text-gray-700 cursor-pointer select-none"
        title="Draw a green arrow for the engine's best move whenever the played move wasn't it"
      >
        <button
          type="button"
          role="switch"
          aria-checked={showBestMoves}
          onClick={() => onToggleBestMoves(!showBestMoves)}
          className={`relative inline-flex h-5 w-9 shrink-0 items-center rounded-full transition-colors ${
            showBestMoves ? 'bg-green-500' : 'bg-gray-300'
          }`}
        >
          <span
            className={`inline-block h-4 w-4 transform rounded-full bg-white shadow transition-transform ${
              showBestMoves ? 'translate-x-4' : 'translate-x-0.5'
            }`}
          />
        </button>
        Show best moves
      </label>
      <button
        type="button"
        onClick={onFlip}
        className="flex items-center gap-1.5 px-3 py-1.5 text-sm bg-gray-100 hover:bg-gray-200 rounded-md transition-colors text-black"
        title="Flip board (your choice is remembered)"
      >
        <span aria-hidden>⇅</span>
        <span>Flip board</span>
        <span className="text-xs text-gray-500">
          ({orientation === 'white' ? 'White' : 'Black'} at bottom)
        </span>
      </button>
    </div>
  )
}
