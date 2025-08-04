// app/page.tsx
import { getServerSession } from "next-auth"
import { authOptions } from "@/lib/auth"
import { redirect } from "next/navigation"
import GameHistory from "@/components/GameHistory"
import GameInput from "@/components/GameInput"

export default async function HomePage() {
  const session = await getServerSession(authOptions)

  if (!session) {
    redirect("/auth") // or "/api/auth/signin" if using NextAuth default
  }

  return (
    <div>
      <h1>Welcome, {session.user?.name}</h1>
      <main className="p-6 max-w-4xl mx-auto">
      <h1 className="text-3xl font-bold mb-6">Chess Game Review</h1>
      <GameInput />
      <hr className="my-8" />
      <GameHistory />
    </main>
    </div>
  )
}
