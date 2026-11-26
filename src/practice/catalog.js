// Stable IDs keep earlier feedback valid when later question sets are added.
export const catalogVersion = 1;
export const subjects = ['英语', '数学'];

export const skills = [
  {
    id: 'en-do', subject: '英语', title: 'do 和 does', description: '根据主语选择一般现在时的助动词。',
    source: { archiveId: 'E008', file: '229521795605343_.pic.jpg', question: 'Unit 3，第 4 题', stem: 'What ___ you do at the weekend? — I often visit my grandparents.', originalAnswer: 'B. does', correctAnswer: 'A. do', observation: '照片中选择了 does，旁边订正为 do。' },
    hint: '先找主语：I、you、we、they 和复数名词（如 my friends）用 do；he、she、it 和第三人称单数（如 my father）用 does。',
    lesson: ['问“平时做什么”，先看是谁在做。', 'What do you do on Sundays? / What does she do on Sundays?', 'does 后面的实义动词用原形：Does she play?'],
    example: 'What does Tom do after school? Tom 是一个人，用 does；后面的 do 保持原形。',
  },
  {
    id: 'en-verb', subject: '英语', title: '主语与动词形式', description: '判断一般现在时的动词是否需要加 s。',
    source: { archiveId: 'E010', file: '229521795605343_.pic.jpg', question: 'Unit 3，第 8 题', stem: 'I usually ___ my grandparents on Sundays. (visit / visits / visiting)', originalAnswer: 'B. visits', correctAnswer: 'A. visit', observation: '照片中选择了 visits，旁边订正为 visit。' },
    hint: '先看主语：I、you、we、they 后用动词原形；第三人称单数（如 he、she、it、Tom、my father）作主语时，一般现在时肯定句的动词要变化。',
    lesson: ['I play. / We play. / They play.', 'He plays. / My sister plays.', '“My brother and I” 是两个人，要像 we 一样处理。'],
    example: 'I often visit my grandparents. 主语是 I，所以用 visit。She often visits her grandparents. 主语是 she，所以用 visits。',
  },
  {
    id: 'en-object', subject: '英语', title: '动词后的人称代词', description: '区分 me、us、them 等宾格与主格、物主代词。',
    source: { archiveId: 'E003', file: '229501795605328_.pic.jpg', question: '第 25 题', stem: "Don't worry. I can help ___. We can do it together. (you / your / I)", originalAnswer: 'B. your', correctAnswer: 'A. you', observation: '照片中选择了 your，旁边订正为 you。' },
    hint: '这里说的是“帮助谁”。动词后用宾格，如 me、you、him、her、us、them；my、your、our 后通常还需要名词。',
    lesson: ['I → me；we → us；they → them；he → him；she → her。', 'help me 是“帮助我”；my book 是“我的书”。', 'you 作主语和宾语时形式一样。'],
    example: 'We need help. Can you help us? help 后说“我们”，用 us。',
  },
  {
    id: 'en-go-ing', subject: '英语', title: 'go 后面的活动形式', description: '练习 go shopping、go fishing 等活动表达。',
    source: { archiveId: 'E012', file: '229531795605349_.pic.jpg', question: 'Unit 3，第 17 题', stem: 'Sometimes I go ___ with my mum. (shop / shopping / shops)', originalAnswer: 'A. shop', correctAnswer: 'B. shopping', observation: '照片中选择了 shop，旁边订正为 shopping。' },
    hint: '表示去进行某项活动时，常用 go + 动词的 -ing 形式，例如 go shopping。',
    lesson: ['go shopping：去购物。', 'go fishing：去钓鱼；go swimming：去游泳。', '注意 shop → shopping、swim → swimming 的拼写。'],
    example: 'We go shopping on Sundays. 这里是“去购物”，用 shopping。',
  },
  {
    id: 'math-bridge', subject: '数学', title: '列车过桥的路程', description: '根据起点和终点确定车头实际走了多远。',
    source: { archiveId: 'M007', file: '229661795606462_.pic.jpg', question: '第 4 题', stem: '列车全长 24 米，桥长 592 米，最高速度 1100 米/分。从车头进桥到车尾离桥，至少需要多少分钟？', originalAnswer: '路程列为 592 + 24 × 2', correctAnswer: '(592 + 24) ÷ 1100 = 0.56（分钟）', observation: '照片中的路程多加了一次车长；具体原因需要重新作答后核查。' },
    hint: '只盯住车头这个点。车尾刚离桥时，车头已经越过桥尾多远？',
    lesson: ['从车头进桥到车头离桥，车头走了一个桥长。', '从车头进桥到车尾离桥，车头走了“桥长 + 车长”。', '时间 = 路程 ÷ 速度；题目给最高速度时，用它求最少时间。'],
    example: '车长 20 米，桥长 180 米，速度 100 米/分。从车头进桥到车尾离桥：路程 180 + 20 = 200 米，时间 200 ÷ 100 = 2 分钟。',
  },
  {
    id: 'math-ribbon', subject: '数学', title: '不能拼接的材料', description: '先按每段材料计算完整个数，再合计。',
    source: { archiveId: 'M016', file: '229741795606575_.pic.jpg', question: '第 2 题（1）', stem: '两卷彩带，每卷 28.5 米，每个蝴蝶结需要 1.8 米，彩带不可拼接。最多做多少个蝴蝶结？', originalAnswer: '先合计 57 米，再用 57 ÷ 1.8，答 31 个', correctAnswer: '每卷最多 15 个，两卷共 30 个', observation: '照片中先把两卷长度相加；“不可拼接”的条件需要单独核查。' },
    hint: '注意能不能拼接。不能拼接时，每卷剩下的短彩带不能凑成另一个完整作品。',
    lesson: ['先看每一卷能剪出多少段完整材料。', '不能拼接时，每一卷分别取完整个数，再相加。', '允许拼接且接头不损耗材料时，才可以按总长度计算。'],
    example: '两卷彩带各 5 米，每段要 2 米且不可拼接。每卷剪 2 段、剩 1 米，两卷共 4 段；两段余料不能拼成第 5 段。',
  },
  {
    id: 'math-digits', subject: '数学', title: '用字母表示两位数', description: '把数字所在的数位表示出来。',
    source: { archiveId: 'M017', file: '229751795606629_.pic.jpg', question: '第 4 课时，第 1 题（1）', stem: '一个两位数，十位上的数字是 a，个位上的数字是 b，这个两位数是多少？', originalAnswer: 'ab', correctAnswer: '10a + b', observation: '照片中写了 ab，旁边订正为 10a + b。' },
    hint: '十位上的一个数字表示几个十？个位上的一个数字表示几个一？',
    lesson: ['十位数字的值 = 十位数字 × 10。', '两位数 = 十位数字 × 10 + 个位数字。', '字母相邻通常表示相乘，ab 不表示把两个数字拼起来。'],
    example: '十位是 4、个位是 2：4 × 10 + 2 = 42。把 4、2 换成 a、b，就是 10a + b。',
  },
  {
    id: 'math-age', subject: '数学', title: '从倍数关系反推', description: '根据“几倍多几”或“几倍少几”倒着列式。',
    source: { archiveId: 'M020', file: '229761795606642_.pic.jpg', question: '第 5 课时，第 1 题（3）', stem: '姐姐今年 a 岁，比弟弟年龄的 2 倍少 1 岁。弟弟今年多少岁？', originalAnswer: 'a − 1', correctAnswer: '(a + 1) ÷ 2', observation: '照片中写了 a − 1；需要核查倍数关系和逆向运算。' },
    hint: '先写出已知年龄是怎样得到的，再倒着还原。比如“乘 2 后少 1”，反过来要先加 1 再除以 2。',
    lesson: ['先写清关系：姐姐年龄 = 弟弟年龄 × 2 − 1。', '求弟弟年龄时倒过来：先把少掉的 1 加回来，再除以 2。', '括号表示先算：必须先算 a + 1。'],
    example: '姐姐 13 岁，是弟弟年龄的 2 倍少 1。弟弟年龄 = (13 + 1) ÷ 2 = 7 岁。代回检查：7 × 2 − 1 = 13。',
  },
];

const roles = ['check', 'practice', 'practice', 'review', 'review', 'transfer', 'review'];
const field = (answer, type = 'text', unit = '') => ({ id: 'answer', label: '你的答案', type, answer: String(answer), unit });
function makeItems(skillId, rows) {
  return rows.map((row, i) => ({ ...row, id: `${skillId}-${i + 1}`, skillId, role: roles[i], sourceId: skillId }));
}
function choice(stem, answer, options, explanation) {
  return { stem, fields: [{ ...field(answer, 'choice'), options }], explanation };
}

const english = [
  ...makeItems('en-do', [
    choice('What ___ you do after school?', 'do', ['does', 'do', 'are'], '主语是 you，一般现在时的这个问句用 do。'),
    choice('___ your sister play tennis on Sundays?', 'Does', ['Do', 'Is', 'Does'], 'your sister 是第三人称单数，用 Does。play 保持原形。'),
    choice('What ___ they do at the weekend?', 'do', ['are', 'do', 'does'], '主语是 they，用 do。'),
    choice('What ___ your friends do on Saturdays?', 'do', ['does', 'do', 'is'], 'your friends 是复数，相当于 they，用 do。'),
    choice('___ Tom read books every evening?', 'Does', ['Do', 'Does', 'Is'], 'Tom 是第三人称单数，用 Does。'),
    choice('What ___ your brother and you do on Sundays?', 'do', ['does', 'are', 'do'], 'your brother and you 是两个人，用 do。'),
    choice('___ we have music on Mondays?', 'Do', ['Are', 'Does', 'Do'], '主语是 we，用 Do。'),
  ]),
  ...makeItems('en-verb', [
    { stem: 'I often ___ my friends after school.（用 visit 的正确形式填空）', fields: [field('visit')], explanation: '主语是 I，一般现在时肯定句用动词原形 visit。' },
    { stem: 'She often ___ books after dinner.（用 read 的正确形式填空）', fields: [field('reads')], explanation: '主语是 she，read 要变成 reads。' },
    { stem: 'We usually ___ football on Saturdays.（用 play 的正确形式填空）', fields: [field('play')], explanation: '主语是 we，用 play。' },
    { stem: 'They often ___ to school together.（用 walk 的正确形式填空）', fields: [field('walk')], explanation: '主语是 they，用 walk。' },
    { stem: 'My father usually ___ dinner on Sundays.（用 cook 的正确形式填空）', fields: [field('cooks')], explanation: 'My father 是第三人称单数，用 cooks。' },
    { stem: 'My sister and I often ___ our grandparents.（用 visit 的正确形式填空）', fields: [field('visit')], explanation: 'My sister and I 是两个人，相当于 we，用 visit。' },
    { stem: 'You usually ___ books in the library.（用 read 的正确形式填空）', fields: [field('read')], explanation: '主语是 you，用 read。' },
  ]),
  ...makeItems('en-object', [
    choice('I cannot carry this box. Can you help ___?', 'me', ['my', 'I', 'me'], 'help 后的“我”用宾格 me；my 表示“我的”，后面通常要跟名词。'),
    choice('My brother and I cannot open the door. Can you help ___?', 'us', ['we', 'us', 'our'], 'My brother and I 是“我们”，help 后用宾格 us。'),
    choice('Tom is my friend. I often help ___.', 'him', ['he', 'his', 'him'], 'help 后的“他”用 him。'),
    choice('The children need help. Please help ___.', 'them', ['their', 'them', 'they'], 'The children 是“他们”，help 后用宾格 them。'),
    choice('I need a pencil. Please give ___ a pencil.', 'me', ['me', 'my', 'I'], 'give 后表示“给我”，用宾格 me。'),
    choice('We are in the classroom. Miss Li teaches ___ English.', 'us', ['our', 'we', 'us'], 'teaches 后表示“教我们”，用宾格 us。'),
    choice('You look tired. Let me help ___.', 'you', ['your', 'you', 'yours'], 'help 后表示“帮助你”，用 you。'),
  ]),
  ...makeItems('en-go-ing', [
    choice('On Saturdays, I go ___ with my dad.', 'shopping', ['shop', 'shopping', 'shops'], 'go shopping 是“去购物”。'),
    choice('We go ___ by the river on Sundays.', 'fishing', ['fishing', 'fish', 'fishes'], 'go fishing 是“去钓鱼”。'),
    choice('They go ___ in the pool after school.', 'swimming', ['swims', 'swim', 'swimming'], 'go swimming 是“去游泳”；swim 变成 swimming。'),
    choice('My mother and I go ___ at the supermarket.', 'shopping', ['shops', 'shop', 'shopping'], '表示去购物，用 go shopping。'),
    choice('We go ___ at the ice rink in winter.', 'skating', ['skate', 'skating', 'skates'], 'go skating 是“去滑冰”；skate 去掉末尾 e 再加 ing。'),
    choice('What do you do on Sundays? — I go ___ with my grandfather.', 'fishing', ['fish', 'fishes', 'fishing'], '回答“周日做什么”，活动表达仍然是 go fishing。'),
    choice('My friends go ___ in the pool on Fridays.', 'swimming', ['swimming', 'swim', 'swims'], 'go swimming 是“去游泳”。'),
  ]),
];

const bridge = makeItems('math-bridge', [
  [20, 480, 100, 'tail'], [10, 190, 50, 'tail'], [20, 180, 100, 'head'],
  [30, 570, 150, 'tail'], [24, 636, 1100, 'tail'], [40, 560, 120, 'tunnel'], [18, 342, 600, 'tail'],
].map(([train, bridgeLength, speed, event]) => {
  const distance = event === 'head' ? bridgeLength : train + bridgeLength;
  const place = event === 'tunnel' ? '隧道' : '桥';
  const answer = Number((distance / speed).toFixed(8));
  return {
    stem: `一列火车长 ${train} 米，${place}长 ${bridgeLength} 米，最高速度为 ${speed} 米/分。从车头进入${place}到${event === 'head' ? '车头' : '车尾'}离开${place}，至少需要多少分钟？`,
    fields: [field(answer, 'number', '分钟')],
    explanation: `车头走过的路程是${event === 'head' ? `一个${place}长：${bridgeLength}` : `${place}长加车长：${bridgeLength} + ${train} = ${distance}`} 米。时间 = ${distance} ÷ ${speed} = ${answer} 分钟。`,
    verification: { kind: 'bridge', train, bridge: bridgeLength, speed, event, distance },
  };
}));

const ribbon = makeItems('math-ribbon', [
  [8.5, 1.5, false, '彩带'], [8, 3, false, '彩带'], [8, 3, true, '彩带'],
  [11, 2, false, '彩带'], [9.5, 2.5, false, '彩带'], [7.5, 2, false, '木条'], [14, 3, false, '彩带'],
].map(([length, each, joining, material]) => {
  const perRoll = Math.floor(Math.round(length * 100) / Math.round(each * 100));
  const answer = joining ? Math.floor(Math.round(length * 200) / Math.round(each * 100)) : perRoll * 2;
  return {
    stem: `有两${material === '木条' ? '根木条' : '卷彩带'}，每${material === '木条' ? '根' : '卷'}长 ${length} 米。每件作品需要一段 ${each} 米的${material}。${joining ? '允许把剩下的材料拼接使用，且接头不损耗长度' : '材料不可拼接'}，最多能做多少件作品？`,
    fields: [field(answer, 'number', '件')],
    explanation: joining ? `允许无损拼接，总长是 ${length} × 2 = ${length * 2} 米，最多可以取 ${answer} 段 ${each} 米的材料。` : `每${material === '木条' ? '根' : '卷'}最多取 ${perRoll} 段完整材料。剩下的部分不能拼接，两${material === '木条' ? '根' : '卷'}合计 ${perRoll} × 2 = ${answer} 件。`,
    verification: { kind: 'ribbon', length, each, joining, count: 2 },
  };
}));

const digits = makeItems('math-digits', [
  ['一个两位数，十位数字是 a，个位数字是 b。用含字母的式子表示这个数。', '10a+b', '十位的 a 表示 10a，个位的 b 表示 b，合起来是 10a + b。'],
  ['一个两位数，十位数字是 3，个位数字是 a。用含 a 的式子表示这个数。', '30+a', '十位的 3 表示 30，加上个位的 a，得到 30 + a。'],
  ['一个两位数，十位数字是 a，个位数字是 6。用含 a 的式子表示这个数。', '10a+6', '十位表示 10a，个位表示 6，合起来是 10a + 6。'],
  ['个位数字是 4，十位数字是 a。用含 a 的式子表示这个两位数。', '10a+4', '先找数位，不要按题目出现的先后顺序拼写：十位是 a，得到 10a + 4。'],
  ['十位数字是 b，个位数字是 a。用含字母的式子表示这个两位数。', '10b+a', '十位是 b，表示 10b；个位是 a，合起来是 10b + a。'],
  ['卡片上写着一个两位数，左边的数字是 a，右边的数字是 7。用含 a 的式子表示这个数。', '10a+7', '两位数左边是十位，右边是个位，这个数是 10a + 7。'],
  ['一个两位数，十位数字是 8，个位数字是 b。用含 b 的式子表示这个数。', '80+b', '8 个十是 80，加上 b 个一，得到 80 + b。'],
].map(([stem, answer, explanation]) => ({ stem, fields: [field(answer, 'expression')], explanation, verification: { kind: 'digits', expression: answer } })));

const age = makeItems('math-age', [
  [2, -3, false], [2, -1, false], [2, 2, false], [3, -2, false], [2, 4, false], [2, -1, true], [3, 1, false],
].map(([multiple, extra, forward]) => {
  const relation = `比妹妹年龄的 ${multiple} 倍${extra < 0 ? '少' : '多'} ${Math.abs(extra)} 岁`;
  const sign = extra < 0 ? '-' : '+';
  const reverse = extra < 0 ? '+' : '-';
  const answer = forward ? `${multiple}a${sign}${Math.abs(extra)}` : `(a${reverse}${Math.abs(extra)})/${multiple}`;
  return {
    stem: forward ? `妹妹今年 a 岁，姐姐的年龄${relation}。用含 a 的式子表示姐姐今年的年龄。` : `姐姐今年 a 岁，她的年龄${relation}。用含 a 的式子表示妹妹今年的年龄。`,
    fields: [field(answer, 'expression', '岁')],
    explanation: forward ? `先把妹妹年龄乘 ${multiple}，再${extra < 0 ? '减' : '加'} ${Math.abs(extra)}，所以是 ${multiple}a ${sign} ${Math.abs(extra)}。` : `已知关系是“姐姐年龄 = 妹妹年龄 × ${multiple} ${sign} ${Math.abs(extra)}”。反过来先${extra < 0 ? '加' : '减'} ${Math.abs(extra)}，再除以 ${multiple}，得到 (a ${reverse} ${Math.abs(extra)}) ÷ ${multiple}。`,
    verification: { kind: 'age', multiple, extra, forward },
  };
}));

export const items = [...english, ...bridge, ...ribbon, ...digits, ...age];
export const skillById = Object.fromEntries(skills.map(skill => [skill.id, skill]));
export const itemById = Object.fromEntries(items.map(item => [item.id, item]));
