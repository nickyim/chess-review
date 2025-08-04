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
}

console.log('GOOGLE_CLIENT_ID', process.env.GOOGLE_CLIENT_ID)
