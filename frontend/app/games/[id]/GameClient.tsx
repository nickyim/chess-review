'use client'

import AnalysisView from '@/components/chess/AnalysisView'
import ComprehensiveAnalysis from '@/components/chess/ComprehensiveAnalysis'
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
    // Simple analysis (FEN or final position)
    fen?: string
    analysis?: {
      best_move?: string // UCI (e.g., "d2d4")
      evaluation?: {
        type: string
        value: number
      }
      [k: string]: any
    }
    // Comprehensive PGN analysis
    type?: 'pgn_comprehensive'
    game_headers?: Record<string, string>
    total_positions?: number
    positions?: Array<{
      ply: number
      move_number: number
      side_to_move: string
      fen: string
      san_move?: string
      uci_move?: string
      analysis: {
        best_move?: string
        evaluation?: {
          type: string
          value: number
        }
        error?: string
      }
    }>
    moves?: string[]
    starting_fen?: string
  } | null
}

export default function GameClient({ game }: { game: PublicGame }) {
  // Debug: Log the entire game object structure
  console.log('Full game object:', game)
  console.log('game.analysis:', game.analysis)
  console.log('Analysis type check:', {
    type: game.analysis?.type,
    hasPositions: !!game.analysis?.positions,
    hasMoves: !!game.analysis?.moves,
    isArray: Array.isArray(game.analysis?.positions),
    positionsLength: game.analysis?.positions?.length,
    rawAnalysis: game.analysis
  })
  
  // Check if this is comprehensive analysis with more detailed logging
  const hasType = game.analysis?.type === 'pgn_comprehensive'
  const hasPositions = game.analysis?.positions && Array.isArray(game.analysis.positions) && game.analysis.positions.length > 0
  const hasMoves = game.analysis?.moves && Array.isArray(game.analysis.moves)
  
  console.log('Comprehensive analysis checks:', { hasType, hasPositions, hasMoves })
  
  const isComprehensiveAnalysis = hasType && hasPositions && hasMoves
  
  console.log('isComprehensiveAnalysis:', isComprehensiveAnalysis)
  
  if (isComprehensiveAnalysis) {
    console.log('Rendering ComprehensiveAnalysis component with data:', {
      total_positions: game.analysis?.total_positions,
      moves_length: game.analysis?.moves?.length,
      positions_length: game.analysis?.positions?.length
    })
    // Render comprehensive analysis component
    return (
      <ComprehensiveAnalysis 
        analysisData={{
          type: 'pgn_comprehensive',
          game_headers: game.analysis?.game_headers || {},
          total_positions: game.analysis?.total_positions || 0,
          positions: game.analysis?.positions || [],
          moves: game.analysis?.moves || [],
          starting_fen: game.analysis?.starting_fen
        }}
      />
    )
  }
  
  console.log('Rendering standard AnalysisView component - this should NOT happen for PGN comprehensive analysis')
  
  // Original simple analysis logic (FEN or single position)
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
      playerElo={(analysisData as any)?.player_elo || 1500}
    />
  )
}
