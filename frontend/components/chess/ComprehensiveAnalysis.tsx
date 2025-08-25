'use client'

import { useState, useMemo, useEffect, useRef } from 'react'
import { Chess } from 'chess.js'
import ChessBoard from './ChessBoard'
import MoveCarousel from './MoveCarousel'
import ActionButtons, { ActionType } from './ActionButtons'

interface ComprehensiveAnalysisProps {
  analysisData: {
    type: 'pgn_comprehensive'
    game_headers?: Record<string, string>
    total_positions?: number
    positions: Array<{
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
    moves: string[]
    starting_fen?: string
  }
}

type SquareStyles = Record<string, React.CSSProperties>

export default function ComprehensiveAnalysis({ analysisData }: ComprehensiveAnalysisProps) {
  const [activeIndex, setActiveIndex] = useState(0) // Start at beginning
  const [squareStyles, setSquareStyles] = useState<SquareStyles>({})
  const [hintIsRetry, setHintIsRetry] = useState(false)
  const [showingBestMove, setShowingBestMove] = useState(false)
  const [bestMoveFen, setBestMoveFen] = useState<string>('')
  const [orientation, setOrientation] = useState<'white' | 'black'>('white')
  const undoStack = useRef<Array<{ index: number; showingBest: boolean; fen: string }>>([])

  // Helper function to convert UCI to from/to
  const uciToFromTo = (uci: string) => {
    const from = uci.substring(0, 2)
    const to = uci.substring(2, 4)
    const promo = uci.length > 4 ? uci[4] : undefined
    return { from, to, promo }
  }

  const toggleOrientation = () => {
    setOrientation(prev => prev === 'white' ? 'black' : 'white')
  }

  // Get current position data
  const currentPosition = useMemo(() => {
    if (!analysisData.positions || activeIndex >= analysisData.positions.length) {
      return null
    }
    return analysisData.positions[activeIndex]
  }, [analysisData.positions, activeIndex])

  // Get current FEN - use best move FEN if showing best move, otherwise use original position FEN
  const currentFen = showingBestMove ? bestMoveFen : (currentPosition?.fen || analysisData.starting_fen || '')
  
  // Get current best move
  const bestMoveUci = currentPosition?.analysis?.best_move || null

  // Handle action buttons
  const handleAction = (action: ActionType) => {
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
  }

  const handleShow = () => {
    setSquareStyles({})
    // Future: show best line/variation
  }

  const handleBest = () => {
    if (!bestMoveUci || !currentPosition) return
    
    try {
      // Save current state for retry functionality
      undoStack.current.push({ 
        index: activeIndex, 
        showingBest: showingBestMove, 
        fen: showingBestMove ? bestMoveFen : currentPosition.fen 
      })
      
      // Apply the best move to the current position
      const chess = new Chess()
      chess.load(currentPosition.fen)
      const { from, to, promo } = uciToFromTo(bestMoveUci)
      const moveResult = chess.move({ from, to, promotion: promo as 'q' | 'r' | 'b' | 'n' | undefined })
      
      if (!moveResult) {
        console.warn('Failed to apply best move:', bestMoveUci)
        return
      }
      
      // Set the new FEN and highlight squares
      setBestMoveFen(chess.fen())
      setShowingBestMove(true)
      setSquareStyles({
        [from]: { backgroundColor: 'rgba(34, 197, 94, 0.7)' }, // Nice green
        [to]: { backgroundColor: 'rgba(34, 197, 94, 0.7)' }
      })
      setHintIsRetry(true)
    } catch (error) {
      console.error('Error applying best move:', error, { bestMoveUci, currentFen })
    }
  }

  const handleHint = () => {
    if (hintIsRetry) {
      // Retry: revert to previous state
      const last = undoStack.current.pop()
      if (last) {
        setActiveIndex(last.index)
        setShowingBestMove(last.showingBest)
        setBestMoveFen(last.fen)
      }
      setSquareStyles({})
      setHintIsRetry(false)
      return
    }
    
    if (!bestMoveUci) return
    
    // Show hint by highlighting the from square in golden yellow
    const fromSquare = bestMoveUci.substring(0, 2)
    setSquareStyles({
      [fromSquare]: { backgroundColor: 'rgba(255, 215, 0, 0.6)' }
    })
  }

  // Navigation handlers
  const onPrev = () => {
    setActiveIndex(prev => Math.max(0, prev - 1))
    setSquareStyles({})
    setHintIsRetry(false)
    setShowingBestMove(false)
    setBestMoveFen('')
    undoStack.current = []
  }

  const onNext = () => {
    setActiveIndex(prev => Math.min(analysisData.positions.length - 1, prev + 1))
    setSquareStyles({})
    setHintIsRetry(false)
    setShowingBestMove(false)
    setBestMoveFen('')
    undoStack.current = []
  }

  // Reset hint state when position changes
  useEffect(() => {
    setSquareStyles({})
    setHintIsRetry(false)
    setShowingBestMove(false)
    setBestMoveFen('')
    undoStack.current = []
  }, [activeIndex])

  if (!analysisData.positions || analysisData.positions.length === 0) {
    return <div className="text-center p-4">No analysis data available</div>
  }

  const evaluation = currentPosition?.analysis?.evaluation
  const evalText = evaluation ? 
    evaluation.type === 'cp' ? 
      `${(evaluation.value / 100).toFixed(1)}` : 
      `M${evaluation.value}` 
    : ''

  return (
    <div className="space-y-4">
      {/* Game info */}
      {analysisData.game_headers && (
        <div className="bg-gray-100 p-3 rounded">
          <div className="text-sm text-gray-600">
            {analysisData.game_headers.White} vs {analysisData.game_headers.Black}
          </div>
          {analysisData.game_headers.Event && (
            <div className="text-xs text-gray-500">{analysisData.game_headers.Event}</div>
          )}
        </div>
      )}

      {/* Position info with orientation toggle */}
      <div className="flex justify-between items-center">
        <div className="text-sm text-gray-600 flex-1 text-center">
          Move {activeIndex + 1} of {analysisData.positions.length}
          {currentPosition?.san_move && (
            <span className="ml-2 font-semibold">{currentPosition.san_move}</span>
          )}
          {evalText && (
            <span className="ml-2 text-blue-600">({evalText})</span>
          )}
        </div>
        <button
          onClick={toggleOrientation}
          className="flex items-center gap-2 px-3 py-1.5 text-sm bg-gray-100 hover:bg-gray-200 rounded-md transition-colors ml-4"
          title={`Switch to ${orientation === 'white' ? 'black' : 'white'} perspective`}
        >
          <span className="text-lg">{orientation === 'white' ? '♔' : '♚'}</span>
          <span>{orientation === 'white' ? 'White' : 'Black'}</span>
        </button>
      </div>

      {/* Chess board */}
      <ChessBoard fen={currentFen} squareStyles={squareStyles} orientation={orientation} />

      {/* Move carousel */}
      <MoveCarousel
        moves={analysisData.moves}
        activeIndex={activeIndex}
        mode="pgn"
        onPrev={onPrev}
        onNext={onNext}
      />

      {/* Action buttons */}
      <ActionButtons
        onAction={handleAction}
        available={{
          show: false, // Not implemented yet
          best: !!bestMoveUci && !hintIsRetry,
          hint: !!bestMoveUci
        }}
        hintIsRetry={hintIsRetry}
      />

      {/* Analysis error display */}
      {currentPosition?.analysis?.error && (
        <div className="text-red-600 text-sm text-center">
          Analysis error: {currentPosition.analysis.error}
        </div>
      )}
    </div>
  )
}
