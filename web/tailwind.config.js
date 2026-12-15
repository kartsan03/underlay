/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Geist', 'ui-sans-serif', 'system-ui', 'sans-serif'],
        mono: ['Geist Mono', 'ui-monospace', 'monospace'],
      },
      colors: {
        // landing (marketing) palette
        ink: '#000026',
        ink2: '#03060d',
        paper: '#f3f3f3',
        navy: { DEFAULT: '#00173d', 2: '#365281', 3: '#9abee7' },
        cream: '#f2efea',
        // app (data) palette
        app: { bg: '#f8fafc', text: '#131e2e', muted: '#465873', line: '#dae2f0', soft: '#eef2f8', head: '#f1f5f9' },
        brand: { DEFAULT: '#316ccd', 500: '#3b82f6', 50: '#eff5ff', 100: '#dbe8fe' },
        up: '#16a34a',
        down: '#dc2626',
      },
      letterSpacing: { hero: '-0.04em', h2: '-0.04em' },
      boxShadow: { card: '0 1px 2px rgba(16,24,40,.04)', pop: '0 12px 32px -12px rgba(0,23,61,.25)' },
    },
  },
  plugins: [],
}
