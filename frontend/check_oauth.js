// Check Google OAuth Configuration
console.log('🔍 Checking Google OAuth Configuration...\n');

// Check environment variables
console.log('📋 Environment Variables:');
console.log('GOOGLE_CLIENT_ID:', process.env.GOOGLE_CLIENT_ID ? '✅ Set' : '❌ Missing');
console.log('GOOGLE_CLIENT_SECRET:', process.env.GOOGLE_CLIENT_SECRET ? '✅ Set' : '❌ Missing');
console.log('NEXTAUTH_SECRET:', process.env.NEXTAUTH_SECRET ? '✅ Set' : '❌ Missing');
console.log('NEXTAUTH_URL:', process.env.NEXTAUTH_URL || '❌ Missing');
console.log('NEXT_PUBLIC_API_URL:', process.env.NEXT_PUBLIC_API_URL || '❌ Missing');

// Check Client ID format
const clientId = process.env.GOOGLE_CLIENT_ID;
if (clientId) {
  console.log('\n🔑 Client ID Analysis:');
  console.log('Format:', clientId.includes('.apps.googleusercontent.com') ? '✅ Correct' : '❌ Incorrect');
  console.log('Length:', clientId.length, 'characters');
  
  // Check if it looks like a valid Google Client ID
  if (clientId.match(/^\d+-\w+\.apps\.googleusercontent\.com$/)) {
    console.log('✅ Client ID format looks valid');
  } else {
    console.log('❌ Client ID format may be invalid');
  }
}

console.log('\n🔧 Common Issues & Solutions:');
console.log('1. If you see "Access Denied":');
console.log('   - Check Google Cloud Console → Credentials → OAuth 2.0 Client IDs');
console.log('   - Verify Authorized Redirect URIs include:');
console.log('     * http://localhost:3000/api/auth/callback/google');
console.log('     * http://127.0.0.1:3000/api/auth/callback/google');
console.log('');
console.log('2. If you see "Invalid redirect_uri":');
console.log('   - Make sure redirect URIs match exactly (no extra spaces)');
console.log('   - Use http:// not https:// for localhost');
console.log('');
console.log('3. If you see "OAuth consent screen not configured":');
console.log('   - Go to Google Cloud Console → OAuth consent screen');
console.log('   - Configure the consent screen');
console.log('   - Add your email as a test user if in testing mode');
console.log('');
console.log('4. If APIs are not enabled:');
console.log('   - Go to Google Cloud Console → APIs & Services → Library');
console.log('   - Enable "Google+ API" or "Google Identity"');

console.log('\n🌐 Test URLs:');
console.log('Frontend: http://localhost:3000');
console.log('Backend: http://localhost:8000');
console.log('NextAuth callback: http://localhost:3000/api/auth/callback/google');

console.log('\n📝 Next Steps:');
console.log('1. Go to https://console.cloud.google.com/');
console.log('2. Select your project');
console.log('3. Go to APIs & Services → Credentials');
console.log('4. Edit your OAuth 2.0 Client ID');
console.log('5. Check the redirect URIs match exactly');
console.log('6. Restart your frontend: npm run dev'); 