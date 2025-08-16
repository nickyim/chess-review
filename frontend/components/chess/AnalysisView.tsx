'use client'

import { useEffect, useMemo, useRef, useState, useCallback } from 'react'
import { Chess } from 'chess.js'
import ChessBoard from './ChessBoard'
import MoveCarousel from './MoveCarousel'
import ActionButtons, { ActionType } from './ActionButtons'

type SquareStyles = Record<string, React.CSSProperties>

interface AnalysisViewProps {
  fen: string
  moves: string[]               // SAN list (for PGN) or appended best moves (for FEN)
  activeIndex: number           // which ply to show
  availableActions: {
    show: boolean
    best: boolean
    hint: boolean
  }
  // Optional best move for current position (UCI like "d2d4")
  bestMoveUci?: string | null
  // Optional mode override - if not provided, will be determined automatically
  mode?: 'pgn' | 'fen'
}

function uciToFromTo(uci: string) {
  const from = uci.substring(0, 2)
  const to = uci.substring(2, 4)
  const promo = uci.length > 4 ? uci[4] : undefined
  return { from, to, promo }
}

/** Compute FEN after applying `plies` SAN moves to `baseFen` */
function fenAfterPlies(baseFen: string, sanMoves: string[], plies: number): string {
  const ch = new Chess()
  ch.load(baseFen)
  for (let i = 0; i < Math.min(plies, sanMoves.length); i++) {
    const mv = ch.move(sanMoves[i])
    if (!mv) break
  }
  return ch.fen()
}

export default function AnalysisView({
  fen,
  moves: initialMoves,
  activeIndex: initialIdx,
  availableActions,
  bestMoveUci,
  mode: modeOverride,
}: AnalysisViewProps) {
  const [baseFen, setBaseFen] = useState(fen)
  const [moves, setMoves] = useState<string[]>(initialMoves || [])
  const [activeIndex, setActiveIndex] = useState<number>(initialIdx || 0)
  const [hintIsRetry, setHintIsRetry] = useState(false)
  const [squareStyles, setSquareStyles] = useState<SquareStyles>({})
  const undoStack = useRef<{ moves: string[]; active: number }[]>([])

  // Use mode override if provided, otherwise determine based on initial moves
  const mode: 'pgn' | 'fen' = modeOverride || (initialMoves.length > 0 ? 'pgn' : 'fen')

  useEffect(() => {
    setBaseFen(fen)
    setMoves(initialMoves || [])
    setActiveIndex(initialIdx || 0)
    setHintIsRetry(false)
    setSquareStyles({})
    undoStack.current = []
  }, [fen, initialMoves, initialIdx])

  // Derived FEN for the current cursor
  const currentFen = useMemo(() => {
    return fenAfterPlies(baseFen, moves, activeIndex)
  }, [baseFen, moves, activeIndex])

  // BEST — apply engine move to currentFen, append SAN, advance cursor
  const handleBest = useCallback(() => {
    if (!bestMoveUci) return
    const ch = new Chess()
    ch.load(currentFen)
    const { from, to, promo } = uciToFromTo(bestMoveUci)
    const res = ch.move({ from, to, promotion: promo as 'q' | 'r' | 'b' | 'n' | undefined })
    if (!res) return

    undoStack.current.push({ moves: [...moves], active: activeIndex })
    setMoves((prev) => [...prev, res.san])
    setActiveIndex((prev) => prev + 1)
    setSquareStyles({})
    setHintIsRetry(true)
  }, [bestMoveUci, currentFen, moves, activeIndex])

  // HINT — highlight only the from-square; Retry — revert to previous state
  const handleHint = useCallback(() => {
    if (hintIsRetry) {
      const last = undoStack.current.pop()
      if (last) {
        setMoves(last.moves)
        setActiveIndex(last.active)
      }
      setSquareStyles({})
      setHintIsRetry(false)
      return
    }
    if (!bestMoveUci) return
    const { from } = uciToFromTo(bestMoveUci)
    setSquareStyles({ [from]: { backgroundColor: 'rgba(255, 215, 0, 0.6)' } })
  }, [hintIsRetry, bestMoveUci])

  const handleShow = () => {
    setSquareStyles({})
    // (Future) show best line / PV sequence here.
  }

  const handleAction = useCallback((action: ActionType) => {
    switch (action) {
      case 'show':
        handleShow()
        break
      case 'best':
        handleBest()
        break
      case 'hint':
        handleHint()
        break
      default:
        console.warn('Unknown action:', action)
    }
  }, [handleBest, handleHint])

  // Arrow navigation — updates activeIndex, which in turn recomputes currentFen
  const onPrev = () => setActiveIndex((i) => Math.max(0, i - 1))
  const onNext = () => setActiveIndex((i) => Math.min(moves.length, i + 1))

  return (
    <div className="space-y-4">
      <ChessBoard fen={currentFen} squareStyles={squareStyles} />
      <MoveCarousel
        moves={moves}
        activeIndex={activeIndex}
        mode={mode}
        onPrev={onPrev}
        onNext={onNext}
      />
      <ActionButtons
        onAction={handleAction}
        available={{
          show: availableActions.show,
          best: availableActions.best && !hintIsRetry,
          hint: availableActions.hint,
        }}
        hintIsRetry={hintIsRetry}
      />
    </div>
  )
}
