'use client'

import { useState, useMemo, useEffect, useRef } from 'react'
import { Chess } from 'chess.js'
import ChessBoard from './ChessBoard'
import MoveCarousel from './MoveCarousel'
import ActionButtons, { ActionType } from './ActionButtons'
import MoveClassificationOverlay from './MoveClassificationOverlay'
import {
  BoardControls,
  BEST_MOVE_ARROW_COLOR,
  useBoardOrientation,
  useMoveKeyboardNav,
  useShowBestMoves,
} from './boardControls'

interface ComprehensiveAnalysisProps {
  analysisData: {
    type: string
    game_headers?: Record<string, string>
    player_elo?: number
    total_positions: number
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
      classification?: {
        label: string
        delta_ep: number
        color: string
        icon: string
        description: string
      }
    }>
    moves: string[]
    starting_fen?: string
    classification_stats?: Record<string, number>
  }
}

type SquareStyles = Record<string, React.CSSProperties>

export default function ComprehensiveAnalysis({ analysisData }: ComprehensiveAnalysisProps) {
  const [activeIndex, setActiveIndex] = useState(0) // Start at beginning
  const [squareStyles, setSquareStyles] = useState<SquareStyles>({})
  const [hintIsRetry, setHintIsRetry] = useState(false)
  const [showingBestMove, setShowingBestMove] = useState(false)
  const [bestMoveFen, setBestMoveFen] = useState<string>('')
  const { orientation, flip: toggleOrientation } = useBoardOrientation()
  const [showBestMoves, setShowBestMoves] = useShowBestMoves()
  const undoStack = useRef<Array<{ index: number; showingBest: boolean; fen: string }>>([])

  // Helper function to convert UCI to from/to
  const uciToFromTo = (uci: string) => {
    const from = uci.substring(0, 2)
    const to = uci.substring(2, 4)
    const promo = uci.length > 4 ? uci[4] : undefined
    return { from, to, promo }
  }

  // Get current position data
  const currentPosition = useMemo(() => {
    if (!analysisData.positions || activeIndex >= analysisData.positions.length) {
      return null
    }
    return analysisData.positions[activeIndex]
  }, [analysisData.positions, activeIndex])

  // Console log current position and classification when activeIndex changes
  useEffect(() => {
    if (currentPosition) {
      console.log(`=== Move ${activeIndex + 1} ===`)
      console.log(`Move: ${currentPosition.san_move || 'Starting position'}`)
      console.log(`FEN: ${currentPosition.fen}`)
      if (currentPosition.classification) {
        console.log(`Classification: ${currentPosition.classification.label}`)
        console.log(`Delta EP: ${currentPosition.classification.delta_ep.toFixed(3)}`)
        console.log(`Description: ${currentPosition.classification.description}`)
      } else {
        console.log('Classification: No classification (starting position or analysis failed)')
      }
      if (currentPosition.analysis?.evaluation) {
        const eval_info = currentPosition.analysis.evaluation
        if (eval_info.type === 'cp') {
          console.log(`Evaluation: ${(eval_info.value / 100).toFixed(2)}`)
        } else {
          console.log(`Evaluation: M${eval_info.value}`)
        }
      }
      if (analysisData.player_elo) {
        console.log(`Player Rating Used: ${analysisData.player_elo}`)
      }
      console.log('==================')
    }
  }, [currentPosition, activeIndex, analysisData.player_elo])

  // Get current FEN - use best move FEN if showing best move, otherwise use original position FEN
  const currentFen = showingBestMove ? bestMoveFen : (currentPosition?.fen || analysisData.starting_fen || '')
  
  // positions[i].fen is the board AFTER move i, and positions[i].analysis.best_move is
  // the engine's best move FROM that board (i.e. the best reply). The best alternative
  // to the move just played therefore lives on the previous position.
  const prevPosition = activeIndex > 0 ? analysisData.positions[activeIndex - 1] : null
  const playedUci = currentPosition?.uci_move || null

  // Best / Hint: best alternative to the move just played. At the starting position no
  // move has been played yet, so fall back to the best first move.
  const bestMoveUci = (prevPosition
    ? prevPosition.analysis?.best_move
    : currentPosition?.analysis?.best_move) || null
  const bestMoveBaseFen = prevPosition ? prevPosition.fen : currentPosition?.fen

  // Green arrow: only when toggled on and the played move wasn't the engine's choice.
  const bestMoveArrows = useMemo(() => {
    if (!showBestMoves || showingBestMove || !prevPosition || !playedUci || !bestMoveUci) return []
    if (bestMoveUci === playedUci) return []
    return [{
      startSquare: bestMoveUci.substring(0, 2),
      endSquare: bestMoveUci.substring(2, 4),
      color: BEST_MOVE_ARROW_COLOR,
    }]
  }, [showBestMoves, showingBestMove, prevPosition, playedUci, bestMoveUci])

  // Get move classification for current position
  const currentClassification = currentPosition?.classification

  // Update square styles to include classification highlighting
  useEffect(() => {
    if (!showingBestMove && currentClassification && currentPosition?.uci_move) {
      // Show classification highlighting for the move that was played
      const fromSquare = currentPosition.uci_move.substring(0, 2)
      const toSquare = currentPosition.uci_move.substring(2, 4)
      setSquareStyles({
        [fromSquare]: { backgroundColor: currentClassification.color },
        [toSquare]: { backgroundColor: currentClassification.color }
      })
    } else if (!showingBestMove && !hintIsRetry) {
      // Clear square styles when there's no classification to show or showing best move
      setSquareStyles({})
    }
  }, [activeIndex, currentClassification, showingBestMove, currentPosition, hintIsRetry])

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
    // Future: show best line/variation
    // Don't clear square styles here as classification highlighting should remain
  }

  const handleBest = () => {
    if (!bestMoveUci || !currentPosition || !bestMoveBaseFen) return
    
    try {
      // Save current state for retry functionality
      undoStack.current.push({ 
        index: activeIndex, 
        showingBest: showingBestMove, 
        fen: showingBestMove ? bestMoveFen : currentPosition.fen 
      })
      
      // Apply the best move to the position the played move was made from
      const chess = new Chess()
      chess.load(bestMoveBaseFen)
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
      setHintIsRetry(false)
      return
    }
    
    if (!bestMoveUci) return
    
    // Show hint by highlighting the from square in golden yellow
    // Preserve any existing classification highlighting
    const fromSquare = bestMoveUci.substring(0, 2)
    const existingStyles = { ...squareStyles }
    existingStyles[fromSquare] = { backgroundColor: 'rgba(255, 215, 0, 0.6)' }
    setSquareStyles(existingStyles)
  }

  // Navigation handlers
  const onPrev = () => {
    setActiveIndex(prev => Math.max(0, prev - 1))
    setHintIsRetry(false)
    setShowingBestMove(false)
    setBestMoveFen('')
    undoStack.current = []
  }

  const onNext = () => {
    setActiveIndex(prev => Math.min(analysisData.positions.length - 1, prev + 1))
    setHintIsRetry(false)
    setShowingBestMove(false)
    setBestMoveFen('')
    undoStack.current = []
  }

  const goTo = (index: number) => {
    setActiveIndex(Math.max(0, Math.min(analysisData.positions.length - 1, index)))
    setHintIsRetry(false)
    setShowingBestMove(false)
    setBestMoveFen('')
    undoStack.current = []
  }

  useMoveKeyboardNav({
    onPrev,
    onNext,
    onFirst: () => goTo(0),
    onLast: () => goTo(analysisData.positions.length - 1),
  })

  // Reset hint state when position changes
  useEffect(() => {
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
          {analysisData.player_elo && (
            <div className="text-xs text-gray-500">Analysis calibrated for rating: {analysisData.player_elo}</div>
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
        <div className="ml-4">
          <BoardControls
            orientation={orientation}
            onFlip={toggleOrientation}
            showBestMoves={showBestMoves}
            onToggleBestMoves={setShowBestMoves}
          />
        </div>
      </div>

      {/* Chess board with move classification overlay */}
      <div className="flex justify-center">
        <div className="relative inline-block">
          <ChessBoard fen={currentFen} squareStyles={squareStyles} orientation={orientation} arrows={bestMoveArrows} />
          
          {/* Move classification overlay on the destination square */}
          {currentClassification && currentPosition?.uci_move && (
            <MoveClassificationOverlay
              classification={currentClassification}
              toSquare={currentPosition.uci_move.substring(2, 4)} // Extract destination square
              boardOrientation={orientation}
            />
          )}
          
          {/* Classification info panel */}
          {currentClassification && (
            <div className="absolute top-2 right-2 bg-white/90 rounded-full px-2 py-1 shadow-md border">
              <div className="flex items-center gap-1">
                {currentClassification.icon && (
                  <span className="text-lg" title={currentClassification.description}>
                    {currentClassification.icon}
                  </span>
                )}
                <span className="text-sm font-medium text-gray-700 capitalize">
                  {currentClassification.label}
                </span>
              </div>
            </div>
          )}
        </div>
      </div>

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

      {/* Move classification statistics */}
      {analysisData.classification_stats && Object.keys(analysisData.classification_stats).length > 0 && (
        <div className="bg-gray-50 p-3 rounded-md">
          <h4 className="text-sm font-semibold text-gray-700 mb-2">Move Quality Summary</h4>
          <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-2 text-xs">
            {Object.entries(analysisData.classification_stats).map(([label, count]) => {
              // Map labels to colors for display
              const labelColors: Record<string, string> = {
                'brilliant': 'text-blue-600',
                'great': 'text-green-700',
                'excellent': 'text-green-600',
                'best': 'text-green-500',
                'good': 'text-green-400',
                'book': 'text-gray-600',
                'start': 'text-gray-400',
                'inaccuracy': 'text-yellow-600',
                'miss': 'text-orange-500',
                'mistake': 'text-orange-600',
                'blunder': 'text-red-600',
                'unknown': 'text-gray-500'
              }
              
              return (
                <div key={label} className="flex justify-between items-center">
                  <span className={`capitalize font-medium ${labelColors[label] || 'text-gray-600'}`}>
                    {label}:
                  </span>
                  <span className="font-semibold">{count}</span>
                </div>
              )
            })}
          </div>
        </div>
      )}
    </div>
  )
}
