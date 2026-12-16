import React, { useState, useMemo } from 'react';
import {
  ResponsiveContainer,
  PieChart,
  Pie,
  Cell,
  Tooltip,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  AreaChart,
  Area,
  Legend,
} from 'recharts';
import { TrendingUp, PieChart as PieIcon, BarChart3, Activity, FilterX, CreditCard } from 'lucide-react';
import { fmtINR, MONTH_NAMES } from '../api/client';
import ColumnFilterHeader from './ColumnFilterHeader';

const PALETTE = [
  '#10b981', '#6366f1', '#f59e0b', '#ec4899', '#06b6d4',
  '#8b5cf6', '#f97316', '#14b8a6', '#ef4444', '#84cc16',
];

export default function ReviewAnalyticsBoard({
  month,
  year,
  incomes = [],
  allocations = [],
  expenses = [],
}) {
  const [selectedCat, setSelectedCat] = useState(null);
  const [trendMode, setTrendMode] = useState('daily'); // 'daily' | 'cumulative'
  const [allocFilters, setAllocFilters] = useState({});
  const [allocSort, setAllocSort] = useState({ col: null, dir: null });

  // Core KPIs
  const totalIncome = useMemo(
    () => incomes.reduce((s, r) => s + (Number(r.Amount ?? r.amount) || 0), 0),
    [incomes]
  );
  const totalAllocated = useMemo(
    () => allocations.reduce((s, r) => s + (Number(r['Allocated Amount'] ?? r.allocated_amount) || 0), 0),
    [allocations]
  );
  const totalSpentFromExp = useMemo(
    () => expenses.reduce((s, r) => s + (Number(r.Amount ?? r.amount) || 0), 0),
    [expenses]
  );
  const totalSpentFromAlloc = useMemo(
    () => allocations.reduce((s, r) => s + (Number(r['Spent Amount'] ?? r.spent_amount) || 0), 0),
    [allocations]
  );
  const totalSpent = totalSpentFromExp || totalSpentFromAlloc;
  const liquidity = totalIncome - totalAllocated;
  const savingsRate = totalIncome > 0 ? Math.round(((totalIncome - totalSpent) / totalIncome) * 100) : 0;
  const utilizationPct = totalAllocated > 0 ? Math.round((totalSpent / totalAllocated) * 100) : 0;

  // Filtered expenses when a category slice/bar is clicked
  const scopedExpenses = useMemo(() => {
    if (!selectedCat) return expenses;
    return expenses.filter((e) => (e.Category || e.category) === selectedCat);
  }, [expenses, selectedCat]);

  // 1. Category Breakdown (from expenses, falling back to allocations)
  const categoryData = useMemo(() => {
    const map = {};
    expenses.forEach((e) => {
      const cat = e.Category || e.category || 'Uncategorized';
      map[cat] = (map[cat] || 0) + (Number(e.Amount ?? e.amount) || 0);
    });
    if (Object.keys(map).length === 0) {
      allocations.forEach((a) => {
        const cat = a.Category || a.category || 'Uncategorized';
        const val = Number(a['Spent Amount'] ?? a.spent_amount) || 0;
        if (val > 0) map[cat] = (map[cat] || 0) + val;
      });
    }
    return Object.entries(map)
      .map(([name, value]) => ({ name, value: Number(value.toFixed(2)) }))
      .sort((a, b) => b.value - a.value);
  }, [expenses, allocations]);

  // 2. Allocated vs Spent Bar Data
  const allocVsSpentData = useMemo(() => {
    const expMap = {};
    expenses.forEach((e) => {
      const c = e.Category || e.category || 'Other';
      expMap[c] = (expMap[c] || 0) + (Number(e.Amount ?? e.amount) || 0);
    });
    return allocations.map((a) => {
      const cat = a.Category || a.category || 'Other';
      const alloc = Number(a['Allocated Amount'] ?? a.allocated_amount) || 0;
      const spent = expMap[cat] ?? (Number(a['Spent Amount'] ?? a.spent_amount) || 0);
      return {
        category: cat,
        Allocated: Number(alloc.toFixed(2)),
        Spent: Number(spent.toFixed(2)),
        Balance: Number((alloc - spent).toFixed(2)),
        pct: alloc > 0 ? Math.round((spent / alloc) * 100) : 0,
      };
    });
  }, [allocations, expenses]);

  // 3. Daily / Cumulative Trend Data
  const trendData = useMemo(() => {
    const byDate = {};
    scopedExpenses.forEach((e) => {
      const d = String(e.Date || e.date || '').slice(0, 10);
      if (!d) return;
      byDate[d] = (byDate[d] || 0) + (Number(e.Amount ?? e.amount) || 0);
    });
    const sortedDates = Object.keys(byDate).sort();
    let running = 0;
    return sortedDates.map((d) => {
      const daily = Number(byDate[d].toFixed(2));
      running = Number((running + daily).toFixed(2));
      return {
        date: d.slice(5), // MM-DD
        Daily: daily,
        Cumulative: running,
      };
    });
  }, [scopedExpenses]);

  // 4. Spend Type Breakdown (Necessary vs Unnecessary)
  const spendTypeData = useMemo(() => {
    let nec = 0;
    let unnec = 0;
    scopedExpenses.forEach((e) => {
      const amt = Number(e.Amount ?? e.amount) || 0;
      if ((e.Spend_Type || e.spend_type) === 'Unnecessary') unnec += amt;
      else nec += amt;
    });
    return [
      { name: 'Necessary', value: Number(nec.toFixed(2)), color: '#10b981' },
      { name: 'Unnecessary', value: Number(unnec.toFixed(2)), color: '#f43f5e' },
    ].filter((x) => x.value > 0);
  }, [scopedExpenses]);

  // 5. Payment Mode Breakdown
  const paymentModeData = useMemo(() => {
    const map = {};
    scopedExpenses.forEach((e) => {
      const pm = e.Payment_Mode || e.payment_mode || 'Other';
      map[pm] = (map[pm] || 0) + (Number(e.Amount ?? e.amount) || 0);
    });
    return Object.entries(map)
      .map(([mode, amount]) => ({ mode, amount: Number(amount.toFixed(2)) }))
      .sort((a, b) => b.amount - a.amount);
  }, [scopedExpenses]);

  // 6. Top Subcategories
  const topSubcats = useMemo(() => {
    const map = {};
    scopedExpenses.forEach((e) => {
      const sub = e.Subcategory || e.subcategory || 'Others';
      map[sub] = (map[sub] || 0) + (Number(e.Amount ?? e.amount) || 0);
    });
    const total = Object.values(map).reduce((s, v) => s + v, 0);
    return Object.entries(map)
      .map(([name, amount]) => ({
        name,
        amount,
        pct: total > 0 ? Math.round((amount / total) * 100) : 0,
      }))
      .sort((a, b) => b.amount - a.amount)
      .slice(0, 6);
  }, [scopedExpenses]);

  // Allocation Status Table filtering
  const getAllocCol = (r, col) => {
    if (col === 'category') return r.category;
    if (col === 'allocated') return fmtINR(r.Allocated);
    if (col === 'spent') return fmtINR(r.Spent);
    if (col === 'balance') return fmtINR(r.Balance);
    if (col === 'status') return r.Balance < 0 ? 'Over Budget' : r.pct >= 80 ? 'Near Limit' : 'On Track';
    return '—';
  };

  const filteredAllocRows = allocVsSpentData
    .filter((r) =>
      Object.entries(allocFilters).every(
        ([col, allowed]) => !Array.isArray(allowed) || allowed.includes(getAllocCol(r, col))
      )
    )
    .sort((a, b) => {
      if (!allocSort.col || !allocSort.dir) return 0;
      if (['allocated', 'spent', 'balance'].includes(allocSort.col)) {
        const k = allocSort.col === 'allocated' ? 'Allocated' : allocSort.col === 'spent' ? 'Spent' : 'Balance';
        return allocSort.dir === 'asc' ? a[k] - b[k] : b[k] - a[k];
      }
      const cmp = getAllocCol(a, allocSort.col).localeCompare(getAllocCol(b, allocSort.col));
      return allocSort.dir === 'asc' ? cmp : -cmp;
    });

  return (
    <div className="space-y-6">
      {/* Header + Active Category Filter Pill */}
      <div className="bg-white rounded-2xl p-4 border border-slate-200 shadow-sm flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold text-slate-900 flex items-center gap-2">
            <Activity className="w-5 h-5 text-emerald-600" />
            Interactive Spending Analytics — {MONTH_NAMES[month]} {year}
          </h2>
          <p className="text-xs text-slate-500">
            Click any category slice or bar to drill down into subcategories, payment modes & daily trends.
          </p>
        </div>
        {selectedCat && (
          <button
            onClick={() => setSelectedCat(null)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-indigo-50 text-indigo-700 hover:bg-indigo-100 text-xs font-semibold border border-indigo-200"
          >
            <FilterX className="w-3.5 h-3.5" />
            Filtered: {selectedCat} (Clear)
          </button>
        )}
      </div>

      {/* Health Summary Strip */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-white rounded-2xl p-4 border border-slate-200 shadow-sm">
          <p className="text-xs font-semibold text-slate-500 uppercase">Liquidity (Unallocated)</p>
          <p className={`text-2xl font-extrabold mt-1 ${liquidity < 0 ? 'text-rose-600' : 'text-emerald-600'}`}>
            {fmtINR(liquidity)}
          </p>
          <p className="text-[11px] text-slate-400 mt-1">Income minus Allocated</p>
        </div>
        <div className="bg-white rounded-2xl p-4 border border-slate-200 shadow-sm">
          <p className="text-xs font-semibold text-slate-500 uppercase">Net Savings Rate</p>
          <p className={`text-2xl font-extrabold mt-1 ${savingsRate < 0 ? 'text-rose-600' : 'text-teal-600'}`}>
            {savingsRate}%
          </p>
          <p className="text-[11px] text-slate-400 mt-1">
            Net Saved: {fmtINR(totalIncome - totalSpent)}
          </p>
        </div>
        <div className="bg-white rounded-2xl p-4 border border-slate-200 shadow-sm">
          <p className="text-xs font-semibold text-slate-500 uppercase">Budget Utilization</p>
          <p className={`text-2xl font-extrabold mt-1 ${utilizationPct > 100 ? 'text-rose-600' : 'text-indigo-600'}`}>
            {utilizationPct}%
          </p>
          <div className="w-full h-1.5 bg-slate-100 rounded-full mt-2 overflow-hidden">
            <div
              className={`h-full rounded-full ${utilizationPct > 100 ? 'bg-rose-500' : 'bg-indigo-600'}`}
              style={{ width: `${Math.min(100, Math.max(0, utilizationPct))}%` }}
            />
          </div>
        </div>
        <div className="bg-white rounded-2xl p-4 border border-slate-200 shadow-sm">
          <p className="text-xs font-semibold text-slate-500 uppercase">Transactions</p>
          <p className="text-2xl font-extrabold text-slate-900 mt-1">{scopedExpenses.length}</p>
          <p className="text-[11px] text-slate-400 mt-1">
            Avg: {fmtINR(scopedExpenses.length ? scopedExpenses.reduce((s, e) => s + (Number(e.Amount ?? e.amount) || 0), 0) / scopedExpenses.length : 0)}
          </p>
        </div>
      </div>

      {/* Row 1: Category Donut + Allocated vs Spent Grouped Bar */}
      <div className="grid lg:grid-cols-2 gap-6">
        <div className="bg-white rounded-2xl p-5 border border-slate-200 shadow-sm">
          <h3 className="font-bold text-slate-900 mb-3 flex items-center gap-2">
            <PieIcon className="w-4 h-4 text-emerald-600" /> Spending by Category
          </h3>
          {categoryData.length === 0 ? (
            <p className="text-sm text-slate-400 py-16 text-center">No spending data for this period.</p>
          ) : (
            <div className="h-72">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={categoryData}
                    dataKey="value"
                    nameKey="name"
                    cx="50%"
                    cy="50%"
                    innerRadius={58}
                    outerRadius={95}
                    paddingAngle={3}
                    onClick={(entry) =>
                      setSelectedCat((prev) => (prev === entry.name ? null : entry.name))
                    }
                    className="cursor-pointer outline-none"
                  >
                    {categoryData.map((entry, idx) => (
                      <Cell
                        key={entry.name}
                        fill={PALETTE[idx % PALETTE.length]}
                        opacity={!selectedCat || selectedCat === entry.name ? 1 : 0.35}
                      />
                    ))}
                  </Pie>
                  <Tooltip
                    contentStyle={{ backgroundColor: '#0f172a', borderColor: '#334155', borderRadius: 12, color: '#f8fafc' }}
                    itemStyle={{ color: '#e2e8f0' }}
                    formatter={(val) => fmtINR(val)}
                  />
                  <Legend />
                </PieChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        <div className="bg-white rounded-2xl p-5 border border-slate-200 shadow-sm">
          <h3 className="font-bold text-slate-900 mb-3 flex items-center gap-2">
            <BarChart3 className="w-4 h-4 text-indigo-600" /> Allocated vs. Spent
          </h3>
          {allocVsSpentData.length === 0 ? (
            <p className="text-sm text-slate-400 py-16 text-center">No allocations set for this period.</p>
          ) : (
            <div className="h-72">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={allocVsSpentData} margin={{ top: 10, right: 10, left: 0, bottom: 5 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="category" tick={{ fontSize: 11, fill: '#94a3b8' }} />
                  <YAxis tick={{ fontSize: 11, fill: '#94a3b8' }} />
                  <Tooltip
                    contentStyle={{ backgroundColor: '#0f172a', borderColor: '#334155', borderRadius: 12, color: '#f8fafc' }}
                    formatter={(val) => fmtINR(val)}
                  />
                  <Legend />
                  <Bar
                    dataKey="Allocated"
                    fill="#6366f1"
                    radius={[6, 6, 0, 0]}
                    onClick={(d) => setSelectedCat((p) => (p === d.category ? null : d.category))}
                    className="cursor-pointer"
                  />
                  <Bar
                    dataKey="Spent"
                    fill="#10b981"
                    radius={[6, 6, 0, 0]}
                    onClick={(d) => setSelectedCat((p) => (p === d.category ? null : d.category))}
                    className="cursor-pointer"
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>
      </div>

      {/* Row 2: Daily/Cumulative Cashflow Trend + Spend Type & Payment Mode */}
      <div className="grid lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 bg-white rounded-2xl p-5 border border-slate-200 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
            <h3 className="font-bold text-slate-900 flex items-center gap-2">
              <TrendingUp className="w-4 h-4 text-teal-600" />
              {selectedCat ? `${selectedCat} ` : ''}Spending Velocity
            </h3>
            <div className="flex bg-slate-100 p-0.5 rounded-lg text-xs font-semibold">
              <button
                onClick={() => setTrendMode('daily')}
                className={`px-2.5 py-1 rounded-md ${trendMode === 'daily' ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-500'}`}
              >
                Daily
              </button>
              <button
                onClick={() => setTrendMode('cumulative')}
                className={`px-2.5 py-1 rounded-md ${trendMode === 'cumulative' ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-500'}`}
              >
                Cumulative
              </button>
            </div>
          </div>
          {trendData.length === 0 ? (
            <p className="text-sm text-slate-400 py-16 text-center">No daily expense entries to plot.</p>
          ) : (
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={trendData} margin={{ top: 10, right: 10, left: 0, bottom: 5 }}>
                  <defs>
                    <linearGradient id="spendGrad" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#10b981" stopOpacity={0.35} />
                      <stop offset="95%" stopColor="#10b981" stopOpacity={0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="date" tick={{ fontSize: 11, fill: '#94a3b8' }} />
                  <YAxis tick={{ fontSize: 11, fill: '#94a3b8' }} />
                  <Tooltip
                    contentStyle={{ backgroundColor: '#0f172a', borderColor: '#334155', borderRadius: 12, color: '#f8fafc' }}
                    formatter={(val) => fmtINR(val)}
                  />
                  <Area
                    type="monotone"
                    dataKey={trendMode === 'daily' ? 'Daily' : 'Cumulative'}
                    stroke="#10b981"
                    strokeWidth={2.5}
                    fillOpacity={1}
                    fill="url(#spendGrad)"
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        <div className="space-y-6">
          {/* Necessary vs Unnecessary */}
          <div className="bg-white rounded-2xl p-5 border border-slate-200 shadow-sm">
            <h3 className="font-bold text-slate-900 mb-3">Spend Type Discipline</h3>
            {spendTypeData.length === 0 ? (
              <p className="text-xs text-slate-400">No expense data.</p>
            ) : (
              <div className="space-y-2.5">
                {spendTypeData.map((s) => {
                  const tot = spendTypeData.reduce((acc, x) => acc + x.value, 0);
                  const pct = tot > 0 ? Math.round((s.value / tot) * 100) : 0;
                  return (
                    <div key={s.name}>
                      <div className="flex justify-between text-xs font-semibold mb-1">
                        <span className={s.name === 'Unnecessary' ? 'text-rose-700' : 'text-emerald-700'}>
                          {s.name} ({pct}%)
                        </span>
                        <span>{fmtINR(s.value)}</span>
                      </div>
                      <div className="w-full h-2 bg-slate-100 rounded-full overflow-hidden">
                        <div
                          className="h-full rounded-full"
                          style={{ width: `${pct}%`, backgroundColor: s.color }}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Payment Modes & Top Subcategories */}
          <div className="bg-white rounded-2xl p-5 border border-slate-200 shadow-sm">
            <h3 className="font-bold text-slate-900 mb-3 flex items-center gap-2">
              <CreditCard className="w-4 h-4 text-indigo-600" /> Payment Modes
            </h3>
            {paymentModeData.length === 0 ? (
              <p className="text-xs text-slate-400">No payment data.</p>
            ) : (
              <div className="space-y-2 text-xs">
                {paymentModeData.map((p) => (
                  <div key={p.mode} className="flex items-center justify-between p-2 rounded-lg bg-slate-50">
                    <span className="font-semibold text-slate-700">{p.mode}</span>
                    <span className="font-bold text-slate-900">{fmtINR(p.amount)}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Row 3: Top Subcategories + Allocation Status Table */}
      <div className="grid lg:grid-cols-3 gap-6">
        <div className="bg-white rounded-2xl p-5 border border-slate-200 shadow-sm">
          <h3 className="font-bold text-slate-900 mb-3">Top Spending Subcategories</h3>
          {topSubcats.length === 0 ? (
            <p className="text-xs text-slate-400">No subcategories recorded.</p>
          ) : (
            <div className="space-y-3">
              {topSubcats.map((sub, i) => (
                <div key={sub.name}>
                  <div className="flex justify-between text-xs font-semibold mb-1">
                    <span className="text-slate-700">{i + 1}. {sub.name}</span>
                    <span className="text-slate-900">{fmtINR(sub.amount)} ({sub.pct}%)</span>
                  </div>
                  <div className="w-full h-1.5 bg-slate-100 rounded-full overflow-hidden">
                    <div
                      className="h-full rounded-full"
                      style={{ width: `${sub.pct}%`, backgroundColor: PALETTE[i % PALETTE.length] }}
                    />
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="lg:col-span-2 bg-white rounded-2xl p-5 border border-slate-200 shadow-sm">
          <h3 className="font-bold text-slate-900 mb-3">Allocation Health Matrix</h3>
          {allocVsSpentData.length === 0 ? (
            <p className="text-xs text-slate-400">No allocations set for this month.</p>
          ) : (
            <div className="overflow-x-auto min-h-[200px]">
              <table className="w-full text-xs sm:text-sm">
                <thead>
                  <tr className="text-left text-xs uppercase text-slate-500 border-b border-slate-200">
                    <ColumnFilterHeader label="Category" values={allocVsSpentData.map((r) => getAllocCol(r, 'category'))} selectedValues={allocFilters.category} onChangeFilter={(v) => setAllocFilters((f) => ({ ...f, category: v }))} sortDir={allocSort.col === 'category' ? allocSort.dir : null} onChangeSort={(d) => setAllocSort({ col: d ? 'category' : null, dir: d })} />
                    <ColumnFilterHeader label="Allocated" align="right" values={allocVsSpentData.map((r) => getAllocCol(r, 'allocated'))} selectedValues={allocFilters.allocated} onChangeFilter={(v) => setAllocFilters((f) => ({ ...f, allocated: v }))} sortDir={allocSort.col === 'allocated' ? allocSort.dir : null} onChangeSort={(d) => setAllocSort({ col: d ? 'allocated' : null, dir: d })} />
                    <ColumnFilterHeader label="Spent" align="right" values={allocVsSpentData.map((r) => getAllocCol(r, 'spent'))} selectedValues={allocFilters.spent} onChangeFilter={(v) => setAllocFilters((f) => ({ ...f, spent: v }))} sortDir={allocSort.col === 'spent' ? allocSort.dir : null} onChangeSort={(d) => setAllocSort({ col: d ? 'spent' : null, dir: d })} />
                    <ColumnFilterHeader label="Balance" align="right" values={allocVsSpentData.map((r) => getAllocCol(r, 'balance'))} selectedValues={allocFilters.balance} onChangeFilter={(v) => setAllocFilters((f) => ({ ...f, balance: v }))} sortDir={allocSort.col === 'balance' ? allocSort.dir : null} onChangeSort={(d) => setAllocSort({ col: d ? 'balance' : null, dir: d })} />
                    <ColumnFilterHeader label="Status" values={allocVsSpentData.map((r) => getAllocCol(r, 'status'))} selectedValues={allocFilters.status} onChangeFilter={(v) => setAllocFilters((f) => ({ ...f, status: v }))} />
                  </tr>
                </thead>
                <tbody>
                  {filteredAllocRows.map((r) => {
                    const statusLabel = getAllocCol(r, 'status');
                    return (
                      <tr key={r.category} className="border-b border-slate-100">
                        <td className="py-2.5 pr-2 font-semibold text-slate-900">{r.category}</td>
                        <td className="py-2.5 pr-2 text-right">{fmtINR(r.Allocated)}</td>
                        <td className="py-2.5 pr-2 text-right text-rose-600 font-semibold">{fmtINR(r.Spent)}</td>
                        <td className={`py-2.5 pr-2 text-right font-bold ${r.Balance < 0 ? 'text-rose-600' : 'text-emerald-600'}`}>
                          {fmtINR(r.Balance)}
                        </td>
                        <td className="py-2.5">
                          <span className={`px-2 py-0.5 rounded-full text-[11px] font-semibold ${
                            statusLabel === 'Over Budget'
                              ? 'bg-rose-100 text-rose-700'
                              : statusLabel === 'Near Limit'
                              ? 'bg-amber-100 text-amber-800'
                              : 'bg-emerald-100 text-emerald-700'
                          }`}>
                            {statusLabel} ({r.pct}%)
                          </span>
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
    </div>
  );
}
