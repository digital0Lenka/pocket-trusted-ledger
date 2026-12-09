/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', 'ui-sans-serif', 'system-ui', '-apple-system', 'Segoe UI', 'Roboto', 'sans-serif'],
        mono: ['JetBrains Mono', 'ui-monospace', 'SFMono-Regular', 'Menlo', 'Consolas', 'monospace'],
      },
      colors: {
        ink: {
          950: '#05080f',
          900: '#080d18',
          850: '#0b1120',
          800: '#0f1729',
          700: '#162038',
          600: '#1f2c4a',
        },
      },
      boxShadow: {
        glow: '0 0 0 1px rgba(52,211,153,0.25), 0 8px 40px -8px rgba(52,211,153,0.25)',
        card: '0 1px 0 0 rgba(255,255,255,0.04) inset, 0 12px 32px -16px rgba(0,0,0,0.7)',
      },
      keyframes: {
        fadeUp: { '0%': { opacity: 0, transform: 'translateY(8px)' }, '100%': { opacity: 1, transform: 'translateY(0)' } },
        slideIn: { '0%': { opacity: 0, transform: 'translateX(-14px)', backgroundColor: 'rgba(52,211,153,0.12)' }, '100%': { opacity: 1, transform: 'translateX(0)' } },
        shimmer: { '100%': { transform: 'translateX(100%)' } },
        pulseDot: { '0%,100%': { opacity: 1, transform: 'scale(1)' }, '50%': { opacity: 0.45, transform: 'scale(1.4)' } },
        toastIn: { '0%': { opacity: 0, transform: 'translateX(24px) scale(0.98)' }, '100%': { opacity: 1, transform: 'translateX(0) scale(1)' } },
      },
      animation: {
        'fade-up': 'fadeUp 0.35s ease-out both',
        'slide-in': 'slideIn 0.45s ease-out both',
        shimmer: 'shimmer 1.6s infinite',
        'pulse-dot': 'pulseDot 1.6s ease-in-out infinite',
        'toast-in': 'toastIn 0.25s ease-out both',
      },
    },
  },
  plugins: [],
};
