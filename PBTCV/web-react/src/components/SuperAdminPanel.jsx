import React, { useState, useEffect, useCallback } from 'react';
import {
  Shield, RefreshCw, Plus, Trash2, Copy, Check, Users, Home,
  BarChart3, KeyRound, UserPlus, ArrowUpCircle, ArrowDownCircle,
  Power, LogIn, X, ListChecks,
} from 'lucide-react';
import { api } from '../api/client';
import ColumnFilterHeader from './ColumnFilterHeader';

const SA_TAB_MAP = {
  overview: 'superadmin/overview',
  families: 'superadmin/families',
  members: 'superadmin/members',
  users: 'superadmin/users',
};

function getSaTabFromHash() {
  const h = (window.location.hash || '').toLowerCase();
  if (h.includes('superadmin/families')) return 'families';
  if (h.includes('superadmin/members')) return 'members';
  if (h.includes('superadmin/users')) return 'users';
  return 'overview';
}

export default function SuperAdminPanel({ notify, onImpersonate }) {
  const [saTab, setSaTabState] = useState(getSaTabFromHash);
  const [loading, setLoading] = useState(false);

  const [stats, setStats] = useState({
    total_households: 0,
    active_households: 0,
    total_users: 0,
    total_admins: 0,
    total_members: 0,
  });
  const [households, setHouseholds] = useState([]);
  const [allUsers, setAllUsers] = useState([]);

  // Tab 2: Create Family + Delete confirm + Login as Family modal
  const [famName, setFamName] = useState('');
  const [admName, setAdmName] = useState('');
  const [admEmail, setAdmEmail] = useState('');
  const [createdFamToken, setCreatedFamToken] = useState('');
  const [copiedTok, setCopiedTok] = useState('');
  const [confirmDelHouse, setConfirmDelHouse] = useState(null);

  const [impersonateHouse, setImpersonateHouse] = useState(null);
  const [saPwdInput, setSaPwdInput] = useState('');
  const [pwdVerified, setPwdVerified] = useState(false);
  const [impersonateBusy, setImpersonateBusy] = useState(false);

  // Tab 3: Manage Members
  const [selectedFamilyId, setSelectedFamilyId] = useState('');
  const [memName, setMemName] = useState('');
  const [memEmail, setMemEmail] = useState('');
  const [memRel, setMemRel] = useState('Spouse');
  const [createdMemToken, setCreatedMemToken] = useState('');
  const [resetTokenInfo, setResetTokenInfo] = useState(null); // { name, token }
  const [confirmDelUser, setConfirmDelUser] = useState(null);

  // Excel-like filters for Overview Households & All Users
  const [hhFilters, setHhFilters] = useState({});
  const [hhSort, setHhSort] = useState({ col: null, dir: null });
  const [userFilters, setUserFilters] = useState({});
  const [userSort, setUserSort] = useState({ col: null, dir: null });

  const setSaTab = (t) => {
    setSaTabState(t);
    const hash = `#/${SA_TAB_MAP[t] || 'superadmin/overview'}`;
    if (window.location.hash !== hash) {
      window.history.pushState(null, '', `${window.location.pathname}${window.location.search}${hash}`);
    }
  };

  useEffect(() => {
    if (!window.location.hash.startsWith('#/superadmin/')) {
      window.history.replaceState(
        null,
        '',
        `${window.location.pathname}${window.location.search}#/${SA_TAB_MAP[saTab]}`
      );
    }
    const onHash = () => setSaTabState(getSaTabFromHash());
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);

  const loadAllSa = useCallback(async () => {
    setLoading(true);
    try {
      const [statsR, hhR, usrR] = await Promise.all([
        api.get('/api/admin/stats').catch(() => ({ data: { data: {} } })),
        api.get('/api/admin/households').catch(() => ({ data: { data: { households: [] } } })),
        api.get('/api/admin/users').catch(() => ({ data: { data: { users: [] } } })),
      ]);
      const st = statsR.data?.data || {};
      const rawHh = hhR.data?.data?.households ?? hhR.data?.data ?? [];
      const rawUs = usrR.data?.data?.users ?? usrR.data?.data ?? [];
      const hhArr = Array.isArray(rawHh) ? rawHh : [];
      const usArr = Array.isArray(rawUs) ? rawUs : [];
      setHouseholds(hhArr);
      setAllUsers(usArr);
      setStats({
        total_households: st.total_households ?? hhArr.length,
        active_households: st.active_households ?? hhArr.filter((h) => h.is_active).length,
        total_users: st.total_users ?? usArr.length,
        total_admins: st.total_admins ?? usArr.filter((u) => u.role === 'admin').length,
        total_members: st.total_members ?? usArr.filter((u) => u.role !== 'admin').length,
      });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAllSa();
  }, [loadAllSa]);

  const copyText = async (txt, key) => {
    if (!txt) return;
    await navigator.clipboard.writeText(txt);
    setCopiedTok(key);
    setTimeout(() => setCopiedTok(''), 2000);
  };

  // --- Create Family ---
  const handleCreateFamily = async (e) => {
    e.preventDefault();
    try {
      const res = await api.post('/api/admin/create-family', {
        household_name: famName.trim(),
        admin_name: admName.trim(),
        admin_email: admEmail.trim(),
      });
      const tok = res.data?.data?.invite_token || '';
      setCreatedFamToken(tok);
      setFamName('');
      setAdmName('');
      setAdmEmail('');
      notify('Family created! Share the invite token with the admin.');
      loadAllSa();
    } catch (err) {
      notify(err?.response?.data?.detail || 'Failed to create family', 'error');
    }
  };

  // --- Toggle / Delete Family ---
  const handleToggleFamily = async (h) => {
    try {
      await api.patch(`/api/admin/households/${h.id}/toggle`);
      notify(`${h.name} status updated`);
      loadAllSa();
    } catch (err) {
      notify(err?.response?.data?.detail || 'Failed to toggle household', 'error');
    }
  };

  const handleDeleteFamily = async (h) => {
    try {
      await api.delete(`/api/admin/households/${h.id}`);
      setConfirmDelHouse(null);
      notify(`Deleted ${h.name}`);
      loadAllSa();
    } catch (err) {
      notify(err?.response?.data?.detail || 'Failed to delete household', 'error');
    }
  };

  // --- Login as Family (Impersonation) ---
  const handleImpersonateMember = async (memberUser) => {
    if (!saPwdInput) {
      notify('Please enter your Super Admin password', 'error');
      return;
    }
    setImpersonateBusy(true);
    try {
      const res = await api.post('/api/admin/impersonate', {
        password: saPwdInput,
        user_id: memberUser.id,
      });
      const data = res.data?.data;
      if (data?.token && data?.user) {
        onImpersonate(data.token, data.user);
      }
    } catch (err) {
      notify(err?.response?.data?.detail || 'Invalid Super Admin password', 'error');
      setPwdVerified(false);
    } finally {
      setImpersonateBusy(false);
    }
  };

  // --- Member Management Actions ---
  const handleAddMember = async (e) => {
    e.preventDefault();
    if (!selectedFamilyId) return;
    try {
      const res = await api.post(`/api/admin/households/${selectedFamilyId}/members`, {
        full_name: memName.trim(),
        email: memEmail.trim(),
        relationship: memRel,
      });
      setCreatedMemToken(res.data?.data?.invite_token || '');
      setMemName('');
      setMemEmail('');
      notify('Member added!');
      loadAllSa();
    } catch (err) {
      notify(err?.response?.data?.detail || 'Failed to add member', 'error');
    }
  };

  const handlePromote = async (u) => {
    try {
      await api.post(`/api/households/${u.household_id}/members/${u.id}/promote`);
      notify(`${u.full_name} promoted to Admin`);
      loadAllSa();
    } catch (err) {
      notify(err?.response?.data?.detail || 'Failed to promote member', 'error');
    }
  };

  const handleDemote = async (u) => {
    try {
      await api.post(`/api/admin/households/${u.household_id}/members/${u.id}/demote`);
      notify(`${u.full_name} demoted to Member`);
      loadAllSa();
    } catch (err) {
      notify(err?.response?.data?.detail || 'Failed to demote admin', 'error');
    }
  };

  const handleResetPassword = async (u) => {
    try {
      const res = await api.post(`/api/admin/users/${u.id}/reset-password`);
      setResetTokenInfo({ name: u.full_name, token: res.data?.data?.invite_token || '' });
      notify(`Password reset for ${u.full_name}`);
    } catch (err) {
      notify(err?.response?.data?.detail || 'Failed to reset password', 'error');
    }
  };

  const handleDeleteUser = async (u) => {
    try {
      await api.delete(`/api/admin/users/${u.id}`);
      setConfirmDelUser(null);
      notify(`Deleted ${u.full_name}`);
      loadAllSa();
    } catch (err) {
      notify(err?.response?.data?.detail || 'Failed to delete user', 'error');
    }
  };

  // --- Filtered tables ---
  const getHhCol = (h, col) => {
    if (col === 'name') return String(h.name || '—');
    if (col === 'admin') return String(h.admin_name || '—');
    if (col === 'email') return String(h.admin_email || '—');
    if (col === 'members') return String(h.member_count ?? 0);
    if (col === 'status') return h.is_active ? 'Active' : 'Inactive';
    if (col === 'created') return String(h.created_at || '—');
    return '—';
  };

  const filteredHouseholds = households
    .filter((h) =>
      Object.entries(hhFilters).every(([col, allowed]) =>
        !Array.isArray(allowed) || allowed.includes(getHhCol(h, col))
      )
    )
    .sort((a, b) => {
      if (!hhSort.col || !hhSort.dir) return 0;
      const cmp = getHhCol(a, hhSort.col).localeCompare(getHhCol(b, hhSort.col), undefined, {
        numeric: true,
        sensitivity: 'base',
      });
      return hhSort.dir === 'asc' ? cmp : -cmp;
    });

  const getUserCol = (u, col) => {
    if (col === 'name') return String(u.full_name || '—');
    if (col === 'email') return String(u.email || '—');
    if (col === 'household') return String(u.household_name || '—');
    if (col === 'role') return String(u.role || '—');
    if (col === 'rel') return String(u.relationship || '—');
    if (col === 'status') return u.is_active ? 'Active' : 'Inactive';
    return '—';
  };

  const filteredUsers = allUsers
    .filter((u) =>
      Object.entries(userFilters).every(([col, allowed]) =>
        !Array.isArray(allowed) || allowed.includes(getUserCol(u, col))
      )
    )
    .sort((a, b) => {
      if (!userSort.col || !userSort.dir) return 0;
      const cmp = getUserCol(a, userSort.col).localeCompare(getUserCol(b, userSort.col), undefined, {
        numeric: true,
        sensitivity: 'base',
      });
      return userSort.dir === 'asc' ? cmp : -cmp;
    });

  const selectedFamilyMembers = selectedFamilyId
    ? allUsers.filter((u) => String(u.household_id) === String(selectedFamilyId))
    : [];
  const selectedFamilyAdminCount = selectedFamilyMembers.filter((u) => u.role === 'admin').length;
  const selectedFamilyObj = households.find((h) => String(h.id) === String(selectedFamilyId));

  return (
    <div className="space-y-6">
      {/* Header + Tabs */}
      <div className="bg-white rounded-2xl p-4 border border-[#dbe4f0] shadow-sm flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <div className="w-9 h-9 rounded-xl bg-indigo-50 border border-indigo-200 text-indigo-700 flex items-center justify-center">
            <Shield className="w-5 h-5" />
          </div>
          <div>
            <h2 className="text-lg font-extrabold text-slate-900">Super Admin Dashboard</h2>
            <p className="text-xs text-slate-500">Manage all households, admins, members & impersonation</p>
          </div>
        </div>
        <button
          onClick={loadAllSa}
          disabled={loading}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-slate-100 hover:bg-slate-200 text-xs font-semibold text-slate-700"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} /> Refresh
        </button>
      </div>

      <div className="flex flex-wrap gap-1.5 bg-white p-1.5 rounded-2xl border border-[#dbe4f0] shadow-sm">
        {[
          { id: 'overview', label: 'Overview', icon: BarChart3 },
          { id: 'families', label: 'Manage Families', icon: Home },
          { id: 'members', label: 'Manage Members', icon: Users },
          { id: 'users', label: 'All Users', icon: ListChecks },
        ].map((t) => {
          const Icon = t.icon;
          const active = saTab === t.id;
          return (
            <button
              key={t.id}
              onClick={() => setSaTab(t.id)}
              className={`flex-1 min-w-[130px] flex items-center justify-center gap-2 py-2.5 px-3 rounded-xl text-sm font-bold btn-3d ${
                active ? 'btn-3d-indigo text-white' : 'text-slate-400 hover:bg-white/5 hover:text-white'
              }`}
            >
              <Icon className="w-4 h-4" />
              <span>{t.label}</span>
            </button>
          );
        })}
      </div>

      {/* TAB 1: OVERVIEW */}
      {saTab === 'overview' && (
        <div className="space-y-6">
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-4">
            {[
              { label: 'Total Households', val: stats.total_households, color: 'text-slate-900' },
              { label: 'Active Households', val: stats.active_households, color: 'text-emerald-600' },
              { label: 'Total Users', val: stats.total_users, color: 'text-indigo-600' },
              { label: 'Family Admins', val: stats.total_admins, color: 'text-amber-600' },
              { label: 'Members', val: stats.total_members, color: 'text-teal-600' },
            ].map((m) => (
              <div key={m.label} className="bg-white rounded-2xl p-4 border border-slate-200 shadow-sm">
                <p className="text-xs font-semibold text-slate-500">{m.label}</p>
                <p className={`text-2xl font-extrabold mt-1 ${m.color}`}>{m.val}</p>
              </div>
            ))}
          </div>

          <div className="bg-white rounded-2xl p-5 border border-slate-200 shadow-sm">
            <h3 className="font-bold text-slate-900 mb-3">Recent Households ({filteredHouseholds.length})</h3>
            <div className="overflow-x-auto min-h-[220px]">
              <table className="w-full text-xs sm:text-sm">
                <thead>
                  <tr className="text-left text-xs uppercase text-slate-500 border-b border-slate-200">
                    <ColumnFilterHeader label="Family Name" values={households.map((h) => getHhCol(h, 'name'))} selectedValues={hhFilters.name} onChangeFilter={(v) => setHhFilters((f) => ({ ...f, name: v }))} sortDir={hhSort.col === 'name' ? hhSort.dir : null} onChangeSort={(d) => setHhSort({ col: d ? 'name' : null, dir: d })} />
                    <ColumnFilterHeader label="Admin Name" values={households.map((h) => getHhCol(h, 'admin'))} selectedValues={hhFilters.admin} onChangeFilter={(v) => setHhFilters((f) => ({ ...f, admin: v }))} sortDir={hhSort.col === 'admin' ? hhSort.dir : null} onChangeSort={(d) => setHhSort({ col: d ? 'admin' : null, dir: d })} />
                    <ColumnFilterHeader label="Admin Email" values={households.map((h) => getHhCol(h, 'email'))} selectedValues={hhFilters.email} onChangeFilter={(v) => setHhFilters((f) => ({ ...f, email: v }))} />
                    <ColumnFilterHeader label="Members" values={households.map((h) => getHhCol(h, 'members'))} selectedValues={hhFilters.members} onChangeFilter={(v) => setHhFilters((f) => ({ ...f, members: v }))} />
                    <ColumnFilterHeader label="Status" values={households.map((h) => getHhCol(h, 'status'))} selectedValues={hhFilters.status} onChangeFilter={(v) => setHhFilters((f) => ({ ...f, status: v }))} />
                    <ColumnFilterHeader label="Created" values={households.map((h) => getHhCol(h, 'created'))} selectedValues={hhFilters.created} onChangeFilter={(v) => setHhFilters((f) => ({ ...f, created: v }))} />
                  </tr>
                </thead>
                <tbody>
                  {filteredHouseholds.map((h) => (
                    <tr key={h.id} className="border-b border-slate-100">
                      <td className="py-2.5 pr-2 font-semibold text-slate-900">{h.name}</td>
                      <td className="py-2.5 pr-2">{h.admin_name || '—'}</td>
                      <td className="py-2.5 pr-2 text-slate-600">{h.admin_email || '—'}</td>
                      <td className="py-2.5 pr-2">{h.member_count ?? 0}</td>
                      <td className="py-2.5 pr-2">
                        <span className={`px-2 py-0.5 rounded-full text-xs font-semibold ${h.is_active ? 'bg-emerald-100 text-emerald-700' : 'bg-rose-100 text-rose-700'}`}>
                          {h.is_active ? 'Active' : 'Inactive'}
                        </span>
                      </td>
                      <td className="py-2.5 pr-2 text-slate-500">{h.created_at || '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* TAB 2: MANAGE FAMILIES */}
      {saTab === 'families' && (
        <div className="grid lg:grid-cols-3 gap-6">
          <div className="bg-white rounded-2xl p-5 border border-slate-200 shadow-sm h-fit space-y-4">
            <h3 className="font-bold text-slate-900 flex items-center gap-2">
              <Plus className="w-4 h-4 text-emerald-600" /> Create New Family
            </h3>
            <form onSubmit={handleCreateFamily} className="space-y-3 text-sm">
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">Family / Household Name</label>
                <input type="text" required value={famName} onChange={(e) => setFamName(e.target.value)} placeholder="e.g., Smith Family" className="w-full px-3 py-2 rounded-xl border border-slate-200" />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">Family Admin Name</label>
                <input type="text" required value={admName} onChange={(e) => setAdmName(e.target.value)} placeholder="Admin full name" className="w-full px-3 py-2 rounded-xl border border-slate-200" />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">Family Admin Email</label>
                <input type="email" required value={admEmail} onChange={(e) => setAdmEmail(e.target.value)} placeholder="admin@example.com" className="w-full px-3 py-2 rounded-xl border border-slate-200" />
              </div>
              <button type="submit" className="w-full py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-semibold">
                Create Family
              </button>
            </form>

            {createdFamToken && (
              <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-xs space-y-2">
                <div className="font-bold text-emerald-900">Admin Invite Token:</div>
                <div className="flex items-center justify-between gap-2 bg-white p-2 rounded-lg border border-emerald-200">
                  <code className="break-all text-slate-800">{createdFamToken}</code>
                  <button onClick={() => copyText(createdFamToken, 'fam')} className="px-2 py-1 rounded bg-emerald-600 text-white shrink-0">
                    {copiedTok === 'fam' ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
                  </button>
                </div>
                <p className="text-emerald-800">Admin uses this token under Accept Invite on the login screen.</p>
              </div>
            )}
          </div>

          <div className="lg:col-span-2 bg-white rounded-2xl p-5 border border-slate-200 shadow-sm space-y-3">
            <h3 className="font-bold text-slate-900">All Families ({households.length})</h3>
            {households.map((h) => (
              <div key={h.id} className="p-4 rounded-xl border border-slate-200 flex flex-wrap items-center justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <button
                      onClick={() => {
                        setImpersonateHouse(h);
                        setSaPwdInput('');
                        setPwdVerified(false);
                      }}
                      className="font-bold text-emerald-700 hover:underline text-left flex items-center gap-1.5"
                      title="Login as a member of this family"
                    >
                      <LogIn className="w-4 h-4" />
                      {h.name}
                    </button>
                    <span className={`px-2 py-0.5 rounded-full text-[11px] font-semibold ${h.is_active ? 'bg-emerald-100 text-emerald-700' : 'bg-rose-100 text-rose-700'}`}>
                      {h.is_active ? 'Active' : 'Inactive'}
                    </span>
                  </div>
                  <p className="text-xs text-slate-500 mt-1">
                    Admin: {h.admin_name} {h.admin_email ? `(${h.admin_email})` : ''} • Members: {h.member_count ?? 0} {h.created_at ? `• Created: ${h.created_at}` : ''}
                  </p>
                </div>

                <div className="flex items-center gap-2">
                  <button
                    onClick={() => handleToggleFamily(h)}
                    className={`inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-semibold ${
                      h.is_active ? 'bg-amber-50 text-amber-800 hover:bg-amber-100' : 'bg-emerald-50 text-emerald-700 hover:bg-emerald-100'
                    }`}
                  >
                    <Power className="w-3.5 h-3.5" /> {h.is_active ? 'Disable' : 'Enable'}
                  </button>
                  <button
                    onClick={() => setConfirmDelHouse(h)}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-rose-50 text-rose-700 hover:bg-rose-100 text-xs font-semibold"
                  >
                    <Trash2 className="w-3.5 h-3.5" /> Delete
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* TAB 3: MANAGE MEMBERS */}
      {saTab === 'members' && (
        <div className="space-y-4">
          <div className="bg-white rounded-2xl p-4 border border-slate-200 shadow-sm flex flex-wrap items-center gap-3">
            <label className="text-sm font-semibold text-slate-700">Select Family:</label>
            <select
              value={selectedFamilyId}
              onChange={(e) => {
                setSelectedFamilyId(e.target.value);
                setCreatedMemToken('');
                setResetTokenInfo(null);
              }}
              className="px-3 py-2 rounded-xl border border-slate-200 text-sm min-w-[240px]"
            >
              <option value="">-- Choose a family --</option>
              {households.map((h) => (
                <option key={h.id} value={h.id}>{h.name}</option>
              ))}
            </select>
          </div>

          {selectedFamilyId && (
            <div className="grid lg:grid-cols-3 gap-6">
              <div className="bg-white rounded-2xl p-5 border border-slate-200 shadow-sm h-fit space-y-4">
                <h3 className="font-bold text-slate-900 flex items-center gap-2">
                  <UserPlus className="w-4 h-4 text-emerald-600" /> Add Member to {selectedFamilyObj?.name}
                </h3>
                <form onSubmit={handleAddMember} className="space-y-3 text-sm">
                  <div>
                    <label className="block text-xs font-semibold text-slate-600 mb-1">Member Name</label>
                    <input type="text" required value={memName} onChange={(e) => setMemName(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-slate-200" />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-600 mb-1">Member Email</label>
                    <input type="email" required value={memEmail} onChange={(e) => setMemEmail(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-slate-200" />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-600 mb-1">Relationship</label>
                    <select value={memRel} onChange={(e) => setMemRel(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-slate-200">
                      {['Spouse', 'Parent', 'Child', 'Sibling', 'Other'].map((r) => (
                        <option key={r} value={r}>{r}</option>
                      ))}
                    </select>
                  </div>
                  <button type="submit" className="w-full py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-semibold">
                    Add Member
                  </button>
                </form>

                {createdMemToken && (
                  <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-xs space-y-2">
                    <div className="font-bold text-emerald-900">Member Invite Token:</div>
                    <div className="flex items-center justify-between gap-2 bg-white p-2 rounded-lg border border-emerald-200">
                      <code className="break-all">{createdMemToken}</code>
                      <button onClick={() => copyText(createdMemToken, 'mem')} className="px-2 py-1 rounded bg-emerald-600 text-white">
                        {copiedTok === 'mem' ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
                      </button>
                    </div>
                  </div>
                )}

                {resetTokenInfo && (
                  <div className="p-3 rounded-xl bg-indigo-50 border border-indigo-200 text-xs space-y-2">
                    <div className="font-bold text-indigo-900">New Token for {resetTokenInfo.name}:</div>
                    <div className="flex items-center justify-between gap-2 bg-white p-2 rounded-lg border border-indigo-200">
                      <code className="break-all">{resetTokenInfo.token}</code>
                      <button onClick={() => copyText(resetTokenInfo.token, 'rst')} className="px-2 py-1 rounded bg-indigo-600 text-white">
                        {copiedTok === 'rst' ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
                      </button>
                    </div>
                  </div>
                )}
              </div>

              <div className="lg:col-span-2 bg-white rounded-2xl p-5 border border-slate-200 shadow-sm space-y-3">
                <div className="flex items-center justify-between">
                  <h3 className="font-bold text-slate-900">Members of {selectedFamilyObj?.name}</h3>
                  <span className="text-xs text-slate-500">
                    Total: {selectedFamilyMembers.length} | Admins: {selectedFamilyAdminCount}
                  </span>
                </div>

                {selectedFamilyMembers.map((u) => {
                  const isAdm = u.role === 'admin';
                  return (
                    <div key={u.id} className="p-3.5 rounded-xl border border-slate-200 flex flex-wrap items-center justify-between gap-3">
                      <div>
                        <p className="font-bold text-slate-900 text-sm">
                          {isAdm ? '👑' : '👤'} {u.full_name}{' '}
                          <span className={`ml-1 px-2 py-0.5 rounded-full text-[11px] font-semibold ${isAdm ? 'bg-amber-100 text-amber-800' : 'bg-slate-100 text-slate-700'}`}>
                            {u.role}
                          </span>
                        </p>
                        <p className="text-xs text-slate-500">{u.email} • {u.relationship || 'Member'}</p>
                      </div>

                      <div className="flex flex-wrap items-center gap-2">
                        {isAdm ? (
                          <button
                            disabled={selectedFamilyAdminCount <= 1}
                            onClick={() => handleDemote(u)}
                            title={selectedFamilyAdminCount <= 1 ? 'Cannot demote the only admin' : 'Demote to Member'}
                            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-amber-50 text-amber-800 hover:bg-amber-100 disabled:opacity-40 text-xs font-semibold"
                          >
                            <ArrowDownCircle className="w-3.5 h-3.5" /> Remove Admin
                          </button>
                        ) : (
                          <button
                            onClick={() => handlePromote(u)}
                            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-emerald-50 text-emerald-700 hover:bg-emerald-100 text-xs font-semibold"
                          >
                            <ArrowUpCircle className="w-3.5 h-3.5" /> Make Admin
                          </button>
                        )}

                        <button
                          onClick={() => handleResetPassword(u)}
                          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-indigo-50 text-indigo-700 hover:bg-indigo-100 text-xs font-semibold"
                        >
                          <KeyRound className="w-3.5 h-3.5" /> Reset Password
                        </button>

                        <button
                          disabled={isAdm}
                          onClick={() => setConfirmDelUser(u)}
                          title={isAdm ? 'Demote admin first before deletion' : 'Delete member'}
                          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-rose-50 text-rose-700 hover:bg-rose-100 disabled:opacity-40 text-xs font-semibold"
                        >
                          <Trash2 className="w-3.5 h-3.5" /> Delete
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      )}

      {/* TAB 4: ALL USERS */}
      {saTab === 'users' && (
        <div className="bg-white rounded-2xl p-5 border border-slate-200 shadow-sm">
          <h3 className="font-bold text-slate-900 mb-3">All Users ({filteredUsers.length})</h3>
          <div className="overflow-x-auto min-h-[260px]">
            <table className="w-full text-xs sm:text-sm">
              <thead>
                <tr className="text-left text-xs uppercase text-slate-500 border-b border-slate-200">
                  <ColumnFilterHeader label="Name" values={allUsers.map((u) => getUserCol(u, 'name'))} selectedValues={userFilters.name} onChangeFilter={(v) => setUserFilters((f) => ({ ...f, name: v }))} sortDir={userSort.col === 'name' ? userSort.dir : null} onChangeSort={(d) => setUserSort({ col: d ? 'name' : null, dir: d })} />
                  <ColumnFilterHeader label="Email" values={allUsers.map((u) => getUserCol(u, 'email'))} selectedValues={userFilters.email} onChangeFilter={(v) => setUserFilters((f) => ({ ...f, email: v }))} />
                  <ColumnFilterHeader label="Household" values={allUsers.map((u) => getUserCol(u, 'household'))} selectedValues={userFilters.household} onChangeFilter={(v) => setUserFilters((f) => ({ ...f, household: v }))} sortDir={userSort.col === 'household' ? userSort.dir : null} onChangeSort={(d) => setUserSort({ col: d ? 'household' : null, dir: d })} />
                  <ColumnFilterHeader label="Role" values={allUsers.map((u) => getUserCol(u, 'role'))} selectedValues={userFilters.role} onChangeFilter={(v) => setUserFilters((f) => ({ ...f, role: v }))} />
                  <ColumnFilterHeader label="Relation" values={allUsers.map((u) => getUserCol(u, 'rel'))} selectedValues={userFilters.rel} onChangeFilter={(v) => setUserFilters((f) => ({ ...f, rel: v }))} />
                  <ColumnFilterHeader label="Status" values={allUsers.map((u) => getUserCol(u, 'status'))} selectedValues={userFilters.status} onChangeFilter={(v) => setUserFilters((f) => ({ ...f, status: v }))} />
                  <th className="py-2 text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {filteredUsers.map((u) => (
                  <tr key={u.id} className="border-b border-slate-100">
                    <td className="py-2.5 pr-2 font-semibold text-slate-900">{u.full_name}</td>
                    <td className="py-2.5 pr-2 text-slate-600">{u.email}</td>
                    <td className="py-2.5 pr-2">{u.household_name || '—'}</td>
                    <td className="py-2.5 pr-2 capitalize">{u.role}</td>
                    <td className="py-2.5 pr-2">{u.relationship || '—'}</td>
                    <td className="py-2.5 pr-2">
                      <span className={`px-2 py-0.5 rounded-full text-xs font-semibold ${u.is_active ? 'bg-emerald-100 text-emerald-700' : 'bg-rose-100 text-rose-700'}`}>
                        {u.is_active ? 'Active' : 'Inactive'}
                      </span>
                    </td>
                    <td className="py-2.5 text-right whitespace-nowrap">
                      <button onClick={() => handleResetPassword(u)} title="Reset Password" className="text-indigo-600 hover:text-indigo-800 p-1 mr-1">
                        <KeyRound className="w-4 h-4 inline" />
                      </button>
                      {u.role !== 'admin' && (
                        <button onClick={() => setConfirmDelUser(u)} title="Delete User" className="text-rose-500 hover:text-rose-700 p-1">
                          <Trash2 className="w-4 h-4 inline" />
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* LOGIN AS FAMILY (IMPERSONATION) MODAL */}
      {impersonateHouse && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 flex items-center justify-center p-4">
          <div className="w-full max-w-md bg-white rounded-2xl shadow-2xl border border-slate-200 p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-slate-900">Login as {impersonateHouse.name}</h3>
              <button onClick={() => setImpersonateHouse(null)}><X className="w-5 h-5 text-slate-400" /></button>
            </div>
            {!pwdVerified ? (
              <div className="space-y-3">
                <p className="text-xs text-slate-600">Verify your Super Admin password to select a member from <b>{impersonateHouse.name}</b>.</p>
                <input
                  type="password"
                  value={saPwdInput}
                  onChange={(e) => setSaPwdInput(e.target.value)}
                  placeholder="Enter Super Admin password"
                  className="w-full px-3 py-2 rounded-xl border border-slate-200 text-sm"
                />
                <div className="flex gap-2">
                  <button onClick={() => setImpersonateHouse(null)} className="flex-1 py-2 rounded-xl border border-slate-200 text-sm font-semibold">Cancel</button>
                  <button
                    onClick={() => {
                      if (!saPwdInput) return notify('Enter password', 'error');
                      setPwdVerified(true);
                    }}
                    className="flex-1 py-2 rounded-xl bg-emerald-600 text-white text-sm font-semibold"
                  >
                    Continue
                  </button>
                </div>
              </div>
            ) : (
              <div className="space-y-2 max-h-72 overflow-y-auto">
                <p className="text-xs text-slate-600 mb-2">Choose a member to impersonate:</p>
                {allUsers
                  .filter((u) => String(u.household_id) === String(impersonateHouse.id))
                  .map((m) => (
                    <div key={m.id} className="p-3 rounded-xl border border-slate-200 flex items-center justify-between">
                      <div>
                        <p className="font-bold text-sm text-slate-900">{m.role === 'admin' ? '👑' : '👤'} {m.full_name}</p>
                        <p className="text-xs text-slate-500">{m.email} • {m.role}</p>
                      </div>
                      <button
                        disabled={impersonateBusy}
                        onClick={() => handleImpersonateMember(m)}
                        className="px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold"
                      >
                        Login
                      </button>
                    </div>
                  ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* DELETE FAMILY CONFIRMATION */}
      {confirmDelHouse && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 flex items-center justify-center p-4">
          <div className="w-full max-w-sm bg-white rounded-2xl shadow-2xl border border-slate-200 p-5 space-y-4">
            <h3 className="font-bold text-slate-900">Delete Household?</h3>
            <p className="text-sm text-slate-600">Are you sure you want to delete <b>{confirmDelHouse.name}</b> and all its data?</p>
            <div className="flex gap-2">
              <button onClick={() => setConfirmDelHouse(null)} className="flex-1 py-2 rounded-xl border border-slate-200 text-sm font-semibold">Cancel</button>
              <button onClick={() => handleDeleteFamily(confirmDelHouse)} className="flex-1 py-2 rounded-xl bg-rose-600 text-white text-sm font-semibold">Delete</button>
            </div>
          </div>
        </div>
      )}

      {/* DELETE USER CONFIRMATION */}
      {confirmDelUser && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 flex items-center justify-center p-4">
          <div className="w-full max-w-sm bg-white rounded-2xl shadow-2xl border border-slate-200 p-5 space-y-4">
            <h3 className="font-bold text-slate-900">Delete User?</h3>
            <p className="text-sm text-slate-600">Are you sure you want to permanently delete <b>{confirmDelUser.full_name}</b>?</p>
            <div className="flex gap-2">
              <button onClick={() => setConfirmDelUser(null)} className="flex-1 py-2 rounded-xl border border-slate-200 text-sm font-semibold">Cancel</button>
              <button onClick={() => handleDeleteUser(confirmDelUser)} className="flex-1 py-2 rounded-xl bg-rose-600 text-white text-sm font-semibold">Delete</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
