import React, { useState, useRef, useEffect } from 'react';
import { Filter, X, Check } from 'lucide-react';

/**
 * Excel-like column header filter & sort popover.
 * - `values`: array of all distinct string values for this column
 * - `selectedValues`: Set or Array of active allowed values (undefined/null means all allowed)
 * - `onChangeFilter(nextSelectedArrayOrNull)`: null clears the filter
 * - `sortDir`: 'asc' | 'desc' | null
 * - `onChangeSort(dir)`: optional sort handler
 */
export default function ColumnFilterHeader({
  label,
  align = 'left',
  values = [],
  selectedValues = null,
  onChangeFilter,
  sortDir = null,
  onChangeSort,
}) {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState('');
  const [draft, setDraft] = useState([]);
  const boxRef = useRef(null);

  const uniqueValues = Array.from(new Set(values.map((v) => String(v ?? '—')))).sort((a, b) =>
    a.localeCompare(b, undefined, { numeric: true, sensitivity: 'base' })
  );

  const isFiltered = Array.isArray(selectedValues);

  useEffect(() => {
    if (open) {
      setDraft(isFiltered ? [...selectedValues] : [...uniqueValues]);
      setSearch('');
    }
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onDocClick = (e) => {
      if (boxRef.current && !boxRef.current.contains(e.target)) {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', onDocClick);
    return () => document.removeEventListener('mousedown', onDocClick);
  }, [open]);

  const visibleValues = uniqueValues.filter((v) =>
    v.toLowerCase().includes(search.trim().toLowerCase())
  );

  const toggleVal = (val) => {
    setDraft((prev) =>
      prev.includes(val) ? prev.filter((x) => x !== val) : [...prev, val]
    );
  };

  const handleApply = () => {
    if (draft.length === uniqueValues.length) {
      onChangeFilter(null);
    } else {
      onChangeFilter(draft);
    }
    setOpen(false);
  };

  const handleClear = () => {
    onChangeFilter(null);
    if (onChangeSort) onChangeSort(null);
    setOpen(false);
  };

  return (
    <th
      ref={boxRef}
      className={`relative py-2 pr-2 select-none ${
        align === 'right' ? 'text-right' : 'text-left'
      }`}
    >
      <div
        className={`inline-flex items-center gap-1 ${
          align === 'right' ? 'justify-end' : 'justify-start'
        }`}
      >
        <span>{label}</span>
        <button
          type="button"
          onClick={() => setOpen((o) => !o)}
          title={`Filter ${label}`}
          className={`p-1 rounded hover:bg-slate-700/60 transition ${
            isFiltered || sortDir
              ? 'text-cyan-300 bg-cyan-500/20'
              : 'text-slate-400 hover:text-slate-200'
          }`}
        >
          <Filter className="w-3.5 h-3.5" />
        </button>
      </div>

      {open && (
        <div
          className={`absolute top-full mt-1 z-40 w-60 bg-slate-900 border border-slate-700 rounded-xl shadow-2xl p-3 text-left text-xs font-normal text-slate-100 normal-case ${
            align === 'right' ? 'right-0' : 'left-0'
          }`}
        >
          <div className="flex items-center justify-between pb-2 mb-2 border-b border-slate-100">
            <span className="font-bold text-slate-900">Filter: {label}</span>
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="text-slate-400 hover:text-slate-700"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>

          {onChangeSort && (
            <div className="flex gap-1.5 mb-2">
              <button
                type="button"
                onClick={() => {
                  onChangeSort(sortDir === 'asc' ? null : 'asc');
                  setOpen(false);
                }}
                className={`flex-1 py-1 rounded-lg border text-[11px] font-semibold ${
                  sortDir === 'asc'
                    ? 'bg-emerald-600 text-white border-emerald-600'
                    : 'bg-slate-50 text-slate-700 border-slate-200 hover:bg-slate-100'
                }`}
              >
                Sort A → Z
              </button>
              <button
                type="button"
                onClick={() => {
                  onChangeSort(sortDir === 'desc' ? null : 'desc');
                  setOpen(false);
                }}
                className={`flex-1 py-1 rounded-lg border text-[11px] font-semibold ${
                  sortDir === 'desc'
                    ? 'bg-emerald-600 text-white border-emerald-600'
                    : 'bg-slate-50 text-slate-700 border-slate-200 hover:bg-slate-100'
                }`}
              >
                Sort Z → A
              </button>
            </div>
          )}

          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search values..."
            className="w-full px-2.5 py-1.5 mb-2 rounded-lg border border-slate-200 text-xs focus:outline-none focus:border-emerald-500"
          />

          <div className="flex items-center justify-between text-[11px] text-emerald-700 font-semibold mb-1.5">
            <button
              type="button"
              onClick={() => setDraft([...uniqueValues])}
              className="hover:underline"
            >
              Select All
            </button>
            <button
              type="button"
              onClick={() => setDraft([])}
              className="hover:underline text-slate-500"
            >
              Clear All
            </button>
          </div>

          <div className="max-h-40 overflow-y-auto space-y-1 border border-slate-100 rounded-lg p-1.5 mb-2.5 bg-slate-50/50">
            {visibleValues.length === 0 ? (
              <div className="text-slate-400 text-center py-2">No matching values</div>
            ) : (
              visibleValues.map((val) => {
                const checked = draft.includes(val);
                return (
                  <label
                    key={val}
                    className="flex items-center gap-2 px-1.5 py-1 rounded hover:bg-white cursor-pointer"
                  >
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => toggleVal(val)}
                      className="rounded text-emerald-600"
                    />
                    <span className="truncate">{val}</span>
                  </label>
                );
              })
            )}
          </div>

          <div className="flex items-center justify-between gap-2">
            <button
              type="button"
              onClick={handleClear}
              className="px-2.5 py-1.5 rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-50 text-xs font-semibold"
            >
              Reset
            </button>
            <button
              type="button"
              onClick={handleApply}
              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold"
            >
              <Check className="w-3.5 h-3.5" /> Apply
            </button>
          </div>
        </div>
      )}
    </th>
  );
}
