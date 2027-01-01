import React, { useState, useEffect, useCallback } from 'react';
import BudgetAuth from './components/BudgetAuth';
import BudgetDashboard from './components/BudgetDashboard';
import SplitExApp from './components/SplitExApp';
import { api } from './api/client';

const INACTIVITY_TIMEOUT_MS = 5 * 60 * 1000; // 5 minutes

export default function App() {
  const [mode, setMode] = useState(() => {
    const params = new URLSearchParams(window.location.search);
    if (params.get('splitex_invite') || localStorage.getItem('sx_active') === '1') {
      return 'splitex';
    }
    return 'budget';
  });

  const [btUser, setBtUser] = useState(() => {
    try {
      const saved = localStorage.getItem('bt_user');
      return saved ? JSON.parse(saved) : null;
    } catch {
      return null;
    }
  });
  const [sessionNotice, setSessionNotice] = useState('');
  const [theme, setTheme] = useState(() => {
    const saved = localStorage.getItem('famifi_theme');
    if (saved === 'light' || saved === 'dark') return saved;
    return window.matchMedia?.('(prefers-color-scheme: light)').matches ? 'light' : 'dark';
  });

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
  }, [theme]);

  const toggleTheme = () => {
    setTheme((prev) => {
      const next = prev === 'dark' ? 'light' : 'dark';
      localStorage.setItem('famifi_theme', next);
      return next;
    });
  };

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    if (params.get('splitex_invite')) {
      setMode('splitex');
    }
  }, []);

  const openSplitEx = () => {
    // Switching to SplitEx logs out Budget Tracker and starts SplitEx fresh at login
    localStorage.removeItem('bt_token');
    localStorage.removeItem('bt_user');
    localStorage.removeItem('sa_backup_token');
    localStorage.removeItem('sa_backup_user');
    localStorage.removeItem('sx_token');
    localStorage.removeItem('sx_user');
    setBtUser(null);
    localStorage.setItem('sx_active', '1');
    setMode('splitex');
    window.history.pushState(null, '', `${window.location.pathname}${window.location.search}#/splitex/login`);
  };

  const backToBudget = () => {
    // Returning to Budget Tracker logs out SplitEx and starts Budget Tracker fresh at login
    localStorage.removeItem('sx_active');
    localStorage.removeItem('sx_token');
    localStorage.removeItem('sx_user');
    localStorage.removeItem('bt_token');
    localStorage.removeItem('bt_user');
    localStorage.removeItem('sa_backup_token');
    localStorage.removeItem('sa_backup_user');
    setBtUser(null);
    setMode('budget');
    window.history.pushState(null, '', `${window.location.pathname}${window.location.search}#/login`);
  };

  const handleBtLogout = useCallback((reason = '') => {
    localStorage.removeItem('bt_token');
    localStorage.removeItem('bt_user');
    localStorage.removeItem('sa_backup_token');
    localStorage.removeItem('sa_backup_user');
    setBtUser(null);
    if (reason) setSessionNotice(reason);
    if (window.location.hash !== '#/login') {
      window.history.replaceState(null, '', `${window.location.pathname}${window.location.search}#/login`);
    }
  }, []);

  const handleBtLogin = (userData) => {
    setSessionNotice('');
    setBtUser(userData);
    const targetHash = userData?.role === 'superadmin' ? '#/superadmin/overview' : '#/expenses';
    window.history.pushState(null, '', `${window.location.pathname}${window.location.search}${targetHash}`);
  };

  // Browser Back -> if returning to #/login while logged in, auto-logout cleanly
  useEffect(() => {
    const onHashOrPop = () => {
      const h = (window.location.hash || '').toLowerCase();
      if (mode === 'budget' && btUser && (h === '' || h === '#' || h === '#/login')) {
        handleBtLogout();
      }
      if (mode === 'splitex' && (h === '' || h === '#' || h === '#/login')) {
        localStorage.removeItem('sx_active');
        setMode('budget');
        if (btUser) handleBtLogout();
      }
    };
    window.addEventListener('hashchange', onHashOrPop);
    window.addEventListener('popstate', onHashOrPop);
    return () => {
      window.removeEventListener('hashchange', onHashOrPop);
      window.removeEventListener('popstate', onHashOrPop);
    };
  }, [mode, btUser, handleBtLogout]);

  // Auto-logout if API returns 401 (expired/invalid JWT) instead of showing blank tabs
  useEffect(() => {
    const onExpired = () => handleBtLogout('Your session expired. Please sign in again.');
    window.addEventListener('famifi:auth-expired', onExpired);
    return () => window.removeEventListener('famifi:auth-expired', onExpired);
  }, [handleBtLogout]);

  // Pre-warm Render API while user is on the login screen
  useEffect(() => {
    if (!btUser) {
      api.get('/health', { timeout: 15000 }).catch(() => {});
    }
  }, [btUser]);

  // 5-minute inactivity auto-logout across Budget & SplitEx
  useEffect(() => {
    const isLoggedIn = Boolean(btUser || localStorage.getItem('sx_token'));
    if (!isLoggedIn) return;

    let timerId = null;
    const triggerTimeout = () => {
      localStorage.removeItem('bt_token');
      localStorage.removeItem('bt_user');
      localStorage.removeItem('sa_backup_token');
      localStorage.removeItem('sa_backup_user');
      localStorage.removeItem('sx_token');
      localStorage.removeItem('sx_user');
      setBtUser(null);
      setSessionNotice('Session timed out after 5 minutes of inactivity. Please sign in again.');
      const target = mode === 'splitex' ? '#/splitex/login' : '#/login';
      window.history.replaceState(null, '', `${window.location.pathname}${window.location.search}${target}`);
      window.dispatchEvent(new Event('famifi:session-timeout'));
    };

    const resetTimer = () => {
      if (timerId) clearTimeout(timerId);
      timerId = setTimeout(triggerTimeout, INACTIVITY_TIMEOUT_MS);
    };

    const events = ['mousemove', 'mousedown', 'keydown', 'touchstart', 'scroll'];
    events.forEach((ev) => window.addEventListener(ev, resetTimer, { passive: true }));
    resetTimer();

    return () => {
      if (timerId) clearTimeout(timerId);
      events.forEach((ev) => window.removeEventListener(ev, resetTimer));
    };
  }, [btUser, mode]);

  if (mode === 'splitex') {
    return <SplitExApp onBackToBudget={backToBudget} sessionNotice={sessionNotice} theme={theme} toggleTheme={toggleTheme} />;
  }

  if (!btUser) {
    return <BudgetAuth onLogin={handleBtLogin} onOpenSplitEx={openSplitEx} sessionNotice={sessionNotice} theme={theme} toggleTheme={toggleTheme} />;
  }

  return (
    <BudgetDashboard
      user={btUser}
      onLogout={() => handleBtLogout('')}
      onOpenSplitEx={openSplitEx}
      onSwitchUser={setBtUser}
      theme={theme}
      toggleTheme={toggleTheme}
    />
  );
}
