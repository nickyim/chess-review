# JWT Authentication Usage Guide

## Overview
The backend now uses JWT (JSON Web Tokens) for secure authentication based on user IDs only. Email-based authentication has been removed for enhanced security.

## API Endpoints

### 1. Create user and get JWT token
```bash
POST /api/auth/create-user
Content-Type: application/json

{
  "email": "user@example.com",
  "name": "John Doe"
}
```

Response:
```json
{
  "access_token": "eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9...",
  "token_type": "bearer"
}
```

### 2. Get current user info
```bash
GET /api/auth/me
Authorization: Bearer <your_jwt_token>
```

Response:
```json
{
  "id": 1,
  "email": "user@example.com",
  "name": "John Doe"
}
```

### 3. Upload game (with JWT auth)
```bash
POST /api/upload
Authorization: Bearer <your_jwt_token>
Content-Type: application/json

{
  "pgn": "1. e4 e5 2. Nf3 Nc6...",
  "fen": "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
  "url": "https://lichess.org/game/abc123"
}
```

## Frontend Integration

### 1. Create user and store token
```javascript
const createUser = async (email, name) => {
  const response = await fetch('/api/auth/create-user', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({ email, name })
  });
  
  const data = await response.json();
  localStorage.setItem('jwt_token', data.access_token);
  return data.access_token;
};
```

### 2. Use token for authenticated requests
```javascript
const uploadGame = async (gameData) => {
  const token = localStorage.getItem('jwt_token');
  
  const response = await fetch('/api/upload', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${token}`
    },
    body: JSON.stringify(gameData)
  });
  
  return response.json();
};
```

### 3. Get current user
```javascript
const getCurrentUser = async () => {
  const token = localStorage.getItem('jwt_token');
  
  const response = await fetch('/api/auth/me', {
    headers: {
      'Authorization': `Bearer ${token}`
    }
  });
  
  return response.json();
};
```

## Security Features

1. **ID-Based Authentication**: Only user IDs are used for authentication, not emails
2. **Token Expiration**: JWT tokens expire after 30 minutes
3. **Secure Headers**: Uses HTTPBearer for proper Authorization header format
4. **User Validation**: Tokens are validated against the database using user IDs
5. **No Email-Based Lookups**: Eliminates potential email-based security vulnerabilities

## Environment Variables

### Development Setup
For development, you can use the default SECRET_KEY or create a `.env` file:

```bash
# Create .env file
cp env.example .env

# Edit .env file and set your values
SECRET_KEY=your-development-key-here
DATABASE_URL=postgresql://user:password@localhost/chess_review
```

### Production Setup
**IMPORTANT**: Always use a unique, secure SECRET_KEY in production!

1. **Generate a secure key:**
   ```bash
   python generate_secret.py
   ```

2. **Create production .env file:**
   ```bash
   SECRET_KEY=pOSL6K0eSWfWqAY6sKhD0BnqXhCqy6WFs1-H4GYy4oo
   DATABASE_URL=postgresql://prod_user:prod_password@prod_host/prod_db
   ```

3. **Set environment variables in your deployment platform:**
   - **Heroku**: `heroku config:set SECRET_KEY=your-key`
   - **Docker**: `-e SECRET_KEY=your-key`
   - **Kubernetes**: Use secrets
   - **AWS**: Use Parameter Store or Secrets Manager

### Security Best Practices
- ✅ **Never commit `.env` files** to version control
- ✅ **Use different keys** for development and production
- ✅ **Rotate keys** periodically in production
- ✅ **Use environment variables** instead of hardcoded values
- ❌ **Don't share keys** between team members
- ❌ **Don't use simple strings** like "secret" or "key"

## Migration from Old System

The old system used email in the Authorization header:
```javascript
// OLD WAY (insecure)
headers: {
  'Authorization': 'user@example.com'
}
```

The new system uses JWT tokens with user IDs:
```javascript
// NEW WAY (secure)
headers: {
  'Authorization': 'Bearer eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9...'
}
```

## Key Changes

- **Removed**: `get_user_by_email()` function
- **Removed**: Email-based login endpoint
- **Added**: User creation endpoint with ID-based authentication
- **Enhanced**: Security by relying solely on user IDs in JWT tokens 