'use client'

import AnalysisView from '@/components/chess/AnalysisView'
import { Chess } from 'chess.js'

function extractMovesFromPGN(pgn?: string) {
  if (!pgn) return []
  const game = new Chess()
  game.loadPgn(pgn)
  return game.history()
}

interface PublicGame {
  id: number
  fen?: string
  pgn?: string
  created_at?: string
  // Your backend returns: { fen: "...", analysis: { best_move: "d2d4", evaluation: {...} } }
  analysis?: {
    fen?: string
    analysis?: {
      best_move?: string // UCI (e.g., "d2d4")
      [k: string]: any
    }
  } | null
}

export default function GameClient({ game }: { game: PublicGame }) {
  // Prefer analyzed FEN if present
  const fenToUse = game.analysis?.fen || game.fen || ''
  // Extract best move (UCI) if present
  const bestMoveUci = game.analysis?.analysis?.best_move || null

  return (
    <AnalysisView
      fen={fenToUse}
      // For FEN screens, we start with no history; for PGN this pre-fills move list
      moves={extractMovesFromPGN(game.pgn)}
      activeIndex={0}
      availableActions={{ show: false, best: !!bestMoveUci, hint: !!bestMoveUci }}
      bestMoveUci={bestMoveUci}
      onShow={() => console.log('Show sequence')}
      onBest={() => {}}
      onHint={() => {}}
    />
  )
}
