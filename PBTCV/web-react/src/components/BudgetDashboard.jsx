import React, { useState, useEffect, useCallback } from 'react';
import {
  Wallet, Target, Receipt, BarChart3, IndianRupee, Bot, Send,
  LogOut, Sparkles, Plus, Trash2, Copy, RefreshCw, Users, Shield, X, ChevronDown, ChevronRight
} from 'lucide-react';
import {
  api, fmtINR, MONTH_NAMES, DEFAULT_SUBCATEGORIES, PAYMENT_MODES
} from '../api/client';

const CUSTOM_SUBCAT = '➕ Add Custom Subcategory...';
const CUSTOM_PD = '➕ Add Custom Payment Details...';

export default function BudgetDashboard({ user, onLogout, onOpenSplitEx }) {
  const isSuperAdmin = user?.role === 'superadmin';
  const isAdmin = user?.role === 'admin';

  const now = new Date();
  const [year, setYear] = useState(now.getFullYear());
  const [month, setMonth] = useState(now.getMonth() + 1);
  const [activeTab, setActiveTab] = useState(isSuperAdmin ? 'superadmin' : 'expenses');

  const [incomes, setIncomes] = useState([]);
  const [allocations, setAllocations] = useState([]);
  const [expenses, setExpenses] = useState([]);
  const [subcatOptions, setSubcatOptions] = useState([...DEFAULT_SUBCATEGORIES, CUSTOM_SUBCAT]);
  const [pdOptions, setPdOptions] = useState([CUSTOM_PD]);
  const [balanceSheet, setBalanceSheet] = useState({ is_admin: isAdmin, members: [] });
  const [loading, setLoading] = useState(false);

  // Forms
  const [incDate, setIncDate] = useState(now.toISOString().slice(0, 10));
  const [incSource, setIncSource] = useState('');
  const [incAmount, setIncAmount] = useState('');

  const [allocCat, setAllocCat] = useState('');
  const [allocAmt, setAllocAmt] = useState('');

  const [expDate, setExpDate] = useState(now.toISOString().slice(0, 10));
  const [expCat, setExpCat] = useState('');
  const [expSubcat, setExpSubcat] = useState(DEFAULT_SUBCATEGORIES[0]);
  const [expCustomSubcat, setExpCustomSubcat] = useState('');
  const [expPayMode, setExpPayMode] = useState(PAYMENT_MODES[0]);
  const [expPayDetails, setExpPayDetails] = useState(CUSTOM_PD);
  const [expCustomPd, setExpCustomPd] = useState('');
  const [expSpendType, setExpSpendType] = useState('Necessary');
  const [expAmt, setExpAmt] = useState('');
  const [expComment, setExpComment] = useState('');
  const [expSearch, setExpSearch] = useState('');

  // Balance Sheet UI state
  const [expandedMembers, setExpandedMembers] = useState({});
  const [bsSelectedYear, setBsSelectedYear] = useState({});
  const [bsSelectedMonth, setBsSelectedMonth] = useState({});
  const [bsShowCum, setBsShowCum] = useState({});

  // Family Members (Admin)
  const [familyMembers, setFamilyMembers] = useState([]);
  const [newMemName, setNewMemName] = useState('');
  const [newMemEmail, setNewMemEmail] = useState('');
  const [newMemRel, setNewMemRel] = useState('Spouse');
  const [lastInviteToken, setLastInviteToken] = useState('');

  // SuperAdmin
  const [saHouseholds, setSaHouseholds] = useState([]);

  // Chatbot & Telegram Modals
  const [chatOpen, setChatOpen] = useState(false);
  const [chatMsgs, setChatMsgs] = useState([
    { role: 'bot', text: 'Hi! Ask me anything about your spending, allocations, or budget insights.' },
  ]);
  const [chatInput, setChatInput] = useState('');
  const [chatBusy, setChatBusy] = useState(false);

  const [tgOpen, setTgOpen] = useState(false);
  const [tgStatus, setTgStatus] = useState(null);
  const [tgLinkInfo, setTgLinkInfo] = useState(null);

  const [toast, setToast] = useState(null);
  const notify = (msg, type = 'success') => {
    setToast({ msg, type });
    setTimeout(() => setToast(null), 3500);
  };

  const loadAll = useCallback(async () => {
    if (isSuperAdmin) {
      setLoading(true);
      try {
        const res = await api.get('/api/admin/households');
        setSaHouseholds(res.data?.data || []);
      } catch (e) {
        console.error(e);
      } finally {
        setLoading(false);
      }
      return;
    }

    setLoading(true);
    try {
      const [incR, allocR, expR, subR, pdR, bsR] = await Promise.all([
        api.get(`/api/income/${user.id}`, { params: { year, month } }),
        api.get(`/api/allocations/${user.id}`, { params: { year, month } }),
        api.get(`/api/expenses/${user.id}`, { params: { year, month } }),
        api.get(`/api/expenses/subcategories/${user.id}`).catch(() => ({ data: { data: DEFAULT_SUBCATEGORIES } })),
        api.get(`/api/expenses/payment-details/${user.id}`).catch(() => ({ data: { data: [] } })),
        api.get(`/api/balance-sheet/${user.id}`).catch(() => ({ data: { data: { is_admin: isAdmin, members: [] } } })),
      ]);

      setIncomes(incR.data?.data || []);
      const allocList = allocR.data?.data || [];
      setAllocations(allocList);
      if (allocList.length > 0 && !expCat) {
        setExpCat(allocList[0].Category || allocList[0].category || '');
      }
      setExpenses(expR.data?.data || []);

      const subs = subR.data?.data || DEFAULT_SUBCATEGORIES;
      setSubcatOptions([...subs, CUSTOM_SUBCAT]);

      const pds = pdR.data?.data || [];
      setPdOptions([...pds, CUSTOM_PD]);
      if (pds.length > 0 && expPayDetails === CUSTOM_PD) {
        setExpPayDetails(pds[0]);
      }

      const bsData = bsR.data?.data || { is_admin: isAdmin, members: [] };
      setBalanceSheet(bsData);
      if ((bsData.members || []).length > 0) {
        const selfM = bsData.members.find((m) => m.is_self) || bsData.members[0];
        setExpandedMembers((prev) => (Object.keys(prev).length === 0 ? { [selfM.user_id]: true } : prev));
      }

      if (isAdmin && user.household_id) {
        const memR = await api.get(`/api/households/${user.household_id}/members`).catch(() => ({ data: { data: [] } }));
        setFamilyMembers(memR.data?.data || []);
      }
    } catch (e) {
      console.error(e);
    } finally {
      setLoading(false);
    }
  }, [user.id, user.household_id, isAdmin, isSuperAdmin, year, month]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleAddIncome = async (e) => {
    e.preventDefault();
    try {
      await api.post('/api/income', {
        user_id: user.id,
        date: incDate,
        source: incSource.trim(),
        amount: parseFloat(incAmount),
      });
      setIncSource('');
      setIncAmount('');
      notify('Income added!');
      loadAll();
    } catch (err) {
      notify(err.response?.data?.detail || 'Failed to add income', 'error');
    }
  };

  const handleAddAllocation = async (e) => {
    e.preventDefault();
    try {
      await api.post('/api/allocations', {
        user_id: user.id,
        category: allocCat.trim(),
        allocated_amount: parseFloat(allocAmt),
        year,
        month,
      });
      setAllocCat('');
      setAllocAmt('');
      notify('Allocation added!');
      loadAll();
    } catch (err) {
      notify(err.response?.data?.detail || 'Failed to add allocation', 'error');
    }
  };

  const handleCopyPrevAllocations = async () => {
    const prevMonth = month === 1 ? 12 : month - 1;
    const prevYear = month === 1 ? year - 1 : year;
    try {
      await api.post('/api/allocations/copy', {
        user_id: user.id,
        from_year: prevYear,
        from_month: prevMonth,
        to_year: year,
        to_month: month,
      });
      notify(`Copied allocations from ${MONTH_NAMES[prevMonth]} ${prevYear}!`);
      loadAll();
    } catch (err) {
      notify(err.response?.data?.detail || 'Nothing to copy from previous month', 'error');
    }
  };

  const handleRecalculateAllocations = async () => {
    try {
      await api.post('/api/admin/recalculate-allocations');
      notify('Recalculated allocation spent amounts!');
      loadAll();
    } catch (err) {
      notify('Failed to recalculate', 'error');
    }
  };

  const handleAddExpense = async (e) => {
    e.preventDefault();
    const finalSub = expSubcat === CUSTOM_SUBCAT ? expCustomSubcat.trim() : expSubcat;
    const finalPd = expPayDetails === CUSTOM_PD ? expCustomPd.trim() : expPayDetails;
    if (!expCat) {
      notify('Please create an Allocation category first.', 'error');
      return;
    }
    if (!finalSub) {
      notify('Please enter a custom subcategory.', 'error');
      return;
    }
    if (finalSub === 'Others' && !expComment.trim()) {
      notify('Comment is required when subcategory is Others.', 'error');
      return;
    }
    try {
      await api.post('/api/expenses', {
        user_id: user.id,
        date: expDate,
        category: expCat,
        subcategory: finalSub,
        amount: parseFloat(expAmt),
        comment: expComment.trim() || null,
        payment_mode: expPayMode,
        payment_details: finalPd || null,
        spend_type: expSpendType,
      });
      setExpAmt('');
      setExpComment('');
      setExpCustomSubcat('');
      setExpCustomPd('');
      notify('Expense added!');
      loadAll();
    } catch (err) {
      notify(err.response?.data?.detail || 'Failed to add expense', 'error');
    }
  };

  const handleAddFamilyMember = async (e) => {
    e.preventDefault();
    try {
      const res = await api.post(`/api/households/${user.household_id}/members`, {
        name: newMemName.trim(),
        email: newMemEmail.trim(),
        relationship: newMemRel,
      });
      setLastInviteToken(res.data?.data?.invite_token || '');
      setNewMemName('');
      setNewMemEmail('');
      notify('Member invited!');
      loadAll();
    } catch (err) {
      notify(err.response?.data?.detail || 'Failed to invite member', 'error');
    }
  };

  const handleSendChat = async (e) => {
    e.preventDefault();
    const q = chatInput.trim();
    if (!q || chatBusy) return;
    setChatMsgs((prev) => [...prev, { role: 'user', text: q }]);
    setChatInput('');
    setChatBusy(true);
    try {
      const res = await api.post('/api/chatbot', { query: q });
      setChatMsgs((prev) => [...prev, { role: 'bot', text: res.data?.data?.answer || 'No response.' }]);
    } catch (err) {
      setChatMsgs((prev) => [...prev, { role: 'bot', text: err.response?.data?.detail || 'AI unavailable right now.' }]);
    } finally {
      setChatBusy(false);
    }
  };

  const openTelegramModal = async () => {
    setTgOpen(true);
    try {
      const res = await api.get('/api/telegram/status');
      setTgStatus(res.data);
    } catch {
      setTgStatus(null);
    }
  };

  const totalIncome = incomes.reduce((s, r) => s + (Number(r.Amount ?? r.amount) || 0), 0);
  const totalAllocated = allocations.reduce((s, r) => s + (Number(r['Allocated Amount'] ?? r.allocated_amount) || 0), 0);
  const totalSpent = allocations.reduce((s, r) => s + (Number(r['Spent Amount'] ?? r.spent_amount) || 0), 0);
  const totalBalance = totalAllocated - totalSpent;

  const necessaryTotal = expenses
    .filter((x) => (x.Spend_Type || x.spend_type || 'Necessary') === 'Necessary')
    .reduce((s, x) => s + (Number(x.Amount ?? x.amount) || 0), 0);
  const unnecessaryTotal = expenses
    .filter((x) => (x.Spend_Type || x.spend_type) === 'Unnecessary')
    .reduce((s, x) => s + (Number(x.Amount ?? x.amount) || 0), 0);

  const filteredExpenses = expenses.filter((x) => {
    if (!expSearch.trim()) return true;
    const q = expSearch.toLowerCase();
    return (
      String(x.Category || x.category || '').toLowerCase().includes(q) ||
      String(x.Subcategory || x.subcategory || '').toLowerCase().includes(q) ||
      String(x.Comment || x.comment || '').toLowerCase().includes(q) ||
      String(x.Payment_Details || x.payment_details || '').toLowerCase().includes(q)
    );
  });

  return (
    <div className="min-h-screen bg-slate-50">
      {/* Toast */}
      {toast && (
        <div
          className={`fixed top-4 right-4 z-50 px-4 py-3 rounded-xl shadow-lg text-sm font-semibold text-white ${
            toast.type === 'error' ? 'bg-rose-600' : 'bg-emerald-600'
          }`}
        >
          {toast.msg}
        </div>
      )}

      {/* Top Navbar */}
      <header className="sticky top-0 z-30 bg-white/90 backdrop-blur border-b border-slate-200">
        <div className="max-w-7xl mx-auto px-4 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-emerald-500 to-teal-600 text-white flex items-center justify-center shadow">
              <Wallet className="w-5 h-5" />
            </div>
            <div>
              <h1 className="font-bold text-slate-900 leading-tight">Family Budget Tracker</h1>
              <p className="text-xs text-slate-500">
                {user?.full_name || user?.email} • <span className="capitalize font-semibold text-emerald-700">{user?.role}</span>
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {!isSuperAdmin && (
              <div className="flex items-center gap-1.5 bg-slate-100 px-2.5 py-1.5 rounded-xl">
                <select
                  value={month}
                  onChange={(e) => setMonth(Number(e.target.value))}
                  className="bg-transparent text-sm font-semibold text-slate-800 outline-none"
                >
                  {MONTH_NAMES.slice(1).map((m, idx) => (
                    <option key={m} value={idx + 1}>{m}</option>
                  ))}
                </select>
                <select
                  value={year}
                  onChange={(e) => setYear(Number(e.target.value))}
                  className="bg-transparent text-sm font-semibold text-slate-800 outline-none"
                >
                  {[now.getFullYear() - 1, now.getFullYear(), now.getFullYear() + 1].map((y) => (
                    <option key={y} value={y}>{y}</option>
                  ))}
                </select>
              </div>
            )}

            {!isSuperAdmin && (
              <>
                <button
                  onClick={() => setChatOpen(!chatOpen)}
                  className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-indigo-50 text-indigo-700 hover:bg-indigo-100 text-xs font-semibold transition"
                >
                  <Bot className="w-4 h-4" />
                  <span>AI Assistant</span>
                </button>
                <button
                  onClick={openTelegramModal}
                  className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-sky-50 text-sky-700 hover:bg-sky-100 text-xs font-semibold transition"
                >
                  <Send className="w-4 h-4" />
                  <span>Telegram</span>
                </button>
              </>
            )}

            <button
              onClick={onOpenSplitEx}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-gradient-to-r from-teal-600 to-emerald-600 text-white text-xs font-semibold shadow-sm hover:brightness-105 transition"
            >
              <Sparkles className="w-4 h-4" />
              <span>SplitEx</span>
            </button>

            <button
              onClick={onLogout}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-rose-50 text-rose-700 hover:bg-rose-100 text-xs font-semibold transition"
            >
              <LogOut className="w-4 h-4" />
              <span>Logout</span>
            </button>
          </div>
        </div>
      </header>

      <main className="max-w-7xl mx-auto px-4 py-6">
        {/* KPI Strip */}
        {!isSuperAdmin && (
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
            <div className="bg-white rounded-2xl p-4 border border-slate-200 shadow-sm">
              <p className="text-xs font-semibold text-slate-500 uppercase">Income ({MONTH_NAMES[month]})</p>
              <p className="text-2xl font-extrabold text-emerald-600 mt-1">{fmtINR(totalIncome)}</p>
            </div>
            <div className="bg-white rounded-2xl p-4 border border-slate-200 shadow-sm">
              <p className="text-xs font-semibold text-slate-500 uppercase">Allocated</p>
              <p className="text-2xl font-extrabold text-indigo-600 mt-1">{fmtINR(totalAllocated)}</p>
            </div>
            <div className="bg-white rounded-2xl p-4 border border-slate-200 shadow-sm">
              <p className="text-xs font-semibold text-slate-500 uppercase">Spent</p>
              <p className="text-2xl font-extrabold text-rose-600 mt-1">{fmtINR(totalSpent)}</p>
            </div>
            <div className="bg-white rounded-2xl p-4 border border-slate-200 shadow-sm">
              <p className="text-xs font-semibold text-slate-500 uppercase">Remaining Balance</p>
              <p className={`text-2xl font-extrabold mt-1 ${totalBalance < 0 ? 'text-rose-600' : 'text-teal-600'}`}>
                {fmtINR(totalBalance)}
              </p>
            </div>
          </div>
        )}

        {/* Navigation Tabs */}
        {!isSuperAdmin && (
          <div className="flex flex-wrap gap-2 mb-6 bg-white p-1.5 rounded-2xl border border-slate-200 shadow-sm">
            {[
              { id: 'income', label: 'Income', icon: Wallet },
              { id: 'allocations', label: 'Allocations', icon: Target },
              { id: 'expenses', label: 'Expenses', icon: Receipt },
              { id: 'review', label: 'Review', icon: BarChart3 },
              { id: 'balance_sheet', label: '₹ Balance Sheet', icon: IndianRupee },
            ].map((t) => {
              const Icon = t.icon;
              const active = activeTab === t.id;
              return (
                <button
                  key={t.id}
                  onClick={() => setActiveTab(t.id)}
                  className={`flex-1 min-w-[120px] flex items-center justify-center gap-2 py-2.5 px-3 rounded-xl text-sm font-semibold transition ${
                    active ? 'bg-emerald-600 text-white shadow' : 'text-slate-600 hover:bg-slate-100'
                  }`}
                >
                  <Icon className="w-4 h-4" />
                  <span>{t.label}</span>
                </button>
              );
            })}
          </div>
        )}

        {/* SUPERADMIN TAB */}
        {isSuperAdmin && (
          <div className="bg-white rounded-2xl p-6 border border-slate-200 shadow-sm">
            <div className="flex items-center justify-between mb-4">
              <h2 className="text-lg font-bold flex items-center gap-2">
                <Shield className="w-5 h-5 text-emerald-600" />
                <span>SuperAdmin — Households ({saHouseholds.length})</span>
              </h2>
              <button onClick={loadAll} className="text-xs font-semibold text-emerald-700 flex items-center gap-1">
                <RefreshCw className="w-3.5 h-3.5" /> Refresh
              </button>
            </div>
            <div className="space-y-3">
              {saHouseholds.map((h) => (
                <div key={h.id} className="p-4 rounded-xl border border-slate-200 flex items-center justify-between">
                  <div>
                    <p className="font-bold text-slate-900">{h.name}</p>
                    <p className="text-xs text-slate-500">ID #{h.id} • Members: {h.member_count ?? '—'}</p>
                  </div>
                  <button
                    onClick={async () => {
                      if (!window.confirm(`Delete household "${h.name}"?`)) return;
                      await api.delete(`/api/admin/households/${h.id}`);
                      notify('Household deleted');
                      loadAll();
                    }}
                    className="px-3 py-1.5 rounded-lg bg-rose-50 text-rose-700 text-xs font-semibold hover:bg-rose-100"
                  >
                    Delete
                  </button>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* TAB 1: INCOME */}
        {!isSuperAdmin && activeTab === 'income' && (
          <div className="grid lg:grid-cols-3 gap-6">
            <form onSubmit={handleAddIncome} className="bg-white rounded-2xl p-5 border border-slate-200 shadow-sm space-y-4 h-fit">
              <h2 className="font-bold text-slate-900">Add Income</h2>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">Date</label>
                <input type="date" required value={incDate} onChange={(e) => setIncDate(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-slate-200" />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">Source</label>
                <input type="text" required value={incSource} onChange={(e) => setIncSource(e.target.value)} placeholder="Salary, Freelance..." className="w-full px-3 py-2 rounded-xl border border-slate-200" />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">Amount (₹)</label>
                <input type="number" step="0.01" min="1" required value={incAmount} onChange={(e) => setIncAmount(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-slate-200" />
              </div>
              <button type="submit" className="w-full py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-semibold flex items-center justify-center gap-2">
                <Plus className="w-4 h-4" /> Add Income
              </button>
            </form>

            <div className="lg:col-span-2 bg-white rounded-2xl p-5 border border-slate-200 shadow-sm">
              <h2 className="font-bold text-slate-900 mb-4">Income History — {MONTH_NAMES[month]} {year}</h2>
              {incomes.length === 0 ? (
                <p className="text-sm text-slate-500">No income recorded for this period.</p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="text-left text-xs uppercase text-slate-500 border-b border-slate-200">
                        <th className="py-2">Date</th>
                        <th className="py-2">Source</th>
                        <th className="py-2 text-right">Amount</th>
                        <th className="py-2 text-right">Action</th>
                      </tr>
                    </thead>
                    <tbody>
                      {incomes.map((inc) => (
                        <tr key={inc.id} className="border-b border-slate-100">
                          <td className="py-2.5">{inc.Date || inc.date}</td>
                          <td className="py-2.5 font-medium">{inc.Source || inc.source}</td>
                          <td className="py-2.5 text-right font-semibold text-emerald-600">{fmtINR(inc.Amount ?? inc.amount)}</td>
                          <td className="py-2.5 text-right">
                            <button
                              onClick={async () => {
                                await api.delete(`/api/income/${inc.id}`);
                                notify('Deleted income');
                                loadAll();
                              }}
                              className="text-rose-600 hover:text-rose-800 p-1"
                            >
                              <Trash2 className="w-4 h-4 inline" />
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>
        )}

        {/* TAB 2: ALLOCATIONS */}
        {!isSuperAdmin && activeTab === 'allocations' && (
          <div className="grid lg:grid-cols-3 gap-6">
            <div className="space-y-4">
              <form onSubmit={handleAddAllocation} className="bg-white rounded-2xl p-5 border border-slate-200 shadow-sm space-y-4">
                <h2 className="font-bold text-slate-900">Add Allocation</h2>
                <div>
                  <label className="block text-xs font-semibold text-slate-600 mb-1">Category</label>
                  <input type="text" required value={allocCat} onChange={(e) => setAllocCat(e.target.value)} placeholder="Food, Rent, Travel..." className="w-full px-3 py-2 rounded-xl border border-slate-200" />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-600 mb-1">Allocated Amount (₹)</label>
                  <input type="number" step="0.01" min="1" required value={allocAmt} onChange={(e) => setAllocAmt(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-slate-200" />
                </div>
                <button type="submit" className="w-full py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-semibold">
                  Save Allocation
                </button>
              </form>

              <div className="bg-white rounded-2xl p-4 border border-slate-200 shadow-sm space-y-2">
                <button onClick={handleCopyPrevAllocations} className="w-full py-2 px-3 rounded-xl bg-indigo-50 text-indigo-700 hover:bg-indigo-100 text-xs font-semibold flex items-center justify-center gap-1.5">
                  <Copy className="w-3.5 h-3.5" /> Copy from Previous Month
                </button>
                <button onClick={handleRecalculateAllocations} className="w-full py-2 px-3 rounded-xl bg-amber-50 text-amber-800 hover:bg-amber-100 text-xs font-semibold flex items-center justify-center gap-1.5">
                  <RefreshCw className="w-3.5 h-3.5" /> Fix Allocation Spent Amounts
                </button>
              </div>
            </div>

            <div className="lg:col-span-2 bg-white rounded-2xl p-5 border border-slate-200 shadow-sm">
              <h2 className="font-bold text-slate-900 mb-4">Allocations — {MONTH_NAMES[month]} {year}</h2>
              {allocations.length === 0 ? (
                <p className="text-sm text-slate-500">No allocations set for this month.</p>
              ) : (
                <div className="space-y-3">
                  {allocations.map((a) => {
                    const cat = a.Category || a.category;
                    const alloc = Number(a['Allocated Amount'] ?? a.allocated_amount) || 0;
                    const spent = Number(a['Spent Amount'] ?? a.spent_amount) || 0;
                    const bal = alloc - spent;
                    const pct = alloc > 0 ? Math.min(100, Math.round((spent / alloc) * 100)) : 0;
                    return (
                      <div key={a.id || cat} className="p-4 rounded-xl border border-slate-200">
                        <div className="flex items-center justify-between mb-1.5">
                          <span className="font-bold text-slate-900">{cat}</span>
                          <div className="flex items-center gap-3 text-xs">
                            <span>Alloc: <b>{fmtINR(alloc)}</b></span>
                            <span>Spent: <b className="text-rose-600">{fmtINR(spent)}</b></span>
                            <span className={bal < 0 ? 'text-rose-600 font-bold' : 'text-emerald-600 font-bold'}>
                              Bal: {fmtINR(bal)}
                            </span>
                            {a.id && (
                              <button
                                onClick={async () => {
                                  await api.delete(`/api/allocations/${a.id}`);
                                  notify('Allocation deleted');
                                  loadAll();
                                }}
                                className="text-rose-500 hover:text-rose-700"
                              >
                                <Trash2 className="w-4 h-4" />
                              </button>
                            )}
                          </div>
                        </div>
                        <div className="w-full h-2 bg-slate-100 rounded-full overflow-hidden">
                          <div
                            className={`h-full rounded-full ${bal < 0 ? 'bg-rose-500' : 'bg-emerald-500'}`}
                            style={{ width: `${pct}%` }}
                          />
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </div>
        )}

        {/* TAB 3: EXPENSES */}
        {!isSuperAdmin && activeTab === 'expenses' && (
          <div className="grid lg:grid-cols-3 gap-6">
            <form onSubmit={handleAddExpense} className="bg-white rounded-2xl p-5 border border-slate-200 shadow-sm space-y-3 h-fit">
              <h2 className="font-bold text-slate-900">Add Expense</h2>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">Date</label>
                <input type="date" required value={expDate} onChange={(e) => setExpDate(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-slate-200 text-sm" />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">Category</label>
                <select value={expCat} onChange={(e) => setExpCat(e.target.value)} required className="w-full px-3 py-2 rounded-xl border border-slate-200 text-sm">
                  {allocations.length === 0 ? (
                    <option value="">No allocations for this month</option>
                  ) : (
                    allocations.map((a) => {
                      const c = a.Category || a.category;
                      return <option key={c} value={c}>{c}</option>;
                    })
                  )}
                </select>
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">Subcategory</label>
                <select value={expSubcat} onChange={(e) => setExpSubcat(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-slate-200 text-sm">
                  {subcatOptions.map((s) => <option key={s} value={s}>{s}</option>)}
                </select>
                {expSubcat === CUSTOM_SUBCAT && (
                  <input type="text" value={expCustomSubcat} onChange={(e) => setExpCustomSubcat(e.target.value)} placeholder="Type custom subcategory" className="mt-2 w-full px-3 py-2 rounded-xl border border-slate-200 text-sm" />
                )}
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">Payment Mode</label>
                <select value={expPayMode} onChange={(e) => setExpPayMode(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-slate-200 text-sm">
                  {PAYMENT_MODES.map((m) => <option key={m} value={m}>{m}</option>)}
                </select>
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">Payment Details</label>
                <select value={expPayDetails} onChange={(e) => setExpPayDetails(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-slate-200 text-sm">
                  {pdOptions.map((p) => <option key={p} value={p}>{p}</option>)}
                </select>
                {expPayDetails === CUSTOM_PD && (
                  <input type="text" value={expCustomPd} onChange={(e) => setExpCustomPd(e.target.value)} placeholder="e.g., HDFC UPI, ICICI Coral" className="mt-2 w-full px-3 py-2 rounded-xl border border-slate-200 text-sm" />
                )}
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">Spend Type</label>
                <select value={expSpendType} onChange={(e) => setExpSpendType(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-slate-200 text-sm">
                  <option value="Necessary">Necessary</option>
                  <option value="Unnecessary">Unnecessary</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">Amount (₹)</label>
                <input type="number" step="0.01" min="0.01" required value={expAmt} onChange={(e) => setExpAmt(e.target.value)} placeholder="0.00" className="w-full px-3 py-2 rounded-xl border border-slate-200 text-sm" />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">Comment</label>
                <input type="text" value={expComment} onChange={(e) => setExpComment(e.target.value)} placeholder="Optional note (required for Others)" className="w-full px-3 py-2 rounded-xl border border-slate-200 text-sm" />
              </div>
              <button type="submit" className="w-full py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-semibold">
                ➕ Add Expense
              </button>
            </form>

            <div className="lg:col-span-2 bg-white rounded-2xl p-5 border border-slate-200 shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
                <h2 className="font-bold text-slate-900">Expenses — {MONTH_NAMES[month]} {year} ({filteredExpenses.length})</h2>
                <input
                  type="text"
                  value={expSearch}
                  onChange={(e) => setExpSearch(e.target.value)}
                  placeholder="Search category, details, comment..."
                  className="px-3 py-1.5 rounded-xl border border-slate-200 text-sm w-64"
                />
              </div>
              {filteredExpenses.length === 0 ? (
                <p className="text-sm text-slate-500">No expenses found for this period.</p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-xs sm:text-sm">
                    <thead>
                      <tr className="text-left text-xs uppercase text-slate-500 border-b border-slate-200">
                        <th className="py-2 pr-2">Date</th>
                        <th className="py-2 pr-2">Category</th>
                        <th className="py-2 pr-2">Subcategory</th>
                        <th className="py-2 pr-2">Payment</th>
                        <th className="py-2 pr-2">Spend Type</th>
                        <th className="py-2 text-right pr-2">Amount</th>
                        <th className="py-2 text-right">Del</th>
                      </tr>
                    </thead>
                    <tbody>
                      {filteredExpenses.map((ex) => {
                        const stType = ex.Spend_Type || ex.spend_type;
                        return (
                          <tr key={ex.id} className="border-b border-slate-100">
                            <td className="py-2.5 pr-2 whitespace-nowrap">{ex.Date || ex.date}</td>
                            <td className="py-2.5 pr-2 font-semibold">{ex.Category || ex.category}</td>
                            <td className="py-2.5 pr-2 text-slate-600">{ex.Subcategory || ex.subcategory || '—'}</td>
                            <td className="py-2.5 pr-2 text-slate-600">
                              {ex.Payment_Mode || ex.payment_mode || '—'}
                              {(ex.Payment_Details || ex.payment_details) ? ` (${ex.Payment_Details || ex.payment_details})` : ''}
                            </td>
                            <td className="py-2.5 pr-2">
                              {stType ? (
                                <span className={`px-2 py-0.5 rounded-full text-xs font-semibold ${stType === 'Unnecessary' ? 'bg-rose-100 text-rose-700' : 'bg-emerald-100 text-emerald-700'}`}>
                                  {stType}
                                </span>
                              ) : '—'}
                            </td>
                            <td className="py-2.5 pr-2 text-right font-bold text-slate-900">{fmtINR(ex.Amount ?? ex.amount)}</td>
                            <td className="py-2.5 text-right">
                              <button
                                onClick={async () => {
                                  await api.delete(`/api/expenses/${ex.id}`);
                                  notify('Expense deleted');
                                  loadAll();
                                }}
                                className="text-rose-500 hover:text-rose-700 p-1"
                              >
                                <Trash2 className="w-4 h-4 inline" />
                              </button>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>
        )}

        {/* TAB 4: REVIEW */}
        {!isSuperAdmin && activeTab === 'review' && (
          <div className="space-y-6">
            <div className="grid md:grid-cols-2 gap-6">
              <div className="bg-white rounded-2xl p-5 border border-slate-200 shadow-sm">
                <h2 className="font-bold text-slate-900 mb-3">Spend Type Breakdown</h2>
                <div className="space-y-3">
                  <div className="flex justify-between p-3 rounded-xl bg-emerald-50">
                    <span className="font-semibold text-emerald-900">Necessary</span>
                    <span className="font-bold text-emerald-700">{fmtINR(necessaryTotal)}</span>
                  </div>
                  <div className="flex justify-between p-3 rounded-xl bg-rose-50">
                    <span className="font-semibold text-rose-900">Unnecessary</span>
                    <span className="font-bold text-rose-700">{fmtINR(unnecessaryTotal)}</span>
                  </div>
                </div>
              </div>

              {isAdmin && (
                <div className="bg-white rounded-2xl p-5 border border-slate-200 shadow-sm">
                  <h2 className="font-bold text-slate-900 mb-3 flex items-center gap-2">
                    <Users className="w-5 h-5 text-emerald-600" /> Household Members ({familyMembers.length})
                  </h2>
                  <form onSubmit={handleAddFamilyMember} className="grid grid-cols-3 gap-2 mb-3">
                    <input type="text" required value={newMemName} onChange={(e) => setNewMemName(e.target.value)} placeholder="Name" className="px-2.5 py-1.5 rounded-lg border border-slate-200 text-xs" />
                    <input type="email" required value={newMemEmail} onChange={(e) => setNewMemEmail(e.target.value)} placeholder="Email" className="px-2.5 py-1.5 rounded-lg border border-slate-200 text-xs" />
                    <div className="flex gap-1">
                      <input type="text" required value={newMemRel} onChange={(e) => setNewMemRel(e.target.value)} placeholder="Relation" className="w-full px-2 py-1.5 rounded-lg border border-slate-200 text-xs" />
                      <button type="submit" className="px-2.5 py-1.5 rounded-lg bg-emerald-600 text-white text-xs font-semibold">Add</button>
                    </div>
                  </form>
                  {lastInviteToken && (
                    <div className="mb-3 p-2 rounded-lg bg-emerald-50 text-xs text-emerald-800 break-all">
                      Invite Token: <b>{lastInviteToken}</b>
                    </div>
                  )}
                  <div className="space-y-1.5 max-h-40 overflow-y-auto">
                    {familyMembers.map((m) => (
                      <div key={m.id} className="flex items-center justify-between text-xs p-2 rounded-lg bg-slate-50">
                        <span><b>{m.full_name}</b> ({m.email}) — {m.role}</span>
                        {m.role !== 'admin' && (
                          <button
                            onClick={async () => {
                              await api.delete(`/api/households/${user.household_id}/members/${m.id}`);
                              loadAll();
                            }}
                            className="text-rose-600 font-semibold"
                          >
                            Remove
                          </button>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </div>
        )}

        {/* TAB 5: ₹ BALANCE SHEET */}
        {!isSuperAdmin && activeTab === 'balance_sheet' && (
          <div className="space-y-4">
            {(balanceSheet.members || []).length === 0 ? (
              <div className="bg-white rounded-2xl p-6 border border-slate-200 text-sm text-slate-500">
                No allocation or expense data found.
              </div>
            ) : (
              balanceSheet.members.map((member) => {
                const yearsObj = member.years || {};
                const yearKeys = Object.keys(yearsObj).sort((a, b) => Number(b) - Number(a));
                const selYear = bsSelectedYear[member.user_id] || yearKeys[0] || '';
                const yearPayload = yearsObj[selYear] || {};
                const monthsObj = yearPayload.months || {};
                const monthKeys = Object.keys(monthsObj).sort((a, b) => Number(a) - Number(b));
                const selMonth = bsSelectedMonth[`${member.user_id}-${selYear}`] || monthKeys[monthKeys.length - 1] || '';
                const showCum = Boolean(bsShowCum[`${member.user_id}-${selYear}`]);
                const isOpen = isAdmin ? Boolean(expandedMembers[member.user_id]) : true;

                const renderCatTable = (rows, allocLbl, spentLbl) => {
                  const tAlloc = rows.reduce((s, r) => s + Number(r.allocated || 0), 0);
                  const tSpent = rows.reduce((s, r) => s + Number(r.spent || 0), 0);
                  const tBal = tAlloc - tSpent;
                  return (
                    <div className="overflow-x-auto border border-slate-200 rounded-xl mt-3">
                      <table className="w-full text-sm">
                        <thead className="bg-slate-50 text-xs uppercase text-slate-600">
                          <tr>
                            <th className="py-2.5 px-3 text-left">Category</th>
                            <th className="py-2.5 px-3 text-right">{allocLbl}</th>
                            <th className="py-2.5 px-3 text-right">{spentLbl}</th>
                            <th className="py-2.5 px-3 text-right">Balance</th>
                          </tr>
                        </thead>
                        <tbody>
                          {rows.map((r) => (
                            <tr key={r.category} className="border-t border-slate-100">
                              <td className="py-2 px-3 font-medium">{r.category}</td>
                              <td className="py-2 px-3 text-right">{fmtINR(r.allocated)}</td>
                              <td className="py-2 px-3 text-right">{fmtINR(r.spent)}</td>
                              <td className={`py-2 px-3 text-right font-semibold ${r.balance < 0 ? 'text-rose-600' : 'text-emerald-600'}`}>
                                {fmtINR(r.balance)}
                              </td>
                            </tr>
                          ))}
                          <tr className="border-t-2 border-slate-200 bg-emerald-50/50 font-bold">
                            <td className="py-2.5 px-3">Total</td>
                            <td className="py-2.5 px-3 text-right">{fmtINR(tAlloc)}</td>
                            <td className="py-2.5 px-3 text-right">{fmtINR(tSpent)}</td>
                            <td className={`py-2.5 px-3 text-right ${tBal < 0 ? 'text-rose-600' : 'text-emerald-700'}`}>
                              {fmtINR(tBal)}
                            </td>
                          </tr>
                        </tbody>
                      </table>
                    </div>
                  );
                };

                return (
                  <div key={member.user_id} className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden">
                    {isAdmin && (
                      <button
                        onClick={() => setExpandedMembers((p) => ({ ...p, [member.user_id]: !p[member.user_id] }))}
                        className="w-full px-5 py-4 bg-slate-50 flex items-center justify-between font-bold text-slate-900"
                      >
                        <span>👤 {member.full_name} ({member.is_self ? 'Self' : member.relationship || 'Member'})</span>
                        {isOpen ? <ChevronDown className="w-5 h-5" /> : <ChevronRight className="w-5 h-5" />}
                      </button>
                    )}

                    {isOpen && (
                      <div className="p-5">
                        {yearKeys.length === 0 ? (
                          <p className="text-sm text-slate-500">No allocation or expense data found.</p>
                        ) : (
                          <>
                            <div className="grid sm:grid-cols-3 gap-3">
                              <div>
                                <label className="block text-xs font-semibold text-slate-500 mb-1">Year</label>
                                <select
                                  value={selYear}
                                  onChange={(e) => setBsSelectedYear((p) => ({ ...p, [member.user_id]: e.target.value }))}
                                  className="w-full px-3 py-2 rounded-xl border border-slate-200 text-sm font-semibold"
                                >
                                  {yearKeys.map((yk) => <option key={yk} value={yk}>{yk}</option>)}
                                </select>
                              </div>
                              <div>
                                <label className="block text-xs font-semibold text-slate-500 mb-1">Month</label>
                                <select
                                  value={selMonth}
                                  onChange={(e) =>
                                    setBsSelectedMonth((p) => ({ ...p, [`${member.user_id}-${selYear}`]: e.target.value }))
                                  }
                                  className="w-full px-3 py-2 rounded-xl border border-slate-200 text-sm font-semibold"
                                >
                                  {monthKeys.map((mk) => (
                                    <option key={mk} value={mk}>{MONTH_NAMES[Number(mk)]}</option>
                                  ))}
                                </select>
                              </div>
                              <div>
                                <label className="block text-xs font-semibold text-slate-500 mb-1">Yearly Cumulative Balance</label>
                                <select
                                  value={showCum ? 'show' : 'hide'}
                                  onChange={(e) =>
                                    setBsShowCum((p) => ({ ...p, [`${member.user_id}-${selYear}`]: e.target.value === 'show' }))
                                  }
                                  className="w-full px-3 py-2 rounded-xl border border-slate-200 text-sm font-semibold"
                                >
                                  <option value="hide">-- Select to View --</option>
                                  <option value="show">Show {selYear} Cumulative Balance</option>
                                </select>
                              </div>
                            </div>

                            {selMonth && monthsObj[selMonth] && (
                              <div className="mt-4">
                                <h3 className="text-sm font-bold text-slate-800">
                                  📋 {MONTH_NAMES[Number(selMonth)]} {selYear} — Allocations Breakdown
                                </h3>
                                {renderCatTable(monthsObj[selMonth], 'Allocated Amount', 'Spent Amount')}
                              </div>
                            )}

                            {showCum && yearPayload.yearly_cumulative && (
                              <div className="mt-5">
                                <h3 className="text-sm font-bold text-emerald-800">
                                  📈 {selYear} — Yearly Cumulative Balance (Per Category)
                                </h3>
                                {renderCatTable(yearPayload.yearly_cumulative, 'Total Allocated', 'Total Spent')}
                              </div>
                            )}
                          </>
                        )}
                      </div>
                    )}
                  </div>
                );
              })
            )}
          </div>
        )}
      </main>

      {/* AI Chatbot Drawer */}
      {chatOpen && (
        <div className="fixed bottom-4 right-4 z-40 w-96 max-w-[92vw] bg-white rounded-2xl shadow-2xl border border-slate-200 flex flex-col overflow-hidden">
          <div className="bg-indigo-600 text-white px-4 py-3 flex items-center justify-between">
            <span className="font-bold text-sm flex items-center gap-2"><Bot className="w-4 h-4" /> Budget Assistant</span>
            <button onClick={() => setChatOpen(false)}><X className="w-4 h-4" /></button>
          </div>
          <div className="p-3 h-72 overflow-y-auto space-y-2.5 text-sm bg-slate-50">
            {chatMsgs.map((m, i) => (
              <div key={i} className={`p-2.5 rounded-xl max-w-[85%] whitespace-pre-wrap ${m.role === 'user' ? 'ml-auto bg-indigo-600 text-white' : 'bg-white border border-slate-200 text-slate-800'}`}>
                {m.text}
              </div>
            ))}
          </div>
          <form onSubmit={handleSendChat} className="p-2.5 border-t border-slate-200 flex gap-2 bg-white">
            <input
              type="text"
              value={chatInput}
              onChange={(e) => setChatInput(e.target.value)}
              placeholder="Ask about your budget..."
              className="flex-1 px-3 py-2 rounded-xl border border-slate-200 text-sm outline-none"
            />
            <button type="submit" disabled={chatBusy} className="px-3 py-2 rounded-xl bg-indigo-600 text-white text-sm font-semibold">
              {chatBusy ? '...' : 'Send'}
            </button>
          </form>
        </div>
      )}

      {/* Telegram Modal */}
      {tgOpen && (
        <div className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-md w-full p-6 shadow-2xl">
            <div className="flex items-center justify-between mb-4">
              <h3 className="font-bold text-lg">🤖 Telegram Bot Integration</h3>
              <button onClick={() => setTgOpen(false)}><X className="w-5 h-5 text-slate-400" /></button>
            </div>
            {tgStatus?.linked ? (
              <div className="space-y-3">
                <p className="text-sm text-emerald-700 font-semibold">✅ Your Telegram account is linked!</p>
                <button
                  onClick={async () => {
                    await api.post('/api/telegram/unlink');
                    setTgStatus({ linked: false });
                    setTgLinkInfo(null);
                  }}
                  className="w-full py-2.5 rounded-xl bg-rose-600 text-white font-semibold text-sm"
                >
                  Unlink Telegram
                </button>
              </div>
            ) : (
              <div className="space-y-3">
                <p className="text-sm text-slate-600">Link your Telegram account to log expenses and view SplitEx trips from Telegram.</p>
                <button
                  onClick={async () => {
                    const res = await api.post('/api/telegram/link-token');
                    setTgLinkInfo(res.data);
                  }}
                  className="w-full py-2.5 rounded-xl bg-sky-600 text-white font-semibold text-sm"
                >
                  Generate Link Token
                </button>
                {tgLinkInfo && (
                  <div className="p-3 rounded-xl bg-slate-100 text-xs space-y-2">
                    {tgLinkInfo.deep_link && (
                      <a href={tgLinkInfo.deep_link} target="_blank" rel="noreferrer" className="block text-center py-2 rounded-lg bg-sky-600 text-white font-semibold">
                        Open in Telegram
                      </a>
                    )}
                    <p>Or send to <b>@{tgLinkInfo.bot_username || 'bdgttrac_bot'}</b>:</p>
                    <code className="block bg-white p-2 rounded border border-slate-200">/start {tgLinkInfo.token}</code>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
