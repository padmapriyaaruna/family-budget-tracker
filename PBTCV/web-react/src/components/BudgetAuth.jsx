import React, { useState, useEffect } from 'react';
import { Wallet, KeyRound, Users, Sparkles, ArrowRight, Eye, EyeOff, Sun, Moon } from 'lucide-react';
import { api } from '../api/client';

export default function BudgetAuth({ onLogin, onOpenSplitEx, sessionNotice = '', theme = 'dark', toggleTheme }) {
  useEffect(() => {
    if (window.location.hash !== '#/login') {
      window.history.replaceState(null, '', `${window.location.pathname}${window.location.search}#/login`);
    }
  }, []);
  const [tab, setTab] = useState('login'); // 'login' | 'invite' | 'create'
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPwd, setShowPwd] = useState(false);

  // Invite setup
  const [inviteToken, setInviteToken] = useState('');
  const [newPwd, setNewPwd] = useState('');
  const [confirmPwd, setConfirmPwd] = useState('');

  // Create family
  const [familyName, setFamilyName] = useState('');
  const [adminName, setAdminName] = useState('');
  const [adminEmail, setAdminEmail] = useState('');
  const [createdToken, setCreatedToken] = useState('');

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const handleLogin = async (e) => {
    e.preventDefault();
    setError('');
    setNotice('');
    setLoading(true);
    try {
      const res = await api.post('/api/auth/login', {
        email: email.trim(),
        password,
      });
      if (res.data?.status === 'success' && res.data?.data) {
        localStorage.setItem('bt_token', res.data.data.token);
        localStorage.setItem('bt_user', JSON.stringify(res.data.data.user));
        onLogin(res.data.data.user);
      }
    } catch (err) {
      if (!err.response || err.response.status >= 500) {
        setError('Server is waking up or temporarily unavailable. Please try again in a few seconds.');
      } else {
        setError(err.response?.data?.detail || 'Invalid email or password.');
      }
    } finally {
      setLoading(false);
    }
  };

  const handleAcceptInvite = async (e) => {
    e.preventDefault();
    setError('');
    setNotice('');
    if (newPwd !== confirmPwd) {
      setError('Passwords do not match.');
      return;
    }
    setLoading(true);
    try {
      const res = await api.post('/api/auth/accept-invite', {
        invite_token: inviteToken.trim(),
        password: newPwd,
      });
      setNotice(res.data?.message || 'Password set! You can now sign in.');
      setTab('login');
      setInviteToken('');
      setNewPwd('');
      setConfirmPwd('');
    } catch (err) {
      setError(err.response?.data?.detail || 'Failed to accept invite.');
    } finally {
      setLoading(false);
    }
  };

  const handleCreateFamily = async (e) => {
    e.preventDefault();
    setError('');
    setNotice('');
    setCreatedToken('');
    setLoading(true);
    try {
      const res = await api.post('/api/families/create', {
        family_name: familyName.trim(),
        admin_name: adminName.trim(),
        admin_email: adminEmail.trim(),
      });
      const tok = res.data?.data?.invite_token;
      setCreatedToken(tok || '');
      setNotice('Family created! Copy your invite token below and set your password.');
    } catch (err) {
      setError(err.response?.data?.detail || 'Failed to create family.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen futuristic-canvas cyber-grid futuristic-shell flex flex-col items-center justify-center p-4 relative overflow-hidden">
      <div className="w-full max-w-md space-y-4 relative z-10 tab-stage-enter">
        {/* Futuristic Top Pill Bar */}
        <div className="flex items-center justify-between px-1">
          <div className="inline-flex items-center gap-2.5">
            <div className="w-10 h-10 rounded-xl btn-3d-indigo flex items-center justify-center">
              <Wallet className="w-5 h-5" />
            </div>
            <div>
              <h1 className="text-lg font-extrabold text-slate-900 tracking-tight leading-tight">FamiFi</h1>
              <p className="text-[11px] font-medium text-indigo-500">Quantum Family Finance & SplitEx</p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            {toggleTheme && (
              <button
                type="button"
                onClick={toggleTheme}
                title={`Switch to ${theme === 'dark' ? 'Light' : 'Dark'} Mode`}
                className="p-2 rounded-xl btn-3d btn-3d-slate"
              >
                {theme === 'dark' ? <Sun className="w-4 h-4 text-amber-300" /> : <Moon className="w-4 h-4 text-indigo-600" />}
              </button>
            )}
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full card-3d text-xs font-semibold text-slate-700">
              <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
              Secure Portal
            </span>
          </div>
        </div>

        <div className="card-3d rounded-2xl p-6">
          <div className="flex items-center justify-between mb-4">
            <span className="text-[11px] font-extrabold uppercase tracking-wider text-cyan-300">
              ● Portal Access
            </span>
            <span className="px-2.5 py-0.5 rounded-full bg-indigo-500/20 border border-indigo-400/30 text-indigo-200 text-[11px] font-bold">
              JWT Encrypted
            </span>
          </div>

          <div className="grid grid-cols-3 gap-1.5 tab-track bg-slate-950/70 p-1.5 rounded-xl mb-5 border border-slate-800">
            {[
              { id: 'login', label: 'Sign In' },
              { id: 'invite', label: 'Set Password' },
              { id: 'create', label: 'New Family' },
            ].map((t) => (
              <button
                key={t.id}
                type="button"
                onClick={() => {
                  setTab(t.id);
                  setError('');
                  setNotice('');
                }}
                className={`py-2 text-xs font-bold rounded-lg transition ${
                  tab === t.id ? 'btn-3d btn-3d-indigo text-white' : 'text-slate-300 hover:bg-indigo-500/10'
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>

          {sessionNotice && !error && (
            <div className="mb-4 p-3 rounded-xl bg-amber-500/15 border border-amber-400/30 text-amber-200 text-xs font-semibold">
              {sessionNotice}
            </div>
          )}
          {error && (
            <div className="mb-4 p-3 rounded-xl bg-rose-500/15 border border-rose-400/30 text-rose-200 text-sm font-medium">
              {error}
            </div>
          )}
          {notice && (
            <div className="mb-4 p-3 rounded-xl bg-emerald-500/15 border border-emerald-400/30 text-emerald-200 text-sm font-medium">
              {notice}
            </div>
          )}

          {tab === 'login' && (
            <form key="login" onSubmit={handleLogin} className="space-y-4 tab-stage-enter">
              <div>
                <label className="block text-xs font-semibold text-slate-300 uppercase tracking-wider mb-1.5">
                  Email or Username
                </label>
                <input
                  type="text"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="you@example.com or superadmin"
                  className="w-full px-3.5 py-2.5 rounded-xl input-3d"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-300 uppercase tracking-wider mb-1.5">
                  Password
                </label>
                <div className="relative">
                  <input
                    type={showPwd ? 'text' : 'password'}
                    required
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Enter your password"
                    className="w-full px-3.5 py-2.5 rounded-xl input-3d pr-10"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPwd(!showPwd)}
                    className="absolute right-3 top-2.5 text-slate-400 hover:text-cyan-300"
                  >
                    {showPwd ? <EyeOff className="w-5 h-5" /> : <Eye className="w-5 h-5" />}
                  </button>
                </div>
              </div>
              <button
                type="submit"
                disabled={loading}
                className="w-full py-3 rounded-xl btn-3d btn-3d-indigo font-bold disabled:opacity-60"
              >
                {loading ? 'Authenticating...' : 'Enter Workspace →'}
              </button>
            </form>
          )}

          {tab === 'invite' && (
            <form key="invite" onSubmit={handleAcceptInvite} className="space-y-4 tab-stage-enter">
              <div>
                <label className="block text-xs font-semibold text-slate-300 uppercase tracking-wider mb-1.5">
                  Invite Token
                </label>
                <input
                  type="text"
                  required
                  value={inviteToken}
                  onChange={(e) => setInviteToken(e.target.value)}
                  placeholder="Paste invite token"
                  className="w-full px-3.5 py-2.5 rounded-xl input-3d"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-300 uppercase tracking-wider mb-1.5">
                  New Password
                </label>
                <input
                  type="password"
                  required
                  value={newPwd}
                  onChange={(e) => setNewPwd(e.target.value)}
                  className="w-full px-3.5 py-2.5 rounded-xl input-3d"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-300 uppercase tracking-wider mb-1.5">
                  Confirm Password
                </label>
                <input
                  type="password"
                  required
                  value={confirmPwd}
                  onChange={(e) => setConfirmPwd(e.target.value)}
                  className="w-full px-3.5 py-2.5 rounded-xl input-3d"
                />
              </div>
              <button
                type="submit"
                disabled={loading}
                className="w-full py-3 rounded-xl btn-3d btn-3d-emerald font-bold disabled:opacity-60 flex items-center justify-center gap-2"
              >
                <KeyRound className="w-4 h-4" />
                <span>{loading ? 'Activating...' : 'Set Password & Activate'}</span>
              </button>
            </form>
          )}

          {tab === 'create' && (
            <form key="create" onSubmit={handleCreateFamily} className="space-y-3.5 tab-stage-enter">
              <div>
                <label className="block text-xs font-semibold text-slate-300 uppercase tracking-wider mb-1">
                  Family Name
                </label>
                <input
                  type="text"
                  required
                  value={familyName}
                  onChange={(e) => setFamilyName(e.target.value)}
                  placeholder="e.g., Kumar Family"
                  className="w-full px-3.5 py-2 rounded-xl input-3d"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-300 uppercase tracking-wider mb-1">
                  Admin Full Name
                </label>
                <input
                  type="text"
                  required
                  value={adminName}
                  onChange={(e) => setAdminName(e.target.value)}
                  placeholder="e.g., Arun Kumar"
                  className="w-full px-3.5 py-2 rounded-xl input-3d"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-300 uppercase tracking-wider mb-1">
                  Admin Email
                </label>
                <input
                  type="email"
                  required
                  value={adminEmail}
                  onChange={(e) => setAdminEmail(e.target.value)}
                  placeholder="arun@example.com"
                  className="w-full px-3.5 py-2 rounded-xl input-3d"
                />
              </div>
              <button
                type="submit"
                disabled={loading}
                className="w-full py-3 rounded-xl btn-3d btn-3d-indigo font-bold disabled:opacity-60 flex items-center justify-center gap-2"
              >
                <Users className="w-4 h-4" />
                <span>{loading ? 'Creating...' : 'Create Family'}</span>
              </button>
              {createdToken && (
                <div className="p-3 rounded-xl bg-slate-950/70 border border-slate-700 text-xs">
                  <p className="font-semibold text-slate-300 mb-1">Your Invite Token (use in Set Password tab):</p>
                  <code className="block break-all bg-slate-900 p-2 rounded border border-slate-700 text-cyan-300 font-mono">
                    {createdToken}
                  </code>
                </div>
              )}
            </form>
          )}
        </div>

        {/* Sleek 3D SplitEx Portal Card */}
        <div className="card-3d card-3d-hover rounded-2xl p-4 flex items-center justify-between gap-3">
          <div>
            <p className="text-[10px] font-extrabold uppercase tracking-wider text-emerald-400">
              ● Group Expense Splitting
            </p>
            <p className="text-xs text-slate-300 mt-0.5">
              Track trips & settle shared bills cleanly with SplitEx.
            </p>
          </div>
          <button
            type="button"
            onClick={onOpenSplitEx}
            className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl btn-3d btn-3d-emerald text-xs font-bold shrink-0"
          >
            <Sparkles className="w-3.5 h-3.5" />
            <span>SplitEx</span>
            <ArrowRight className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>
    </div>
  );
}
