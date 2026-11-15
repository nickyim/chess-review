'use client'

import { useEffect, useMemo, useRef, useState, useCallback } from 'react'
import { Chess } from 'chess.js'
import ChessBoard from './ChessBoard'
import MoveCarousel from './MoveCarousel'
import ActionButtons, { ActionType } from './ActionButtons'
import MoveClassificationOverlay from './MoveClassificationOverlay'
import { gamesApi } from '../../lib/api'
import {
  BoardControls,
  BEST_MOVE_ARROW_COLOR,
  useBoardOrientation,
  useMoveKeyboardNav,
  useShowBestMoves,
} from './boardControls'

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
  // Player rating for move classification
  playerElo?: number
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
  playerElo = 1500,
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
  const { orientation, flip: toggleOrientation } = useBoardOrientation()
  const [showBestMoves, setShowBestMoves] = useShowBestMoves()
  const undoStack = useRef<{ 
    moves: string[]; 
    active: number; 
    fen?: string;
    singleMoveMode?: boolean;
    playerMove?: { from: string; to: string; uci: string; san: string };
    showingBest?: boolean;
    bestFen?: string;
  }[]>([])
  
  // Single move analysis stack
  const [singleMoveStack, setSingleMoveStack] = useState<Array<{
    fen: string
    move: { from: string; to: string; uci: string; san: string }
    classification?: any
    bestMoveUci?: string
    bestMoveFen?: string
    showingBest?: boolean
  }>>([])
  
  // Current single move analysis state
  const [currentMoveAnalysis, setCurrentMoveAnalysis] = useState<{
    classification?: any
    isAnalyzing: boolean
    error?: string
    toSquare?: string
    fromSquare?: string
    moveInfo?: { from: string; to: string; uci: string; san: string }
  } | null>(null)
  
  // For PGN mode: track if we're exploring a move (temporarily showing a different position)
  const [explorationFen, setExplorationFen] = useState<string | null>(null)

  // Use mode override if provided, otherwise determine based on initial moves
  const mode: 'pgn' | 'fen' = modeOverride || (safeMoves.length > 0 ? 'pgn' : 'fen')

  // Derived FEN for the current cursor
  const currentFen = useMemo(() => {
    // If we have single moves in the stack, use the latest position
    if (singleMoveStack.length > 0) {
      const latestMove = singleMoveStack[singleMoveStack.length - 1]
      if (latestMove.showingBest && latestMove.bestMoveFen) {
        return latestMove.bestMoveFen
      }
      return latestMove.fen
    }
    // In PGN mode, if we're exploring a move, show the exploration FEN
    if (mode === 'pgn' && explorationFen) {
      return explorationFen
    }
    return fenAfterPlies(baseFen, moves, activeIndex)
  }, [baseFen, moves, activeIndex, mode, explorationFen, singleMoveStack])

  // Handle player moves during analysis
  const handlePlayerMove = useCallback(async (newFen: string, moveInfo?: { from: string; to: string; uci: string; san: string }) => {
    if (!moveInfo) return

    console.log('Player move detected:', { moveInfo, mode, currentFen })

    // Clear any previous analysis immediately to prevent icon persistence
    setCurrentMoveAnalysis(null)
    setSquareStyles({}) // Clear any previous square highlighting
    
    // Set analyzing state for the new move
    setCurrentMoveAnalysis({
      isAnalyzing: true,
      toSquare: moveInfo.to,
      fromSquare: moveInfo.from,
      moveInfo: moveInfo
    })

    try {
      // Analyze the move
      const analysisResult = await gamesApi.analyzeSingleMove({
        fen: currentFen,
        move: moveInfo.uci,
        player_elo: playerElo
      })

      // Add the move to the single move stack
      setSingleMoveStack(prev => [...prev, {
        fen: newFen,
        move: moveInfo,
        classification: analysisResult.classification,
        bestMoveUci: analysisResult.analysis.best_move,
        showingBest: false
      }])

      // Update with analysis result
      setCurrentMoveAnalysis({
        classification: analysisResult.classification,
        isAnalyzing: false,
        toSquare: moveInfo.to,
        fromSquare: moveInfo.from,
        moveInfo: moveInfo
      })

      // Highlight the move squares with classification color
      if (analysisResult.classification) {
        setSquareStyles({
          [moveInfo.from]: { backgroundColor: analysisResult.classification.color },
          [moveInfo.to]: { backgroundColor: analysisResult.classification.color }
        })
      } else {
        // Fallback to blue if no classification
        setSquareStyles({
          [moveInfo.from]: { backgroundColor: 'rgba(59, 130, 246, 0.5)' },
          [moveInfo.to]: { backgroundColor: 'rgba(59, 130, 246, 0.5)' }
        })
      }

    } catch (error) {
      console.error('Move analysis failed:', error)
      setCurrentMoveAnalysis({
        isAnalyzing: false,
        error: error instanceof Error ? error.message : 'Analysis failed',
        toSquare: moveInfo.to,
        fromSquare: moveInfo.from,
        moveInfo: moveInfo
      })
    }
  }, [currentFen, mode, playerElo])

  useEffect(() => {
    setBaseFen(fen)
    setMoves(safeMoves)
    setActiveIndex(initialIdx || 0)
    setHintIsRetry(false)
    setSquareStyles({})
    setCurrentMoveAnalysis(null)
    setExplorationFen(null)
    setSingleMoveStack([])
    undoStack.current = []
  }, [fen, safeMoves, initialIdx])

  // BEST — apply engine move to currentFen, append SAN, advance cursor
  const handleBest = useCallback(() => {
    const latestSingleMove = singleMoveStack.length > 0 ? singleMoveStack[singleMoveStack.length - 1] : null
    // In single-move mode the API returned the best move from the position the player
    // moved from (fen_before); the `bestMoveUci` prop is for the original position only.
    const effectiveBestUci = latestSingleMove?.bestMoveUci || bestMoveUci
    if (!effectiveBestUci) return
    
    try {
      if (latestSingleMove) {
        // Single move mode: show best move position        
        // Get the position before the player's move
        const positionBeforePlayerMove = singleMoveStack.length > 1 
          ? singleMoveStack[singleMoveStack.length - 2].fen 
          : fenAfterPlies(baseFen, moves, activeIndex)
        
        const chBefore = new Chess()
        chBefore.load(positionBeforePlayerMove)
        const { from, to, promo } = uciToFromTo(effectiveBestUci)
        const bestRes = chBefore.move({ from, to, promotion: promo as 'q' | 'r' | 'b' | 'n' | undefined })
        
        if (!bestRes) {
          console.warn('Failed to apply best move from original position:', effectiveBestUci)
          return
        }
        
        // Update the latest move in the stack to show best move
        setSingleMoveStack(prev => {
          const newStack = [...prev]
          newStack[newStack.length - 1] = {
            ...newStack[newStack.length - 1],
            bestMoveFen: chBefore.fen(),
            showingBest: true
          }
          return newStack
        })
        
        setHintIsRetry(true)
        
        // Clear the single move analysis (remove the icon)
        setCurrentMoveAnalysis(null)
        
        // Highlight the from and to squares in green
        setSquareStyles({
          [from]: { backgroundColor: 'rgba(34, 197, 94, 0.7)' }, // Nice green
          [to]: { backgroundColor: 'rgba(34, 197, 94, 0.7)' }
        })
      } else {
        // Regular mode behavior
        const ch = new Chess()
        ch.load(currentFen)
        const { from, to, promo } = uciToFromTo(effectiveBestUci)
        const res = ch.move({ from, to, promotion: promo as 'q' | 'r' | 'b' | 'n' | undefined })
        if (!res) {
          console.warn('Failed to apply best move:', effectiveBestUci)
          return
        }

        undoStack.current.push({ moves: [...moves], active: activeIndex })
        
        const newMoves = [...moves.slice(0, activeIndex), res.san]
        setMoves(newMoves)
        setActiveIndex(activeIndex + 1)
        setHintIsRetry(true)
        
        // Highlight the from and to squares in green
        setSquareStyles({
          [from]: { backgroundColor: 'rgba(34, 197, 94, 0.7)' }, // Nice green
          [to]: { backgroundColor: 'rgba(34, 197, 94, 0.7)' }
        })
      }
    } catch (error) {
      console.error('Error applying best move:', error, { effectiveBestUci, currentFen })
    }
  }, [bestMoveUci, currentFen, moves, activeIndex, singleMoveStack, baseFen])

  // HINT — highlight only the from-square; Retry — revert to previous state
  const handleHint = useCallback(() => {
    // Check if we should do a retry based on the current state
    const shouldRetry = hintIsRetry || (singleMoveStack.length > 0 && currentMoveAnalysis?.classification)
    
    if (shouldRetry) {
      if (singleMoveStack.length > 0) {
        // Single move mode retry: pop the latest move from the stack
        setSingleMoveStack(prev => {
          const newStack = [...prev]
          newStack.pop()
          return newStack
        })
        
        // Clear single move analysis state
        setCurrentMoveAnalysis(null)
      } else {
        // Regular retry (undo best move)
        const last = undoStack.current.pop()
        if (last) {
          setMoves(last.moves)
          setActiveIndex(last.active)
        }
      }
      setSquareStyles({})
      setHintIsRetry(false)
      return
    }
    
    // Regular hint: highlight the from square
    if (!bestMoveUci) return
    const { from } = uciToFromTo(bestMoveUci)
    setSquareStyles({ [from]: { backgroundColor: 'rgba(255, 215, 0, 0.6)' } })
  }, [hintIsRetry, bestMoveUci, singleMoveStack, currentMoveAnalysis])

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
    setCurrentMoveAnalysis(null) // Clear move analysis when navigating
    setExplorationFen(null) // Clear exploration state when navigating
    setSingleMoveStack([]) // Clear single move stack when navigating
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
    setCurrentMoveAnalysis(null) // Clear move analysis when navigating
    setExplorationFen(null) // Clear exploration state when navigating
    setSingleMoveStack([]) // Clear single move stack when navigating
  }

  // Home / End: jump to the start or end of the game (same cleanup as stepping)
  const goToEdge = (edge: 'first' | 'last') => {
    let currentMoves = moves
    if (hintIsRetry) {
      const last = undoStack.current.pop()
      if (last) currentMoves = last.moves
      setMoves(currentMoves)
      setHintIsRetry(false)
    }
    setActiveIndex(edge === 'first' ? 0 : currentMoves.length)
    setSquareStyles({})
    setCurrentMoveAnalysis(null)
    setExplorationFen(null)
    setSingleMoveStack([])
  }

  useMoveKeyboardNav({
    onPrev,
    onNext,
    onFirst: () => goToEdge('first'),
    onLast: () => goToEdge('last'),
  })

  // Green arrow for a move the user played on the board: the API's best move from the
  // position before that move, shown only if it differs from what was played.
  const latestSingle = singleMoveStack.length > 0 ? singleMoveStack[singleMoveStack.length - 1] : null
  const bestMoveArrows =
    showBestMoves && latestSingle && !latestSingle.showingBest && latestSingle.bestMoveUci &&
    latestSingle.bestMoveUci !== latestSingle.move.uci
      ? [{
          startSquare: latestSingle.bestMoveUci.substring(0, 2),
          endSquare: latestSingle.bestMoveUci.substring(2, 4),
          color: BEST_MOVE_ARROW_COLOR,
        }]
      : []

  return (
    <div className="space-y-4">
      {/* Header with board controls */}
      <div className="flex justify-end items-center">
        <BoardControls
          orientation={orientation}
          onFlip={toggleOrientation}
          showBestMoves={showBestMoves}
          onToggleBestMoves={setShowBestMoves}
        />
      </div>
      {/* Chess board with move classification overlay */}
      <div className="flex justify-center">
        <div className="relative inline-block">
          <ChessBoard 
            fen={currentFen} 
            squareStyles={squareStyles} 
            orientation={orientation}
            onMove={handlePlayerMove}
            arrows={bestMoveArrows}
          />
          
          {/* Move classification overlay on the destination square */}
          {!currentMoveAnalysis?.isAnalyzing && (
            (currentMoveAnalysis?.classification && currentMoveAnalysis.toSquare) || 
            (singleMoveStack.length > 0 && !singleMoveStack[singleMoveStack.length - 1].showingBest && singleMoveStack[singleMoveStack.length - 1].classification)
          ) ? (
            <MoveClassificationOverlay
              classification={currentMoveAnalysis?.classification || singleMoveStack[singleMoveStack.length - 1].classification}
              toSquare={currentMoveAnalysis?.toSquare || singleMoveStack[singleMoveStack.length - 1].move.to}
              boardOrientation={orientation}
            />
          ) : null}
          
          {/* Analysis status panel */}
          {currentMoveAnalysis && (
            <div className="absolute top-2 right-2 bg-white/90 rounded-full px-2 py-1 shadow-md border">
              {currentMoveAnalysis.isAnalyzing ? (
                <div className="flex items-center gap-2">
                  <div className="animate-spin w-4 h-4 border-2 border-blue-500 border-t-transparent rounded-full"></div>
                  <span className="text-sm text-blue-700">Analyzing...</span>
                </div>
              ) : currentMoveAnalysis.error ? (
                <div className="flex items-center gap-1">
                  <span className="text-red-500">⚠️</span>
                  <span className="text-sm text-red-700">Analysis failed</span>
                </div>
              ) : currentMoveAnalysis.classification ? (
                <div className="flex items-center gap-1">
                  {currentMoveAnalysis.classification.icon && (
                    <span className="text-lg" title={currentMoveAnalysis.classification.description}>
                      {currentMoveAnalysis.classification.icon}
                    </span>
                  )}
                  <span className="text-sm font-medium text-gray-700 capitalize">
                    {currentMoveAnalysis.classification.label}
                    {mode === 'pgn' && <span className="text-xs text-gray-500 ml-1">(exploration)</span>}
                  </span>
                </div>
              ) : null}
            </div>
          )}
        </div>
      </div>
      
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
          best: (availableActions.best && !hintIsRetry) || (singleMoveStack.length > 0 && currentMoveAnalysis?.classification),
          hint: availableActions.hint || hintIsRetry || (singleMoveStack.length > 0 && currentMoveAnalysis?.classification),
        }}
        hintIsRetry={hintIsRetry || (singleMoveStack.length > 0 && currentMoveAnalysis?.classification)}
      />
    </div>
  )
}
