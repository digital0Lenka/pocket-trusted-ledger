import { Navigate, Route, Routes } from 'react-router-dom';
import Layout from './components/Layout';
import { DisabledFeature } from './components/ui';
import { useApp } from './state';
import Dashboard from './pages/Dashboard';
import Transactions from './pages/Transactions';
import Categories from './pages/Categories';
import Insights from './pages/Insights';
import Chat from './pages/Chat';
import Pipeline from './pages/Pipeline';
import TestCases from './pages/TestCases';
import About from './pages/About';

export default function App() {
  const { features } = useApp();
  // AI pages: hidden from the nav when disabled; a direct link shows an explanation instead of a broken page.
  const gate = (key: 'insights' | 'chat', name: string, el: JSX.Element) => {
    if (!features) return null;
    return features[key] ? el : <DisabledFeature name={name} reason={features.reasons?.[key]} />;
  };
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Dashboard />} />
        <Route path="transactions" element={<Transactions />} />
        <Route path="categories" element={<Categories />} />
        <Route path="insights" element={gate('insights', 'AI Insights', <Insights />)} />
        <Route path="chat" element={gate('chat', 'AI Chat', <Chat />)} />
        <Route path="pipeline" element={<Pipeline />} />
        <Route path="testcases" element={<TestCases />} />
        <Route path="about" element={<About />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
