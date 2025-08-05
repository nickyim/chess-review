# Frontend Setup Guide

## Environment Variables

Create a `.env.local` file in the frontend directory with the following variables:

```env
# Frontend Environment Variables
NEXT_PUBLIC_API_URL=http://localhost:8000

# NextAuth Configuration
NEXTAUTH_SECRET=your-nextauth-secret-key-change-in-production
NEXTAUTH_URL=http://localhost:3000

# Google OAuth (you'll need to add these)
GOOGLE_CLIENT_ID=your-google-client-id
GOOGLE_CLIENT_SECRET=your-google-client-secret
```

## Google OAuth Setup

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Create a new project or select existing one
3. Enable the Google+ API
4. Go to Credentials → Create Credentials → OAuth 2.0 Client IDs
5. Set Application Type to "Web application"
6. Add authorized redirect URIs:
   - `http://localhost:3000/api/auth/callback/google`
   - `http://127.0.0.1:3000/api/auth/callback/google`
7. Copy the Client ID and Client Secret to your `.env.local` file

## Running the Frontend

```bash
npm install
npm run dev
```

The frontend will run on http://localhost:3000

## How It Works

1. **User signs in with Google** → NextAuth handles OAuth flow
2. **NextAuth calls backend** → Creates/gets user in your database
3. **Backend returns JWT token** → Stored in NextAuth session
4. **Frontend uses JWT token** → For all API requests to backend
5. **User can upload games** → PGN, FEN, or URLs
6. **User can view games** → Fetched from backend with JWT auth

## API Endpoints Used

- `POST /api/auth/create-user` - Create/get user (called by NextAuth)
- `POST /api/upload` - Upload chess game
- `GET /api/games` - Get user's games 