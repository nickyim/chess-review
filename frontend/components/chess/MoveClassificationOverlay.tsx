'use client'

import { useMemo } from 'react'

interface MoveClassificationOverlayProps {
  classification?: {
    label: string
    delta_ep: number
    color: string
    icon: string
    description: string
  }
  toSquare: string
  boardOrientation: 'white' | 'black'
}

const MoveClassificationOverlay: React.FC<MoveClassificationOverlayProps> = ({
  classification,
  toSquare,
  boardOrientation
}) => {
  const overlayStyle = useMemo(() => {
    if (!classification) return null

    // Calculate board size based on the same logic as ChessBoard component
    const viewportWidth = typeof window !== 'undefined' ? window.innerWidth : 640
    const boardSize = Math.min(viewportWidth * 0.9, 640)

    // Convert square (e.g., "e4") to position
    const file = toSquare.charCodeAt(0) - 97 // 'a' = 0, 'b' = 1, etc.
    const rank = parseInt(toSquare[1]) - 1    // 1-indexed to 0-indexed

    // Calculate position based on board orientation
    const squareSize = boardSize / 8
    let left: number
    let top: number

    if (boardOrientation === 'white') {
      left = file * squareSize
      top = (7 - rank) * squareSize // Flip rank for display
    } else {
      left = (7 - file) * squareSize // Flip file for black orientation
      top = rank * squareSize
    }

    return {
      position: 'absolute' as const,
      left: `${left + squareSize - 20}px`, // Top-right corner minus icon size
      top: `${top + 4}px`, // Small offset from top
      width: '18px',
      height: '18px',
      borderRadius: '3px',
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'center',
      fontSize: '10px',
      fontWeight: 'bold',
      zIndex: 10,
      pointerEvents: 'none' as const,
      background: getClassificationBackground(classification.label),
      color: getClassificationTextColor(classification.label),
      boxShadow: '0 2px 4px rgba(0,0,0,0.5)',
      border: '1px solid rgba(255,255,255,0.4)'
    }
  }, [classification, toSquare, boardOrientation])

  if (!classification || !overlayStyle) {
    return null
  }

  return (
    <div 
      style={overlayStyle}
      className="move-classification-overlay"
      title={classification.description}
    >
      {getClassificationSymbol(classification.label)}
    </div>
  )
}

// Helper function to get background color for each classification
function getClassificationBackground(label: string): string {
  switch (label.toLowerCase()) {
    case 'brilliant':
      return '#1baca6' // Teal/cyan
    case 'great':
      return '#5d9cec' // Blue  
    case 'best':
      return '#96af8b' // Green
    case 'excellent':
      return '#96af8b' // Green
    case 'good':
      return '#96af8b' // Green
    case 'book':
      return '#a88865' // Brown
    case 'inaccuracy':
      return '#f0c14b' // Yellow
    case 'mistake':
      return '#ff9500' // Orange
    case 'blunder':
      return '#fa412d' // Red
    case 'miss':
      return '#ca3146' // Dark red
    default:
      return '#888888' // Gray
  }
}

// Helper function to get text color for contrast
function getClassificationTextColor(label: string): string {
  switch (label.toLowerCase()) {
    case 'inaccuracy':
      return '#000000' // Black text on yellow
    case 'book':
      return '#ffffff' // White text on brown
    default:
      return '#ffffff' // White text for most backgrounds
  }
}

// Helper function to get symbol for each classification
function getClassificationSymbol(label: string): string {
  switch (label.toLowerCase()) {
    case 'brilliant':
      return '!!'
    case 'great':
      return '!'
    case 'best':
      return '★'
    case 'excellent':
      return '✓'
    case 'good':
      return '✓'
    case 'book':
      return '📖'
    case 'inaccuracy':
      return '?!'
    case 'mistake':
      return '?'
    case 'blunder':
      return '??'
    case 'miss':
      return 'X'
    default:
      return ''
  }
}

export default MoveClassificationOverlay
