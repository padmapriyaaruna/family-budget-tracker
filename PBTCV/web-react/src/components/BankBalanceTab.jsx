import React, { useState, useEffect, useCallback } from 'react';
import { Landmark, RefreshCw, Check, X, History, AlertCircle } from 'lucide-react';
import { api, fmtINR } from '../api/client';

const TYPE_META = {
  DEBT: {
    label: 'Debt',
    badgeClass: 'bg-rose-50 text-rose-700 border-rose-200',
  },
  ADHOC_ADD: {
    label: 'Ad-hoc Add',
    badgeClass: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  },
  ADHOC_SUB: {
    label: 'Ad-hoc Sub',
    badgeClass: 'bg-amber-50 text-amber-800 border-amber-200',
  },
};

export default function BankBalanceTab({ userId, defaultYear, notify }) {
  const [selectedYear, setSelectedYear] = useState(defaultYear || new Date().getFullYear());
  const [summary, setSummary] = useState({
    year: defaultYear || new Date().getFullYear(),
    available_years: [defaultYear || new Date().getFullYear()],
    rows: [],
    adjustments: [],
  });
  const [loading, setLoading] = useState(false);

  // Inline draft inputs keyed by `${bank_id}_${type}`
  const [drafts, setDrafts] = useState({});

  // Reason modal state when user submits/changes Debt, Add Adhoc Amt, or Adhoc Amt Sub
  const [pendingAdj, setPendingAdj] = useState(null); // { bank_id, bank_name, adjustment_type, amount }
  const [reasonText, setReasonText] = useState('');
  const [savingAdj, setSavingAdj] = useState(false);

  const loadSummary = useCallback(async (yr) => {
    if (!userId) return;
    setLoading(true);
    try {
      const res = await api.get(`/api/bank-balance/${userId}`, { params: { year: yr } });
      const data = res.data?.data || { year: yr, available_years: [yr], rows: [], adjustments: [] };
      setSummary(data);
      setDrafts({});
    } catch (err) {
      notify(err?.response?.data?.detail || 'Failed to load bank balance summary', 'error');
    } finally {
      setLoading(false);
    }
  }, [userId, notify]);

  useEffect(() => {
    loadSummary(selectedYear);
  }, [selectedYear, loadSummary]);

  const yearOptions = Array.from(
    new Set([
      ...(summary.available_years || []),
      selectedYear,
      new Date().getFullYear(),
      new Date().getFullYear() - 1,
    ])
  ).sort((a, b) => Number(b) - Number(a));

  const triggerReasonModal = (row, adjustmentType) => {
    const key = `${row.bank_id}_${adjustmentType}`;
    const rawVal = drafts[key];
    if (rawVal === undefined || rawVal === '') return;
    const num = parseFloat(rawVal);
    if (Number.isNaN(num) || num <= 0) {
      notify('Enter a positive amount (> 0) to record an adjustment.', 'error');
      return;
    }
    setPendingAdj({
      bank_id: row.bank_id,
      bank_name: row.bank_name,
      adjustment_type: adjustmentType,
      amount: num,
    });
    setReasonText('');
  };

  const handleConfirmAdjustment = async (e) => {
    e.preventDefault();
    if (!pendingAdj) return;
    if (!reasonText.trim()) {
      notify('Reason is required.', 'error');
      return;
    }
    setSavingAdj(true);
    try {
      const res = await api.post('/api/bank-balance/adjustments', {
        user_id: userId,
        year: selectedYear,
        bank_id: pendingAdj.bank_id,
        adjustment_type: pendingAdj.adjustment_type,
        amount: pendingAdj.amount,
        reason: reasonText.trim(),
      });
      if (res.data?.data) {
        setSummary(res.data.data);
      } else {
        await loadSummary(selectedYear);
      }
      setDrafts((prev) => {
        const next = { ...prev };
        delete next[`${pendingAdj.bank_id}_${pendingAdj.adjustment_type}`];
        return next;
      });
      setPendingAdj(null);
      setReasonText('');
      notify('Bank balance adjustment recorded!');
    } catch (err) {
      notify(err?.response?.data?.detail || 'Failed to save adjustment', 'error');
    } finally {
      setSavingAdj(false);
    }
  };

  const renderEditableCell = (row, adjustmentType, currentTotal) => {
    const key = `${row.bank_id}_${adjustmentType}`;
    const val = drafts[key] ?? '';
    return (
      <td className="py-2.5 px-2">
        <div className="space-y-1">
          <div className="text-[11px] font-semibold text-slate-500 tabular-nums">
            Total: <span className="text-slate-900 font-bold">{fmtINR(currentTotal)}</span>
          </div>
          <div className="flex items-center gap-1">
            <input
              type="number"
              step="0.01"
              min="0.01"
              value={val}
              onChange={(e) => setDrafts((p) => ({ ...p, [key]: e.target.value }))}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  e.preventDefault();
                  triggerReasonModal(row, adjustmentType);
                }
              }}
              placeholder="+ Amount"
              className="w-24 px-2 py-1 rounded-lg border border-slate-200 text-xs tabular-nums"
            />
            <button
              type="button"
              onClick={() => triggerReasonModal(row, adjustmentType)}
              disabled={!val}
              title="Apply adjustment & enter reason"
              className="p-1.5 rounded-lg btn-3d btn-3d-indigo disabled:opacity-40"
            >
              <Check className="w-3 h-3" />
            </button>
          </div>
        </div>
      </td>
    );
  };

  return (
    <div className="space-y-5">
      {/* Top Year Filter Bar */}
      <div className="bg-white rounded-2xl p-4 border border-slate-200 shadow-sm flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <div className="w-9 h-9 rounded-xl bg-indigo-50 text-indigo-700 flex items-center justify-center border border-indigo-200">
            <Landmark className="w-5 h-5" />
          </div>
          <div>
            <h2 className="text-lg font-bold text-slate-900">Bank Balance</h2>
            <p className="text-xs text-slate-500">
              Curr Yr Bal = (Cumulative Curr Yr Bal Value + Add Adhoc Amt) - (Cumulative Debt + Adhoc Amt Sub)
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <label className="text-xs font-bold uppercase tracking-wider text-slate-500">Year:</label>
          <select
            value={selectedYear}
            onChange={(e) => setSelectedYear(Number(e.target.value))}
            className="px-3 py-1.5 rounded-xl border border-slate-200 text-sm font-bold"
          >
            {yearOptions.map((y) => (
              <option key={y} value={y}>{y}</option>
            ))}
          </select>
          <button
            type="button"
            onClick={() => loadSummary(selectedYear)}
            disabled={loading}
            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl btn-3d btn-3d-slate text-xs font-semibold"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} /> Refresh
          </button>
        </div>
      </div>

      {/* Two-Column Layout: Main Table (Left) + Adjustment Reasons Panel (Right under Year Dropdown) */}
      <div className="grid lg:grid-cols-3 gap-6 items-start">
        <div className="lg:col-span-2 bg-white rounded-2xl p-5 border border-slate-200 shadow-sm">
          <h3 className="font-bold text-slate-900 mb-3">
            Bank Balance Summary — {selectedYear}
          </h3>
          {summary.rows.length === 0 ? (
            <div className="p-6 text-center text-sm text-slate-500 bg-slate-50 rounded-xl border border-slate-200">
              No bank activity recorded yet. Select a <b>Deposit Bank</b> when adding Income or a <b>Bank</b> when adding an Allocation to see live bank balances here.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-xs sm:text-sm">
                <thead>
                  <tr className="text-left text-xs uppercase text-slate-500 border-b border-slate-200">
                    <th className="py-2.5 pr-2">Bank</th>
                    <th className="py-2.5 px-2 text-right">Bal Car Prev Yr</th>
                    <th className="py-2.5 px-2 text-right">Curr Yr Bal</th>
                    <th className="py-2.5 px-2">Debt</th>
                    <th className="py-2.5 px-2">Add Adhoc Amt</th>
                    <th className="py-2.5 px-2">Adhoc Amt Sub</th>
                  </tr>
                </thead>
                <tbody>
                  {summary.rows.map((r) => (
                    <tr key={r.bank_id} className="border-b border-slate-100 align-top">
                      <td className="py-3 pr-2 font-bold text-slate-900 whitespace-nowrap">
                        {r.bank_name}
                      </td>
                      <td className="py-3 px-2 text-right font-semibold tabular-nums text-slate-700">
                        {fmtINR(r.bal_car_prev_yr)}
                      </td>
                      <td className={`py-3 px-2 text-right font-extrabold tabular-nums ${r.curr_yr_bal < 0 ? 'text-rose-600' : 'text-emerald-600'}`}>
                        {fmtINR(r.curr_yr_bal)}
                      </td>
                      {renderEditableCell(r, 'DEBT', r.debt)}
                      {renderEditableCell(r, 'ADHOC_ADD', r.add_adhoc_amt)}
                      {renderEditableCell(r, 'ADHOC_SUB', r.adhoc_amt_sub)}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* Right Side: Adjustment Reasons / Audit Log */}
        <div className="bg-white rounded-2xl p-5 border border-slate-200 shadow-sm space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="font-bold text-slate-900 flex items-center gap-2 text-sm">
              <History className="w-4 h-4 text-indigo-500" />
              Adjustment Reasons ({selectedYear})
            </h3>
            <span className="text-xs font-semibold text-slate-500">
              {summary.adjustments.length}
            </span>
          </div>

          {summary.adjustments.length === 0 ? (
            <p className="text-xs text-slate-500 py-4 text-center">
              No adjustments recorded for {selectedYear}. Enter an amount in Debt, Add Adhoc Amt, or Adhoc Amt Sub to log one.
            </p>
          ) : (
            <div className="space-y-2.5 max-h-[460px] overflow-y-auto pr-1">
              {summary.adjustments.map((adj) => {
                const meta = TYPE_META[adj.adjustment_type] || TYPE_META.DEBT;
                return (
                  <div
                    key={adj.id}
                    className="p-3 rounded-xl bg-slate-50 border border-slate-200 space-y-1.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-bold text-xs text-slate-900">{adj.bank_name}</span>
                      <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold border ${meta.badgeClass}`}>
                        {meta.label}
                      </span>
                    </div>
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-extrabold tabular-nums text-slate-900">
                        {fmtINR(adj.amount)}
                      </span>
                      <span className="text-[11px] text-slate-500">{adj.created_at}</span>
                    </div>
                    <p className="text-xs text-slate-700 leading-relaxed">{adj.reason}</p>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>

      {/* Reason Popup Modal */}
      {pendingAdj && (
        <div className="fixed inset-0 z-50 bg-black/60 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="w-full max-w-md card-3d bg-white rounded-2xl p-6 shadow-2xl space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-slate-900 text-base flex items-center gap-2">
                <AlertCircle className="w-5 h-5 text-indigo-500" />
                Enter Adjustment Reason
              </h3>
              <button
                type="button"
                onClick={() => setPendingAdj(null)}
                className="text-slate-400 hover:text-slate-700"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="p-3 rounded-xl bg-slate-50 border border-slate-200 text-xs space-y-1">
              <div><b>Bank:</b> {pendingAdj.bank_name}</div>
              <div><b>Type:</b> {TYPE_META[pendingAdj.adjustment_type]?.label || pendingAdj.adjustment_type}</div>
              <div><b>Amount:</b> <span className="font-bold tabular-nums">{fmtINR(pendingAdj.amount)}</span> ({selectedYear})</div>
            </div>

            <form onSubmit={handleConfirmAdjustment} className="space-y-3">
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">
                  Reason (Required)
                </label>
                <textarea
                  rows={3}
                  required
                  autoFocus
                  value={reasonText}
                  onChange={(e) => setReasonText(e.target.value)}
                  placeholder="Explain why this Debt / Ad-hoc adjustment is being recorded..."
                  className="w-full px-3 py-2 rounded-xl input-3d text-sm"
                />
              </div>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => setPendingAdj(null)}
                  className="flex-1 py-2.5 rounded-xl btn-3d btn-3d-slate text-xs font-bold"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={savingAdj}
                  className="flex-1 py-2.5 rounded-xl btn-3d btn-3d-indigo text-xs font-bold disabled:opacity-50"
                >
                  {savingAdj ? 'Saving...' : 'Save Adjustment'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
