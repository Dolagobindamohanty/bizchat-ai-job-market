/* Public runtime configuration. In Vercel-only deployment, API is same-origin /api. */
window.BIZCHAT_CONFIG = window.BIZCHAT_CONFIG || {
  apiUrl: (window.location && window.location.origin ? window.location.origin + '/api' : '/api'),
  supabaseUrl: 'https://onbovypondmukhzheyhx.supabase.co',
  supabaseAnonKey: 'sb_publishable_n8S8hTryXQvRxqsZsmvE8A_t7wxET5m',
  authRedirectUrl: (window.location ? window.location.origin + '/' : 'https://bizchat-ai-job-market.vercel.app/')
};
