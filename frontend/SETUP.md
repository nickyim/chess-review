# Frontend Setup

## Environment Variables

Create a `.env.local` file in the frontend directory with the following variables:

```env
NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
NEXT_PUBLIC_APP_URL=http://localhost:3000

# Auth Settings
NEXT_PUBLIC_IDLE_TIMEOUT_MINUTES=15
NEXT_PUBLIC_IDLE_WARNING_SECONDS=90
NEXT_PUBLIC_REFRESH_PROACTIVE_SECONDS=60

# Environment
NEXT_PUBLIC_ENV=development
```

## Installation

1. Install dependencies:
```bash
npm install
```

2. Start the development server:
```bash
npm run dev
```

3. Open [http://localhost:3000](http://localhost:3000) in your browser.

## Features

- JWT-based authentication with refresh tokens
- Automatic token refresh
- Idle timeout with warning modal
- Multi-tab synchronization
- Protected routes
- Game analysis interface 