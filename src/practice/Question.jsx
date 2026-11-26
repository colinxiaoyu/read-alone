import { useEffect, useRef } from 'react';
import { itemById, skillById } from './catalog.js';
import { phaseNames } from './model.js';

export function BridgeDiagram() {
  return <figure className="review-diagram">
    <svg viewBox="0 0 680 220" role="img" aria-label="车头进桥时在桥头；车尾离桥时，车头已越过桥尾一个车长。车头总共走过桥长加车长。">
      <path d="M180 75H490M180 170H490" stroke="#97a9ba" strokeWidth="12" />
      <path d="M180 55V194M490 55V194" stroke="#c7d3de" strokeDasharray="4 5" />
      <rect x="90" y="40" width="90" height="29" rx="5" fill="#17736a" /><circle cx="110" cy="72" r="6" fill="#203549" /><circle cx="159" cy="72" r="6" fill="#203549" />
      <rect x="490" y="135" width="90" height="29" rx="5" fill="#17736a" /><circle cx="510" cy="168" r="6" fill="#203549" /><circle cx="559" cy="168" r="6" fill="#203549" />
      <text x="24" y="28">车头进桥</text><text x="24" y="123">车尾离桥</text>
      <path d="M180 202H580" stroke="#17736a" strokeWidth="3" /><path d="M180 196V208M490 196V208M580 196V208" stroke="#17736a" strokeWidth="3" />
      <text x="305" y="195">桥长</text><text x="505" y="195">车长</text><text x="295" y="58">桥</text>
    </svg>
    <figcaption>只跟着车头看：桥长走完后，还要走一个车长，车尾才离桥。示意图不按比例。</figcaption>
  </figure>;
}

export default function Question({ data, onDraft, onHint, onSubmit, onNext, onEnd }) {
  const session = data.activeSession;
  const step = session.queue[session.index];
  const item = itemById[step.itemId];
  const skill = skillById[item.skillId];
  const feedback = session.stage === 'feedback';
  const attempt = data.attempts.find(a => a.id === session.attemptId);
  const heading = useRef(null);
  const resultHeading = useRef(null);
  const canSubmit = item.fields.every(f => String(session.draft.answers[f.id] || '').trim());
  const nextIsQuestion = session.index + 1 < session.queue.length;
  useEffect(() => { heading.current?.focus(); }, [item.id]);
  useEffect(() => { if (feedback) resultHeading.current?.focus(); }, [feedback]);

  return <section className="review-session" aria-label="当前练习">
    <div className="review-session-bar">
      <span className={`review-subject ${skill.subject === '数学' ? 'is-math' : ''}`}>{skill.subject}</span>
      <span>{phaseNames[step.phase]} · 第 {session.index + 1} 题</span>
      <button className="review-link-button" onClick={onEnd}>结束本次</button>
    </div>
    <div className="review-question-card">
      <div className="review-question-meta"><span>{skill.title}</span><span>{step.phase === 'practice' ? '照着刚才的方法试一试' : '先自己想一想，再提交'}</span></div>
      <h1 className="review-question-stem" ref={heading} tabIndex={-1}>{item.stem}</h1>
      {!feedback ? <form onSubmit={event => { event.preventDefault(); if (canSubmit) onSubmit(false); }}>
        {item.fields.map(field => <div className="review-answer" key={field.id}>
          {field.type === 'choice' ? <fieldset>
            <legend className="review-sr-only">选择你的答案</legend>
            <div className="review-options">{field.options.map((option, index) => <label key={option} className={`review-option${session.draft.answers[field.id] === option ? ' is-selected' : ''}`}>
              <input type="radio" name={field.id} value={option} checked={session.draft.answers[field.id] === option} onChange={() => onDraft({ answers: { ...session.draft.answers, [field.id]: option } })} />
              <span className="review-option-letter" aria-hidden="true">{String.fromCharCode(65 + index)}</span><span lang="en">{option}</span>
            </label>)}</div>
          </fieldset> : <>
            <label htmlFor={`answer-${field.id}`}>{field.label}</label>
            <div className="review-input-row"><input id={`answer-${field.id}`} aria-describedby={field.type === 'expression' ? 'expression-help' : undefined} value={session.draft.answers[field.id] || ''} autoComplete="off" autoCapitalize="off" spellCheck="false" maxLength={120} inputMode={field.type === 'number' ? 'decimal' : 'text'} onChange={event => onDraft({ answers: { ...session.draft.answers, [field.id]: event.target.value } })} /><span>{field.unit}</span></div>
            {field.type === 'expression' && <p id="expression-help" className="review-help">可以用键盘输入括号；乘号用 *，除号用 /。相邻的数字和字母表示相乘。</p>}
          </>}
        </div>)}
        {skill.subject === '数学' && <details className="review-work"><summary>记录我的列式或想法（选填，也可以在纸上写）</summary><label className="review-sr-only" htmlFor="review-work-input">列式或想法</label><textarea id="review-work-input" rows="2" maxLength={1000} value={session.draft.work} onChange={event => onDraft({ work: event.target.value })} placeholder="写下你的想法，方便之后一起看。" /></details>}
        {session.draft.hintUsed && <aside className="review-hint" role="status"><strong>一个小提示</strong><p>{skill.hint}</p><small>这道题会记为“看过提示”。</small></aside>}
        <div className="review-question-actions">
          <button className="review-primary" type="submit" disabled={!canSubmit}>提交答案</button>
          <button type="button" onClick={onHint} disabled={session.draft.hintUsed}>{session.draft.hintUsed ? '已看过提示' : '给我一点提示'}</button>
          <button className="review-link-button" type="button" onClick={() => onSubmit(true)}>我还不会</button>
        </div>
        <label className="review-help-check"><input type="checkbox" checked={session.draft.helped} disabled={session.draft.helped} onChange={() => onDraft({ helped: true })} />这道题有家长帮助</label>
      </form> : <div className="review-feedback" aria-live="polite">
        <div className={`review-result ${attempt.correct ? 'is-correct' : 'is-learning'}`}>
          <span className="review-result-mark" aria-hidden="true">{attempt.correct ? '✓' : '…'}</span>
          <div><h2 ref={resultHeading} tabIndex={-1}>{attempt.correct ? (attempt.independent ? '这次，你独立答对了' : '这一步做对了') : '我们一起把这一步弄明白'}</h2><p>{attempt.correct ? (attempt.independent ? '先记下这次表现，隔一段时间再用新题检查。' : '这次会保留为练习记录，下次再独立试试。') : '先看看方法，再决定要不要继续。'}</p></div>
        </div>
        <div className="review-answer-review">{item.fields.map(f => <div key={f.id}><span>你的答案：{attempt.answers[f.id] || '还没有答案'}{attempt.answers[f.id] ? f.unit : ''}</span><strong>参考答案：{f.answer}{f.unit}</strong></div>)}</div>
        <div className="review-explanation"><h3>这道题怎么想</h3><p>{item.explanation}</p></div>
        {(!attempt.correct || !attempt.independent) && <div className="review-worked-example"><h3>再看一个例子</h3><p>{skill.example}</p>{skill.id === 'math-bridge' && <BridgeDiagram />}</div>}
        {session.stopReason === 'two-errors' && <p className="review-stop-note">今天先到这里。可以用纸笔或实物再看一遍例子，下一次再试。</p>}
        <div className="review-question-actions"><button className="review-primary" onClick={onNext}>{nextIsQuestion ? '试一道练习题' : '完成本次练习'}</button></div>
      </div>}
    </div>
    <p className="review-session-note">每次只练一个知识点，最多 3 题。可以随时结束，已提交的记录会保留。</p>
  </section>;
}
