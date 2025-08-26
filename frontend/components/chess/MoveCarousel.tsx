'use client'

import { useEffect, useMemo, useRef } from 'react'

type Item =
  | { type: 'num'; text: string }
  | { type: 'move'; text: string; side: 'w' | 'b' }

function buildPgnItems(moves: string[]): Item[] {
  const items: Item[] = []
  let moveNo = 1
  for (let i = 0; i < moves.length; i += 2) {
    items.push({ type: 'num', text: `${moveNo}.` })
    if (moves[i]) items.push({ type: 'move', text: moves[i], side: 'w' })
    if (moves[i + 1]) items.push({ type: 'move', text: moves[i + 1], side: 'b' })
    moveNo++
  }
  return items
}

function buildFenItems(moves: string[]): Item[] {
  return moves.map((m) => ({ type: 'move', text: m, side: 'w' as const }))
}

export default function MoveCarousel({
  moves,
  activeIndex,
  mode = 'fen',
  onPrev,
  onNext,
}: {
  moves: string[]
  activeIndex: number
  mode?: 'pgn' | 'fen'
  onPrev?: () => void
  onNext?: () => void
}) {
  const containerRef = useRef<HTMLDivElement | null>(null)
  const itemRefs = useRef<(HTMLDivElement | null)[]>([])

  const items = useMemo(() => {
    return mode === 'pgn' ? buildPgnItems(moves) : buildFenItems(moves)
  }, [moves, mode])

  const activeItemIndex = useMemo(() => {
    if (mode === 'fen') {
      return Math.max(0, Math.min(moves.length - 1, activeIndex))
    } else {
      // For PGN mode: activeIndex 0 = starting position (no move highlighted)
      // activeIndex 1 = after first move, activeIndex 2 = after second move, etc.
      if (activeIndex === 0) {
        return -1 // No move should be highlighted at starting position
      }
      
      const k = Math.max(0, Math.min(moves.length, activeIndex)) - 1 // Adjust for 0-based move indexing
      const full = Math.floor(k / 2)
      const offset = k % 2 === 0 ? 1 : 2
      return full * 3 + offset
    }
  }, [activeIndex, moves.length, mode])

  itemRefs.current = new Array(items.length)

  useEffect(() => {
    const container = containerRef.current
    const node = activeItemIndex >= 0 ? itemRefs.current[activeItemIndex] : null
    
    if (!container || !node) return
    
    const targetPosition = node.offsetLeft - (container.clientWidth - node.clientWidth) / 2
    const maxScroll = container.scrollWidth - container.clientWidth
    
    // Clamp the scroll position to valid range
    const dx = Math.max(0, Math.min(maxScroll, targetPosition))
    
    container.scrollTo({ left: dx, behavior: 'smooth' })
  }, [activeItemIndex, items.length])

  return (
    <div className="relative w-full">
      <div className="pointer-events-none absolute left-0 top-0 h-full w-12 bg-gradient-to-r from-white to-transparent z-10" />
      <div className="pointer-events-none absolute right-0 top-0 h-full w-12 bg-gradient-to-l from-white to-transparent z-10" />

      <button
        type="button"
        onClick={onPrev}
        className="absolute left-2 top-1/2 -translate-y-1/2 z-20 rounded-full bg-gray-200 hover:bg-gray-300 px-2 py-1 shadow"
        aria-label="Previous"
      >
        ‹
      </button>

      <button
        type="button"
        onClick={onNext}
        className="absolute right-2 top-1/2 -translate-y-1/2 z-20 rounded-full bg-gray-200 hover:bg-gray-300 px-2 py-1 shadow"
        aria-label="Next"
      >
        ›
      </button>

      <div
        ref={containerRef}
        className={`flex overflow-x-auto gap-2 p-2 bg-gray-100 rounded scroll-smooth ${items.length <= 2 ? 'justify-center' : ''}`}
        style={{ paddingLeft: '3.5rem', paddingRight: '3.5rem', scrollSnapType: 'x mandatory' }}
      >
        {items.length > 2 && <div aria-hidden className="shrink-0" style={{ width: '40%' }} />}
        {items.map((it, i) => {
          const isActive = i === activeItemIndex && activeItemIndex >= 0 // Only highlight if activeItemIndex is valid
          const base =
            it.type === 'num'
              ? 'text-gray-500 border border-gray-300 bg-white'
              : isActive
              ? 'bg-blue-500 text-white'
              : 'bg-white text-black border'
          return (
            <div
              key={`${it.type}-${i}-${it.text}`}
              ref={(el) => {
                itemRefs.current[i] = el // <-- do NOT return anything here
              }}
              className={`px-3 py-1 rounded ${base}`}
              style={{ scrollSnapAlign: 'center', whiteSpace: 'nowrap', minWidth: it.type === 'num' ? 44 : 'auto', textAlign: 'center' }}
            >
              {it.text}
            </div>
          )
        })}
        {items.length > 2 && <div aria-hidden className="shrink-0" style={{ width: '40%' }} />}
      </div>
    </div>
  )
}
