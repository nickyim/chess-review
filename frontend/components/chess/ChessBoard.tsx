'use client'

import { useEffect, useRef, useState } from 'react'
import dynamic from 'next/dynamic'
import { Chess } from 'chess.js'
import type { ChessboardOptions } from 'react-chessboard'

const Chessboard = dynamic(
  () => import('react-chessboard').then((mod) => mod.Chessboard),
  { ssr: false }
)

// react-chessboard doesn't export its Arrow type from the package root
type Arrow = NonNullable<ChessboardOptions['arrows']>[number]

interface ChessBoardProps {
  fen?: string
  onMove?: (fen: string, move?: { from: string; to: string; uci: string; san: string }) => void
  squareStyles?: Record<string, React.CSSProperties> // <— styles per-square (for Hint)
  orientation?: 'white' | 'black' // External orientation control
  arrows?: Arrow[] // Programmatic arrows (e.g. engine best move)
}

export default function ChessBoard({ fen, onMove, squareStyles, orientation: externalOrientation, arrows }: ChessBoardProps) {
  const [game, setGame] = useState(new Chess())
  const [internalOrientation, setInternalOrientation] = useState<'white' | 'black'>('white')
  const orientationLocked = useRef(false)

  // Use external orientation if provided, otherwise use internal
  const orientation = externalOrientation || internalOrientation

  const orientationFromFen = (fenString: string) => {
    try {
      const parts = fenString.trim().split(' ')
      return parts[1] === 'b' ? 'black' : 'white'
    } catch {
      return 'white'
    }
  }

  useEffect(() => {
    if (fen) {
      const g = new Chess()
      try {
        g.load(fen)
        setGame(g)
        if (!orientationLocked.current && !externalOrientation) {
          const newOrientation = orientationFromFen(fen)
          setInternalOrientation(newOrientation)
          orientationLocked.current = true
        }
      } catch (e) {
        console.error('Invalid FEN:', e)
      }
    }
  }, [fen, externalOrientation])

  // Keep a permissive handler signature to avoid TS mismatch with lib types
  const onDrop = ({ sourceSquare, targetSquare }: any) => {
    if (!targetSquare) return false
    const g = new Chess(game.fen())
    const mv = g.move({ from: sourceSquare, to: targetSquare, promotion: 'q' })
    if (!mv) return false
    setGame(g)
    
    // Create move info object
    const moveInfo = {
      from: sourceSquare,
      to: targetSquare,
      uci: `${sourceSquare}${targetSquare}${mv.promotion || ''}`,
      san: mv.san
    }
    
    onMove?.(g.fen(), moveInfo)
    return true
  }

  const options: ChessboardOptions = {
    position: game.fen(),
    boardOrientation: orientation,
    showNotation: true,
    animationDurationInMs: 300,
    allowDragging: true,
    onPieceDrop: onDrop,
    squareStyles: squareStyles || {},
    arrows: arrows || [],
    boardStyle: {
      width: 'min(90vw, 640px)',
      height: 'min(90vw, 640px)',
      margin: '0 auto',
      borderRadius: '8px',
      boxShadow: '0 2px 10px rgba(0,0,0,0.5)',
    },
  }

  return <Chessboard options={options} />
}
