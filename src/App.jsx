import { Suspense, lazy, useEffect } from 'react';
import { BrowserRouter, Routes, Route, useLocation, Navigate } from 'react-router-dom';
import { Navbar } from './components/Navbar';
import LandingPage from './pages/LandingPage';

const AuthPage = lazy(() => import('./pages/AuthPage'));
const Dashboard = lazy(() => import('./pages/Dashboard'));
const HowItWorksPage = lazy(() => import('./pages/HowItWorksPage'));
const AboutPage = lazy(() => import('./pages/AboutPage'));

const hasToken = () => !!localStorage.getItem('ganshield_token');

function ProtectedRoute({ children }) {
    return hasToken() ? children : <Navigate to="/auth" replace />;
}

function AuthRedirect({ children }) {
    return hasToken() ? <Navigate to="/dashboard" replace /> : children;
}

function ScrollToHash() {
    const { pathname, hash } = useLocation();

    useEffect(() => {
        if (!hash) {
            window.scrollTo({ top: 0 });
            return undefined;
        }
        let attempts = 0;
        let timer;
        const tryScroll = () => {
            const el = document.getElementById(hash.slice(1));
            if (el) {
                el.scrollIntoView({ behavior: 'smooth', block: 'start' });
            } else if (attempts++ < 30) {
                timer = window.setTimeout(tryScroll, 80);
            }
        };
        tryScroll();
        return () => window.clearTimeout(timer);
    }, [pathname, hash]);

    return null;
}

function App() {
    return (
        <BrowserRouter>
            <ScrollToHash />
            <Navbar />
            <Suspense fallback={<div className="grid min-h-screen place-items-center text-ink-muted">Loading…</div>}>
                <Routes>
                    <Route path="/" element={<LandingPage />} />
                    <Route path="/how-it-works" element={<HowItWorksPage />} />
                    <Route path="/about" element={<AboutPage />} />
                    <Route path="/auth" element={<AuthRedirect><AuthPage /></AuthRedirect>} />
                    <Route path="/dashboard" element={<ProtectedRoute><Dashboard /></ProtectedRoute>} />
                    <Route path="*" element={<Navigate to="/" replace />} />
                </Routes>
            </Suspense>
        </BrowserRouter>
    );
}

export default App;
