import React, { useState, useEffect } from 'react';
import BudgetAuth from './components/BudgetAuth';
import BudgetDashboard from './components/BudgetDashboard';
import SplitExApp from './components/SplitExApp';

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

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    if (params.get('splitex_invite')) {
      setMode('splitex');
    }
  }, []);

  const openSplitEx = () => {
    localStorage.setItem('sx_active', '1');
    setMode('splitex');
  };

  const backToBudget = () => {
    localStorage.removeItem('sx_active');
    setMode('budget');
  };

  const handleBtLogout = () => {
    localStorage.removeItem('bt_token');
    localStorage.removeItem('bt_user');
    localStorage.removeItem('sa_backup_token');
    localStorage.removeItem('sa_backup_user');
    setBtUser(null);
  };

  if (mode === 'splitex') {
    return <SplitExApp onBackToBudget={backToBudget} />;
  }

  if (!btUser) {
    return <BudgetAuth onLogin={setBtUser} onOpenSplitEx={openSplitEx} />;
  }

  return (
    <BudgetDashboard
      user={btUser}
      onLogout={handleBtLogout}
      onOpenSplitEx={openSplitEx}
      onSwitchUser={setBtUser}
    />
  );
}
