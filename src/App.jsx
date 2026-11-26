import { useEffect, useState } from 'react';
import ReadingApp from './ReadingApp.jsx';
import PracticeApp from './practice/PracticeApp.jsx';
import './practice/practice.css';

function readMode() {
  if (location.hash === '#practice') return 'practice';
  if (location.hash === '#reading') return 'reading';
  try { return localStorage.getItem('read-alone.mode.v1') === 'practice' ? 'practice' : 'reading'; }
  catch { return 'reading'; }
}

export default function App() {
  const [mode, setMode] = useState(readMode);
  useEffect(() => {
    const change = () => setMode(readMode());
    window.addEventListener('hashchange', change);
    return () => window.removeEventListener('hashchange', change);
  }, []);
  const selectMode = next => {
    setMode(next);
    location.hash = next;
    try { localStorage.setItem('read-alone.mode.v1', next); } catch { /* The URL still selects the module. */ }
  };
  return <div className="learning-app">
    <nav className="app-nav" aria-label="学习模块">
      <span className="app-brand"><span className="app-brand-mark" aria-hidden="true">R</span>Read Alone</span>
      <div className="app-tabs">
        <button type="button" aria-current={mode === 'practice' ? 'page' : undefined} onClick={() => selectMode('practice')}>错题练习</button>
        <button type="button" aria-current={mode === 'reading' ? 'page' : undefined} onClick={() => selectMode('reading')}>单词跟读</button>
      </div>
      <span className="app-nav-note">一点一点，练得更明白</span>
    </nav>
    {mode === 'reading' ? <ReadingApp /> : <PracticeApp />}
  </div>;
}
