// components/Providers.tsx
'use client'

import { ReactNode } from 'react'
import { Provider as ReduxProvider } from 'react-redux'
import { store } from '@/lib/store'
import { AuthProvider } from './AuthProvider'

export default function Providers({ children }: { children: ReactNode }) {
  return (
    <ReduxProvider store={store}>
      <AuthProvider>
        {children}
      </AuthProvider>
    </ReduxProvider>
  )
}