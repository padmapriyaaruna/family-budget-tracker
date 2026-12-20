import React, { useState, useEffect, useCallback } from 'react';
import {
  ArrowLeft,
  Plus,
  Trash2,
  Edit3,
  Lock,
  Unlock,
  Copy,
  Check,
  Send,
  RefreshCw,
  Users,
  Receipt,
  Wallet,
  ShieldCheck,
  X,
  Eye,
  AlertCircle,
  LogOut,
  Link2,
  UserPlus,
  CheckCircle2,
  XCircle,
  Sun,
  Moon,
} from 'lucide-react';
import { splitexApi, fmtINR } from '../api/client';

const getErr = (err, fallback = 'Something went wrong') =>
  err?.response?.data?.detail || err?.response?.data?.message || err?.message || fallback;

export default function SplitExApp({ onBackToBudget, sessionNotice = '', theme = 'dark', toggleTheme }) {
  const [inviteToken, setInviteToken] = useState(() => {
    const params = new URLSearchParams(window.location.search);
    return params.get('splitex_invite') || '';
  });
  const [inviteData, setInviteData] = useState(null);
  const [inviteExpired, setInviteExpired] = useState(false);

  const [user, setUser] = useState(() => {
    try {
      const saved = localStorage.getItem('sx_user');
      return saved ? JSON.parse(saved) : null;
    } catch {
      return null;
    }
  });

  // Auth states
  const [authTab, setAuthTab] = useState('login'); // 'login' | 'register' | 'forgot' | 'superadmin'
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [name, setName] = useState('');
  const [upiId, setUpiId] = useState('');
  const [saPassword, setSaPassword] = useState('');
  const [resetToken, setResetToken] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [authBusy, setAuthBusy] = useState(false);
  const [authMsg, setAuthMsg] = useState('');
  const [authErr, setAuthErr] = useState('');

  // Groups & active group
  const [groups, setGroups] = useState([]);
  const [selectedGroupId, setSelectedGroupId] = useState(null);
  const [groupDetail, setGroupDetail] = useState(null);
  const [loadingGroups, setLoadingGroups] = useState(false);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [activeTab, setActiveTabState] = useState(() => {
    const h = (window.location.hash || '').toLowerCase();
    if (h.includes('splitex/expenses')) return 'expenses';
    if (h.includes('splitex/people')) return 'people';
    return 'who_owes';
  });

  const setActiveTab = (nextTab) => {
    setActiveTabState(nextTab);
    const slug = nextTab === 'who_owes' ? 'who-owes' : nextTab;
    const targetHash = `#/splitex/${slug}`;
    if (window.location.hash !== targetHash) {
      window.history.pushState(null, '', `${window.location.pathname}${window.location.search}${targetHash}`);
    }
  };

  useEffect(() => {
    if (!user) {
      if (window.location.hash !== '#/splitex/login') {
        window.history.replaceState(null, '', `${window.location.pathname}${window.location.search}#/splitex/login`);
      }
    } else if (!window.location.hash.startsWith('#/splitex/') || window.location.hash === '#/splitex/login') {
      const slug = activeTab === 'who_owes' ? 'who-owes' : activeTab;
      window.history.replaceState(null, '', `${window.location.pathname}${window.location.search}#/splitex/${slug}`);
    }
    const onHash = () => {
      const h = (window.location.hash || '').toLowerCase();
      if (user && (h === '#/splitex/login' || h === '#/login' || h === '' || h === '#')) {
        handleLogout();
        return;
      }
      if (h.includes('splitex/expenses')) setActiveTabState('expenses');
      else if (h.includes('splitex/people')) setActiveTabState('people');
      else if (h.includes('splitex/who-owes')) setActiveTabState('who_owes');
    };
    const onTimeout = () => handleLogout();
    window.addEventListener('hashchange', onHash);
    window.addEventListener('famifi:session-timeout', onTimeout);
    return () => {
      window.removeEventListener('hashchange', onHash);
      window.removeEventListener('famifi:session-timeout', onTimeout);
    };
  }, [user]);

  // Feedback banners
  const [banner, setBanner] = useState({ type: '', text: '' });

  // Create Group modal
  const [showCreateGroup, setShowCreateGroup] = useState(false);
  const [newGroupTitle, setNewGroupTitle] = useState('');
  const [joinAsMember, setJoinAsMember] = useState(true);
  const [ownerUpiId, setOwnerUpiId] = useState('');

  // Add Member form
  const [memberName, setMemberName] = useState('');
  const [memberUpi, setMemberUpi] = useState('');
  const [memberRole, setMemberRole] = useState('member');

  // Invite Modal
  const [inviteTarget, setInviteTarget] = useState(null);
  const [inviteEmail, setInviteEmail] = useState('');
  const [inviteMobile, setInviteMobile] = useState('');
  const [generatedInviteUrl, setGeneratedInviteUrl] = useState('');

  // Expense form / edit
  const [showExpenseModal, setShowExpenseModal] = useState(false);
  const [editingExpense, setEditingExpense] = useState(null);
  const [expDate, setExpDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [expReason, setExpReason] = useState('');
  const [expAmount, setExpAmount] = useState('');
  const [expPaidBy, setExpPaidBy] = useState('');
  const [expSplitType, setExpSplitType] = useState('equal');
  const [expMemberIds, setExpMemberIds] = useState([]);

  // Settle Up modal (Strict Offline UPI / Cash flow; Online disabled)
  const [settleTarget, setSettleTarget] = useState(null); // transfer object
  const [settleChannel, setSettleChannel] = useState(null); // null | 'offline'
  const [offlineSubMethod, setOfflineSubMethod] = useState(null); // null | 'upi' | 'cash'
  const [settleAmount, setSettleAmount] = useState('');
  const [copiedUpi, setCopiedUpi] = useState(false);

  // Creditor Partial Verification inline input
  const [partialTargetKey, setPartialTargetKey] = useState(null);
  const [partialAmountInput, setPartialAmountInput] = useState('');

  const [copiedReadonly, setCopiedReadonly] = useState(false);

  const flash = (type, text) => {
    setBanner({ type, text });
    setTimeout(() => setBanner({ type: '', text: '' }), 4500);
  };

  // Load invite token context if present
  const loadInviteContext = useCallback(async (tok) => {
    if (!tok) return;
    try {
      const res = await splitexApi.get(`/api/splitex/invite/${encodeURIComponent(tok)}`);
      if (res.data?.expired) {
        setInviteExpired(true);
        setInviteData(null);
      } else {
        setInviteExpired(false);
        setInviteData(res.data?.data || res.data);
      }
    } catch (err) {
      setInviteExpired(true);
    }
  }, []);

  useEffect(() => {
    if (inviteToken) {
      loadInviteContext(inviteToken);
    }
  }, [inviteToken, loadInviteContext]);

  const loadGroups = useCallback(async () => {
    if (!user || !localStorage.getItem('sx_token')) return;
    setLoadingGroups(true);
    try {
      const res = await splitexApi.get('/api/splitex/groups');
      const list = res.data?.groups || res.data?.data?.groups || res.data?.data || [];
      setGroups(Array.isArray(list) ? list : []);
      if (Array.isArray(list) && list.length > 0 && !selectedGroupId) {
        setSelectedGroupId(list[0].id);
      }
    } catch (err) {
      if (err?.response?.status === 401) {
        handleLogout();
        return;
      }
      flash('error', getErr(err, 'Failed to load groups'));
    } finally {
      setLoadingGroups(false);
    }
  }, [user, selectedGroupId]);

  const loadGroupDetail = useCallback(async (gid) => {
    if (!gid || !localStorage.getItem('sx_token')) return;
    setLoadingDetail(true);
    try {
      const res = await splitexApi.get(`/api/splitex/groups/${gid}`);
      setGroupDetail(res.data?.data || res.data);
    } catch (err) {
      if (err?.response?.status === 401) {
        handleLogout();
        return;
      }
      flash('error', getErr(err, 'Failed to load group details'));
    } finally {
      setLoadingDetail(false);
    }
  }, []);

  useEffect(() => {
    if (user) {
      loadGroups();
    }
  }, [user, loadGroups]);

  useEffect(() => {
    if (user && selectedGroupId) {
      loadGroupDetail(selectedGroupId);
    }
  }, [user, selectedGroupId, loadGroupDetail]);

  const handleLogout = () => {
    localStorage.removeItem('sx_token');
    localStorage.removeItem('sx_user');
    setUser(null);
    setGroups([]);
    setSelectedGroupId(null);
    setGroupDetail(null);
    if (window.location.hash !== '#/splitex/login') {
      window.history.replaceState(null, '', `${window.location.pathname}${window.location.search}#/splitex/login`);
    }
  };

  const completeAuth = async (res) => {
    const payload = res.data?.data || res.data || {};
    const token = payload.token || payload.access_token;
    const u = payload.user || payload;
    if (token) localStorage.setItem('sx_token', token);
    localStorage.setItem('sx_user', JSON.stringify(u));
    window.history.pushState(null, '', `${window.location.pathname}${window.location.search}#/splitex/who-owes`);
    setUser(u);

    // If registering/logging in via personal invite link, link the member
    if (inviteToken && inviteData && !inviteData?.group?.is_readonly_link) {
      try {
        const prefix = (email || u?.email || '').split('@')[0];
        await splitexApi.post(`/api/splitex/invite/${encodeURIComponent(inviteToken)}/link`, {
          email_prefix: prefix,
          upi_id: upiId.trim(),
        });
        const url = new URL(window.location.href);
        url.searchParams.delete('splitex_invite');
        window.history.replaceState({}, '', url.toString());
        setInviteToken('');
        setInviteData(null);
      } catch {
        // Non-fatal if already linked
      }
    }
  };

  const handleAuthSubmit = async (e) => {
    e.preventDefault();
    setAuthErr('');
    setAuthMsg('');
    setAuthBusy(true);
    try {
      if (authTab === 'login') {
        const res = await splitexApi.post('/api/splitex/auth/login', { email, password });
        await completeAuth(res);
      } else if (authTab === 'register') {
        if (inviteToken && !upiId.trim()) {
          setAuthErr('UPI ID is mandatory when registering via an invite link.');
          setAuthBusy(false);
          return;
        }
        const res = await splitexApi.post('/api/splitex/auth/register', {
          email,
          password,
          name,
          upi_id: upiId.trim(),
          via_invite: Boolean(inviteToken),
        });
        await completeAuth(res);
      } else if (authTab === 'superadmin') {
        const res = await splitexApi.post('/api/splitex/auth/superadmin', {
          password: saPassword,
        });
        await completeAuth(res);
      } else if (authTab === 'forgot') {
        if (!resetToken) {
          const res = await splitexApi.post('/api/splitex/auth/forgot-password', { email });
          const tok = res.data?.data?.token || res.data?.token || '';
          setResetToken(tok);
          setAuthMsg(
            tok
              ? `Reset token generated: ${tok}. Enter your new password below.`
              : 'If the email exists, a reset token was generated.'
          );
        } else {
          await splitexApi.post('/api/splitex/auth/reset-password', {
            token: resetToken,
            new_password: newPassword,
          });
          setAuthMsg('Password reset successful! You can now sign in.');
          setResetToken('');
          setNewPassword('');
          setAuthTab('login');
        }
      }
    } catch (err) {
      setAuthErr(getErr(err, 'Authentication failed'));
    } finally {
      setAuthBusy(false);
    }
  };

  // --- Group Actions ---
  const handleCreateGroup = async (e) => {
    e.preventDefault();
    if (!newGroupTitle.trim()) return;
    if (joinAsMember && !ownerUpiId.trim()) {
      flash('error', 'UPI ID is required when joining the group as a member.');
      return;
    }
    try {
      const res = await splitexApi.post('/api/splitex/groups', {
        title: newGroupTitle.trim(),
        join_as_member: joinAsMember,
        owner_upi_id: joinAsMember ? ownerUpiId.trim() : '',
      });
      setShowCreateGroup(false);
      setNewGroupTitle('');
      setOwnerUpiId('');
      await loadGroups();
      const createdId = res.data?.group?.id || res.data?.data?.id || res.data?.id;
      if (createdId) setSelectedGroupId(createdId);
      flash('success', 'Group created!');
    } catch (err) {
      flash('error', getErr(err, 'Failed to create group'));
    }
  };

  const handleToggleFreeze = async () => {
    if (!groupDetail?.group) return;
    const nextState = !groupDetail.group.is_frozen;
    try {
      await splitexApi.post(`/api/splitex/groups/${groupDetail.group.id}/freeze`, {
        is_frozen: nextState,
      });
      await loadGroupDetail(groupDetail.group.id);
      flash('success', nextState ? 'Expenses frozen by owner.' : 'Expenses unfrozen.');
    } catch (err) {
      flash('error', getErr(err, 'Failed to toggle freeze'));
    }
  };

  const handleDeleteGroup = async () => {
    if (!groupDetail?.group) return;
    if (!window.confirm(`Delete group "${groupDetail.group.title}"?`)) return;
    try {
      await splitexApi.delete(`/api/splitex/groups/${groupDetail.group.id}`);
      setSelectedGroupId(null);
      setGroupDetail(null);
      await loadGroups();
      flash('success', 'Group deleted.');
    } catch (err) {
      flash('error', getErr(err, 'Failed to delete group'));
    }
  };

  // --- Member Actions ---
  const handleAddMember = async (e) => {
    e.preventDefault();
    if (!memberName.trim() || !selectedGroupId) return;
    try {
      await splitexApi.post(`/api/splitex/groups/${selectedGroupId}/members`, {
        name: memberName.trim(),
        upi_id: memberUpi.trim(),
        member_role: memberRole,
      });
      setMemberName('');
      setMemberUpi('');
      setMemberRole('member');
      await loadGroupDetail(selectedGroupId);
      flash('success', 'Member added.');
    } catch (err) {
      flash('error', getErr(err, 'Failed to add member'));
    }
  };

  const handleDeleteMember = async (memberId) => {
    if (!window.confirm('Remove this member?')) return;
    try {
      await splitexApi.delete(`/api/splitex/groups/${selectedGroupId}/members/${memberId}`);
      await loadGroupDetail(selectedGroupId);
      flash('success', 'Member removed.');
    } catch (err) {
      flash('error', getErr(err, 'Failed to remove member'));
    }
  };

  const handleRoleChange = async (memberId, nextRole) => {
    try {
      await splitexApi.put(`/api/splitex/groups/${selectedGroupId}/members/${memberId}/role`, {
        member_role: nextRole,
      });
      await loadGroupDetail(selectedGroupId);
      flash('success', 'Role updated.');
    } catch (err) {
      flash('error', getErr(err, 'Failed to update role'));
    }
  };

  const handleAccessChange = async (memberId, nextAccess) => {
    try {
      await splitexApi.put(`/api/splitex/groups/${selectedGroupId}/members/${memberId}/access`, {
        access_level: nextAccess,
      });
      await loadGroupDetail(selectedGroupId);
      flash('success', 'Access level updated.');
    } catch (err) {
      flash('error', getErr(err, 'Failed to update access'));
    }
  };

  const handleSendInvite = async (e) => {
    e.preventDefault();
    if (!inviteTarget) return;
    try {
      const res = await splitexApi.post(
        `/api/splitex/groups/${selectedGroupId}/members/${inviteTarget.id}/invite`,
        { email: inviteEmail.trim(), mobile_number: inviteMobile.trim() }
      );
      const token = res.data?.invite_token || res.data?.data?.invite_token || '';
      const base = `${window.location.origin}${window.location.pathname}`;
      const url = token ? `${base}?splitex_invite=${token}` : res.data?.invite_link || '';
      setGeneratedInviteUrl(url);
      await loadGroupDetail(selectedGroupId);
      flash('success', 'Invite link ready!');
    } catch (err) {
      flash('error', getErr(err, 'Failed to create invite'));
    }
  };

  // --- Expense Actions ---
  const openAddExpense = () => {
    const members = groupDetail?.members || [];
    setEditingExpense(null);
    setExpDate(new Date().toISOString().slice(0, 10));
    setExpReason('');
    setExpAmount('');
    setExpPaidBy(members[0]?.id ? String(members[0].id) : '');
    setExpSplitType('equal');
    setExpMemberIds(members.map((m) => m.id));
    setShowExpenseModal(true);
  };

  const openEditExpense = (exp) => {
    const members = groupDetail?.members || [];
    setEditingExpense(exp);
    setExpDate((exp.expense_date || '').slice(0, 10) || new Date().toISOString().slice(0, 10));
    setExpReason(exp.reason || '');
    setExpAmount(String(exp.amount || ''));
    setExpPaidBy(String(exp.paid_by_member_id || members[0]?.id || ''));
    setExpSplitType(exp.split_type || 'equal');
    setExpMemberIds(
      Array.isArray(exp.member_ids) && exp.member_ids.length > 0
        ? exp.member_ids
        : members.map((m) => m.id)
    );
    setShowExpenseModal(true);
  };

  const handleSaveExpense = async (e) => {
    e.preventDefault();
    const payload = {
      expense_date: expDate,
      reason: expReason.trim(),
      amount: parseFloat(expAmount),
      paid_by_member_id: Number(expPaidBy),
      split_type: expSplitType,
      member_ids: expSplitType === 'equal' ? (groupDetail?.members || []).map((m) => m.id) : expMemberIds,
    };
    try {
      if (editingExpense) {
        await splitexApi.put(
          `/api/splitex/groups/${selectedGroupId}/expenses/${editingExpense.id}`,
          payload
        );
        flash('success', 'Expense updated.');
      } else {
        await splitexApi.post(`/api/splitex/groups/${selectedGroupId}/expenses`, payload);
        flash('success', 'Expense added.');
      }
      setShowExpenseModal(false);
      await loadGroupDetail(selectedGroupId);
    } catch (err) {
      flash('error', getErr(err, 'Failed to save expense'));
    }
  };

  const handleDeleteExpense = async (expId) => {
    if (!window.confirm('Delete this expense?')) return;
    try {
      await splitexApi.delete(`/api/splitex/groups/${selectedGroupId}/expenses/${expId}`);
      await loadGroupDetail(selectedGroupId);
      flash('success', 'Expense deleted.');
    } catch (err) {
      flash('error', getErr(err, 'Failed to delete expense'));
    }
  };

  // --- Settlement Actions (Offline UPI / Cash only, Online Disabled) ---
  const openSettleModal = (tr) => {
    setSettleTarget(tr);
    setSettleChannel(null);
    setOfflineSubMethod(null);
    setSettleAmount(String(Number(tr.remaining_amount ?? tr.amount ?? 0).toFixed(2)));
    setCopiedUpi(false);
  };

  const handleCopyCreditorUpi = async (upi) => {
    if (!upi) return;
    try {
      await navigator.clipboard.writeText(upi);
      setCopiedUpi(true);
      setTimeout(() => setCopiedUpi(false), 2000);
    } catch {
      flash('error', 'Clipboard copy failed');
    }
  };

  const handleSubmitOfflineSettlement = async (method) => {
    if (!settleTarget) return;
    const owed = Number(settleTarget.remaining_amount ?? settleTarget.amount ?? 0);
    const paid = parseFloat(settleAmount);
    if (!paid || paid <= 0 || paid > owed + 0.01) {
      flash('error', `Enter an amount between ₹0.01 and ${fmtINR(owed)}`);
      return;
    }
    try {
      await splitexApi.post(`/api/splitex/groups/${selectedGroupId}/settle-initiate`, {
        from_id: settleTarget.from_id,
        to_id: settleTarget.to_id,
        owed_amount: owed,
        paid_amount: paid,
        payment_method: method, // 'offline_upi' | 'offline_cash'
        upi_id: method === 'offline_upi' ? (settleTarget.to_upi_id || '') : '',
      });
      setSettleTarget(null);
      await loadGroupDetail(selectedGroupId);
      flash('success', 'Settlement marked as sent and awaiting creditor verification.');
    } catch (err) {
      flash('error', getErr(err, 'Failed to initiate settlement'));
    }
  };

  const handleVerifyFull = async (tr) => {
    try {
      await splitexApi.post(`/api/splitex/groups/${selectedGroupId}/settle-verify`, {
        from_id: tr.from_id,
        to_id: tr.to_id,
        settlement_type: 'full',
        verified_amount: Number(tr.remaining_amount ?? tr.amount ?? 0),
      });
      await loadGroupDetail(selectedGroupId);
      flash('success', 'Full settlement verified!');
    } catch (err) {
      flash('error', getErr(err, 'Verification failed'));
    }
  };

  const handleVerifyPartial = async (tr) => {
    const owed = Number(tr.remaining_amount ?? tr.amount ?? 0);
    const val = parseFloat(partialAmountInput);
    if (!val || val <= 0 || val >= owed) {
      flash('error', `Partial amount must be > 0 and < ${fmtINR(owed)}`);
      return;
    }
    try {
      await splitexApi.post(`/api/splitex/groups/${selectedGroupId}/settle-verify`, {
        from_id: tr.from_id,
        to_id: tr.to_id,
        settlement_type: 'partial',
        verified_amount: val,
      });
      setPartialTargetKey(null);
      setPartialAmountInput('');
      await loadGroupDetail(selectedGroupId);
      flash('success', `Partial settlement of ${fmtINR(val)} recorded.`);
    } catch (err) {
      flash('error', getErr(err, 'Partial verification failed'));
    }
  };

  const handleRejectSettlement = async (tr) => {
    try {
      await splitexApi.post(`/api/splitex/groups/${selectedGroupId}/settle-reject`, {
        from_id: tr.from_id,
        to_id: tr.to_id,
      });
      await loadGroupDetail(selectedGroupId);
      flash('success', 'Settlement rejected. Debtor can re-initiate.');
    } catch (err) {
      flash('error', getErr(err, 'Reject failed'));
    }
  };

  // --- READ-ONLY PUBLIC LINK VIEW ---
  if (inviteToken && inviteData?.group?.is_readonly_link) {
    const { group, members = [], expenses = [], transfers = [] } = inviteData;
    return (
      <div className="min-h-screen futuristic-canvas cyber-grid futuristic-shell p-4 md:p-8">
        <div className="max-w-5xl mx-auto space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-4 card-3d rounded-2xl p-5">
            <div>
              <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-indigo-500/20 text-indigo-300 text-xs font-medium mb-2">
                <Eye className="w-3.5 h-3.5" /> Read-Only Group View
              </div>
              <h1 className="text-2xl font-bold text-white">{group.title}</h1>
            </div>
            <button
              onClick={() => {
                const url = new URL(window.location.href);
                url.searchParams.delete('splitex_invite');
                window.history.replaceState({}, '', url.toString());
                setInviteToken('');
                setInviteData(null);
              }}
              className="px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-sm font-medium text-white"
            >
              Sign In to SplitEx
            </button>
          </div>

          <div className="grid md:grid-cols-2 gap-6">
            <div className="bg-slate-900/70 border border-slate-800 rounded-2xl p-5">
              <h2 className="text-lg font-semibold mb-3 flex items-center gap-2">
                <Wallet className="w-5 h-5 text-emerald-400" /> Who Owes Whom
              </h2>
              {transfers.length === 0 ? (
                <p className="text-sm text-slate-400">All settled up!</p>
              ) : (
                <div className="space-y-3">
                  {transfers.map((t, idx) => (
                    <div
                      key={idx}
                      className="flex items-center justify-between p-3 rounded-xl bg-slate-800/60 border border-slate-700/50"
                    >
                      <div className="text-sm">
                        <span className="font-semibold text-white">{t.from_name}</span>{' '}
                        <span className="text-slate-400">owes</span>{' '}
                        <span className="font-semibold text-emerald-300">{t.to_name}</span>
                      </div>
                      <span className="font-bold text-amber-300">
                        {fmtINR(t.remaining_amount ?? t.amount)}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="bg-slate-900/70 border border-slate-800 rounded-2xl p-5">
              <h2 className="text-lg font-semibold mb-3 flex items-center gap-2">
                <Users className="w-5 h-5 text-sky-400" /> Members ({members.length})
              </h2>
              <div className="flex flex-wrap gap-2">
                {members.map((m) => (
                  <span
                    key={m.id}
                    className="px-3 py-1.5 rounded-xl bg-slate-800 text-slate-200 text-sm border border-slate-700"
                  >
                    {m.name}
                  </span>
                ))}
              </div>
            </div>
          </div>

          <div className="bg-slate-900/70 border border-slate-800 rounded-2xl p-5">
            <h2 className="text-lg font-semibold mb-3 flex items-center gap-2">
              <Receipt className="w-5 h-5 text-indigo-400" /> Expenses ({expenses.length})
            </h2>
            <div className="space-y-2">
              {expenses.map((ex) => (
                <div
                  key={ex.id}
                  className="flex items-center justify-between p-3 rounded-xl bg-slate-800/50 text-sm"
                >
                  <div>
                    <div className="font-medium text-white">{ex.reason}</div>
                    <div className="text-xs text-slate-400">
                      {ex.expense_date} · Paid by {ex.paid_by_name}
                    </div>
                  </div>
                  <span className="font-semibold text-emerald-300">{fmtINR(ex.amount)}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    );
  }

  // --- AUTH SCREEN ---
  if (!user) {
    const isPersonalInvite = Boolean(inviteToken && !inviteExpired);
    return (
      <div className="min-h-screen futuristic-canvas cyber-grid futuristic-shell flex items-center justify-center p-4">
        <div className="w-full max-w-md card-3d rounded-3xl p-6 md:p-8 tab-stage-enter">
          <div className="flex items-center justify-between mb-6">
            <button
              onClick={onBackToBudget}
              className="inline-flex items-center gap-1.5 text-xs text-slate-400 hover:text-indigo-400 transition font-semibold"
            >
              <ArrowLeft className="w-4 h-4" /> Budget Tracker
            </button>
            <div className="flex items-center gap-2">
              {toggleTheme && (
                <button
                  type="button"
                  onClick={toggleTheme}
                  title={`Switch to ${theme === 'dark' ? 'Light' : 'Dark'} Mode`}
                  className="p-1.5 rounded-xl btn-3d btn-3d-slate"
                >
                  {theme === 'dark' ? <Sun className="w-4 h-4 text-amber-300" /> : <Moon className="w-4 h-4 text-indigo-600" />}
                </button>
              )}
              <span className="px-2.5 py-1 rounded-full bg-indigo-500/20 text-indigo-300 text-xs font-semibold">
                SplitEx
              </span>
            </div>
          </div>

          <h1 className="text-2xl font-bold text-white mb-1">
            {isPersonalInvite ? 'Join SplitEx Group' : 'SplitEx Expense Splitter'}
          </h1>
          <p className="text-sm text-slate-400 mb-5">
            {isPersonalInvite
              ? 'Sign in or create your account to join the invited group.'
              : 'Track shared expenses and settle balances cleanly.'}
          </p>

          {inviteExpired && (
            <div className="mb-4 p-3 rounded-xl bg-rose-500/15 border border-rose-500/30 text-rose-200 text-xs">
              This invite link has expired or is invalid. You can still sign in below.
            </div>
          )}

          {/* In personalized invite link: ONLY Sign In | New User (no Super Admin) */}
          <div className="flex gap-1.5 tab-track bg-slate-800/80 p-1 rounded-xl mb-5 border border-slate-700/60">
            <button
              type="button"
              onClick={() => setAuthTab('login')}
              className={`flex-1 py-2 rounded-lg text-xs font-bold transition ${
                authTab === 'login' ? 'btn-3d btn-3d-indigo text-white' : 'text-slate-300 hover:bg-indigo-500/10'
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => setAuthTab('register')}
              className={`flex-1 py-2 rounded-lg text-xs font-bold transition ${
                authTab === 'register'
                  ? 'btn-3d btn-3d-indigo text-white'
                  : 'text-slate-300 hover:bg-indigo-500/10'
              }`}
            >
              New User
            </button>
            {!isPersonalInvite && (
              <>
                <button
                  type="button"
                  onClick={() => setAuthTab('forgot')}
                  className={`flex-1 py-2 rounded-lg text-xs font-bold transition ${
                    authTab === 'forgot'
                      ? 'btn-3d btn-3d-indigo text-white'
                      : 'text-slate-300 hover:bg-indigo-500/10'
                  }`}
                >
                  Reset
                </button>
                <button
                  type="button"
                  onClick={() => setAuthTab('superadmin')}
                  className={`flex-1 py-2 rounded-lg text-xs font-bold transition ${
                    authTab === 'superadmin'
                      ? 'btn-3d btn-3d-indigo text-white'
                      : 'text-slate-300 hover:bg-indigo-500/10'
                  }`}
                >
                  Admin
                </button>
              </>
            )}
          </div>

          {sessionNotice && !authErr && (
            <div className="mb-4 p-3 rounded-xl bg-amber-500/15 border border-amber-500/30 text-amber-200 text-xs">
              {sessionNotice}
            </div>
          )}
          {authErr && (
            <div className="mb-4 p-3 rounded-xl bg-rose-500/15 border border-rose-500/30 text-rose-200 text-xs flex items-center gap-2">
              <AlertCircle className="w-4 h-4 shrink-0" /> {authErr}
            </div>
          )}
          {authMsg && (
            <div className="mb-4 p-3 rounded-xl bg-emerald-500/15 border border-emerald-500/30 text-emerald-200 text-xs">
              {authMsg}
            </div>
          )}

          <form onSubmit={handleAuthSubmit} className="space-y-4">
            {authTab === 'superadmin' ? (
              <div>
                <label className="block text-xs text-slate-400 mb-1">Super Admin Password</label>
                <input
                  type="password"
                  required
                  value={saPassword}
                  onChange={(e) => setSaPassword(e.target.value)}
                  placeholder="Enter Super Admin password"
                  className="w-full px-3.5 py-2.5 rounded-xl bg-slate-800 border border-slate-700 text-white text-sm focus:outline-none focus:border-indigo-500"
                />
              </div>
            ) : (
              <>
                {authTab === 'register' && (
                  <div>
                    <label className="block text-xs text-slate-400 mb-1">Full Name</label>
                    <input
                      type="text"
                      required
                      value={name}
                      onChange={(e) => setName(e.target.value)}
                      placeholder="Your name"
                      className="w-full px-3.5 py-2.5 rounded-xl bg-slate-800 border border-slate-700 text-white text-sm focus:outline-none focus:border-indigo-500"
                    />
                  </div>
                )}

                <div>
                  <label className="block text-xs text-slate-400 mb-1">Email</label>
                  <input
                    type="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="you@example.com"
                    className="w-full px-3.5 py-2.5 rounded-xl bg-slate-800 border border-slate-700 text-white text-sm focus:outline-none focus:border-indigo-500"
                  />
                </div>

                {authTab !== 'forgot' && (
                  <div>
                    <label className="block text-xs text-slate-400 mb-1">Password</label>
                    <input
                      type="password"
                      required
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder="••••••••"
                      className="w-full px-3.5 py-2.5 rounded-xl bg-slate-800 border border-slate-700 text-white text-sm focus:outline-none focus:border-indigo-500"
                    />
                  </div>
                )}

                {authTab === 'register' && (
                  <div>
                    <label className="block text-xs text-slate-400 mb-1">
                      UPI ID {isPersonalInvite ? '(Mandatory)' : '(Optional)'}
                    </label>
                    <input
                      type="text"
                      required={isPersonalInvite}
                      value={upiId}
                      onChange={(e) => setUpiId(e.target.value)}
                      placeholder="e.g. name@okaxis"
                      className="w-full px-3.5 py-2.5 rounded-xl bg-slate-800 border border-slate-700 text-white text-sm focus:outline-none focus:border-indigo-500"
                    />
                  </div>
                )}

                {authTab === 'forgot' && resetToken && (
                  <>
                    <div>
                      <label className="block text-xs text-slate-400 mb-1">Reset Token</label>
                      <input
                        type="text"
                        required
                        value={resetToken}
                        onChange={(e) => setResetToken(e.target.value)}
                        className="w-full px-3.5 py-2.5 rounded-xl bg-slate-800 border border-slate-700 text-white text-sm"
                      />
                    </div>
                    <div>
                      <label className="block text-xs text-slate-400 mb-1">New Password</label>
                      <input
                        type="password"
                        required
                        value={newPassword}
                        onChange={(e) => setNewPassword(e.target.value)}
                        className="w-full px-3.5 py-2.5 rounded-xl bg-slate-800 border border-slate-700 text-white text-sm"
                      />
                    </div>
                  </>
                )}
              </>
            )}

            <button
              type="submit"
              disabled={authBusy}
              className="w-full py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 font-semibold text-sm text-white transition"
            >
              {authBusy
                ? 'Please wait...'
                : authTab === 'login'
                ? 'Sign In'
                : authTab === 'register'
                ? 'Create Account'
                : authTab === 'superadmin'
                ? 'Sign In as Super Admin'
                : resetToken
                ? 'Reset Password'
                : 'Generate Reset Token'}
            </button>
          </form>
        </div>
      </div>
    );
  }

  // --- AUTHENTICATED SPLITEX WORKSPACE ---
  const g = groupDetail?.group;
  const members = groupDetail?.members || [];
  const expenses = groupDetail?.expenses || [];
  const transfers = groupDetail?.transfers || [];
  const myMemberIds = groupDetail?.current_user_member_ids || [];
  const permissions = groupDetail?.permissions || {};
  const isCreatorOrSa = Boolean(groupDetail?.is_creator_or_sa);
  const canManageRoles = Boolean(permissions.can_manage_roles || isCreatorOrSa);
  const canAddExpense = Boolean(permissions.can_add_expense ?? !g?.is_frozen);
  const canEditExpense = Boolean(permissions.can_edit_expense ?? !g?.is_frozen);

  const readonlyUrl = groupDetail?.readonly_link
    ? `${window.location.origin}${window.location.pathname}?splitex_invite=${groupDetail.readonly_link}`
    : '';

  return (
    <div className="min-h-screen futuristic-canvas cyber-grid futuristic-shell text-slate-100">
      {/* Top Navbar */}
      <header className="sticky top-0 z-30 bg-slate-950/75 backdrop-blur-xl border-b border-white/10">
        <div className="max-w-6xl mx-auto px-4 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <button
              onClick={onBackToBudget}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl btn-3d btn-3d-slate text-xs font-semibold text-slate-200"
            >
              <ArrowLeft className="w-3.5 h-3.5" /> Budget Tracker
            </button>
            <h1 className="text-lg font-extrabold text-white tracking-tight">SplitEx</h1>
          </div>

          <div className="flex items-center gap-2.5">
            <span className="text-xs text-slate-400 hidden sm:inline">
              {user.name || user.email}
            </span>
            <button
              onClick={() => setShowCreateGroup(true)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl btn-3d btn-3d-indigo text-xs font-bold"
            >
              <Plus className="w-3.5 h-3.5" /> New Group
            </button>
            {toggleTheme && (
              <button
                type="button"
                onClick={toggleTheme}
                title={`Switch to ${theme === 'dark' ? 'Light' : 'Dark'} Mode`}
                className="p-2 rounded-xl btn-3d btn-3d-slate"
              >
                {theme === 'dark' ? <Sun className="w-4 h-4 text-amber-300" /> : <Moon className="w-4 h-4 text-indigo-400" />}
              </button>
            )}
            <button
              onClick={handleLogout}
              className="p-2 rounded-xl btn-3d btn-3d-rose"
              title="Sign Out"
            >
              <LogOut className="w-4 h-4" />
            </button>
          </div>
        </div>
      </header>

      <main className="max-w-6xl mx-auto px-4 py-6 space-y-6">
        {banner.text && (
          <div
            className={`p-3.5 rounded-xl text-sm border flex items-center justify-between ${
              banner.type === 'error'
                ? 'bg-rose-500/15 border-rose-500/30 text-rose-200'
                : 'bg-emerald-500/15 border-emerald-500/30 text-emerald-200'
            }`}
          >
            <span>{banner.text}</span>
            <button onClick={() => setBanner({ type: '', text: '' })}>
              <X className="w-4 h-4" />
            </button>
          </div>
        )}

        {/* Group Selector Strip */}
        <div className="flex flex-wrap items-center gap-2">
          {loadingGroups ? (
            <span className="text-xs text-slate-400">Loading groups...</span>
          ) : groups.length === 0 ? (
            <div className="w-full p-8 text-center bg-slate-900/60 border border-slate-800 rounded-2xl">
              <p className="text-slate-400 text-sm mb-3">No SplitEx groups yet.</p>
              <button
                onClick={() => setShowCreateGroup(true)}
                className="px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-sm font-semibold text-white"
              >
                Create Your First Group
              </button>
            </div>
          ) : (
            groups.map((grp) => (
              <button
                key={grp.id}
                onClick={() => setSelectedGroupId(grp.id)}
                className={`px-4 py-2 rounded-xl text-sm font-medium border transition ${
                  selectedGroupId === grp.id
                    ? 'bg-indigo-600 border-indigo-500 text-white shadow'
                    : 'bg-slate-900 border-slate-800 text-slate-300 hover:bg-slate-800'
                }`}
              >
                {grp.title}
              </button>
            ))
          )}
        </div>

        {/* Active Group Content */}
        {g && (
          <>
            {/* Group Header Card */}
            <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-5 flex flex-wrap items-center justify-between gap-4">
              <div>
                <div className="flex items-center gap-2.5">
                  <span className="text-xs uppercase tracking-wider text-indigo-400 font-semibold">
                    Active Group
                  </span>
                  {g.is_frozen && (
                    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-amber-500/20 text-amber-300 text-xs font-medium">
                      <Lock className="w-3 h-3" /> Frozen
                    </span>
                  )}
                </div>
                <h2 className="text-2xl font-bold text-white mt-0.5">{g.title}</h2>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                {readonlyUrl && (
                  <button
                    onClick={async () => {
                      await navigator.clipboard.writeText(readonlyUrl);
                      setCopiedReadonly(true);
                      setTimeout(() => setCopiedReadonly(false), 2000);
                    }}
                    className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-xs font-medium text-slate-200 border border-slate-700"
                  >
                    {copiedReadonly ? (
                      <>
                        <Check className="w-3.5 h-3.5 text-emerald-400" /> Copied!
                      </>
                    ) : (
                      <>
                        <Link2 className="w-3.5 h-3.5 text-indigo-400" /> Read Only Link
                      </>
                    )}
                  </button>
                )}

                {isCreatorOrSa && (
                  <>
                    <button
                      onClick={handleToggleFreeze}
                      className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-amber-500/15 hover:bg-amber-500/25 text-xs font-medium text-amber-300 border border-amber-500/30"
                    >
                      {g.is_frozen ? (
                        <>
                          <Unlock className="w-3.5 h-3.5" /> Unfreeze
                        </>
                      ) : (
                        <>
                          <Lock className="w-3.5 h-3.5" /> Freeze Expenses
                        </>
                      )}
                    </button>
                    <button
                      onClick={handleDeleteGroup}
                      className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-rose-500/15 hover:bg-rose-500/25 text-xs font-medium text-rose-300 border border-rose-500/30"
                    >
                      <Trash2 className="w-3.5 h-3.5" /> Delete Group
                    </button>
                  </>
                )}
              </div>
            </div>

            {/* 3D Sub-navigation Tabs */}
            <div className="flex gap-2 card-3d p-1.5 rounded-2xl w-fit">
              <button
                onClick={() => setActiveTab('who_owes')}
                className={`px-4 py-2 rounded-xl text-sm font-bold flex items-center gap-2 btn-3d ${
                  activeTab === 'who_owes'
                    ? 'btn-3d-indigo text-white'
                    : 'text-slate-400 hover:text-white'
                }`}
              >
                <Wallet className="w-4 h-4" /> Who Owes Whom
              </button>
              <button
                onClick={() => setActiveTab('expenses')}
                className={`px-4 py-2 rounded-xl text-sm font-bold flex items-center gap-2 btn-3d ${
                  activeTab === 'expenses'
                    ? 'btn-3d-indigo text-white'
                    : 'text-slate-400 hover:text-white'
                }`}
              >
                <Receipt className="w-4 h-4" /> Expenses ({expenses.length})
              </button>
              <button
                onClick={() => setActiveTab('people')}
                className={`px-4 py-2 rounded-xl text-sm font-medium flex items-center gap-2 transition ${
                  activeTab === 'people'
                    ? 'bg-indigo-600 text-white'
                    : 'text-slate-400 hover:text-white'
                }`}
              >
                <Users className="w-4 h-4" /> People ({members.length})
              </button>
            </div>

            {loadingDetail ? (
              <div className="p-8 text-center text-slate-400 text-sm">Loading group data...</div>
            ) : (
              <>
                {/* TAB 1: WHO OWES WHOM */}
                {activeTab === 'who_owes' && (
                  <div className="space-y-3">
                    {transfers.length === 0 ? (
                      <div className="p-8 bg-slate-900/60 border border-slate-800 rounded-2xl text-center text-slate-400 text-sm">
                        All balances are settled!
                      </div>
                    ) : (
                      transfers.map((tr) => {
                        const pairKey = `${tr.from_id}_${tr.to_id}`;
                        const owed = Number(tr.remaining_amount ?? tr.amount ?? 0);
                        const isDebtor = myMemberIds.includes(tr.from_id);
                        const isCreditor = myMemberIds.includes(tr.to_id);
                        const isPending = tr.status === 'pending_verification';
                        const isReadOnlyAccess =
                          groupDetail?.access_level === 'read_only' ||
                          permissions.access_level === 'read_only';

                        return (
                          <div
                            key={pairKey}
                            className="bg-slate-900/80 border border-slate-800 rounded-2xl p-4 flex flex-col md:flex-row md:items-center justify-between gap-4"
                          >
                            <div>
                              <div className="text-base font-medium text-white">
                                <span className="text-rose-300 font-semibold">{tr.from_name}</span>{' '}
                                <span className="text-slate-400 text-sm">owes</span>{' '}
                                <span className="text-emerald-300 font-semibold">{tr.to_name}</span>
                              </div>
                              <div className="flex flex-wrap items-center gap-2 mt-1">
                                <span className="text-lg font-bold text-amber-300">
                                  {fmtINR(owed)}
                                </span>
                                {isPending && (
                                  <span className="px-2.5 py-0.5 rounded-full bg-amber-500/20 text-amber-300 text-xs font-medium">
                                    Pending Verification (
                                    {tr.pending_amount ? fmtINR(tr.pending_amount) : fmtINR(owed)})
                                  </span>
                                )}
                              </div>
                            </div>

                            <div className="flex flex-wrap items-center gap-2">
                              {/* Debtor Settle Up button (per individual creditor) */}
                              {isDebtor && !isReadOnlyAccess && (
                                <button
                                  disabled={isPending}
                                  onClick={() => openSettleModal(tr)}
                                  className="px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 disabled:bg-slate-800 disabled:text-slate-500 text-xs font-semibold text-white transition"
                                >
                                  {isPending ? 'Awaiting Verification' : 'Settle Up'}
                                </button>
                              )}

                              {/* Creditor Verification Actions: Verify | Partially Settled | Reject */}
                              {isCreditor && isPending && (
                                <div className="flex flex-wrap items-center gap-2">
                                  <button
                                    onClick={() => handleVerifyFull(tr)}
                                    className="inline-flex items-center gap-1 px-3 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-xs font-semibold text-white"
                                  >
                                    <CheckCircle2 className="w-3.5 h-3.5" /> Verify
                                  </button>
                                  <button
                                    onClick={() => {
                                      setPartialTargetKey(
                                        partialTargetKey === pairKey ? null : pairKey
                                      );
                                      setPartialAmountInput('');
                                    }}
                                    className="px-3 py-2 rounded-xl bg-amber-600 hover:bg-amber-500 text-xs font-semibold text-white"
                                  >
                                    Partially Settled
                                  </button>
                                  <button
                                    onClick={() => handleRejectSettlement(tr)}
                                    className="inline-flex items-center gap-1 px-3 py-2 rounded-xl bg-rose-600 hover:bg-rose-500 text-xs font-semibold text-white"
                                  >
                                    <XCircle className="w-3.5 h-3.5" /> Reject
                                  </button>
                                </div>
                              )}
                            </div>

                            {/* Inline Partially Settled Input */}
                            {isCreditor && isPending && partialTargetKey === pairKey && (
                              <div className="w-full md:w-auto flex items-center gap-2 pt-2 md:pt-0 border-t md:border-t-0 border-slate-800">
                                <input
                                  type="number"
                                  step="0.01"
                                  min="0.01"
                                  max={owed - 0.01}
                                  value={partialAmountInput}
                                  onChange={(e) => setPartialAmountInput(e.target.value)}
                                  placeholder={`< ${owed.toFixed(2)}`}
                                  className="w-36 px-3 py-1.5 rounded-xl bg-slate-800 border border-slate-700 text-white text-xs"
                                />
                                <button
                                  onClick={() => handleVerifyPartial(tr)}
                                  className="px-3 py-1.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-xs font-semibold text-white"
                                >
                                  Confirm
                                </button>
                              </div>
                            )}
                          </div>
                        );
                      })
                    )}
                  </div>
                )}

                {/* TAB 2: EXPENSES */}
                {activeTab === 'expenses' && (
                  <div className="space-y-4">
                    <div className="flex justify-between items-center">
                      <h3 className="text-base font-semibold text-white">Group Expenses</h3>
                      {canAddExpense && (
                        <button
                          onClick={openAddExpense}
                          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-xs font-semibold text-white"
                        >
                          <Plus className="w-3.5 h-3.5" /> Add Expense
                        </button>
                      )}
                    </div>

                    {expenses.length === 0 ? (
                      <div className="p-8 bg-slate-900/60 border border-slate-800 rounded-2xl text-center text-slate-400 text-sm">
                        No expenses recorded yet.
                      </div>
                    ) : (
                      <div className="space-y-2.5">
                        {expenses.map((ex) => (
                          <div
                            key={ex.id}
                            className="bg-slate-900/80 border border-slate-800 rounded-2xl p-4 flex items-center justify-between gap-4"
                          >
                            <div>
                              <div className="font-semibold text-white">{ex.reason}</div>
                              <div className="text-xs text-slate-400 mt-0.5">
                                {ex.expense_date} · Paid by{' '}
                                <span className="text-slate-200">{ex.paid_by_name}</span> · Split:{' '}
                                {ex.split_type || 'equal'}
                              </div>
                            </div>
                            <div className="flex items-center gap-3">
                              <span className="font-bold text-emerald-300">
                                {fmtINR(ex.amount)}
                              </span>
                              {canEditExpense && (
                                <div className="flex items-center gap-1">
                                  <button
                                    onClick={() => openEditExpense(ex)}
                                    className="p-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300"
                                  >
                                    <Edit3 className="w-3.5 h-3.5" />
                                  </button>
                                  <button
                                    onClick={() => handleDeleteExpense(ex.id)}
                                    className="p-2 rounded-lg bg-slate-800 hover:bg-rose-500/20 text-rose-300"
                                  >
                                    <Trash2 className="w-3.5 h-3.5" />
                                  </button>
                                </div>
                              )}
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}

                {/* TAB 3: PEOPLE (STRICT: NO upi_id DISPLAYED HERE) */}
                {activeTab === 'people' && (
                  <div className="space-y-6">
                    {canManageRoles && (
                      <form
                        onSubmit={handleAddMember}
                        className="bg-slate-900/80 border border-slate-800 rounded-2xl p-4 grid grid-cols-1 md:grid-cols-4 gap-3 items-end"
                      >
                        <div>
                          <label className="block text-xs text-slate-400 mb-1">Member Name</label>
                          <input
                            type="text"
                            required
                            value={memberName}
                            onChange={(e) => setMemberName(e.target.value)}
                            placeholder="e.g. Arun"
                            className="w-full px-3 py-2 rounded-xl bg-slate-800 border border-slate-700 text-white text-sm"
                          />
                        </div>
                        <div>
                          <label className="block text-xs text-slate-400 mb-1">
                            UPI ID (stored privately)
                          </label>
                          <input
                            type="text"
                            value={memberUpi}
                            onChange={(e) => setMemberUpi(e.target.value)}
                            placeholder="arun@okaxis"
                            className="w-full px-3 py-2 rounded-xl bg-slate-800 border border-slate-700 text-white text-sm"
                          />
                        </div>
                        <div>
                          <label className="block text-xs text-slate-400 mb-1">Role</label>
                          <select
                            value={memberRole}
                            onChange={(e) => setMemberRole(e.target.value)}
                            className="w-full px-3 py-2 rounded-xl bg-slate-800 border border-slate-700 text-white text-sm"
                          >
                            <option value="member">Member</option>
                            <option value="admin">Admin</option>
                            <option value="co_host">Co-Host / Co-Owner</option>
                          </select>
                        </div>
                        <button
                          type="submit"
                          className="inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-sm font-semibold text-white"
                        >
                          <UserPlus className="w-4 h-4" /> Add Person
                        </button>
                      </form>
                    )}

                    <div className="space-y-3">
                      {members.map((m) => (
                        <div
                          key={m.id}
                          className="bg-slate-900/80 border border-slate-800 rounded-2xl p-4 flex flex-col md:flex-row md:items-center justify-between gap-3"
                        >
                          <div>
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="font-semibold text-white">{m.name}</span>
                              {m.invited_email && (
                                <span className="text-xs text-indigo-300 bg-indigo-500/15 px-2 py-0.5 rounded-full">
                                  {m.invited_email}
                                </span>
                              )}
                              <span className="text-xs px-2 py-0.5 rounded-full bg-slate-800 text-slate-300 capitalize">
                                {(m.member_role || 'member').replace('_', ' ')}
                              </span>
                            </div>
                          </div>

                          {canManageRoles && (
                            <div className="flex flex-wrap items-center gap-2">
                              <select
                                value={m.member_role || 'member'}
                                onChange={(e) => handleRoleChange(m.id, e.target.value)}
                                className="px-2.5 py-1.5 rounded-xl bg-slate-800 border border-slate-700 text-xs text-slate-200"
                              >
                                <option value="member">Member</option>
                                <option value="admin">Admin</option>
                                <option value="co_host">Co-Host</option>
                              </select>

                              <select
                                value={m.access_level || 'edit_expense'}
                                onChange={(e) => handleAccessChange(m.id, e.target.value)}
                                className="px-2.5 py-1.5 rounded-xl bg-slate-800 border border-slate-700 text-xs text-slate-200"
                              >
                                <option value="read_only">Read Only</option>
                                <option value="add_expense">Add Expense Only</option>
                                <option value="edit_expense">Full Expense Access</option>
                              </select>

                              <button
                                onClick={() => {
                                  setInviteTarget(m);
                                  setInviteEmail(m.invited_email || '');
                                  setInviteMobile('');
                                  setGeneratedInviteUrl(
                                    m.invite_token
                                      ? `${window.location.origin}${window.location.pathname}?splitex_invite=${m.invite_token}`
                                      : ''
                                  );
                                }}
                                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-indigo-500/20 hover:bg-indigo-500/30 text-indigo-300 text-xs font-medium"
                              >
                                {m.invite_token ? (
                                  <>
                                    <RefreshCw className="w-3.5 h-3.5" /> Resend Link
                                  </>
                                ) : (
                                  <>
                                    <Send className="w-3.5 h-3.5" /> Send Link
                                  </>
                                )}
                              </button>

                              <button
                                onClick={() => handleDeleteMember(m.id)}
                                className="p-1.5 rounded-xl bg-rose-500/15 hover:bg-rose-500/25 text-rose-300"
                                title="Remove Member"
                              >
                                <Trash2 className="w-3.5 h-3.5" />
                              </button>
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </>
            )}
          </>
        )}
      </main>

      {/* CREATE GROUP MODAL */}
      {showCreateGroup && (
        <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4">
          <div className="w-full max-w-md bg-slate-900 border border-slate-800 rounded-2xl p-6 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-lg font-bold text-white">Create SplitEx Group</h3>
              <button onClick={() => setShowCreateGroup(false)}>
                <X className="w-5 h-5 text-slate-400" />
              </button>
            </div>
            <form onSubmit={handleCreateGroup} className="space-y-4">
              <div>
                <label className="block text-xs text-slate-400 mb-1">Group Name</label>
                <input
                  type="text"
                  required
                  value={newGroupTitle}
                  onChange={(e) => setNewGroupTitle(e.target.value)}
                  placeholder="e.g. Goa Trip"
                  className="w-full px-3.5 py-2.5 rounded-xl bg-slate-800 border border-slate-700 text-white text-sm"
                />
              </div>
              <label className="flex items-center gap-2.5 text-sm text-slate-200 cursor-pointer">
                <input
                  type="checkbox"
                  checked={joinAsMember}
                  onChange={(e) => setJoinAsMember(e.target.checked)}
                  className="rounded"
                />
                Also join this group as a participating member
              </label>
              {joinAsMember && (
                <div>
                  <label className="block text-xs text-slate-400 mb-1">
                    Your UPI ID (Required for members)
                  </label>
                  <input
                    type="text"
                    required
                    value={ownerUpiId}
                    onChange={(e) => setOwnerUpiId(e.target.value)}
                    placeholder="yourname@okaxis"
                    className="w-full px-3.5 py-2.5 rounded-xl bg-slate-800 border border-slate-700 text-white text-sm"
                  />
                </div>
              )}
              <button
                type="submit"
                className="w-full py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-sm font-semibold text-white"
              >
                Create Group
              </button>
            </form>
          </div>
        </div>
      )}

      {/* INVITE LINK MODAL */}
      {inviteTarget && (
        <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4">
          <div className="w-full max-w-md bg-slate-900 border border-slate-800 rounded-2xl p-6 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-lg font-bold text-white">Invite {inviteTarget.name}</h3>
              <button onClick={() => setInviteTarget(null)}>
                <X className="w-5 h-5 text-slate-400" />
              </button>
            </div>
            <form onSubmit={handleSendInvite} className="space-y-3">
              <div>
                <label className="block text-xs text-slate-400 mb-1">Email</label>
                <input
                  type="email"
                  required
                  value={inviteEmail}
                  onChange={(e) => setInviteEmail(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl bg-slate-800 border border-slate-700 text-white text-sm"
                />
              </div>
              <div>
                <label className="block text-xs text-slate-400 mb-1">Mobile (Optional)</label>
                <input
                  type="text"
                  value={inviteMobile}
                  onChange={(e) => setInviteMobile(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl bg-slate-800 border border-slate-700 text-white text-sm"
                />
              </div>
              <button
                type="submit"
                className="w-full py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-sm font-semibold text-white"
              >
                Generate Personal Invite Link
              </button>
            </form>

            {generatedInviteUrl && (
              <div className="p-3 rounded-xl bg-slate-800 border border-slate-700 space-y-2">
                <div className="text-xs text-slate-400 break-all">{generatedInviteUrl}</div>
                <button
                  onClick={async () => {
                    await navigator.clipboard.writeText(generatedInviteUrl);
                    flash('success', 'Invite link copied!');
                  }}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-700 hover:bg-slate-600 text-xs text-white"
                >
                  <Copy className="w-3.5 h-3.5" /> Copy Link
                </button>
              </div>
            )}
          </div>
        </div>
      )}

      {/* EXPENSE ADD / EDIT MODAL */}
      {showExpenseModal && (
        <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4">
          <div className="w-full max-w-md bg-slate-900 border border-slate-800 rounded-2xl p-6 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-lg font-bold text-white">
                {editingExpense ? 'Edit Expense' : 'Add Expense'}
              </h3>
              <button onClick={() => setShowExpenseModal(false)}>
                <X className="w-5 h-5 text-slate-400" />
              </button>
            </div>
            <form onSubmit={handleSaveExpense} className="space-y-3">
              <div>
                <label className="block text-xs text-slate-400 mb-1">Date</label>
                <input
                  type="date"
                  required
                  value={expDate}
                  onChange={(e) => setExpDate(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl bg-slate-800 border border-slate-700 text-white text-sm"
                />
              </div>
              <div>
                <label className="block text-xs text-slate-400 mb-1">Description</label>
                <input
                  type="text"
                  required
                  value={expReason}
                  onChange={(e) => setExpReason(e.target.value)}
                  placeholder="Dinner, Cab, Hotel..."
                  className="w-full px-3 py-2 rounded-xl bg-slate-800 border border-slate-700 text-white text-sm"
                />
              </div>
              <div>
                <label className="block text-xs text-slate-400 mb-1">Amount (₹)</label>
                <input
                  type="number"
                  step="0.01"
                  min="0.01"
                  required
                  value={expAmount}
                  onChange={(e) => setExpAmount(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl bg-slate-800 border border-slate-700 text-white text-sm"
                />
              </div>
              <div>
                <label className="block text-xs text-slate-400 mb-1">Paid By</label>
                <select
                  value={expPaidBy}
                  onChange={(e) => setExpPaidBy(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl bg-slate-800 border border-slate-700 text-white text-sm"
                >
                  {members.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.name}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs text-slate-400 mb-1">Split Type</label>
                <select
                  value={expSplitType}
                  onChange={(e) => setExpSplitType(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl bg-slate-800 border border-slate-700 text-white text-sm"
                >
                  <option value="equal">Split Equally (All Members)</option>
                  <option value="custom">Custom Members</option>
                </select>
              </div>
              {expSplitType === 'custom' && (
                <div className="space-y-1.5 max-h-36 overflow-y-auto p-2 rounded-xl bg-slate-800/60 border border-slate-700">
                  {members.map((m) => (
                    <label key={m.id} className="flex items-center gap-2 text-xs text-slate-200">
                      <input
                        type="checkbox"
                        checked={expMemberIds.includes(m.id)}
                        onChange={(e) => {
                          if (e.target.checked) setExpMemberIds([...expMemberIds, m.id]);
                          else setExpMemberIds(expMemberIds.filter((id) => id !== m.id));
                        }}
                      />
                      {m.name}
                    </label>
                  ))}
                </div>
              )}
              <button
                type="submit"
                className="w-full py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-sm font-semibold text-white"
              >
                {editingExpense ? 'Update Expense' : 'Save Expense'}
              </button>
            </form>
          </div>
        </div>
      )}

      {/* SETTLE UP MODAL (Online Disabled Coming Soon; Offline -> UPI Copy / Cash) */}
      {settleTarget && (
        <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4">
          <div className="w-full max-w-md bg-slate-900 border border-slate-800 rounded-2xl p-6 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-lg font-bold text-white">Settle Up with {settleTarget.to_name}</h3>
              <button onClick={() => setSettleTarget(null)}>
                <X className="w-5 h-5 text-slate-400" />
              </button>
            </div>

            <div className="p-3 rounded-xl bg-slate-800/80 border border-slate-700 text-sm">
              Owed Balance:{' '}
              <span className="font-bold text-amber-300">
                {fmtINR(settleTarget.remaining_amount ?? settleTarget.amount)}
              </span>
            </div>

            <div>
              <label className="block text-xs text-slate-400 mb-1">Amount Paying (₹)</label>
              <input
                type="number"
                step="0.01"
                min="0.01"
                value={settleAmount}
                onChange={(e) => setSettleAmount(e.target.value)}
                className="w-full px-3.5 py-2.5 rounded-xl bg-slate-800 border border-slate-700 text-white text-sm"
              />
            </div>

            {!settleChannel && (
              <div className="grid grid-cols-2 gap-3">
                <button
                  disabled
                  className="p-3 rounded-xl bg-slate-800/40 border border-slate-700/50 text-slate-500 text-xs font-semibold cursor-not-allowed text-center"
                >
                  Online Payment
                  <span className="block text-[10px] font-normal mt-0.5 text-slate-500">
                    Coming Soon
                  </span>
                </button>
                <button
                  onClick={() => setSettleChannel('offline')}
                  className="p-3 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold text-center"
                >
                  Offline Payment
                  <span className="block text-[10px] font-normal mt-0.5 text-indigo-200">
                    UPI / Cash
                  </span>
                </button>
              </div>
            )}

            {settleChannel === 'offline' && !offlineSubMethod && (
              <div className="space-y-2">
                <div className="text-xs text-slate-400">Select Offline Payment Method:</div>
                <div className="grid grid-cols-2 gap-3">
                  <button
                    onClick={() => setOfflineSubMethod('upi')}
                    className="py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-xs font-semibold text-white"
                  >
                    UPI
                  </button>
                  <button
                    onClick={() => handleSubmitOfflineSettlement('offline_cash')}
                    className="py-2.5 rounded-xl bg-amber-600 hover:bg-amber-500 text-xs font-semibold text-white"
                  >
                    Cash (Submit)
                  </button>
                </div>
              </div>
            )}

            {settleChannel === 'offline' && offlineSubMethod === 'upi' && (
              <div className="space-y-3 p-4 rounded-xl bg-slate-800/80 border border-slate-700">
                <div className="text-xs text-slate-400">
                  Creditor UPI ID ({settleTarget.to_name}):
                </div>
                {settleTarget.to_upi_id ? (
                  <div className="flex items-center justify-between gap-2 p-2.5 rounded-xl bg-slate-900 border border-slate-700">
                    <span className="font-mono text-sm text-emerald-300 break-all">
                      {settleTarget.to_upi_id}
                    </span>
                    <button
                      onClick={() => handleCopyCreditorUpi(settleTarget.to_upi_id)}
                      className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-white shrink-0"
                    >
                      {copiedUpi ? (
                        <>
                          <Check className="w-3.5 h-3.5 text-emerald-400" /> Copied!
                        </>
                      ) : (
                        <>
                          <Copy className="w-3.5 h-3.5" /> Copy
                        </>
                      )}
                    </button>
                  </div>
                ) : (
                  <div className="text-xs text-amber-300">
                    UPI ID not provided by this user.
                  </div>
                )}

                <button
                  onClick={() => handleSubmitOfflineSettlement('offline_upi')}
                  className="w-full py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-xs font-semibold text-white"
                >
                  Mark UPI Payment as Sent
                </button>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
