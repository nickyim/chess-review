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
  try {
    const ch = new Chess()
    ch.load(baseFen)
    for (let i = 0; i < Math.min(plies, sanMoves.length); i++) {
      const move = sanMoves[i]
      if (!move || typeof move !== 'string') {
        console.warn(`Invalid move at index ${i}:`, move)
        break
      }
      const mv = ch.move(move)
      if (!mv) {
        console.warn(`Failed to apply move "${move}" at position ${i}`)
        break
      }
    }
    return ch.fen()
  } catch (error) {
    console.error('Error in fenAfterPlies:', error, { baseFen, sanMoves, plies })
    return baseFen // Return original FEN if there's an error
  }
}

export default function AnalysisView({
  fen,
  moves: initialMoves,
  activeIndex: initialIdx,
  availableActions,
  bestMoveUci,
  mode: modeOverride,
}: AnalysisViewProps) {
  // Safety check for moves array
  const safeMoves = useMemo(() => 
    Array.isArray(initialMoves) ? initialMoves.filter(move => typeof move === 'string') : [], 
    [initialMoves]
  )
  
  const [baseFen, setBaseFen] = useState(fen)
  const [moves, setMoves] = useState<string[]>(safeMoves)
  const [activeIndex, setActiveIndex] = useState<number>(initialIdx || 0)
  const [hintIsRetry, setHintIsRetry] = useState(false)
  const [squareStyles, setSquareStyles] = useState<SquareStyles>({})
  const [orientation, setOrientation] = useState<'white' | 'black'>('white')
  const undoStack = useRef<{ moves: string[]; active: number }[]>([])

  // Use mode override if provided, otherwise determine based on initial moves
  const mode: 'pgn' | 'fen' = modeOverride || (safeMoves.length > 0 ? 'pgn' : 'fen')

  const toggleOrientation = () => {
    setOrientation(prev => prev === 'white' ? 'black' : 'white')
  }

  useEffect(() => {
    setBaseFen(fen)
    setMoves(safeMoves)
    setActiveIndex(initialIdx || 0)
    setHintIsRetry(false)
    setSquareStyles({})
    undoStack.current = []
  }, [fen, safeMoves, initialIdx])

  // Derived FEN for the current cursor
  const currentFen = useMemo(() => {
    return fenAfterPlies(baseFen, moves, activeIndex)
  }, [baseFen, moves, activeIndex])

  // BEST — apply engine move to currentFen, append SAN, advance cursor
  const handleBest = useCallback(() => {
    if (!bestMoveUci) return
    
    try {
      const ch = new Chess()
      ch.load(currentFen)
      const { from, to, promo } = uciToFromTo(bestMoveUci)
      const res = ch.move({ from, to, promotion: promo as 'q' | 'r' | 'b' | 'n' | undefined })
      if (!res) {
        console.warn('Failed to apply best move:', bestMoveUci)
        return
      }

      // Save current state for retry functionality
      undoStack.current.push({ moves: [...moves], active: activeIndex })
      
      // Create a temporary moves array with the best move appended
      const newMoves = [...moves.slice(0, activeIndex), res.san]
      setMoves(newMoves)
      setActiveIndex(activeIndex + 1) // Advance to show the best move position
      
      // Highlight the from and to squares in green
      setSquareStyles({
        [from]: { backgroundColor: 'rgba(34, 197, 94, 0.7)' }, // Nice green
        [to]: { backgroundColor: 'rgba(34, 197, 94, 0.7)' }
      })
      setHintIsRetry(true)
    } catch (error) {
      console.error('Error applying best move:', error, { bestMoveUci, currentFen })
    }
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
  const onPrev = () => {
    if (hintIsRetry) {
      // If we're in retry mode and user navigates, revert to original moves
      const last = undoStack.current.pop()
      if (last) {
        setMoves(last.moves)
        setActiveIndex(Math.max(0, last.active - 1))
      }
      setHintIsRetry(false)
    } else {
      setActiveIndex((i) => Math.max(0, i - 1))
    }
    setSquareStyles({})
  }
  
  const onNext = () => {
    if (hintIsRetry) {
      // If we're in retry mode and user navigates, revert to original moves
      const last = undoStack.current.pop()
      if (last) {
        setMoves(last.moves)
        setActiveIndex(Math.min(last.moves.length, last.active + 1))
      }
      setHintIsRetry(false)
    } else {
      setActiveIndex((i) => Math.min(moves.length, i + 1))
    }
    setSquareStyles({})
  }

  return (
    <div className="space-y-4">
      {/* Header with orientation toggle */}
      <div className="flex justify-between items-center">
        <div className="flex-1" /> {/* Spacer */}
        <button
          onClick={toggleOrientation}
          className="flex items-center gap-2 px-3 py-1.5 text-sm bg-gray-100 hover:bg-gray-200 rounded-md transition-colors text-black"
          title={`Switch to ${orientation === 'white' ? 'black' : 'white'} perspective`}
        >
          <span className="text-lg">{orientation === 'white' ? '♔' : '♚'}</span>
          <span>{orientation === 'white' ? 'White' : 'Black'}</span>
        </button>
      </div>
      <ChessBoard fen={currentFen} squareStyles={squareStyles} orientation={orientation} />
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
