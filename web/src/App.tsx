import { lazy, Suspense } from 'react'
import { Link, Navigate, Route, Routes, useSearchParams } from 'react-router-dom'
import AppShell from './components/AppShell'
import Landing from './pages/Landing'
import Overview from './pages/Overview'
import { Loading } from './components/ui'

const Asset = lazy(() => import('./pages/Asset'))
const Stocks = lazy(() => import('./pages/Stocks'))
const Issuers = lazy(() => import('./pages/Issuers'))
const Weekends = lazy(() => import('./pages/Weekends'))
const Swaps = lazy(() => import('./pages/Swaps'))
const Method = lazy(() => import('./pages/Method'))
const Portfolio = lazy(() => import('./pages/Portfolio'))

function NotFound() {
  return <div className="py-32 text-center"><div className="text-[39px] font-light">Page not found</div><Link to="/app" className="mt-4 inline-block text-brand hover:underline">Go to the market overview →</Link></div>
}

export default function App() {
  return (
    <Suspense fallback={<Loading />}>
      <Routes>
        <Route path="/" element={<Landing />} />
        <Route path="/verify" element={<Navigate to="/app/swaps" replace />} />
        <Route path="/app" element={<AppShell />}>
          <Route index element={<Overview />} />
          <Route path="stocks" element={<Stocks />} />
          <Route path="asset/:slug" element={<Asset />} />
          <Route path="issuers" element={<Issuers />} />
          <Route path="weekends" element={<Weekends />} />
          <Route path="swaps" element={<Swaps />} />
          <Route path="swaps/:sig" element={<Swaps />} />
          <Route path="method" element={<Method />} />
          <Route path="portfolio" element={<Portfolio />} />
          <Route path="*" element={<NotFound />} />
        </Route>
        <Route path="*" element={<AppShell />}><Route path="*" element={<NotFound />} /></Route>
      </Routes>
    </Suspense>
  )
}
