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
  // Public API returns analysis directly as a dict
  analysis?: {
    fen?: string
    analysis?: {
      best_move?: string // UCI (e.g., "d2d4")
      evaluation?: {
        type: string
        value: number
      }
      [k: string]: any
    }
  } | null
}

export default function GameClient({ game }: { game: PublicGame }) {
  // Debug: Log the entire game object structure
  console.log('Full game object:', game)
  console.log('game.analysis:', game.analysis)
  
  // Get the analysis data directly from the public API response
  const analysisData = game.analysis
  
  // Prefer analyzed FEN if present, fallback to game FEN
  const rawFen = analysisData?.fen || game.fen || ''
  
  // Validate FEN and provide fallback
  let fenToUse = rawFen
  if (!rawFen || rawFen.trim() === '') {
    // If no FEN provided, use starting position
    fenToUse = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1'
    console.log('No FEN provided, using starting position')
  } else {
    // Basic FEN validation - should have 6 space-separated parts
    const fenParts = rawFen.trim().split(' ')
    if (fenParts.length !== 6) {
      console.warn('Invalid FEN detected, using starting position:', rawFen)
      fenToUse = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1'
    } else {
      console.log('Using FEN from game:', rawFen)
      fenToUse = rawFen
    }
  }
  
  // Extract best move (UCI) if present
  const bestMoveUci = analysisData?.analysis?.best_move || null
  
  console.log('Analysis data:', {
    hasAnalysis: !!analysisData,
    bestMoveUci,
    evaluation: analysisData?.analysis?.evaluation
  })
  
  // Determine if this is a PGN game or FEN position
  const isPgnGame = !!game.pgn
  const moves = extractMovesFromPGN(game.pgn)
  
  // For PGN games, start at the end; for FEN positions, start at 0 (no moves yet)
  const initialActiveIndex = isPgnGame ? moves.length : 0

  return (
    <AnalysisView
      fen={fenToUse}
      moves={moves}
      activeIndex={initialActiveIndex}
      mode={isPgnGame ? 'pgn' : 'fen'} // Explicitly set mode based on game type
      availableActions={{ 
        show: false, // Show is not implemented yet
        best: !!bestMoveUci, // Best move available if we have engine analysis
        hint: !!bestMoveUci  // Hint available if we have engine analysis
      }}
      bestMoveUci={bestMoveUci}
      onShow={() => console.log('Show sequence')}
      onBest={() => console.log('Best move')}
      onHint={() => console.log('Hint/Retry')}
    />
  )
}
