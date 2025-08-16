// check_env.js
// Quick script to verify environment variables are set

console.log('🔍 Checking Environment Variables...\n')

// Check required variables
const requiredVars = [
  'NEXT_PUBLIC_API_BASE_URL',
  'NEXT_PUBLIC_APP_URL',
  'NEXT_PUBLIC_IDLE_TIMEOUT_MINUTES',
  'NEXT_PUBLIC_IDLE_WARNING_SECONDS',
  'NEXT_PUBLIC_REFRESH_PROACTIVE_SECONDS',
  'NEXT_PUBLIC_ENV'
]

let allSet = true

requiredVars.forEach(varName => {
  const value = process.env[varName]
  if (value) {
    console.log(`✅ ${varName}: ${value}`)
  } else {
    console.log(`❌ ${varName}: Missing`)
    allSet = false
  }
})

console.log('\n📊 Summary:')
if (allSet) {
  console.log('🎉 All required environment variables are set!')
} else {
  console.log('⚠️  Some environment variables are missing. Please check your .env.local file.')
}

console.log('\n📝 Make sure your .env.local contains:')
console.log('NEXT_PUBLIC_API_BASE_URL=http://localhost:8000')
console.log('NEXT_PUBLIC_APP_URL=http://localhost:3000')
console.log('NEXT_PUBLIC_IDLE_TIMEOUT_MINUTES=15')
console.log('NEXT_PUBLIC_IDLE_WARNING_SECONDS=90')
console.log('NEXT_PUBLIC_REFRESH_PROACTIVE_SECONDS=60')
console.log('NEXT_PUBLIC_ENV=development') 