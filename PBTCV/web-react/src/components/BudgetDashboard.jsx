import React, { useState, useEffect, useCallback } from 'react';
import {
  Wallet, Target, Receipt, BarChart3, IndianRupee, Landmark, Bot, Send,
  LogOut, Sparkles, Plus, Trash2, Edit3, Copy, Check, KeyRound, RefreshCw, Users, Shield, X, ChevronDown, ChevronRight, Sun, Moon
} from 'lucide-react';
import ColumnFilterHeader from './ColumnFilterHeader';
import SuperAdminPanel from './SuperAdminPanel';
import ReviewAnalyticsBoard from './ReviewAnalyticsBoard';
import BankSelect from './BankSelect';
import BankBalanceTab from './BankBalanceTab';
import {
  api, fmtINR, MONTH_NAMES, DEFAULT_SUBCATEGORIES, PAYMENT_MODES
} from '../api/client';

const TAB_SLUG_MAP = {
  income: 'income',
  allocations: 'allocations',
  expenses: 'expenses',
  review: 'review',
  balance_sheet: 'balance-sheet',
  bank_balance: 'bank-balance',
  members: 'manage-members',
  superadmin: 'superadmin',
};
const SLUG_TO_TAB = Object.fromEntries(Object.entries(TAB_SLUG_MAP).map(([k, v]) => [v, k]));

function getTabFromHash(isSuperAdmin) {
  const raw = (window.location.hash || '').replace(/^#\/?/, '').split('?')[0].toLowerCase();
  if (raw && SLUG_TO_TAB[raw]) {
    if (isSuperAdmin && SLUG_TO_TAB[raw] !== 'superadmin') return 'superadmin';
    if (!isSuperAdmin && SLUG_TO_TAB[raw] === 'superadmin') return 'expenses';
    return SLUG_TO_TAB[raw];
  }
  return isSuperAdmin ? 'superadmin' : 'expenses';
}

const CUSTOM_SUBCAT = '➕ Add Custom Subcategory...';
const CUSTOM_PD = '➕ Add Custom Payment Details...';

export default function BudgetDashboard({ user, onLogout, onOpenSplitEx, onSwitchUser, theme = 'dark', toggleTheme }) {
  const isSuperAdmin = user?.role === 'superadmin';
  const isAdmin = user?.role === 'admin';

  const now = new Date();
  const [year, setYear] = useState(now.getFullYear());
  const [month, setMonth] = useState(now.getMonth() + 1);
  const [activeTab, setActiveTabState] = useState(() => getTabFromHash(isSuperAdmin));

  const setActiveTab = useCallback((nextTab) => {
    setActiveTabState(nextTab);
    const slug = TAB_SLUG_MAP[nextTab] || nextTab;
    const targetHash = `#/${slug}`;
    if (window.location.hash !== targetHash) {
      window.history.pushState(null, '', `${window.location.pathname}${window.location.search}${targetHash}`);
    }
  }, []);

  useEffect(() => {
    const slug = TAB_SLUG_MAP[activeTab] || activeTab;
    if (!window.location.hash) {
      window.history.replaceState(null, '', `${window.location.pathname}${window.location.search}#/${slug}`);
    }
    const onHash = () => setActiveTabState(getTabFromHash(isSuperAdmin));
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, [activeTab, isSuperAdmin]);

  // Excel-like column filters & sort for Expenses table
  const [expColFilters, setExpColFilters] = useState({});
  const [expSort, setExpSort] = useState({ col: null, dir: null });

  // Edit & Delete Expense / Allocation modal states
  const [editingExpense, setEditingExpense] = useState(null);
  const [deletingExpense, setDeletingExpense] = useState(null);
  const [editingAllocation, setEditingAllocation] = useState(null);
  const [deletingAllocation, setDeletingAllocation] = useState(null);
  const [editBusy, setEditBusy] = useState(false);

  const [incomes, setIncomes] = useState([]);
  const [allocations, setAllocations] = useState([]);
  const [expenses, setExpenses] = useState([]);
  const [subcatOptions, setSubcatOptions] = useState([...DEFAULT_SUBCATEGORIES, CUSTOM_SUBCAT]);
  const [pdOptions, setPdOptions] = useState([CUSTOM_PD]);
  const [balanceSheet, setBalanceSheet] = useState({ is_admin: isAdmin, members: [] });
  const [bsError, setBsError] = useState('');
  const [loadError, setLoadError] = useState('');
  const [loading, setLoading] = useState(false);

  // Forms
  const [incDate, setIncDate] = useState(now.toISOString().slice(0, 10));
  const [incSource, setIncSource] = useState('');
  const [incAmount, setIncAmount] = useState('');
  const [incBank, setIncBank] = useState(null);

  const [allocCat, setAllocCat] = useState('');
  const [allocAmt, setAllocAmt] = useState('');
  const [allocBank, setAllocBank] = useState(null);
  const [banks, setBanks] = useState([]);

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
  const [memberResetInfo, setMemberResetInfo] = useState(null);
  const [confirmDeleteMember, setConfirmDeleteMember] = useState(null);
  const [copiedMemTok, setCopiedMemTok] = useState('');
  const [expandedMemToken, setExpandedMemToken] = useState({});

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
        const rawHouseholds = res.data?.data?.households ?? res.data?.data ?? [];
        setSaHouseholds(Array.isArray(rawHouseholds) ? rawHouseholds : []);
      } catch (e) {
        console.error(e);
      notify(e?.response?.data?.detail || e?.message || 'Failed to load dashboard data', 'error');
      } finally {
        setLoading(false);
      }
      return;
    }

    setLoading(true);
    setBsError('');
    setLoadError('');
    try {
      let fetchErr = '';
      const _captureErr = (label, err) => {
        const msg = err?.response?.data?.detail || err?.message || 'Failed to load data';
        console.error(`[FamiFi Web] ${label} fetch failed:`, err?.response?.status, msg);
        if (!fetchErr) fetchErr = `${label}: ${msg}`;
        return { _failed: true };
      };
      const [incR, allocR, expR, subR, pdR, bsR, bankR] = await Promise.all([
        api.get(`/api/income/${user.id}`, { params: { year, month } }).catch((err) => _captureErr('Income', err)),
        api.get(`/api/allocations/${user.id}`, { params: { year, month } }).catch((err) => _captureErr('Allocations', err)),
        api.get(`/api/expenses/${user.id}`, { params: { year, month } }).catch((err) => _captureErr('Expenses', err)),
        api.get(`/api/expenses/subcategories/${user.id}`).catch(() => ({ data: { data: DEFAULT_SUBCATEGORIES } })),
        api.get(`/api/expenses/payment-details/${user.id}`).catch(() => ({ data: { data: [] } })),
        api.get(`/api/balance-sheet/${user.id}`).catch((err) => {
          setBsError(err?.response?.data?.detail || err?.message || 'Failed to load balance sheet from server.');
          return { data: { data: { is_admin: isAdmin, members: [] } } };
        }),
        api.get('/api/banks').catch(() => ({ data: { data: [] } })),
      ]);
      if (fetchErr) {
        setLoadError(fetchErr);
        notify(`Could not load records: ${fetchErr}`, 'error');
      }

      setBanks(Array.isArray(bankR.data?.data) ? bankR.data.data : []);

      if (!incR._failed) {
        setIncomes(incR.data?.data || []);
      }
      const allocList = !allocR._failed ? (allocR.data?.data || []) : allocations;
      if (!allocR._failed) {
        setAllocations(allocList);
        if (allocList.length > 0 && !expCat) {
          setExpCat(allocList[0].Category || allocList[0].category || '');
        }
      }
      if (!expR._failed) {
        setExpenses(expR.data?.data || []);
      }

      const subs = subR.data?.data || DEFAULT_SUBCATEGORIES;
      setSubcatOptions([...subs, CUSTOM_SUBCAT]);

      const pds = pdR.data?.data || [];
      setPdOptions([...pds, CUSTOM_PD]);
      if (pds.length > 0 && expPayDetails === CUSTOM_PD) {
        setExpPayDetails(pds[0]);
      }

      const rawBsMembers = bsR.data?.data?.members;
      let bsData = {
        is_admin: bsR.data?.data?.is_admin ?? isAdmin,
        members: Array.isArray(rawBsMembers) ? rawBsMembers : [],
      };
      if (bsData.members.length === 0 && (allocList.length > 0 || (expR.data?.data || []).length > 0)) {
        const expList = expR.data?.data || [];
        const catMap = {};
        allocList.forEach((a) => {
          const cat = a.Category || a.category;
          if (!cat) return;
          catMap[cat] = {
            category: cat,
            allocated: Number(a['Allocated Amount'] ?? a.allocated_amount) || 0,
            spent: Number(a['Spent Amount'] ?? a.spent_amount) || 0,
          };
        });
        expList.forEach((e) => {
          const cat = e.Category || e.category;
          if (!cat) return;
          if (!catMap[cat]) catMap[cat] = { category: cat, allocated: 0, spent: 0 };
        });
        const rows = Object.values(catMap).map((r) => ({
          ...r,
          balance: Number((r.allocated - r.spent).toFixed(2)),
        }));
        bsData = {
          is_admin: isAdmin,
          members: [
            {
              user_id: user.id,
              full_name: user.full_name || 'Self',
              role: user.role,
              relationship: user.relationship || 'Self',
              is_self: true,
              years: {
                [String(year)]: {
                  yearly_cumulative: rows,
                  months: { [String(month)]: rows },
                },
              },
            },
          ],
        };
      }
      setBalanceSheet(bsData);
      if (bsData.members.length > 0) {
        const selfM = bsData.members.find((m) => m.is_self) || bsData.members[0];
        setExpandedMembers((prev) => (Object.keys(prev).length === 0 ? { [selfM.user_id]: true } : prev));
      }

      if (isAdmin && user.household_id) {
        const memR = await api.get(`/api/households/${user.household_id}/members`).catch(() => ({ data: { data: [] } }));
        const rawMembers = memR.data?.data?.members ?? memR.data?.data ?? [];
        setFamilyMembers(Array.isArray(rawMembers) ? rawMembers : []);
      }
    } catch (e) {
      console.error(e);
      notify(e?.response?.data?.detail || e?.message || 'Failed to load dashboard data', 'error');
    } finally {
      setLoading(false);
    }
  }, [user.id, user.household_id, isAdmin, isSuperAdmin, year, month]);

  useEffect(() => {
    loadAll();
  }, [loadAll, activeTab]);

  useEffect(() => {
    const onVisible = () => {
      if (document.visibilityState === 'visible') {
        loadAll();
      }
    };
    document.addEventListener('visibilitychange', onVisible);
    window.addEventListener('focus', onVisible);
    return () => {
      document.removeEventListener('visibilitychange', onVisible);
      window.removeEventListener('focus', onVisible);
    };
  }, [loadAll]);

  const handleAddIncome = async (e) => {
    e.preventDefault();
    try {
      await api.post('/api/income', {
        user_id: user.id,
        date: incDate,
        source: incSource.trim(),
        amount: parseFloat(incAmount),
        bank_id: incBank?.id || null,
        bank_name: incBank?.name || null,
      });
      setIncSource('');
      setIncAmount('');
      setIncBank(null);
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
        bank_id: allocBank?.id || null,
        bank_name: allocBank?.name || null,
      });
      setAllocCat('');
      setAllocAmt('');
      setAllocBank(null);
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
      if (expSubcat === CUSTOM_SUBCAT && finalSub) setExpSubcat(finalSub);
      if (expPayDetails === CUSTOM_PD && finalPd) setExpPayDetails(finalPd);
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

  const getExpColValue = (ex, col) => {
    switch (col) {
      case 'date':
        return String(ex.Date || ex.date || '—');
      case 'category':
        return String(ex.Category || ex.category || '—');
      case 'subcategory':
        return String(ex.Subcategory || ex.subcategory || '—');
      case 'payment': {
        const pm = ex.Payment_Mode || ex.payment_mode || '—';
        const pd = ex.Payment_Details || ex.payment_details;
        return pd ? `${pm} (${pd})` : String(pm);
      }
      case 'spend_type':
        return String(ex.Spend_Type || ex.spend_type || '—');
      case 'amount':
        return fmtINR(ex.Amount ?? ex.amount);
      default:
        return '—';
    }
  };

  const filteredExpenses = expenses
    .filter((x) => {
      if (expSearch.trim()) {
        const q = expSearch.toLowerCase();
        const matchesSearch =
          String(x.Category || x.category || '').toLowerCase().includes(q) ||
          String(x.Subcategory || x.subcategory || '').toLowerCase().includes(q) ||
          String(x.Comment || x.comment || '').toLowerCase().includes(q) ||
          String(x.Payment_Details || x.payment_details || '').toLowerCase().includes(q);
        if (!matchesSearch) return false;
      }
      for (const [col, allowed] of Object.entries(expColFilters)) {
        if (Array.isArray(allowed) && !allowed.includes(getExpColValue(x, col))) {
          return false;
        }
      }
      return true;
    })
    .sort((a, b) => {
      if (!expSort.col || !expSort.dir) return 0;
      if (expSort.col === 'amount') {
        const diff = (Number(a.Amount ?? a.amount) || 0) - (Number(b.Amount ?? b.amount) || 0);
        return expSort.dir === 'asc' ? diff : -diff;
      }
      const va = getExpColValue(a, expSort.col);
      const vb = getExpColValue(b, expSort.col);
      const cmp = va.localeCompare(vb, undefined, { numeric: true, sensitivity: 'base' });
      return expSort.dir === 'asc' ? cmp : -cmp;
    });

  const openEditExpenseModal = (ex) => {
    const rawSub = ex.Subcategory || ex.subcategory || 'Others';
    const rawPd = ex.Payment_Details || ex.payment_details || '';
    const subInList = subcatOptions.includes(rawSub);
    const pdInList = pdOptions.includes(rawPd);
    setEditingExpense({
      id: ex.id,
      date: (ex.Date || ex.date || now.toISOString().slice(0, 10)).slice(0, 10),
      category: ex.Category || ex.category || '',
      subcat: subInList ? rawSub : CUSTOM_SUBCAT,
      customSubcat: subInList ? '' : rawSub,
      paymentMode: ex.Payment_Mode || ex.payment_mode || 'UPI',
      paymentDetails: pdInList ? rawPd : rawPd ? CUSTOM_PD : (pdOptions[0] || ''),
      customPaymentDetails: pdInList ? '' : rawPd,
      spendType: ex.Spend_Type || ex.spend_type || 'Necessary',
      amount: String(ex.Amount ?? ex.amount ?? ''),
      comment: ex.Comment || ex.comment || '',
    });
  };

  const handleUpdateExpense = async (e) => {
    e.preventDefault();
    if (!editingExpense) return;
    const finalSub =
      editingExpense.subcat === CUSTOM_SUBCAT
        ? editingExpense.customSubcat.trim() || 'Others'
        : editingExpense.subcat;
    const finalPd =
      editingExpense.paymentDetails === CUSTOM_PD
        ? editingExpense.customPaymentDetails.trim()
        : editingExpense.paymentDetails;
    setEditBusy(true);
    try {
      await api.put(`/api/expenses/${editingExpense.id}`, {
        user_id: user.id,
        date: editingExpense.date,
        category: editingExpense.category,
        amount: parseFloat(editingExpense.amount),
        comment: editingExpense.comment,
        subcategory: finalSub,
        payment_mode: editingExpense.paymentMode,
        payment_details: finalPd,
        spend_type: editingExpense.spendType,
      });
      notify('Expense updated!');
      setEditingExpense(null);
      loadAll();
    } catch (err) {
      notify(err?.response?.data?.detail || 'Failed to update expense', 'error');
    } finally {
      setEditBusy(false);
    }
  };

  const handleUpdateAllocation = async (e) => {
    e.preventDefault();
    if (!editingAllocation) return;
    setEditBusy(true);
    try {
      await api.put(`/api/allocations/${editingAllocation.id}`, {
        user_id: user.id,
        category: editingAllocation.category.trim(),
        allocated_amount: parseFloat(editingAllocation.allocated_amount),
        year,
        month,
        bank_id: editingAllocation.bank?.id || null,
        bank_name: editingAllocation.bank?.name || null,
      });
      notify('Allocation updated!');
      setEditingAllocation(null);
      loadAll();
    } catch (err) {
      notify(err?.response?.data?.detail || 'Failed to update allocation', 'error');
    } finally {
      setEditBusy(false);
    }
  };

  const confirmDeleteAllocation = async () => {
    if (!deletingAllocation) return;
    try {
      await api.delete(`/api/allocations/${deletingAllocation.id}`);
      notify('Allocation deleted');
      setDeletingAllocation(null);
      loadAll();
    } catch (err) {
      notify(err?.response?.data?.detail || 'Failed to delete allocation', 'error');
    }
  };

  const confirmDeleteExpense = async () => {
    if (!deletingExpense) return;
    try {
      await api.delete(`/api/expenses/${deletingExpense.id}`);
      notify('Expense deleted');
      setDeletingExpense(null);
      loadAll();
    } catch (err) {
      notify(err?.response?.data?.detail || 'Failed to delete expense', 'error');
    }
  };

  return (
    <div className="min-h-screen futuristic-canvas cyber-grid futuristic-shell text-slate-100">
      {/* Toast */}
      {toast && (
        <div
          className={`fixed top-4 right-4 z-50 px-4 py-3 rounded-xl shadow-2xl text-sm font-semibold text-white tab-stage-enter ${
            toast.type === 'error' ? 'btn-3d-rose' : 'btn-3d-indigo'
          }`}
        >
          {toast.msg}
        </div>
      )}

      {/* Top Navbar */}
      <header className="sticky top-0 z-30 bg-slate-950/75 backdrop-blur-xl border-b border-white/10">
        <div className="max-w-7xl mx-auto px-4 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl btn-3d-indigo flex items-center justify-center">
              <Wallet className="w-5 h-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="font-extrabold text-white tracking-tight leading-tight">FamiFi</h1>
                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-emerald-500/15 border border-emerald-400/30 text-[11px] font-bold text-emerald-300 capitalize">
                  <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
                  {user?.role}
                </span>
              </div>
              <p className="text-xs text-slate-400">
                {user?.full_name || user?.email}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {!isSuperAdmin && (
              <div className="flex items-center gap-1.5 bg-slate-900/80 border border-slate-700/70 px-2.5 py-1.5 rounded-xl">
                <select
                  value={month}
                  onChange={(e) => setMonth(Number(e.target.value))}
                  className="bg-transparent text-sm font-semibold text-slate-100 outline-none border-0"
                >
                  {MONTH_NAMES.slice(1).map((m, idx) => (
                    <option key={m} value={idx + 1}>{m}</option>
                  ))}
                </select>
                <select
                  value={year}
                  onChange={(e) => setYear(Number(e.target.value))}
                  className="bg-transparent text-sm font-semibold text-slate-100 outline-none border-0"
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
                  className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl btn-3d btn-3d-slate text-xs font-semibold text-cyan-300"
                >
                  <Bot className="w-4 h-4" />
                  <span>AI Assistant</span>
                </button>
                <button
                  onClick={openTelegramModal}
                  className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl btn-3d btn-3d-slate text-xs font-semibold text-sky-300"
                >
                  <Send className="w-4 h-4" />
                  <span>Telegram</span>
                </button>
              </>
            )}

            <button
              onClick={onOpenSplitEx}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl btn-3d btn-3d-emerald text-xs font-bold"
            >
              <Sparkles className="w-4 h-4" />
              <span>SplitEx</span>
            </button>

            {localStorage.getItem('sa_backup_token') && (
              <button
                onClick={() => {
                  const bakTok = localStorage.getItem('sa_backup_token');
                  const bakUsr = localStorage.getItem('sa_backup_user');
                  if (bakTok && bakUsr && onSwitchUser) {
                    localStorage.setItem('bt_token', bakTok);
                    localStorage.setItem('bt_user', bakUsr);
                    localStorage.removeItem('sa_backup_token');
                    localStorage.removeItem('sa_backup_user');
                    onSwitchUser(JSON.parse(bakUsr));
                    window.location.hash = '#/superadmin/overview';
                  }
                }}
                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl btn-3d btn-3d-slate text-xs font-semibold text-amber-300"
              >
                <span>↩️ Return to Super Admin</span>
              </button>
            )}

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

            <button
              onClick={onLogout}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl btn-3d btn-3d-rose text-xs font-bold"
            >
              <LogOut className="w-4 h-4" />
              <span>Logout</span>
            </button>
          </div>
        </div>
      </header>

      <main className="max-w-7xl mx-auto px-4 py-6">
        {/* 3D KPI Strip */}
        {!isSuperAdmin && (
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
            <div className="card-3d card-3d-hover rounded-2xl p-4">
              <p className="text-[11px] font-extrabold text-emerald-400 uppercase tracking-wider">● Income ({MONTH_NAMES[month]})</p>
              <p className="text-2xl font-extrabold text-white tabular-nums mt-1.5">{fmtINR(totalIncome)}</p>
            </div>
            <div className="card-3d card-3d-hover rounded-2xl p-4">
              <p className="text-[11px] font-extrabold text-indigo-400 uppercase tracking-wider">● Allocated</p>
              <p className="text-2xl font-extrabold text-white tabular-nums mt-1.5">{fmtINR(totalAllocated)}</p>
            </div>
            <div className="card-3d card-3d-hover rounded-2xl p-4">
              <p className="text-[11px] font-extrabold text-rose-400 uppercase tracking-wider">● Spent</p>
              <p className="text-2xl font-extrabold text-white tabular-nums mt-1.5">{fmtINR(totalSpent)}</p>
            </div>
            <div className="card-3d card-3d-hover rounded-2xl p-4">
              <p className="text-[11px] font-extrabold text-cyan-400 uppercase tracking-wider">● Remaining Balance</p>
              <p className={`text-2xl font-extrabold tabular-nums mt-1.5 ${totalBalance < 0 ? 'text-rose-400' : 'text-emerald-400'}`}>
                {fmtINR(totalBalance)}
              </p>
            </div>
          </div>
        )}

        {/* 3D Extruded Navigation Tabs */}
        {!isSuperAdmin && (
          <div className="flex flex-wrap gap-2 mb-6 card-3d p-2 rounded-2xl">
            {[
              { id: 'income', label: 'Income', icon: Wallet },
              { id: 'allocations', label: 'Allocations', icon: Target },
              { id: 'expenses', label: 'Expenses', icon: Receipt },
              { id: 'review', label: 'Review', icon: BarChart3 },
              { id: 'balance_sheet', label: '₹ Balance Sheet', icon: IndianRupee },
              { id: 'bank_balance', label: 'Bank Balance', icon: Landmark },
              ...(isAdmin ? [{ id: 'members', label: 'Manage Members', icon: Users }] : []),
            ].map((t) => {
              const Icon = t.icon;
              const active = activeTab === t.id;
              return (
                <button
                  key={t.id}
                  onClick={() => setActiveTab(t.id)}
                  className={`flex-1 min-w-[120px] flex items-center justify-center gap-2 py-2.5 px-3 rounded-xl text-sm font-bold btn-3d ${
                    active ? 'btn-3d-indigo text-white' : 'text-slate-600 hover:bg-indigo-500/10 hover:text-indigo-500'
                  }`}
                >
                  <Icon className="w-4 h-4" />
                  <span>{t.label}</span>
                </button>
              );
            })}
          </div>
        )}

        <div key={activeTab} className="tab-stage-enter">

        {loadError && (
          <div className="mb-4 p-4 rounded-2xl border border-rose-500/40 bg-rose-500/10 flex flex-wrap items-center justify-between gap-3">
            <div className="text-sm font-semibold text-rose-400">
              ⚠️ Unable to fetch latest data from server ({loadError}). Please retry.
            </div>
            <button
              type="button"
              onClick={loadAll}
              className="px-4 py-1.5 rounded-xl bg-rose-600 hover:bg-rose-500 text-white text-xs font-bold"
            >
              Retry Now
            </button>
          </div>
        )}

        {/* SUPERADMIN TAB */}
        {isSuperAdmin && (
          <SuperAdminPanel
            notify={notify}
            onImpersonate={(newToken, memberUser) => {
              localStorage.setItem('sa_backup_token', localStorage.getItem('bt_token') || '');
              localStorage.setItem('sa_backup_user', localStorage.getItem('bt_user') || JSON.stringify(user));
              localStorage.setItem('bt_token', newToken);
              localStorage.setItem('bt_user', JSON.stringify(memberUser));
              if (onSwitchUser) onSwitchUser(memberUser);
              window.location.hash = '#/expenses';
            }}
          />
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
                <label className="block text-xs font-semibold text-slate-600 mb-1">Deposit Bank</label>
                <BankSelect
                  banks={banks}
                  value={incBank}
                  onChange={setIncBank}
                  onBankCreated={(b) => setBanks((prev) => [...prev, b])}
                  placeholder="Select or add Deposit Bank"
                />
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
                        <th className="py-2">Deposit Bank</th>
                        <th className="py-2 text-right">Amount</th>
                        <th className="py-2 text-right">Action</th>
                      </tr>
                    </thead>
                    <tbody>
                      {incomes.map((inc) => (
                        <tr key={inc.id} className="border-b border-slate-100">
                          <td className="py-2.5">{inc.Date || inc.date}</td>
                          <td className="py-2.5 font-medium">{inc.Source || inc.source}</td>
                          <td className="py-2.5 text-xs text-slate-600">{inc.bank_name || '—'}</td>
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
                <div>
                  <label className="block text-xs font-semibold text-slate-600 mb-1">Bank</label>
                  <BankSelect
                    banks={banks}
                    value={allocBank}
                    onChange={setAllocBank}
                    onBankCreated={(b) => setBanks((prev) => [...prev, b])}
                    placeholder="Select or add Bank"
                  />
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
                          <span className="font-bold text-slate-900">
                            {cat}
                            {a.bank_name ? (
                              <span className="ml-2 px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-700 text-[11px] font-semibold">
                                {a.bank_name}
                              </span>
                            ) : null}
                          </span>
                          <div className="flex items-center gap-3 text-xs">
                            <span>Alloc: <b>{fmtINR(alloc)}</b></span>
                            <span>Spent: <b className="text-rose-600">{fmtINR(spent)}</b></span>
                            <span className={bal < 0 ? 'text-rose-600 font-bold' : 'text-emerald-600 font-bold'}>
                              Bal: {fmtINR(bal)}
                            </span>
                            {a.id && (
                              <div className="flex items-center gap-1.5">
                                <button
                                  type="button"
                                  title="Edit Allocation"
                                  onClick={() =>
                                    setEditingAllocation({
                                      id: a.id,
                                      category: cat,
                                      allocated_amount: String(alloc),
                                      bank: a.bank_name ? { id: a.bank_id || null, name: a.bank_name } : null,
                                    })
                                  }
                                  className="text-indigo-500 hover:text-indigo-700 p-1"
                                >
                                  <Edit3 className="w-4 h-4" />
                                </button>
                                <button
                                  type="button"
                                  title="Delete Allocation"
                                  onClick={() =>
                                    setDeletingAllocation({
                                      id: a.id,
                                      category: cat,
                                      allocated_amount: alloc,
                                      bank_name: a.bank_name || null,
                                    })
                                  }
                                  className="text-rose-500 hover:text-rose-700 p-1"
                                >
                                  <Trash2 className="w-4 h-4" />
                                </button>
                              </div>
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
                <div className="flex flex-wrap items-center gap-2">
                  {Object.values(expColFilters).some((v) => Array.isArray(v)) && (
                    <button
                      type="button"
                      onClick={() => {
                        setExpColFilters({});
                        setExpSort({ col: null, dir: null });
                      }}
                      className="px-2.5 py-1.5 rounded-xl bg-amber-50 text-amber-800 border border-amber-200 text-xs font-semibold hover:bg-amber-100"
                    >
                      Clear Column Filters
                    </button>
                  )}
                  <input
                    type="text"
                    value={expSearch}
                    onChange={(e) => setExpSearch(e.target.value)}
                    placeholder="Search category, details, comment..."
                    className="px-3 py-1.5 rounded-xl border border-slate-200 text-sm w-64"
                  />
                </div>
              </div>
              {expenses.length === 0 ? (
                <p className="text-sm text-slate-500">No expenses found for this period.</p>
              ) : (
                <div className="overflow-x-auto min-h-[260px]">
                  <table className="w-full text-xs sm:text-sm">
                    <thead>
                      <tr className="text-left text-xs uppercase text-slate-500 border-b border-slate-200">
                        <ColumnFilterHeader
                          label="Date"
                          values={expenses.map((x) => getExpColValue(x, 'date'))}
                          selectedValues={expColFilters.date}
                          onChangeFilter={(v) => setExpColFilters((f) => ({ ...f, date: v }))}
                          sortDir={expSort.col === 'date' ? expSort.dir : null}
                          onChangeSort={(dir) => setExpSort({ col: dir ? 'date' : null, dir })}
                        />
                        <ColumnFilterHeader
                          label="Category"
                          values={expenses.map((x) => getExpColValue(x, 'category'))}
                          selectedValues={expColFilters.category}
                          onChangeFilter={(v) => setExpColFilters((f) => ({ ...f, category: v }))}
                          sortDir={expSort.col === 'category' ? expSort.dir : null}
                          onChangeSort={(dir) => setExpSort({ col: dir ? 'category' : null, dir })}
                        />
                        <ColumnFilterHeader
                          label="Subcategory"
                          values={expenses.map((x) => getExpColValue(x, 'subcategory'))}
                          selectedValues={expColFilters.subcategory}
                          onChangeFilter={(v) => setExpColFilters((f) => ({ ...f, subcategory: v }))}
                          sortDir={expSort.col === 'subcategory' ? expSort.dir : null}
                          onChangeSort={(dir) => setExpSort({ col: dir ? 'subcategory' : null, dir })}
                        />
                        <ColumnFilterHeader
                          label="Payment"
                          values={expenses.map((x) => getExpColValue(x, 'payment'))}
                          selectedValues={expColFilters.payment}
                          onChangeFilter={(v) => setExpColFilters((f) => ({ ...f, payment: v }))}
                          sortDir={expSort.col === 'payment' ? expSort.dir : null}
                          onChangeSort={(dir) => setExpSort({ col: dir ? 'payment' : null, dir })}
                        />
                        <ColumnFilterHeader
                          label="Spend Type"
                          values={expenses.map((x) => getExpColValue(x, 'spend_type'))}
                          selectedValues={expColFilters.spend_type}
                          onChangeFilter={(v) => setExpColFilters((f) => ({ ...f, spend_type: v }))}
                          sortDir={expSort.col === 'spend_type' ? expSort.dir : null}
                          onChangeSort={(dir) => setExpSort({ col: dir ? 'spend_type' : null, dir })}
                        />
                        <ColumnFilterHeader
                          label="Amount"
                          align="right"
                          values={expenses.map((x) => getExpColValue(x, 'amount'))}
                          selectedValues={expColFilters.amount}
                          onChangeFilter={(v) => setExpColFilters((f) => ({ ...f, amount: v }))}
                          sortDir={expSort.col === 'amount' ? expSort.dir : null}
                          onChangeSort={(dir) => setExpSort({ col: dir ? 'amount' : null, dir })}
                        />
                        <th className="py-2 text-right">Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {filteredExpenses.length === 0 ? (
                        <tr>
                          <td colSpan={7} className="py-6 text-center text-sm text-slate-500">
                            No expenses match the active filters.
                          </td>
                        </tr>
                      ) : (
                        filteredExpenses.map((ex) => {
                          const stType = ex.Spend_Type || ex.spend_type;
                          return (
                            <tr key={ex.id} className="border-b border-slate-100 hover:bg-slate-50/70">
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
                              <td className="py-2.5 text-right whitespace-nowrap">
                                <button
                                  type="button"
                                  onClick={() => openEditExpenseModal(ex)}
                                  title="Edit Expense"
                                  className="text-indigo-600 hover:text-indigo-800 p-1 mr-1"
                                >
                                  <Edit3 className="w-4 h-4 inline" />
                                </button>
                                <button
                                  type="button"
                                  onClick={() => setDeletingExpense(ex)}
                                  title="Delete Expense"
                                  className="text-rose-500 hover:text-rose-700 p-1"
                                >
                                  <Trash2 className="w-4 h-4 inline" />
                                </button>
                              </td>
                            </tr>
                          );
                        })
                      )}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>
        )}

        {/* TAB 4: REVIEW */}
        {!isSuperAdmin && activeTab === 'review' && (
          <ReviewAnalyticsBoard
            month={month}
            year={year}
            incomes={incomes}
            allocations={allocations}
            expenses={expenses}
          />
        )}

        {/* TAB: BANK BALANCE */}
        {!isSuperAdmin && activeTab === 'bank_balance' && (
          <BankBalanceTab userId={user.id} defaultYear={year} notify={notify} />
        )}

        {/* TAB 6: MANAGE MEMBERS (ADMIN) */}
        {!isSuperAdmin && isAdmin && activeTab === 'members' && (
          <div className="grid lg:grid-cols-3 gap-6">
            <div className="bg-white rounded-2xl p-5 border border-slate-200 shadow-sm h-fit space-y-4">
              <h2 className="font-bold text-slate-900 flex items-center gap-2">
                <Plus className="w-4 h-4 text-emerald-600" /> Add New Member
              </h2>
              <form onSubmit={handleAddFamilyMember} className="space-y-3 text-sm">
                <div>
                  <label className="block text-xs font-semibold text-slate-600 mb-1">Full Name</label>
                  <input
                    type="text"
                    required
                    value={newMemName}
                    onChange={(e) => setNewMemName(e.target.value)}
                    placeholder="Member full name"
                    className="w-full px-3 py-2 rounded-xl border border-slate-200"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-600 mb-1">Email Address</label>
                  <input
                    type="email"
                    required
                    value={newMemEmail}
                    onChange={(e) => setNewMemEmail(e.target.value)}
                    placeholder="member@example.com"
                    className="w-full px-3 py-2 rounded-xl border border-slate-200"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-600 mb-1">Relationship</label>
                  <select
                    value={newMemRel}
                    onChange={(e) => setNewMemRel(e.target.value)}
                    className="w-full px-3 py-2 rounded-xl border border-slate-200"
                  >
                    {['Spouse', 'Child', 'Parent', 'Sibling', 'Other'].map((r) => (
                      <option key={r} value={r}>{r}</option>
                    ))}
                  </select>
                </div>
                <button
                  type="submit"
                  className="w-full py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-semibold"
                >
                  Add Member
                </button>
              </form>

              {lastInviteToken && (
                <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-xs space-y-2">
                  <div className="font-bold text-emerald-900">🔑 Invite Token</div>
                  <div className="flex items-center justify-between gap-2 bg-white p-2 rounded-lg border border-emerald-200">
                    <code className="break-all text-slate-800">{lastInviteToken}</code>
                    <button
                      type="button"
                      onClick={async () => {
                        await navigator.clipboard.writeText(lastInviteToken);
                        setCopiedMemTok('new');
                        setTimeout(() => setCopiedMemTok(''), 2000);
                      }}
                      className="px-2 py-1 rounded bg-emerald-600 text-white shrink-0"
                    >
                      {copiedMemTok === 'new' ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
                    </button>
                  </div>
                  <p className="text-emerald-800">
                    Share this token with the member to set up their password via <b>Accept Invite</b> on the login screen.
                  </p>
                </div>
              )}

              {memberResetInfo && (
                <div className="p-3 rounded-xl bg-indigo-50 border border-indigo-200 text-xs space-y-2">
                  <div className="font-bold text-indigo-900">🔑 New Reset Token for {memberResetInfo.name}</div>
                  <div className="flex items-center justify-between gap-2 bg-white p-2 rounded-lg border border-indigo-200">
                    <code className="break-all text-slate-800">{memberResetInfo.token}</code>
                    <button
                      type="button"
                      onClick={async () => {
                        await navigator.clipboard.writeText(memberResetInfo.token);
                        setCopiedMemTok('rst');
                        setTimeout(() => setCopiedMemTok(''), 2000);
                      }}
                      className="px-2 py-1 rounded bg-indigo-600 text-white shrink-0"
                    >
                      {copiedMemTok === 'rst' ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
                    </button>
                  </div>
                  <p className="text-indigo-800">
                    User must paste this token under <b>Accept Invite</b> to set their new password.
                  </p>
                </div>
              )}
            </div>

            <div className="lg:col-span-2 bg-white rounded-2xl p-5 border border-slate-200 shadow-sm space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="font-bold text-slate-900 flex items-center gap-2">
                  <Users className="w-5 h-5 text-emerald-600" /> Current Family Members ({(Array.isArray(familyMembers) ? familyMembers : []).length})
                </h2>
              </div>

              {(Array.isArray(familyMembers) ? familyMembers : []).length === 0 ? (
                <p className="text-sm text-slate-500">No additional members yet.</p>
              ) : (
                <div className="space-y-3">
                  {(Array.isArray(familyMembers) ? familyMembers : []).map((m) => {
                    const isPending = Boolean(m.invite_token);
                    const tokOpen = Boolean(expandedMemToken[m.id]);
                    return (
                      <div key={m.id} className="p-4 rounded-xl border border-slate-200 space-y-2">
                        <div className="flex flex-wrap items-start justify-between gap-3">
                          <div>
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="font-bold text-slate-900 text-sm">{m.full_name}</span>
                              <span className={`px-2 py-0.5 rounded-full text-[11px] font-semibold ${m.is_active ? 'bg-emerald-100 text-emerald-700' : 'bg-rose-100 text-rose-700'}`}>
                                {m.is_active ? 'Active' : 'Inactive'}
                              </span>
                              <span className={`px-2 py-0.5 rounded-full text-[11px] font-semibold ${isPending ? 'bg-amber-100 text-amber-800' : 'bg-slate-100 text-slate-700'}`}>
                                {isPending ? '⏳ Pending Invite' : '✓ Password Set'}
                              </span>
                            </div>
                            <p className="text-xs text-slate-500 mt-1">
                              📧 {m.email} • 👔 <span className="capitalize">{m.role}</span> • 🤝 {m.relationship || 'Member'}
                            </p>
                          </div>

                          <div className="flex flex-wrap items-center gap-2">
                            <button
                              type="button"
                              onClick={async () => {
                                try {
                                  const res = await api.post(`/api/households/${user.household_id}/members/${m.id}/reset-password`);
                                  setMemberResetInfo({ name: m.full_name, token: res.data?.data?.invite_token || '' });
                                  notify(`Password reset for ${m.full_name}`);
                                  loadAll();
                                } catch (err) {
                                  notify(err?.response?.data?.detail || 'Failed to reset password', 'error');
                                }
                              }}
                              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-indigo-50 text-indigo-700 hover:bg-indigo-100 text-xs font-semibold"
                            >
                              <KeyRound className="w-3.5 h-3.5" /> Reset Password
                            </button>

                            {m.role !== 'admin' ? (
                              <button
                                type="button"
                                onClick={() => setConfirmDeleteMember(m)}
                                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-rose-50 text-rose-700 hover:bg-rose-100 text-xs font-semibold"
                              >
                                <Trash2 className="w-3.5 h-3.5" /> Delete
                              </button>
                            ) : (
                              <span className="text-[11px] text-slate-400 italic px-2">Admins cannot be deleted</span>
                            )}
                          </div>
                        </div>

                        {isPending && (
                          <div className="pt-1">
                            <button
                              type="button"
                              onClick={() => setExpandedMemToken((p) => ({ ...p, [m.id]: !p[m.id] }))}
                              className="text-xs font-semibold text-emerald-700 hover:underline"
                            >
                              {tokOpen ? 'Hide Invite Token' : '📋 View Invite Token'}
                            </button>
                            {tokOpen && (
                              <div className="mt-2 flex items-center justify-between gap-2 bg-slate-50 p-2 rounded-lg border border-slate-200 text-xs">
                                <code className="break-all text-slate-800">{m.invite_token}</code>
                                <button
                                  type="button"
                                  onClick={async () => {
                                    await navigator.clipboard.writeText(m.invite_token);
                                    setCopiedMemTok(`m-${m.id}`);
                                    setTimeout(() => setCopiedMemTok(''), 2000);
                                  }}
                                  className="px-2 py-1 rounded bg-emerald-600 text-white shrink-0"
                                >
                                  {copiedMemTok === `m-${m.id}` ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
                                </button>
                              </div>
                            )}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </div>
        )}

        {/* TAB 5: ₹ BALANCE SHEET */}
        {!isSuperAdmin && activeTab === 'balance_sheet' && (
          <div className="space-y-4">
            {bsError && (
              <div className="bg-amber-50 border border-amber-200 rounded-2xl p-4 flex flex-wrap items-center justify-between gap-3 text-sm text-amber-900">
                <span>⚠️ {bsError}</span>
                <button
                  type="button"
                  onClick={loadAll}
                  className="px-3 py-1.5 rounded-xl bg-amber-600 text-white text-xs font-semibold hover:bg-amber-700"
                >
                  Retry
                </button>
              </div>
            )}
            {(Array.isArray(balanceSheet?.members) ? balanceSheet.members : []).length === 0 ? (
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
        </div>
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
        <div className="fixed inset-0 z-50 modal-backdrop flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-md w-full p-6 shadow-2xl">
            <div className="flex items-center justify-between mb-4">
              <h3 className="font-bold text-lg">🤖 Telegram Bot Integration</h3>
              <button onClick={() => setTgOpen(false)}><X className="w-5 h-5 text-slate-400" /></button>
            </div>
            {tgStatus?.connected || tgStatus?.linked ? (
              <div className="space-y-3">
                <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-sm text-emerald-800 font-semibold">
                  ✅ Telegram is already connected!
                  {tgStatus?.telegram_chat_id ? (
                    <span className="block text-xs font-normal text-emerald-700 mt-1">
                      Chat ID: {tgStatus.telegram_chat_id}
                    </span>
                  ) : null}
                </div>
                <button
                  onClick={async () => {
                    await api.post('/api/telegram/unlink');
                    setTgStatus({ connected: false, linked: false });
                    setTgLinkInfo(null);
                  }}
                  className="w-full py-2.5 rounded-xl bg-rose-600 hover:bg-rose-700 text-white font-semibold text-sm"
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
                {tgLinkInfo && (() => {
                  const dl = tgLinkInfo.deep_link || '';
                  const tok = tgLinkInfo.token || (dl.includes('?start=') ? dl.split('?start=')[1] : '');
                  const bot = tgLinkInfo.bot_username || (dl.match(/t\.me\/([^?]+)/)?.[1]) || 'bdgttrac_bot';
                  return (
                    <div className="p-3 rounded-xl bg-slate-100 text-xs space-y-2">
                      {dl && (
                        <a href={dl} target="_blank" rel="noreferrer" className="block text-center py-2 rounded-lg bg-sky-600 text-white font-semibold">
                          Open in Telegram
                        </a>
                      )}
                      <p>Or send to <b>@{bot}</b>:</p>
                      <code className="block bg-white p-2 rounded border border-slate-200 break-all">/start {tok}</code>
                    </div>
                  );
                })()}
              </div>
            )}
          </div>
        </div>
      )}

      {/* EDIT EXPENSE MODAL */}
      {editingExpense && (
        <div className="fixed inset-0 z-50 modal-backdrop flex items-center justify-center p-4">
          <div className="w-full max-w-md bg-white rounded-2xl shadow-2xl border border-slate-200 p-5 space-y-4 max-h-[90vh] overflow-y-auto">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-slate-900 text-base">Edit Expense</h3>
              <button onClick={() => setEditingExpense(null)} className="text-slate-400 hover:text-slate-700">
                <X className="w-5 h-5" />
              </button>
            </div>
            <form onSubmit={handleUpdateExpense} className="space-y-3 text-sm">
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">Date</label>
                <input
                  type="date"
                  required
                  value={editingExpense.date}
                  onChange={(e) => setEditingExpense({ ...editingExpense, date: e.target.value })}
                  className="w-full px-3 py-2 rounded-xl border border-slate-200"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">Category</label>
                <select
                  value={editingExpense.category}
                  onChange={(e) => setEditingExpense({ ...editingExpense, category: e.target.value })}
                  className="w-full px-3 py-2 rounded-xl border border-slate-200"
                >
                  {Array.from(
                    new Set([
                      editingExpense.category,
                      ...allocations.map((a) => a.Category || a.category).filter(Boolean),
                    ])
                  )
                    .filter(Boolean)
                    .map((c) => (
                      <option key={c} value={c}>{c}</option>
                    ))}
                </select>
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">Subcategory</label>
                <select
                  value={editingExpense.subcat}
                  onChange={(e) => setEditingExpense({ ...editingExpense, subcat: e.target.value })}
                  className="w-full px-3 py-2 rounded-xl border border-slate-200"
                >
                  {subcatOptions.map((s) => (
                    <option key={s} value={s}>{s}</option>
                  ))}
                </select>
                {editingExpense.subcat === CUSTOM_SUBCAT && (
                  <input
                    type="text"
                    required
                    value={editingExpense.customSubcat}
                    onChange={(e) => setEditingExpense({ ...editingExpense, customSubcat: e.target.value })}
                    placeholder="Enter custom subcategory"
                    className="mt-2 w-full px-3 py-2 rounded-xl border border-slate-200"
                  />
                )}
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-xs font-semibold text-slate-600 mb-1">Payment Mode</label>
                  <select
                    value={editingExpense.paymentMode}
                    onChange={(e) => setEditingExpense({ ...editingExpense, paymentMode: e.target.value })}
                    className="w-full px-3 py-2 rounded-xl border border-slate-200"
                  >
                    {PAYMENT_MODES.map((m) => (
                      <option key={m} value={m}>{m}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-600 mb-1">Spend Type</label>
                  <select
                    value={editingExpense.spendType}
                    onChange={(e) => setEditingExpense({ ...editingExpense, spendType: e.target.value })}
                    className="w-full px-3 py-2 rounded-xl border border-slate-200"
                  >
                    <option value="Necessary">Necessary</option>
                    <option value="Unnecessary">Unnecessary</option>
                  </select>
                </div>
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">Payment Details</label>
                <select
                  value={editingExpense.paymentDetails}
                  onChange={(e) => setEditingExpense({ ...editingExpense, paymentDetails: e.target.value })}
                  className="w-full px-3 py-2 rounded-xl border border-slate-200"
                >
                  {pdOptions.map((p) => (
                    <option key={p} value={p}>{p}</option>
                  ))}
                </select>
                {editingExpense.paymentDetails === CUSTOM_PD && (
                  <input
                    type="text"
                    value={editingExpense.customPaymentDetails}
                    onChange={(e) => setEditingExpense({ ...editingExpense, customPaymentDetails: e.target.value })}
                    placeholder="e.g. HDFC UPI, SBI Card"
                    className="mt-2 w-full px-3 py-2 rounded-xl border border-slate-200"
                  />
                )}
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">Amount (₹)</label>
                <input
                  type="number"
                  step="0.01"
                  min="0.01"
                  required
                  value={editingExpense.amount}
                  onChange={(e) => setEditingExpense({ ...editingExpense, amount: e.target.value })}
                  className="w-full px-3 py-2 rounded-xl border border-slate-200"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">Comment</label>
                <input
                  type="text"
                  value={editingExpense.comment}
                  onChange={(e) => setEditingExpense({ ...editingExpense, comment: e.target.value })}
                  placeholder="Optional note"
                  className="w-full px-3 py-2 rounded-xl border border-slate-200"
                />
              </div>
              <div className="flex gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setEditingExpense(null)}
                  className="flex-1 py-2.5 rounded-xl border border-slate-200 text-slate-700 font-semibold hover:bg-slate-50"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={editBusy}
                  className="flex-1 py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-semibold disabled:opacity-50"
                >
                  {editBusy ? 'Saving...' : 'Update Expense'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* DELETE MEMBER CONFIRMATION MODAL */}
      {confirmDeleteMember && (
        <div className="fixed inset-0 z-50 modal-backdrop flex items-center justify-center p-4">
          <div className="w-full max-w-sm bg-white rounded-2xl shadow-2xl border border-slate-200 p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-slate-900 text-base">Delete Family Member?</h3>
              <button onClick={() => setConfirmDeleteMember(null)} className="text-slate-400 hover:text-slate-700">
                <X className="w-5 h-5" />
              </button>
            </div>
            <p className="text-sm text-slate-600">
              Are you sure you want to delete <b>{confirmDeleteMember.full_name}</b> ({confirmDeleteMember.email})?
            </p>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => setConfirmDeleteMember(null)}
                className="flex-1 py-2.5 rounded-xl border border-slate-200 text-slate-700 font-semibold text-sm hover:bg-slate-50"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={async () => {
                  try {
                    await api.delete(`/api/households/${user.household_id}/members/${confirmDeleteMember.id}`);
                    notify(`Deleted ${confirmDeleteMember.full_name}`);
                    setConfirmDeleteMember(null);
                    loadAll();
                  } catch (err) {
                    notify(err?.response?.data?.detail || 'Failed to delete member', 'error');
                  }
                }}
                className="flex-1 py-2.5 rounded-xl bg-rose-600 hover:bg-rose-700 text-white font-semibold text-sm"
              >
                Delete
              </button>
            </div>
          </div>
        </div>
      )}

      {/* EDIT ALLOCATION MODAL */}
      {editingAllocation && (
        <div className="fixed inset-0 z-50 modal-backdrop flex items-center justify-center p-4">
          <div className="w-full max-w-md bg-white rounded-2xl shadow-2xl border border-slate-200 p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-slate-900 text-base">Edit Allocation</h3>
              <button onClick={() => setEditingAllocation(null)} className="text-slate-400 hover:text-slate-700">
                <X className="w-5 h-5" />
              </button>
            </div>
            <form onSubmit={handleUpdateAllocation} className="space-y-3 text-sm">
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">Category</label>
                <input
                  type="text"
                  required
                  value={editingAllocation.category}
                  onChange={(e) => setEditingAllocation({ ...editingAllocation, category: e.target.value })}
                  className="w-full px-3 py-2 rounded-xl border border-slate-200"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">Allocated Amount (₹)</label>
                <input
                  type="number"
                  step="0.01"
                  min="1"
                  required
                  value={editingAllocation.allocated_amount}
                  onChange={(e) => setEditingAllocation({ ...editingAllocation, allocated_amount: e.target.value })}
                  className="w-full px-3 py-2 rounded-xl border border-slate-200"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">Bank</label>
                <BankSelect
                  banks={banks}
                  value={editingAllocation.bank}
                  onChange={(b) => setEditingAllocation({ ...editingAllocation, bank: b })}
                  onBankCreated={(b) => setBanks((prev) => [...prev, b])}
                  placeholder="Select or add Bank"
                />
              </div>
              <div className="flex gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setEditingAllocation(null)}
                  className="flex-1 py-2.5 rounded-xl border border-slate-200 text-slate-700 font-semibold hover:bg-slate-50"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={editBusy}
                  className="flex-1 py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white font-semibold disabled:opacity-50"
                >
                  {editBusy ? 'Saving...' : 'Update Allocation'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* DELETE ALLOCATION CONFIRMATION MODAL */}
      {deletingAllocation && (
        <div className="fixed inset-0 z-50 modal-backdrop flex items-center justify-center p-4">
          <div className="w-full max-w-sm bg-white rounded-2xl shadow-2xl border border-slate-200 p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-slate-900 text-base">Confirm Delete Allocation</h3>
              <button onClick={() => setDeletingAllocation(null)} className="text-slate-400 hover:text-slate-700">
                <X className="w-5 h-5" />
              </button>
            </div>
            <p className="text-sm text-slate-600">
              Are you sure you want to permanently delete this allocation?
            </p>
            <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-xs space-y-1 text-slate-800">
              <div><b>Category:</b> {deletingAllocation.category}</div>
              {deletingAllocation.bank_name && <div><b>Bank:</b> {deletingAllocation.bank_name}</div>}
              <div><b>Allocated:</b> {fmtINR(deletingAllocation.allocated_amount)}</div>
            </div>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => setDeletingAllocation(null)}
                className="flex-1 py-2.5 rounded-xl border border-slate-200 text-slate-700 font-semibold text-sm hover:bg-slate-50"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={confirmDeleteAllocation}
                className="flex-1 py-2.5 rounded-xl bg-rose-600 hover:bg-rose-700 text-white font-semibold text-sm"
              >
                Delete Allocation
              </button>
            </div>
          </div>
        </div>
      )}

      {/* DELETE EXPENSE CONFIRMATION MODAL */}
      {deletingExpense && (
        <div className="fixed inset-0 z-50 modal-backdrop flex items-center justify-center p-4">
          <div className="w-full max-w-sm bg-white rounded-2xl shadow-2xl border border-slate-200 p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-slate-900 text-base">Confirm Delete Expense</h3>
              <button onClick={() => setDeletingExpense(null)} className="text-slate-400 hover:text-slate-700">
                <X className="w-5 h-5" />
              </button>
            </div>
            <p className="text-sm text-slate-600">
              Are you sure you want to permanently delete this expense?
            </p>
            <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-xs space-y-1 text-slate-800">
              <div><b>Date:</b> {deletingExpense.Date || deletingExpense.date}</div>
              <div><b>Category:</b> {deletingExpense.Category || deletingExpense.category} ({deletingExpense.Subcategory || deletingExpense.subcategory || '—'})</div>
              <div><b>Amount:</b> {fmtINR(deletingExpense.Amount ?? deletingExpense.amount)}</div>
            </div>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => setDeletingExpense(null)}
                className="flex-1 py-2.5 rounded-xl border border-slate-200 text-slate-700 font-semibold text-sm hover:bg-slate-50"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={confirmDeleteExpense}
                className="flex-1 py-2.5 rounded-xl bg-rose-600 hover:bg-rose-700 text-white font-semibold text-sm"
              >
                Delete Expense
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
