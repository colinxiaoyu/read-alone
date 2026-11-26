import { useEffect, useRef, useState } from 'react';
import { items, itemById, skills, skillById } from './catalog.js';
import { addFeedback, advanceSession, beginSession, changeDraft, dayKey, exportBackup, finishSession, mergeBackup, phaseNames, progressFor, recommendations, revealHint, sessionReport, submitAnswer } from './model.js';
import usePracticeStore from './usePracticeStore.js';
import Question from './Question.jsx';

function download(text, filename, type = 'text/plain;charset=utf-8') {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1500);
}
const dateLabel = value => value ? new Date(value).toLocaleString('zh-CN', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false }) : '';
const statusClass = status => status === '近期稳定' ? 'is-steady' : status === '练习中' ? 'is-working' : status === '待复测' ? 'is-review' : '';

function Source({ skill }) {
  return <details className="review-source"><summary>查看原题与归档来源</summary>
    <p>{skill.source.stem}</p>
    <p><strong>照片中的作答：</strong>{skill.source.originalAnswer}</p>
    <p><strong>核对后的解法：</strong>{skill.source.correctAnswer}</p>
    <p>{skill.source.observation}</p>
    <p>文字档案编号：{skill.source.archiveId} · {skill.source.question}</p>
  </details>;
}

function Dashboard({ data, today, subject, onSubject, onStart, onRecords, blocked }) {
  const rows = recommendations(data, today, subject);
  const ready = rows.filter(row => row.ready);
  const suggested = ready[0];
  const dueCount = rows.filter(row => row.ready && row.progress.due).length;
  const unknownCount = rows.filter(row => row.progress.status === '待确认').length;
  const recentCorrect = data.attempts.filter(a => a.day === today && a.correct && a.independent && (subject === '全部' || skillById[a.skillId].subject === subject)).length;
  return <>
    <div className="review-hero">
      <div><p className="review-eyebrow">专属练习 · 从真实错题出发</p><h1>今天，弄明白一个小问题。</h1><p>先自己试一题，再决定练什么。<br className="review-mobile-break" /> 每一点进步，都有迹可循。</p></div>
      <div className="review-today-stats" aria-label="今天的记录"><div><strong>{unknownCount}</strong><span>待检查</span></div><div><strong>{dueCount}</strong><span>到期复测</span></div><div><strong>{recentCorrect}</strong><span>今日独立答对</span></div></div>
    </div>
    <div className="review-section-heading"><h2>今天练什么</h2><div className="review-filter" aria-label="选择学科">{['全部', '英语', '数学'].map(value => <button key={value} aria-pressed={subject === value} onClick={() => onSubject(value)}>{value}</button>)}</div></div>
    <div className="review-home-grid">
      <section className="review-recommendation">
        {suggested ? <>
          <div className="review-card-top"><span className="review-eyebrow">{suggested.progress.due ? '到时间，再试一试' : '从这一题开始'}</span><span className={`review-subject ${suggested.skill.subject === '数学' ? 'is-math' : ''}`}>{suggested.skill.subject}</span></div>
          <h2>{suggested.skill.title}</h2><p>{suggested.skill.description}</p>
          <div className="review-route"><span>自己试一题</span><span>需要时看讲解</span><span>隔天再检查</span></div>
          <button className="review-primary" disabled={blocked} onClick={() => onStart(suggested.skill.id)}>{suggested.progress.due ? '开始今天的复测' : '开始今天的检查'}</button>
          <small>只练这一个知识点，最多 3 题。</small>
        </> : <>
          <p className="review-eyebrow">今天先到这里</p><h2>给知识一点沉淀的时间。</h2><p>{rows.some(r => r.item) ? '今天的检查已经完成。到复测日期，再用新题试一试。' : '这一批未见过的检查题已用完。请导出反馈，后续补充新题。'}</p><button onClick={onRecords}>看看学习记录</button>
        </>}
      </section>
      <aside className="review-how"><span className="review-line-icon" aria-hidden="true">✓</span><h3>练得少一点，想得清楚一点。</h3><p>会了，就先放一放。卡住了，就一起看看方法。</p><ul><li>数学可以在纸上演算。</li><li>可以看提示，也可以请家长帮助。</li><li>完成后，留一句今天的感受。</li></ul></aside>
    </div>
    <div className="review-section-heading review-list-heading"><h2>也可以自己选</h2><span>每道练习都对应一处原错题</span></div>
    <div className="review-skill-grid">{rows.map(({ skill, progress, item, ready: available }) => <article className="review-skill-card" key={skill.id}>
      <div className="review-card-top"><span className={`review-subject ${skill.subject === '数学' ? 'is-math' : ''}`}>{skill.subject}</span><span className={`review-status ${statusClass(progress.status)}`}>{progress.status}</span></div>
      <h3>{skill.title}</h3><p>{skill.description}</p>
      <div className="review-card-bottom"><span>{!item ? '未见题目已用完' : progress.due ? `复测日期 ${progress.due.slice(5)}` : '先检查现在会不会'}</span><button disabled={!available || blocked} onClick={() => onStart(skill.id)}>{available ? (progress.due ? '复测' : '检查') : '待复测'}</button></div>
    </article>)}</div>
  </>;
}

function Summary({ data, sessionId, onSave, onHome }) {
  const session = data.sessions.find(s => s.id === sessionId);
  const skill = skillById[session.skillId];
  const attempts = data.attempts.filter(a => a.sessionId === sessionId);
  const progress = progressFor(data, skill.id);
  const [note, setNote] = useState('');
  const [feeling, setFeeling] = useState('');
  const [notice, setNotice] = useState('');
  const [showReport, setShowReport] = useState(false);
  const report = sessionReport(data, sessionId);
  const feedback = data.feedback.filter(f => f.sessionId === sessionId);
  const unsaved = Boolean(note.trim() || feeling);
  function save() {
    if (!unsaved) return data;
    const next = onSave(sessionId, note, feeling);
    setNote(''); setFeeling(''); setNotice('观察已记下。');
    return next;
  }
  function exportReport() {
    const next = save();
    download(sessionReport(next, sessionId), `错题反馈-${skill.id}-${session.startedAt.slice(0, 10)}.txt`);
    setNotice('反馈文件已生成，可以在下载目录找到。');
  }
  async function copyReport() {
    const next = save();
    try { await navigator.clipboard.writeText(sessionReport(next, sessionId)); setNotice('本次反馈已复制，可以发给我继续分析。'); }
    catch { setShowReport(true); setNotice('请在下方选中并复制反馈文字。'); }
  }
  return <section className="review-summary">
    <div className="review-summary-header"><span className="review-summary-check" aria-hidden="true">✓</span><p className="review-eyebrow">今天的练习，记下来了</p><h1>{skill.title}</h1><p>{attempts.length ? `本次完成 ${attempts.length} 题，独立答对 ${attempts.filter(a => a.correct && a.independent).length} 题。` : '本次没有提交答案，不计对错。'}</p></div>
    <div className="review-summary-body">
      <div className="review-next-date"><div><span>下一次</span><strong>{progress.due || '准备好了再开始'}</strong></div><p>{progress.due ? '用一道没见过的题，看看是否还记得。复测间隔会根据表现调整。' : '未提交的答案没有计入学习记录。'}</p></div>
      <div className="review-attempt-list">{attempts.map(a => <article key={a.id}><span className={`review-status ${a.correct ? 'is-steady' : 'is-working'}`}>{a.gaveUp ? '还需要讲解' : a.correct ? '答对' : '待练习'}</span><div><strong>{itemById[a.itemId].stem}</strong><p>{phaseNames[a.phase]} · {a.independent ? '独立首答' : a.phase === 'practice' ? '讲解后练习' : '有提示或帮助'}</p></div></article>)}</div>
      {session.endReason === 'two-errors' && <p className="review-stop-note">这次已经连续遇到两个难点，先休息。下次可以结合纸笔或实物，再慢慢理解。</p>}
      <div className="review-parent-note"><h2>给这次练习留一句话</h2><p>家长可以记录：哪里需要提醒、孩子怎样解释、今天是否吃力。</p><div className="review-feelings">{['合适', '有点难', '很轻松', '需要陪同'].map(value => <button key={value} aria-pressed={feeling === value} onClick={() => setFeeling(feeling === value ? '' : value)}>{value}</button>)}</div><label className="review-sr-only" htmlFor="parent-feedback">家长观察</label><textarea id="parent-feedback" maxLength={2000} rows="3" value={note} onChange={event => setNote(event.target.value)} placeholder="例如：第一次漏看了条件，画出图后能自己解释了。" /><button disabled={!unsaved} onClick={save}>保存观察</button>
        {feedback.map(f => <p className="review-saved-note" key={f.id}><strong>{f.feeling}</strong> {f.note}</p>)}
      </div>
      <div className="review-question-actions"><button className="review-primary" onClick={exportReport}>导出本次反馈</button><button onClick={copyReport}>复制反馈文字</button><button className="review-link-button" onClick={() => { save(); onHome(); }}>回到今日练习</button></div>
      <p className="review-help">把反馈文字或文件发给我，就能继续调整题目和补习内容。</p>
      {notice && <p className="review-inline-notice" role="status">{notice}</p>}
      <details open={showReport || undefined}><summary onClick={event => { if (showReport) { event.preventDefault(); setShowReport(false); } }}>查看本次反馈文字</summary><pre className="review-report">{report}</pre></details>
    </div>
  </section>;
}

function Records({ data, onOpenSession, onName }) {
  const [name, setName] = useState(data.learner.name);
  return <>
    <div className="review-record-heading"><div><p className="review-eyebrow">把表现留下，把下一步看清</p><h1>学习记录</h1><p>这里只记录已练习内容的证据。其他知识点仍然是“未观测”。</p></div><form className="review-name" onSubmit={event => { event.preventDefault(); onName(name.trim() || '小同学'); }}><label htmlFor="learner-name">称呼</label><input id="learner-name" value={name} maxLength={40} onChange={event => setName(event.target.value)} /><button type="submit">保存</button></form></div>
    <div className="review-table-wrap"><table className="review-progress-table"><caption className="review-sr-only">各知识点的作答证据与复测安排</caption><thead><tr><th>知识点</th><th>当前状态</th><th>最近一次</th><th>下次安排</th></tr></thead><tbody>{skills.map(skill => {
      const p = progressFor(data, skill.id);
      return <tr key={skill.id}><th scope="row"><span>{skill.subject}</span>{skill.title}</th><td><span className={`review-status ${statusClass(p.status)}`}>{p.status}</span></td><td>{p.last ? <>{p.last.gaveUp ? '选择了“我还不会”' : p.last.correct ? '答对' : '未答对'}<small>{p.last.independent ? '独立首答' : p.last.phase === 'practice' ? '讲解后练习' : '有提示或帮助'} · {dateLabel(p.last.at)}</small></> : '尚未检查'}</td><td>{p.due ? `${p.due} 复测` : '先做一道检查题'}</td></tr>;
    })}</tbody></table></div>
    <p className="review-help">“近期稳定”需要至少三次不同日期、未见题目的独立答对，其中包含间隔复测。一次答对或订正成功不会直接标记为掌握。</p>
    <div className="review-section-heading"><h2>每次练习与反馈</h2><span>{data.sessions.length} 次练习</span></div>
    {data.sessions.length ? <div className="review-history">{[...data.sessions].reverse().map(session => <button key={session.id} onClick={() => onOpenSession(session.id)}><span><strong>{skillById[session.skillId].title}</strong><small>{dateLabel(session.startedAt)} · {data.attempts.filter(a => a.sessionId === session.id).length} 题</small></span><span>{session.endedAt ? '查看与补充反馈' : '查看已保存部分'}</span></button>)}</div> : <div className="review-empty">完成第一道检查题后，这里会留下学习记录。</div>}
    <div className="review-section-heading"><h2>这一批题目的来源</h2><span>{skills.length} 道原错题 · {items.length} 道变式</span></div>
    <div className="review-source-grid">{skills.map(skill => <article key={skill.id}><h3>{skill.subject} · {skill.title}</h3><Source skill={skill} /></article>)}</div>
  </>;
}

export default function PracticeApp() {
  const store = usePracticeStore();
  const { data, update } = store;
  const [tab, setTab] = useState('today');
  const [subject, setSubject] = useState('全部');
  const [summaryId, setSummaryId] = useState(null);
  const [notice, setNotice] = useState('');
  const [today, setToday] = useState(() => dayKey());
  const [fullscreen, setFullscreen] = useState(() => Boolean(document.fullscreenElement));
  const fileInput = useRef(null);
  useEffect(() => {
    document.title = '错题练习 · Read Alone';
    const refresh = () => setToday(dayKey());
    const resize = () => setFullscreen(Boolean(document.fullscreenElement));
    const timer = setInterval(refresh, 30000);
    window.addEventListener('focus', refresh);
    document.addEventListener('fullscreenchange', resize);
    return () => { clearInterval(timer); window.removeEventListener('focus', refresh); document.removeEventListener('fullscreenchange', resize); };
  }, []);
  async function toggleFullscreen() {
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else if (document.documentElement.requestFullscreen) await document.documentElement.requestFullscreen();
      else setNotice('这个浏览器未提供网页全屏，可以使用浏览器菜单中的全屏功能。');
    } catch { setNotice('暂时未能进入全屏，可以使用浏览器菜单中的全屏功能。'); }
  }
  async function importFile(event) {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file) return;
    if (data.activeSession) { setNotice('请先完成或结束当前练习，再导入记录。'); return; }
    if (file.size > 5 * 1024 * 1024) { setNotice('文件超过 5 MB，请使用较小的备份文件。'); return; }
    try {
      const text = await file.text();
      update(previous => mergeBackup(previous, text), { recovery: store.blocked });
      setNotice('记录已合并，重复记录不会重复计数。');
    } catch (error) { setNotice(`没有导入：${error.message}`); }
  }
  function start(skillId) {
    update(previous => beginSession(previous, skillId));
    setSummaryId(null); setNotice(''); window.scrollTo({ top: 0 });
  }
  function end(advance = false) {
    const id = data.activeSession.id;
    const next = update(previous => advance ? advanceSession(previous) : finishSession(previous, new Date(), 'early'));
    if (!next.activeSession) setSummaryId(id);
    window.scrollTo({ top: 0, behavior: 'instant' });
  }
  function selectTab(next) { setTab(next); setSummaryId(null); setNotice(''); }
  return <main className="review-app">
    <div className="review-toolbar"><div className="review-inner-tabs" aria-label="练习页面"><button aria-pressed={!summaryId && tab === 'today'} onClick={() => selectTab('today')}>今日练习</button><button aria-pressed={!summaryId && tab === 'records'} onClick={() => selectTab('records')}>学习记录</button></div><div className="review-backup-actions"><button onClick={toggleFullscreen}>{fullscreen ? '退出全屏' : '全屏'}</button><button disabled={store.blocked} onClick={() => { download(exportBackup(data), `错题记录-${today}.json`, 'application/json'); setNotice('已生成记录备份。备份包含已提交记录；未提交的答案保留在当前浏览器。'); }}>导出全部记录</button><button onClick={() => fileInput.current?.click()} disabled={Boolean(data.activeSession)}>{store.blocked ? '从备份恢复' : '导入记录'}</button><input ref={fileInput} type="file" accept=".json,application/json" hidden onChange={importFile} /></div></div>
    {store.error && <div className="review-alert" role="alert">{store.error}</div>}
    {store.raw && <button className="review-recovery" onClick={() => download(store.raw, `错题记录-原始数据-${today}.txt`)}>下载原始记录</button>}
    {notice && <div className="review-notice" role="status">{notice}</div>}
    {data.activeSession ? <Question data={data} onDraft={changes => update(previous => changeDraft(previous, changes))} onHint={() => update(previous => revealHint(previous))} onSubmit={gaveUp => update(previous => submitAnswer(previous, { gaveUp }))} onNext={() => end(true)} onEnd={() => end(false)} /> : summaryId ? <Summary key={summaryId} data={data} sessionId={summaryId} onSave={(id, note, feeling) => update(previous => addFeedback(previous, id, note, feeling))} onHome={() => selectTab('today')} /> : tab === 'today' ? <Dashboard data={data} today={today} subject={subject} onSubject={setSubject} onStart={start} onRecords={() => selectTab('records')} blocked={store.blocked} /> : <Records data={data} onOpenSession={setSummaryId} onName={name => update(previous => ({ ...previous, learner: { ...previous.learner, name } }))} />}
    <footer className="review-footer"><span>围绕错题，按需练习。</span><span>单个孩子的记录保存在当前浏览器；换设备前请导出备份。</span></footer>
  </main>;
}
