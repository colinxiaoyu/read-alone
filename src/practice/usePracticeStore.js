import { useCallback, useEffect, useRef, useState } from 'react';
import { emptyState, storageKey, validateState } from './model.js';

function load() {
  let raw = null;
  try {
    raw = localStorage.getItem(storageKey);
    return { data: raw ? validateState(JSON.parse(raw)) : emptyState(), error: '', blocked: false, raw: null };
  } catch {
    return {
      data: emptyState(), raw, blocked: Boolean(raw),
      error: raw ? '原有记录暂时无法读取。请先下载原始记录，再导入有效备份恢复。原记录尚未被覆盖。' : '浏览器存储不可用。本次记录暂存在内存，请在离开前导出。',
    };
  }
}

export default function usePracticeStore() {
  const [state, setState] = useState(load);
  const current = useRef(state);
  useEffect(() => {
    const sync = event => {
      if (event.key !== storageKey && event.key !== null) return;
      const next = load();
      current.current = next;
      setState(next);
    };
    window.addEventListener('storage', sync);
    return () => window.removeEventListener('storage', sync);
  }, []);
  const update = useCallback((recipe, { recovery = false } = {}) => {
    const previous = current.current;
    if (previous.blocked && !recovery) return previous.data;
    const data = recipe(previous.data);
    if (data === previous.data && !recovery) return data;
    let error = '';
    try { localStorage.setItem(storageKey, JSON.stringify(data)); }
    catch { error = '记录暂时未能保存到浏览器，当前页面中的记录仍在。请先导出备份，避免关闭页面后丢失。'; }
    const next = { data, error, blocked: false, raw: previous.raw };
    current.current = next;
    setState(next);
    return data;
  }, []);
  return { ...state, update };
}
