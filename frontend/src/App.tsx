import { Navigate, Route, Routes } from 'react-router-dom'
import { AppShell } from './components/AppShell'
import { Screen01Onboarding } from './routes/Screen01Onboarding'
import { Screen02ImportMapping } from './routes/Screen02ImportMapping'
import { Screen03SeriesExploration } from './routes/Screen03SeriesExploration'
import { Screen04Forecasts } from './routes/Screen04Forecasts'
import { Screen05StockFreshness } from './routes/Screen05StockFreshness'
import { Screen06SupplierConstraints } from './routes/Screen06SupplierConstraints'
import { Screen07Recommendations } from './routes/Screen07Recommendations'
import { Screen08ApprovalExport } from './routes/Screen08ApprovalExport'
import { Screen09ReceivingWaste } from './routes/Screen09ReceivingWaste'
import { Screen10Governance } from './routes/Screen10Governance'

export function App() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<Navigate to="/onboarding" replace />} />
        <Route path="/onboarding" element={<Screen01Onboarding />} />
        <Route path="/import-mapping" element={<Screen02ImportMapping />} />
        <Route path="/series-exploration" element={<Screen03SeriesExploration />} />
        <Route path="/forecasts" element={<Screen04Forecasts />} />
        <Route path="/stock-freshness" element={<Screen05StockFreshness />} />
        <Route path="/supplier-constraints" element={<Screen06SupplierConstraints />} />
        <Route path="/recommendations" element={<Screen07Recommendations />} />
        <Route path="/approval-export" element={<Screen08ApprovalExport />} />
        <Route path="/receiving-waste" element={<Screen09ReceivingWaste />} />
        <Route path="/governance" element={<Screen10Governance />} />
        <Route path="*" element={<Navigate to="/onboarding" replace />} />
      </Route>
    </Routes>
  )
}
