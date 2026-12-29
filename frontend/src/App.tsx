import { BrowserRouter, Route, Routes } from 'react-router-dom';
import AuthScreen from './components/AuthScreen';
import AppLayout from './layouts/AppLayout';
import DatasetsPage from './pages/DatasetsPage';
import DatasetProfilePage from './pages/DatasetProfilePage';
import DatasetAnomaliesPage from './pages/DatasetAnomaliesPage';
import DatasetQualityPage from './pages/DatasetQualityPage';
import HomePage from './pages/HomePage';
import { AuthProvider, useAuth } from './auth';

function AppRoutes() {
  const { status } = useAuth();
  if (status === 'loading') {
    return <div className="auth-screen"><p className="auth-hint">Loading…</p></div>;
  }
  if (status === 'anonymous') {
    return <AuthScreen />;
  }
  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route path="/" element={<HomePage />} />
        <Route path="/datasets" element={<DatasetsPage />} />
        <Route path="/datasets/:datasetId" element={<DatasetProfilePage />} />
        <Route path="/datasets/:datasetId/quality" element={<DatasetQualityPage />} />
        <Route path="/datasets/:datasetId/anomalies" element={<DatasetAnomaliesPage />} />
      </Route>
    </Routes>
  );
}

export default function App() {
  return (
    <BrowserRouter basename={import.meta.env.BASE_URL}>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </BrowserRouter>
  );
}
