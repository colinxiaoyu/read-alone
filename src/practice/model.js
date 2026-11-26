import { catalogVersion, items, itemById, skills, skillById } from './catalog.js';

export const storageKey = 'read-alone.practice.v1';
export const phaseNames = { check: '首次检查', practice: '讲解后练习', review: '间隔复测' };
const close = (a, b) => Number.isFinite(a) && Number.isFinite(b) && Math.abs(a - b) < 1e-8;
export const normalize = value => String(value ?? '').normalize('NFKC').trim().toLowerCase();

// Parse only arithmetic and linear expressions in a/b. Never execute student input.
export function parseExpression(value) {
  const input = normalize(value).replace(/[×·]/g, '*').replace(/÷/g, '/').replace(/[−–]/g, '-').replace(/\s/g, '');
  if (!input || input.length > 120 || /[^\d.ab+*/()\-]/.test(input)) return null;
  const raw = input.match(/(?:\d+(?:\.\d*)?|\.\d+)|[ab()+*/-]/g) || [];
  if (raw.join('') !== input || raw.length > 80) return null;
  const tokens = [];
  const ends = token => token && (/^[\d.ab]/.test(token) || token === ')');
  for (const token of raw) {
    if (ends(tokens.at(-1)) && (token === '(' || /^[ab]$/.test(token))) tokens.push('*');
    tokens.push(token);
  }
  let index = 0;
  const scalar = v => v[1] === 0 && v[2] === 0;
  function atom(depth) {
    if (depth > 20) throw new Error('depth');
    const token = tokens[index++];
    if (token === '+' || token === '-') return atom(depth + 1).map(v => token === '-' ? -v : v);
    if (token === '(') {
      const v = sum(depth + 1);
      if (tokens[index++] !== ')') throw new Error('parentheses');
      return v;
    }
    if (token === 'a') return [0, 1, 0];
    if (token === 'b') return [0, 0, 1];
    if (token && /^(?:\d+(?:\.\d*)?|\.\d+)$/.test(token)) return [Number(token), 0, 0];
    throw new Error('token');
  }
  function product(depth) {
    let v = atom(depth);
    while (tokens[index] === '*' || tokens[index] === '/') {
      const op = tokens[index++];
      const w = atom(depth);
      if (op === '/') {
        if (!scalar(w) || w[0] === 0) throw new Error('division');
        v = v.map(n => n / w[0]);
      } else if (scalar(v)) v = w.map(n => n * v[0]);
      else if (scalar(w)) v = v.map(n => n * w[0]);
      else throw new Error('nonlinear');
    }
    return v;
  }
  function sum(depth) {
    let v = product(depth);
    while (tokens[index] === '+' || tokens[index] === '-') {
      const op = tokens[index++];
      const w = product(depth);
      v = v.map((n, i) => n + (op === '+' ? w[i] : -w[i]));
    }
    return v;
  }
  try {
    const result = sum(0);
    return index === tokens.length && result.every(Number.isFinite) ? result : null;
  } catch { return null; }
}

export function grade(item, answers) {
  const fields = item.fields.map(field => {
    let answer = normalize(answers[field.id]);
    if (field.unit && answer.endsWith(field.unit)) answer = answer.slice(0, -field.unit.length).trim();
    let correct;
    if (field.type === 'expression' || field.type === 'number') {
      const actual = parseExpression(answer);
      const expected = parseExpression(field.answer);
      correct = Boolean(actual && expected && actual.every((v, i) => close(v, expected[i])));
    } else correct = answer === normalize(field.answer);
    return { id: field.id, correct };
  });
  return { correct: fields.every(field => field.correct), fields };
}

export function dayKey(date = new Date()) {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
}
export function plusDays(day, days) {
  const [year, month, date] = day.split('-').map(Number);
  return dayKey(new Date(year, month - 1, date + days, 12));
}
export const newId = () => globalThis.crypto.randomUUID();
export function emptyState() {
  return { formatVersion: 1, catalogVersion, learner: { id: newId(), name: '小同学' }, attempts: [], sessions: [], exposures: [], feedback: [], activeSession: null };
}

export function progressFor(data, skillId) {
  // Stable sorting preserves submission order when timestamps are identical.
  const history = data.attempts.filter(a => a.skillId === skillId).sort((a, b) => a.at.localeCompare(b.at));
  let status = '待确认';
  let due = null;
  let streak = 0;
  let lastSuccessDay = null;
  const seen = new Set();
  for (const a of history) {
    const novel = !seen.has(a.itemId);
    seen.add(a.itemId);
    if (!a.correct || a.gaveUp) {
      streak = 0;
      lastSuccessDay = null;
      status = '练习中';
      due = plusDays(a.day, 1);
    } else if (a.phase !== 'practice' && a.independent && novel && a.day !== lastSuccessDay && (!due || a.day >= due)) {
      streak = Math.min(streak + 1, 3);
      lastSuccessDay = a.day;
      status = streak >= 3 ? '近期稳定' : '待复测';
      due = plusDays(a.day, streak === 1 ? 1 : streak === 2 ? 7 : 14);
    } else if (!a.independent && a.phase !== 'practice') {
      streak = 0;
      lastSuccessDay = null;
      status = '待复测';
      due = plusDays(a.day, 1);
    } else if (a.phase === 'practice' && status === '练习中') {
      status = '待复测';
    }
  }
  return { status, due, streak, history, last: history.at(-1), independentCorrect: history.filter(a => a.independent && a.correct).length };
}

export function nextUnseenItem(data, skillId) {
  const seen = new Set([...data.attempts.map(a => a.itemId), ...data.exposures.map(e => e.itemId)]);
  const available = items.filter(item => item.skillId === skillId && item.role !== 'practice' && !seen.has(item.id));
  if (progressFor(data, skillId).streak === 2) return available.find(item => item.role === 'transfer') || available[0] || null;
  return available[0] || null;
}

export function recommendations(data, today = dayKey(), subject = '全部') {
  return skills.filter(skill => subject === '全部' || skill.subject === subject).map(skill => {
    const progress = progressFor(data, skill.id);
    const item = nextUnseenItem(data, skill.id);
    return { skill, progress, item, ready: Boolean(item && (!progress.due || progress.due <= today)) };
  }).sort((a, b) => Number(b.ready) - Number(a.ready) || Number(Boolean(b.progress.due)) - Number(Boolean(a.progress.due)) || (a.progress.due || '').localeCompare(b.progress.due || ''));
}

const blankDraft = () => ({ answers: {}, work: '', hintUsed: false, helped: false });
export function beginSession(data, skillId, now = new Date(), id = newId()) {
  if (data.activeSession) return data;
  const p = progressFor(data, skillId);
  const item = nextUnseenItem(data, skillId);
  if (!item || (p.due && p.due > dayKey(now))) return data;
  const session = { id, skillId, startedAt: now.toISOString(), endedAt: null, endReason: null };
  return {
    ...data, sessions: [...data.sessions, session],
    activeSession: { ...session, queue: [{ itemId: item.id, phase: p.history.length ? 'review' : 'check' }], index: 0, stage: 'answer', draft: blankDraft(), stopReason: null },
  };
}

export function changeDraft(data, changes) {
  const session = data.activeSession;
  if (!session || session.stage !== 'answer') return data;
  return { ...data, activeSession: { ...session, draft: { ...session.draft, ...changes } } };
}
export function revealHint(data, now = new Date(), id = newId()) {
  const session = data.activeSession;
  if (!session || session.stage !== 'answer' || session.draft.hintUsed) return data;
  const itemId = session.queue[session.index].itemId;
  return { ...changeDraft(data, { hintUsed: true }), exposures: [...data.exposures, { id, sessionId: session.id, itemId, at: now.toISOString() }] };
}

export function submitAnswer(data, { gaveUp = false, now = new Date(), id = newId() } = {}) {
  const session = data.activeSession;
  if (!session || session.stage !== 'answer') return data;
  const step = session.queue[session.index];
  const item = itemById[step.itemId];
  const result = grade(item, session.draft.answers);
  const seen = data.attempts.some(a => a.itemId === item.id) || data.exposures.some(e => e.itemId === item.id);
  const independent = !gaveUp && step.phase !== 'practice' && !seen && !session.draft.hintUsed && !session.draft.helped;
  const attempt = {
    id, sessionId: session.id, itemId: item.id, skillId: item.skillId,
    phase: step.phase, at: now.toISOString(), day: dayKey(now), answers: { ...session.draft.answers },
    work: session.draft.work, hintUsed: session.draft.hintUsed, helped: session.draft.helped,
    gaveUp, independent, correct: !gaveUp && result.correct,
  };
  let queue = [...session.queue];
  if (step.phase !== 'practice' && (!attempt.correct || !attempt.independent)) {
    const practice = items.filter(q => q.skillId === item.skillId && q.role === 'practice');
    queue.push(...practice.map(q => ({ itemId: q.id, phase: 'practice' })));
  }
  const previous = data.attempts.filter(a => a.sessionId === session.id).at(-1);
  const stopReason = !attempt.correct && previous && !previous.correct ? 'two-errors' : null;
  if (stopReason) queue = queue.slice(0, session.index + 1);
  return { ...data, attempts: [...data.attempts, attempt], activeSession: { ...session, queue, stage: 'feedback', attemptId: id, stopReason } };
}

export function finishSession(data, now = new Date(), reason = 'finished') {
  const session = data.activeSession;
  if (!session) return data;
  return {
    ...data, activeSession: null,
    sessions: data.sessions.map(s => s.id === session.id ? { ...s, endedAt: now.toISOString(), endReason: session.stopReason || reason } : s),
  };
}
export function advanceSession(data, now = new Date()) {
  const session = data.activeSession;
  if (!session || session.stage !== 'feedback') return data;
  if (session.index + 1 >= session.queue.length) return finishSession(data, now);
  return { ...data, activeSession: { ...session, index: session.index + 1, stage: 'answer', draft: blankDraft(), attemptId: null } };
}

export function addFeedback(data, sessionId, note, feeling, now = new Date(), id = newId()) {
  if (!data.sessions.some(s => s.id === sessionId) || (!note.trim() && !feeling)) return data;
  return { ...data, feedback: [...data.feedback, { id, sessionId, note: note.trim().slice(0, 2000), feeling, at: now.toISOString() }] };
}

const validDate = value => typeof value === 'string' && value.length <= 40 && !Number.isNaN(Date.parse(value));
const validString = (value, max = 120) => typeof value === 'string' && value.length <= max;
const validId = value => validString(value) && /^[a-zA-Z0-9_-]{1,120}$/.test(value);
const validDay = value => typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value) && validDate(`${value}T12:00:00`);
function assert(condition, message) { if (!condition) throw new Error(message); }
function validateAnswers(answers, item) {
  assert(answers && typeof answers === 'object' && !Array.isArray(answers), '答案格式不正确。');
  assert(Object.entries(answers).every(([key, value]) => item.fields.some(f => f.id === key) && validString(value, 200)), '答案字段不正确。');
}

export function validateState(data, { includeActive = true } = {}) {
  assert(data && data.formatVersion === 1 && data.catalogVersion === catalogVersion, '记录或题库版本不匹配，请使用这一版网页导出的记录。');
  assert(data.learner && validId(data.learner.id) && validString(data.learner.name, 40), '学习者信息不正确。');
  for (const key of ['attempts', 'sessions', 'exposures', 'feedback']) {
    assert(Array.isArray(data[key]) && data[key].length <= 10000, '记录数量或格式不正确。');
    const ids = new Set();
    for (const row of data[key]) {
      assert(row && validId(row.id) && !ids.has(row.id), '记录编号缺失或重复。');
      ids.add(row.id);
    }
  }
  for (const s of data.sessions) {
    assert(skillById[s.skillId] && validDate(s.startedAt) && (s.endedAt === null || validDate(s.endedAt)), '练习日期或知识点不正确。');
    assert(s.endReason === null || ['finished', 'early', 'two-errors'].includes(s.endReason), '练习结束状态不正确。');
  }
  const sessionIds = new Set(data.sessions.map(s => s.id));
  for (const a of data.attempts) {
    const item = itemById[a.itemId];
    assert(item && item.skillId === a.skillId && phaseNames[a.phase] && sessionIds.has(a.sessionId), '有不属于当前题库的答题记录。');
    assert(validDate(a.at) && validDay(a.day) && validString(a.work, 1000), '作答时间或过程格式不正确。');
    validateAnswers(a.answers, item);
    assert(['hintUsed', 'helped', 'gaveUp', 'independent', 'correct'].every(key => typeof a[key] === 'boolean'), '作答状态不正确。');
    assert(a.correct === (!a.gaveUp && grade(item, a.answers).correct), '记录中的答案与判题结果不一致。');
    assert(!a.independent || (!a.hintUsed && !a.helped && !a.gaveUp && a.phase !== 'practice'), '独立作答标记与帮助记录不一致。');
  }
  for (const e of data.exposures) assert(itemById[e.itemId] && sessionIds.has(e.sessionId) && validDate(e.at), '提示记录不正确。');
  for (const f of data.feedback) assert(sessionIds.has(f.sessionId) && validDate(f.at) && validString(f.note, 2000) && ['', '合适', '有点难', '很轻松', '需要陪同'].includes(f.feeling), '反馈内容不正确。');
  if (includeActive && data.activeSession) {
    const s = data.activeSession;
    assert(sessionIds.has(s.id) && skillById[s.skillId] && ['answer', 'feedback'].includes(s.stage), '未完成练习的格式不正确。');
    assert(Array.isArray(s.queue) && s.queue.length >= 1 && s.queue.length <= 3 && s.queue.every(q => itemById[q.itemId]?.skillId === s.skillId && phaseNames[q.phase]), '未完成练习的题目不正确。');
    assert(Number.isInteger(s.index) && s.index >= 0 && s.index < s.queue.length, '练习进度不正确。');
    assert(s.draft && validString(s.draft.work, 1000) && typeof s.draft.hintUsed === 'boolean' && typeof s.draft.helped === 'boolean', '未提交答案的格式不正确。');
    validateAnswers(s.draft.answers, itemById[s.queue[s.index].itemId]);
    if (s.stage === 'feedback') assert(data.attempts.some(a => a.id === s.attemptId && a.sessionId === s.id && a.itemId === s.queue[s.index].itemId), '讲解对应的答题记录缺失。');
  }
  return data;
}

export function exportBackup(data, now = new Date()) {
  const { activeSession: _active, ...records } = data;
  return JSON.stringify({ application: 'read-alone-practice', exportedAt: now.toISOString(), ...records, activeSession: null }, null, 2);
}
export function mergeBackup(current, text) {
  assert(text.length <= 5 * 1024 * 1024, '文件超过 5 MB，请分批保存记录。');
  const incoming = JSON.parse(text);
  assert(incoming.application === 'read-alone-practice', '这不是错题练习导出的记录文件。');
  validateState(incoming, { includeActive: false });
  const hasData = current.attempts.length || current.sessions.length || current.exposures.length;
  assert(!hasData || incoming.learner.id === current.learner.id, '这份记录属于另一个学习档案，不能合并到当前孩子的记录中。');
  const merged = { ...current, learner: hasData ? current.learner : { ...incoming.learner } };
  for (const key of ['attempts', 'sessions', 'exposures', 'feedback']) {
    const rows = new Map(current[key].map(row => [row.id, row]));
    for (const row of incoming[key]) {
      const old = rows.get(row.id);
      if (old && JSON.stringify(old) !== JSON.stringify(row)) {
        if (key === 'sessions' && old.startedAt === row.startedAt && old.skillId === row.skillId) {
          // Do not close the locally active session while restoring another backup.
          if (!old.endedAt && row.endedAt && current.activeSession?.id !== old.id) rows.set(row.id, row);
        } else throw new Error('备份中存在编号相同但内容不同的记录，已停止导入。');
      } else if (!old) rows.set(row.id, row);
    }
    merged[key] = [...rows.values()].sort((a, b) => (a.at || a.startedAt).localeCompare(b.at || b.startedAt));
  }
  return validateState(merged);
}

export function sessionReport(data, sessionId) {
  const session = data.sessions.find(s => s.id === sessionId);
  if (!session) return '';
  const skill = skillById[session.skillId];
  const attempts = data.attempts.filter(a => a.sessionId === sessionId);
  const progress = progressFor(data, skill.id);
  const lines = [
    'Read Alone 错题练习反馈', `学习者：${data.learner.name}`, `练习时间：${session.startedAt}`,
    `知识点：${skill.subject} · ${skill.title}`, `来源档案：${skill.source.archiveId} · docs/学习档案/题目档案.md · ${skill.source.question}`,
    `当前状态：${progress.status}`, `下次复测：${progress.due || '尚未提交答案'}`, '',
  ];
  attempts.forEach((a, index) => {
    const item = itemById[a.itemId];
    lines.push(`${index + 1}. ${item.stem}`, `题目编号：${item.id}；阶段：${phaseNames[a.phase]}`);
    for (const f of item.fields) lines.push(`作答：${a.answers[f.id] || '未作答'}；参考答案：${f.answer}${f.unit}`);
    lines.push(`结果：${a.gaveUp ? '选择了“我还不会”' : a.correct ? '答对' : '未答对'}；${a.independent ? '独立首答' : a.phase === 'practice' ? '讲解后练习' : '有提示、帮助或看过本题'}`);
    lines.push(`看提示：${a.hintUsed ? '是' : '否'}；家长协助：${a.helped ? '是' : '否'}`);
    if (a.work) lines.push(`列式或想法：${a.work}`);
    lines.push('');
  });
  for (const f of data.feedback.filter(f => f.sessionId === sessionId)) lines.push(`家长反馈（${f.at}）：${f.feeling} ${f.note}`.trim());
  if (!attempts.length) lines.push('本次没有提交答案，不计对错。');
  lines.push('', '以上是本次学习证据；未练习的内容不代表已经掌握。');
  return lines.join('\n');
}
