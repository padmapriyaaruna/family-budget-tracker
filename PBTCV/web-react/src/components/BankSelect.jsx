import React, { useState, useRef, useEffect } from 'react';
import { ChevronDown, Plus, Search, Building2, X } from 'lucide-react';
import { api } from '../api/client';

/**
 * Searchable + Creatable Bank Dropdown (Indian banks + custom persisted banks).
 * value: { id, name } | null
 * onChange: (bankObj | null) => void
 * onBankCreated: (newBankObj) => void
 */
export default function BankSelect({
  banks = [],
  value = null,
  onChange,
  onBankCreated,
  placeholder = 'Select or type bank name...',
}) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [creating, setCreating] = useState(false);
  const wrapRef = useRef(null);

  useEffect(() => {
    const onDocClick = (e) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target)) {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', onDocClick);
    return () => document.removeEventListener('mousedown', onDocClick);
  }, []);

  const trimmed = query.trim();
  const filtered = banks.filter((b) =>
    b.name.toLowerCase().includes(trimmed.toLowerCase())
  );
  const exactMatch = banks.some(
    (b) => b.name.toLowerCase() === trimmed.toLowerCase()
  );

  const handleCreate = async () => {
    if (!trimmed || creating) return;
    setCreating(true);
    try {
      const res = await api.post('/api/banks', { name: trimmed });
      const created = res.data?.data;
      if (created) {
        if (onBankCreated) onBankCreated(created);
        onChange(created);
        setQuery('');
        setOpen(false);
      }
    } catch {
      // Fallback: pass raw name so parent submit still creates/resolves it
      onChange({ id: null, name: trimmed });
      setQuery('');
      setOpen(false);
    } finally {
      setCreating(false);
    }
  };

  return (
    <div ref={wrapRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="w-full px-3 py-2 rounded-xl border border-slate-200 flex items-center justify-between gap-2 text-left text-sm bg-white"
      >
        <span className="flex items-center gap-2 truncate">
          <Building2 className="w-4 h-4 text-indigo-500 shrink-0" />
          <span className={value?.name ? 'text-slate-900 font-medium truncate' : 'text-slate-500 truncate'}>
            {value?.name || placeholder}
          </span>
        </span>
        <span className="flex items-center gap-1 shrink-0">
          {value?.name && (
            <span
              role="button"
              tabIndex={-1}
              onClick={(e) => {
                e.stopPropagation();
                onChange(null);
              }}
              className="p-0.5 rounded hover:bg-slate-200/60 text-slate-400"
              title="Clear bank"
            >
              <X className="w-3.5 h-3.5" />
            </span>
          )}
          <ChevronDown className="w-4 h-4 text-slate-400" />
        </span>
      </button>

      {open && (
        <div className="absolute left-0 right-0 mt-1 z-50 card-3d rounded-xl shadow-2xl border border-slate-200 p-2 space-y-1.5">
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-2.5" />
            <input
              type="text"
              autoFocus
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && trimmed && !exactMatch) {
                  e.preventDefault();
                  handleCreate();
                }
              }}
              placeholder="Search or type new bank..."
              className="w-full pl-8 pr-2.5 py-1.5 rounded-lg border border-slate-200 text-xs"
            />
          </div>

          {trimmed && !exactMatch && (
            <button
              type="button"
              disabled={creating}
              onClick={handleCreate}
              className="w-full flex items-center gap-1.5 px-2.5 py-2 rounded-lg btn-3d btn-3d-indigo text-xs font-bold text-left"
            >
              <Plus className="w-3.5 h-3.5 shrink-0" />
              <span className="truncate">
                {creating ? 'Adding...' : `Add & select "${trimmed}"`}
              </span>
            </button>
          )}

          <div className="max-h-48 overflow-y-auto space-y-0.5">
            {filtered.length === 0 ? (
              <p className="text-xs text-slate-500 text-center py-2">
                No matching banks. Type above to add.
              </p>
            ) : (
              filtered.map((b) => {
                const selected = value?.name?.toLowerCase() === b.name.toLowerCase();
                return (
                  <button
                    key={b.id || b.name}
                    type="button"
                    onClick={() => {
                      onChange(b);
                      setQuery('');
                      setOpen(false);
                    }}
                    className={`w-full text-left px-2.5 py-1.5 rounded-lg text-xs font-medium transition ${
                      selected
                        ? 'bg-indigo-600 text-white font-bold'
                        : 'text-slate-800 hover:bg-indigo-500/15'
                    }`}
                  >
                    {b.name}
                  </button>
                );
              })
            )}
          </div>
        </div>
      )}
    </div>
  );
}
