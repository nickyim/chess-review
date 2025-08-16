// middleware.ts
import { NextResponse } from 'next/server'
import type { NextRequest } from 'next/server'

export async function middleware(req: NextRequest) {
  const { pathname } = req.nextUrl

  // Only allow static files, auth routes, and health checks to pass through
  // AuthProvider will handle all other redirects in client-side code
  if (
    pathname.startsWith('/api/') ||
    pathname.startsWith('/auth') ||
    pathname.startsWith('/_next') ||
    pathname === '/favicon.ico' ||
    pathname === '/health' ||
    pathname.includes('.') // Allow all static files
  ) {
    return NextResponse.next()
  }

  // For all other routes, let them through and AuthProvider will handle authentication
  return NextResponse.next()
}

export const config = {
  matcher: ['/((?!_next/static|_next/image|favicon.ico).*)'],
}
