import test from 'node:test';
import assert from 'node:assert/strict';
import { items, itemById, skills } from '../src/practice/catalog.js';
import { addFeedback, advanceSession, beginSession, changeDraft, dayKey, emptyState, exportBackup, finishSession, grade, mergeBackup, nextUnseenItem, parseExpression, plusDays, progressFor, recommendations, revealHint, sessionReport, submitAnswer, validateState } from '../src/practice/model.js';

const at = day => new Date(`${day}T12:00:00`);
function answer(data, text, day = '2026-11-25') {
  return submitAnswer(changeDraft(data, { answers: { answer: text } }), { now: at(day) });
}
function passCheck(data, skillId, day) {
  const active = beginSession(data, skillId, at(day));
  assert.ok(active.activeSession);
  const item = itemById[active.activeSession.queue[0].itemId];
  return advanceSession(answer(active, item.fields[0].answer, day), at(day));
}

test('all 56 variants have distinct IDs, linked sources, and one usable answer', () => {
  assert.equal(items.length, 56);
  assert.equal(new Set(items.map(item => item.id)).size, items.length);
  for (const skill of skills) {
    assert.equal(items.filter(item => item.skillId === skill.id).length, 7);
    assert.ok(skill.source.file.endsWith('.jpg'));
  }
  for (const item of items) {
    assert.ok(skills.some(skill => skill.id === item.sourceId));
    assert.ok(grade(item, Object.fromEntries(item.fields.map(f => [f.id, f.answer]))).correct, item.id);
    for (const f of item.fields) if (f.options) {
      assert.equal(f.options.filter(option => grade(item, { [f.id]: option }).correct).length, 1, item.id);
    }
  }
});

test('math answers are checked from independent numeric fixtures', () => {
  const expected = {
    'math-bridge': [5, 4, 1.8, 4, .6, 5, .6],
    'math-ribbon': [10, 4, 5, 10, 6, 6, 8],
  };
  for (const [skillId, values] of Object.entries(expected)) values.forEach((value, i) => {
    assert.ok(grade(itemById[`${skillId}-${i + 1}`], { answer: String(value) }).correct, `${skillId}-${i + 1}`);
    assert.equal(grade(itemById[`${skillId}-${i + 1}`], { answer: String(value + 1) }).correct, false);
  });
  // Plug a=13, b=4 into every expression; age relationships are checked independently.
  const digitValues = [134, 43, 136, 134, 53, 137, 84];
  digitValues.forEach((value, i) => {
    const expression = parseExpression(itemById[`math-digits-${i + 1}`].fields[0].answer);
    assert.equal(expression[0] + 13 * expression[1] + 4 * expression[2], value);
  });
  for (const item of items.filter(q => q.skillId === 'math-age')) {
    const [c, a, b] = parseExpression(item.fields[0].answer);
    assert.equal(b, 0);
    const { multiple, extra, forward } = item.verification;
    const older = multiple * 7 + extra;
    assert.ok(Math.abs((c + a * (forward ? 7 : older)) - (forward ? older : 7)) < 1e-8);
  }
});

test('equivalent expressions, fractions, full-width punctuation, and units are accepted safely', () => {
  for (const expression of ['10a+b', 'b+10*a', '１０ａ＋ｂ', 'a*10+b']) assert.ok(grade(itemById['math-digits-1'], { answer: expression }).correct);
  for (const expression of ['(a+3)/2', '（a＋3）÷2', 'a/2+1.5', '0.5a+1.5']) assert.ok(grade(itemById['math-age-1'], { answer: expression }).correct);
  assert.ok(grade(itemById['math-bridge-5'], { answer: '3/5 分钟' }).correct);
  for (const expression of ['ab', 'a+3/2', '(a-3)/2', 'a/2-1.5']) assert.equal(grade(itemById['math-age-1'], { answer: expression }).correct, false);
  for (const expression of ['window.alert(1)', '1/0', 'a**2', '2..5', '(1+2', 'a/b', 'a*b', '', '1'.repeat(121)]) assert.equal(parseExpression(expression), null);
});

test('wrong or assisted checks lead to at most two practice items; submissions cannot be counted twice', () => {
  let data = beginSession(emptyState(), 'en-do', at('2026-11-25'));
  data = answer(data, 'does');
  assert.equal(data.attempts.length, 1);
  assert.equal(data.activeSession.queue.length, 3);
  assert.equal(submitAnswer(data), data);
  data = advanceSession(data);
  data = answer(data, 'Does');
  assert.equal(data.attempts[1].correct, true);
  assert.equal(data.attempts[1].independent, false);
  data = advanceSession(data);
  data = answer(data, 'do');
  data = advanceSession(data);
  assert.equal(data.activeSession, null);
  assert.equal(progressFor(data, 'en-do').status, '待复测');
  assert.equal(progressFor(data, 'en-do').streak, 0);
});

test('two consecutive wrong answers stop the session instead of adding more questions', () => {
  let data = answer(beginSession(emptyState(), 'en-do', at('2026-11-25')), 'are');
  data = answer(advanceSession(data), 'Do');
  assert.equal(data.activeSession.stopReason, 'two-errors');
  assert.equal(data.activeSession.queue.length, 2);
  data = advanceSession(data);
  assert.equal(data.sessions[0].endReason, 'two-errors');
  assert.equal(data.activeSession, null);
});

test('hint exposure survives leaving the question; aided correctness never counts as independent', () => {
  let data = beginSession(emptyState(), 'en-do', at('2026-11-25'));
  data = revealHint(data, at('2026-11-25'));
  data = validateState(JSON.parse(JSON.stringify(data)));
  assert.equal(data.activeSession.draft.hintUsed, true);
  const aided = answer(data, 'do');
  assert.equal(aided.attempts[0].independent, false);
  assert.equal(progressFor(aided, 'en-do').streak, 0);
  data = finishSession(data);
  assert.notEqual(nextUnseenItem(data, 'en-do').id, 'en-do-1');
  assert.equal(progressFor(data, 'en-do').status, '待确认');
});

test('review becomes stable only on distinct days after the scheduled delays', () => {
  let data = passCheck(emptyState(), 'en-do', '2026-11-25');
  assert.equal(progressFor(data, 'en-do').due, '2026-11-26');
  assert.equal(beginSession(data, 'en-do', at('2026-11-25')), data);
  data = passCheck(data, 'en-do', '2026-11-26');
  assert.equal(progressFor(data, 'en-do').status, '待复测');
  assert.equal(progressFor(data, 'en-do').due, '2026-12-03');
  assert.equal(beginSession(data, 'en-do', at('2026-12-02')), data);
  data = passCheck(data, 'en-do', '2026-12-03');
  assert.equal(itemById[data.attempts.at(-1).itemId].role, 'transfer');
  assert.equal(progressFor(data, 'en-do').status, '近期稳定');
  assert.equal(progressFor(data, 'en-do').due, '2026-12-17');
  assert.equal(new Set(data.attempts.map(a => a.itemId)).size, 3);
  let failed = beginSession(data, 'en-do', at('2026-12-17'));
  failed = answer(failed, 'wrong', '2026-12-17');
  assert.equal(progressFor(failed, 'en-do').streak, 0);
  assert.equal(progressFor(failed, 'en-do').status, '练习中');
});

test('calendar dates cross months and DST without shortening the local day', () => {
  assert.equal(plusDays('2026-11-30', 7), '2026-12-07');
  assert.equal(plusDays('2026-12-31', 1), '2027-01-01');
  assert.equal(plusDays('2026-10-24', 1), '2026-10-25');
  assert.equal(dayKey(at('2026-11-25')), '2026-11-25');
});

test('a fresh learner has no inferred weaknesses and only due checks are recommended', () => {
  let data = emptyState();
  assert.ok(skills.every(skill => progressFor(data, skill.id).status === '待确认'));
  data = passCheck(data, 'en-do', '2026-11-25');
  assert.equal(recommendations(data, '2026-11-25').find(row => row.skill.id === 'en-do').ready, false);
  assert.equal(recommendations(data, '2026-11-26')[0].skill.id, 'en-do');
  assert.ok(recommendations(data, '2026-11-26', '数学').every(row => row.skill.subject === '数学'));
});

test('backup import merges once, preserves notes, and rejects wrong learner or malformed grades', () => {
  let data = passCheck(emptyState(), 'math-digits', '2026-11-25');
  data = addFeedback(data, data.sessions[0].id, '能解释十位是几个十。', '合适', at('2026-11-25'));
  const backup = exportBackup(data);
  const restored = mergeBackup(emptyState(), backup);
  assert.equal(restored.attempts.length, 1);
  assert.equal(restored.feedback[0].note, '能解释十位是几个十。');
  const twice = mergeBackup(restored, backup);
  assert.equal(twice.attempts.length, 1);
  assert.equal(twice.feedback.length, 1);
  assert.match(sessionReport(twice, twice.sessions[0].id), /独立首答/);
  assert.match(sessionReport(twice, twice.sessions[0].id), /10a\+b/);
  const other = passCheck(emptyState(), 'en-do', '2026-11-25');
  assert.throws(() => mergeBackup(other, backup), /另一个/);
  const forged = JSON.parse(backup);
  forged.attempts[0].correct = false;
  assert.throws(() => mergeBackup(emptyState(), JSON.stringify(forged)), /判题结果/);
  assert.throws(() => mergeBackup(emptyState(), '{}'), /不是/);
});

test('draft and feedback survive a serialization round trip; blank exits create no wrong answer', () => {
  let data = beginSession(emptyState(), 'math-age', at('2026-11-25'));
  data = changeDraft(data, { answers: { answer: '(a+3)/2' }, work: '先加回 3。', helped: true });
  const restored = validateState(JSON.parse(JSON.stringify(data)));
  assert.equal(restored.activeSession.draft.work, '先加回 3。');
  assert.equal(finishSession(data).attempts.length, 0);
  const answered = answer(restored, '(a+3)/2');
  assert.equal(answered.attempts[0].independent, false);
  assert.equal(validateState(JSON.parse(JSON.stringify(answered))).activeSession.stage, 'feedback');
});

test('exhausted unseen items are never silently reused as new mastery evidence', () => {
  let data = emptyState();
  for (const day of ['2026-11-25', '2026-11-26', '2026-12-03', '2026-12-17', '2026-12-31']) data = passCheck(data, 'en-do', day);
  assert.equal(nextUnseenItem(data, 'en-do'), null);
  assert.equal(recommendations(data, '2027-01-20').find(r => r.skill.id === 'en-do').ready, false);
});
