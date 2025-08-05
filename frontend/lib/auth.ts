import GoogleProvider from 'next-auth/providers/google'
import { NextAuthOptions } from 'next-auth'

export const authOptions: NextAuthOptions = {
  providers: [
    GoogleProvider({
      clientId: process.env.GOOGLE_CLIENT_ID!,
      clientSecret: process.env.GOOGLE_CLIENT_SECRET!,
    }),
  ],
  pages: {
    signIn: '/api/auth/signin', // default built-in page
  },
  secret: process.env.NEXTAUTH_SECRET,
  callbacks: {
    async signIn({ user, account, profile }) {
      // Only proceed for Google OAuth
      if (account?.provider === 'google') {
        try {
          // Call your backend to create/get user
          const response = await fetch(`${process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'}/api/auth/create-user`, {
            method: 'POST',
            headers: {
              'Content-Type': 'application/json',
            },
            body: JSON.stringify({
              email: user.email,
              name: user.name || user.email?.split('@')[0] || 'User',
            }),
          })

          if (response.ok) {
            const data = await response.json()
            // Store the backend token in the session
            user.backendToken = data.access_token
            return true
          } else {
            console.error('Failed to create user in backend:', await response.text())
            return false
          }
        } catch (error) {
          console.error('Error creating user in backend:', error)
          return false
        }
      }
      return true
    },
    async jwt({ token, user, account }) {
      // Persist the backend token in the JWT
      if (user?.backendToken) {
        token.backendToken = user.backendToken
      }
      return token
    },
    async session({ session, token }) {
      // Make the backend token available in the session
      if (token.backendToken) {
        session.backendToken = token.backendToken
      }
      return session
    },
  },
}

console.log('GOOGLE_CLIENT_ID', process.env.GOOGLE_CLIENT_ID)
