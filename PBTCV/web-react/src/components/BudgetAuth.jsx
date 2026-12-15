import React, { useState } from 'react';
import { Wallet, KeyRound, Users, Sparkles, ArrowRight, Eye, EyeOff } from 'lucide-react';
import { api } from '../api/client';

export default function BudgetAuth({ onLogin, onOpenSplitEx }) {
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
      setError(err.response?.data?.detail || 'Invalid email/username or password.');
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
    <div className="min-h-screen bg-gradient-to-br from-emerald-950 via-teal-900 to-slate-950 flex flex-col items-center justify-center p-4">
      <div className="w-full max-w-md">
        <div className="text-center mb-6">
          <div className="inline-flex items-center justify-center w-14 h-14 rounded-2xl bg-emerald-500/20 border border-emerald-400/30 text-emerald-300 mb-3 shadow-lg">
            <Wallet className="w-7 h-7" />
          </div>
          <h1 className="text-3xl font-extrabold text-white tracking-tight">Family Budget Tracker</h1>
          <p className="text-emerald-200/80 text-sm mt-1">Smart household budgeting, AI insights & SplitEx</p>
        </div>

        <button
          onClick={onOpenSplitEx}
          className="w-full mb-5 flex items-center justify-between px-5 py-3.5 rounded-2xl bg-gradient-to-r from-teal-500 to-emerald-500 text-white font-semibold shadow-lg shadow-emerald-950/50 hover:brightness-105 transition"
        >
          <span className="flex items-center gap-2.5">
            <Sparkles className="w-5 h-5" />
            <span>Open SplitEx (Group Bill Splitting)</span>
          </span>
          <ArrowRight className="w-5 h-5" />
        </button>

        <div className="bg-white/95 backdrop-blur rounded-3xl shadow-2xl p-6 border border-white/20">
          <div className="grid grid-cols-3 gap-1.5 bg-slate-100 p-1 rounded-xl mb-5">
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
                className={`py-2 text-xs font-semibold rounded-lg transition ${
                  tab === t.id ? 'bg-white text-emerald-700 shadow-sm' : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>

          {error && (
            <div className="mb-4 p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-sm font-medium">
              {error}
            </div>
          )}
          {notice && (
            <div className="mb-4 p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-800 text-sm font-medium">
              {notice}
            </div>
          )}

          {tab === 'login' && (
            <form onSubmit={handleLogin} className="space-y-4">
              <div>
                <label className="block text-xs font-semibold text-slate-600 uppercase tracking-wider mb-1.5">
                  Email or Username
                </label>
                <input
                  type="text"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="you@example.com or superadmin"
                  className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500 outline-none text-slate-900"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 uppercase tracking-wider mb-1.5">
                  Password
                </label>
                <div className="relative">
                  <input
                    type={showPwd ? 'text' : 'password'}
                    required
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Enter your password"
                    className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500 outline-none text-slate-900 pr-10"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPwd(!showPwd)}
                    className="absolute right-3 top-2.5 text-slate-400 hover:text-slate-600"
                  >
                    {showPwd ? <EyeOff className="w-5 h-5" /> : <Eye className="w-5 h-5" />}
                  </button>
                </div>
              </div>
              <button
                type="submit"
                disabled={loading}
                className="w-full py-3 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-semibold shadow-md transition disabled:opacity-60"
              >
                {loading ? 'Signing in...' : 'Sign In'}
              </button>
            </form>
          )}

          {tab === 'invite' && (
            <form onSubmit={handleAcceptInvite} className="space-y-4">
              <div>
                <label className="block text-xs font-semibold text-slate-600 uppercase tracking-wider mb-1.5">
                  Invite Token
                </label>
                <input
                  type="text"
                  required
                  value={inviteToken}
                  onChange={(e) => setInviteToken(e.target.value)}
                  placeholder="Paste invite token"
                  className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 focus:ring-2 focus:ring-emerald-500 outline-none text-slate-900"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 uppercase tracking-wider mb-1.5">
                  New Password
                </label>
                <input
                  type="password"
                  required
                  value={newPwd}
                  onChange={(e) => setNewPwd(e.target.value)}
                  className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 focus:ring-2 focus:ring-emerald-500 outline-none text-slate-900"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 uppercase tracking-wider mb-1.5">
                  Confirm Password
                </label>
                <input
                  type="password"
                  required
                  value={confirmPwd}
                  onChange={(e) => setConfirmPwd(e.target.value)}
                  className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 focus:ring-2 focus:ring-emerald-500 outline-none text-slate-900"
                />
              </div>
              <button
                type="submit"
                disabled={loading}
                className="w-full py-3 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-semibold shadow-md transition disabled:opacity-60 flex items-center justify-center gap-2"
              >
                <KeyRound className="w-4 h-4" />
                <span>{loading ? 'Setting Password...' : 'Set Password & Activate'}</span>
              </button>
            </form>
          )}

          {tab === 'create' && (
            <form onSubmit={handleCreateFamily} className="space-y-3.5">
              <div>
                <label className="block text-xs font-semibold text-slate-600 uppercase tracking-wider mb-1">
                  Family Name
                </label>
                <input
                  type="text"
                  required
                  value={familyName}
                  onChange={(e) => setFamilyName(e.target.value)}
                  placeholder="e.g., Kumar Family"
                  className="w-full px-3.5 py-2 rounded-xl border border-slate-200 focus:ring-2 focus:ring-emerald-500 outline-none"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 uppercase tracking-wider mb-1">
                  Admin Full Name
                </label>
                <input
                  type="text"
                  required
                  value={adminName}
                  onChange={(e) => setAdminName(e.target.value)}
                  placeholder="e.g., Arun Kumar"
                  className="w-full px-3.5 py-2 rounded-xl border border-slate-200 focus:ring-2 focus:ring-emerald-500 outline-none"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 uppercase tracking-wider mb-1">
                  Admin Email
                </label>
                <input
                  type="email"
                  required
                  value={adminEmail}
                  onChange={(e) => setAdminEmail(e.target.value)}
                  placeholder="arun@example.com"
                  className="w-full px-3.5 py-2 rounded-xl border border-slate-200 focus:ring-2 focus:ring-emerald-500 outline-none"
                />
              </div>
              <button
                type="submit"
                disabled={loading}
                className="w-full py-3 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-semibold shadow-md transition disabled:opacity-60 flex items-center justify-center gap-2"
              >
                <Users className="w-4 h-4" />
                <span>{loading ? 'Creating...' : 'Create Family'}</span>
              </button>
              {createdToken && (
                <div className="p-3 rounded-xl bg-slate-100 border border-slate-200 text-xs">
                  <p className="font-semibold text-slate-700 mb-1">Your Invite Token (use in Set Password tab):</p>
                  <code className="block break-all bg-white p-2 rounded border border-slate-200 text-emerald-700 font-mono">
                    {createdToken}
                  </code>
                </div>
              )}
            </form>
          )}
        </div>
      </div>
    </div>
  );
}
