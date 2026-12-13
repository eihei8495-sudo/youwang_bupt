/**
 * 端侧离线兜底引擎（当本地 FastAPI 后端未启动或教学楼弱网时自动接管）
 * 完整支持北邮沙河/本部双校区、三元匹配卡片、众包时效反馈与防迟到红线计算
 */

const CAMPUS_DATA = {
  SHAHE: {
    campus_code: 'SHAHE',
    campus_name: '北京邮电大学（沙河校区）',
    nodes: [
      { id: 'SHAHE_JIAOZONG_S', short_name: '教综S楼', name: '教学实验综合楼 S楼', type: 'BUILDING', parent: 'SHAHE_JIAOZONG_S', floor: 1, categories: ['CLASSROOM'] },
      { id: 'SHAHE_JIAOZONG_N', short_name: '教综N楼', name: '教学实验综合楼 N楼', type: 'BUILDING', parent: 'SHAHE_JIAOZONG_N', floor: 1, categories: ['CLASSROOM'] },
      { id: 'SHAHE_ZHIHUI', short_name: '智慧教学楼', name: '智慧教学楼', type: 'BUILDING', parent: 'SHAHE_ZHIHUI', floor: 1, categories: ['CLASSROOM'] },
      { id: 'SHAHE_LIBRARY', short_name: '图书馆', name: '沙河图书馆', type: 'BUILDING', parent: 'SHAHE_LIBRARY', floor: 1, categories: ['LIBRARY'] },
      { id: 'SHAHE_DORM_YANBEI', short_name: '雁北宿舍', name: '雁北学生公寓', type: 'BUILDING', parent: 'SHAHE_DORM_YANBEI', floor: 1, categories: ['DORM'] },
      { id: 'SHAHE_CANTEEN', short_name: '学生食堂', name: '沙河学生食堂', type: 'POI', parent: 'SHAHE_CANTEEN', floor: 1, categories: ['CANTEEN'], wait: 2.5 },
      { id: 'SHAHE_EXPRESS', short_name: '菜鸟驿站', name: '沙河菜鸟驿站快递中心', type: 'POI', parent: 'SHAHE_EXPRESS', floor: 1, categories: ['EXPRESS'], wait: 2.5 },
      { id: 'SHAHE_PRINT_JZS_1F', short_name: '教综S自助打印', name: '教综S楼1层自助打印点', type: 'POI', parent: 'SHAHE_JIAOZONG_S', floor: 1, categories: ['PRINT_SHOP'], wait: 1.5 },
      { id: 'SHAHE_ADMIN', short_name: '学生事务中心', name: '沙河学生事务中心', type: 'POI', parent: 'SHAHE_ADMIN', floor: 2, categories: ['ADMIN'], wait: 3.0 },
      { id: 'SHAHE_COFFEE_ZH', short_name: '智慧楼咖啡', name: '智慧教学楼一层咖啡自提点', type: 'POI', parent: 'SHAHE_ZHIHUI', floor: 1, categories: ['COFFEE'], wait: 2.0 },
      { id: 'SHAHE_VENDING_JZS', short_name: '教综S售货机', name: '教综S楼自动售货机', type: 'POI', parent: 'SHAHE_JIAOZONG_S', floor: 1, categories: ['VENDING'], wait: 0.5 },
      { id: 'SHAHE_GARDEN', short_name: '中心绿地', name: '沙河中心绿地步道', type: 'POI', parent: 'SHAHE_GARDEN', floor: 1, categories: ['OUTDOOR'], wait: 0.0 }
    ],
    walk: {
      SHAHE_JIAOZONG_S: { SHAHE_JIAOZONG_N: 2.0, SHAHE_ZHIHUI: 4.5, SHAHE_LIBRARY: 3.5, SHAHE_DORM_YANBEI: 7.5, SHAHE_CANTEEN: 5.5, SHAHE_EXPRESS: 6.5, SHAHE_ADMIN: 4.0, SHAHE_GARDEN: 2.5 },
      SHAHE_JIAOZONG_N: { SHAHE_ZHIHUI: 4.0, SHAHE_LIBRARY: 3.0, SHAHE_DORM_YANBEI: 6.5, SHAHE_CANTEEN: 5.0, SHAHE_EXPRESS: 6.0, SHAHE_ADMIN: 4.5, SHAHE_GARDEN: 2.5 },
      SHAHE_ZHIHUI: { SHAHE_LIBRARY: 4.0, SHAHE_DORM_YANBEI: 5.5, SHAHE_CANTEEN: 4.5, SHAHE_EXPRESS: 5.0, SHAHE_ADMIN: 5.0, SHAHE_GARDEN: 3.0 },
      SHAHE_LIBRARY: { SHAHE_DORM_YANBEI: 6.0, SHAHE_CANTEEN: 4.0, SHAHE_EXPRESS: 5.5, SHAHE_ADMIN: 3.5, SHAHE_GARDEN: 2.0 },
      SHAHE_DORM_YANBEI: { SHAHE_CANTEEN: 3.5, SHAHE_EXPRESS: 2.5, SHAHE_ADMIN: 7.0, SHAHE_GARDEN: 5.0 },
      SHAHE_CANTEEN: { SHAHE_EXPRESS: 2.5, SHAHE_ADMIN: 5.5, SHAHE_GARDEN: 3.5 },
      SHAHE_EXPRESS: { SHAHE_ADMIN: 6.5, SHAHE_GARDEN: 4.5 },
      SHAHE_ADMIN: { SHAHE_GARDEN: 3.0 }
    },
    demoGaps: [
      { gap_id: 'g1', label: '高等数学下课 → 程序设计基础', start_time: '09:45', end_time: '10:10', gap_minutes: 25, start_node_id: 'SHAHE_JIAOZONG_S', start_node_name: '教综S楼', start_floor: 4, end_node_id: 'SHAHE_ZHIHUI', end_node_name: '智慧教学楼', end_floor: 3, suggested_energy_mode: 'ERRAND' },
      { gap_id: 'g2', label: '上午末节下课 → 午饭前错峰', start_time: '11:50', end_time: '12:15', gap_minutes: 25, start_node_id: 'SHAHE_ZHIHUI', start_node_name: '智慧教学楼', start_floor: 3, end_node_id: 'SHAHE_CANTEEN', end_node_name: '学生食堂', end_floor: 1, suggested_energy_mode: 'ERRAND' },
      { gap_id: 'g3', label: '线性代数下课 → 大学英语', start_time: '15:10', end_time: '15:35', gap_minutes: 25, start_node_id: 'SHAHE_JIAOZONG_N', start_node_name: '教综N楼', start_floor: 3, end_node_id: 'SHAHE_JIAOZONG_S', end_node_name: '教综S楼', end_floor: 2, suggested_energy_mode: 'RECOVERY' },
      { gap_id: 'g4', label: '晚课前长空档 → 创新创业导论', start_time: '17:50', end_time: '18:30', gap_minutes: 40, start_node_id: 'SHAHE_CANTEEN', start_node_name: '学生食堂', start_floor: 1, end_node_id: 'SHAHE_ZHIHUI', end_node_name: '智慧教学楼', end_floor: 2, suggested_energy_mode: 'STUDY' }
    ]
  },
  BENBU: {
    campus_code: 'BENBU',
    campus_name: '北京邮电大学（西土城本部）',
    nodes: [
      { id: 'BENBU_JIAO3', short_name: '教三楼', name: '教三楼', type: 'BUILDING', parent: 'BENBU_JIAO3', floor: 1, categories: ['CLASSROOM'] },
      { id: 'BENBU_JIAO4', short_name: '教四楼', name: '教四楼', type: 'BUILDING', parent: 'BENBU_JIAO4', floor: 1, categories: ['CLASSROOM'] },
      { id: 'BENBU_JIAO2', short_name: '教二楼', name: '教二楼', type: 'BUILDING', parent: 'BENBU_JIAO2', floor: 1, categories: ['CLASSROOM'] },
      { id: 'BENBU_LIBRARY', short_name: '图书馆', name: '本部图书馆', type: 'BUILDING', parent: 'BENBU_LIBRARY', floor: 1, categories: ['LIBRARY'] },
      { id: 'BENBU_DORM', short_name: '学生宿舍', name: '学苑学生公寓区', type: 'BUILDING', parent: 'BENBU_DORM', floor: 1, categories: ['DORM'] },
      { id: 'BENBU_CANTEEN', short_name: '综合食堂', name: '新食堂/综合食堂', type: 'POI', parent: 'BENBU_CANTEEN', floor: 1, categories: ['CANTEEN'], wait: 2.5 },
      { id: 'BENBU_EXPRESS', short_name: '菜鸟驿站', name: '本部菜鸟驿站', type: 'POI', parent: 'BENBU_EXPRESS', floor: 1, categories: ['EXPRESS'], wait: 2.5 },
      { id: 'BENBU_PRINT_J3_1F', short_name: '教三自助打印', name: '教三楼1层自助打印点', type: 'POI', parent: 'BENBU_JIAO3', floor: 1, categories: ['PRINT_SHOP'], wait: 1.5 },
      { id: 'BENBU_ADMIN', short_name: '行政办事大厅', name: '教一楼/行政办事大厅', type: 'POI', parent: 'BENBU_ADMIN', floor: 2, categories: ['ADMIN'], wait: 3.0 },
      { id: 'BENBU_COFFEE', short_name: '校园咖啡', name: '学生活动中心咖啡点', type: 'POI', parent: 'BENBU_ACT_CENTER', floor: 1, categories: ['COFFEE'], wait: 2.0 },
      { id: 'BENBU_VENDING_J3', short_name: '教三售货机', name: '教三楼层自动售货机', type: 'POI', parent: 'BENBU_JIAO3', floor: 1, categories: ['VENDING'], wait: 0.5 },
      { id: 'BENBU_GARDEN', short_name: '中心花园', name: '中心花园与操场步道', type: 'POI', parent: 'BENBU_GARDEN', floor: 1, categories: ['OUTDOOR'], wait: 0.0 }
    ],
    walk: {
      BENBU_JIAO3: { BENBU_JIAO4: 3.0, BENBU_JIAO2: 2.5, BENBU_LIBRARY: 3.5, BENBU_DORM: 4.5, BENBU_CANTEEN: 4.0, BENBU_EXPRESS: 5.0, BENBU_ADMIN: 2.5, BENBU_ACT_CENTER: 3.5, BENBU_GARDEN: 2.0 },
      BENBU_JIAO4: { BENBU_JIAO2: 3.0, BENBU_LIBRARY: 3.0, BENBU_DORM: 3.5, BENBU_CANTEEN: 3.0, BENBU_EXPRESS: 4.0, BENBU_ADMIN: 3.5, BENBU_ACT_CENTER: 2.5, BENBU_GARDEN: 2.5 },
      BENBU_JIAO2: { BENBU_LIBRARY: 2.0, BENBU_DORM: 5.0, BENBU_CANTEEN: 4.5, BENBU_EXPRESS: 5.5, BENBU_ADMIN: 2.0, BENBU_ACT_CENTER: 4.0, BENBU_GARDEN: 1.5 },
      BENBU_LIBRARY: { BENBU_DORM: 4.5, BENBU_CANTEEN: 4.0, BENBU_EXPRESS: 5.0, BENBU_ADMIN: 2.5, BENBU_ACT_CENTER: 3.5, BENBU_GARDEN: 1.5 },
      BENBU_DORM: { BENBU_CANTEEN: 2.0, BENBU_EXPRESS: 2.0, BENBU_ADMIN: 5.0, BENBU_ACT_CENTER: 2.5, BENBU_GARDEN: 3.5 },
      BENBU_CANTEEN: { BENBU_EXPRESS: 2.0, BENBU_ADMIN: 4.5, BENBU_ACT_CENTER: 2.0, BENBU_GARDEN: 3.0 }
    },
    demoGaps: [
      { gap_id: 'bg1', label: '数据结构下课 → 大学物理', start_time: '09:45', end_time: '10:10', gap_minutes: 25, start_node_id: 'BENBU_JIAO3', start_node_name: '教三楼', start_floor: 7, end_node_id: 'BENBU_JIAO4', end_node_name: '教四楼', end_floor: 3, suggested_energy_mode: 'ERRAND' },
      { gap_id: 'bg2', label: '概率论下课 → 英语读写译', start_time: '15:10', end_time: '15:35', gap_minutes: 25, start_node_id: 'BENBU_JIAO3', start_node_name: '教三楼', start_floor: 4, end_node_id: 'BENBU_JIAO2', end_node_name: '教二楼', end_floor: 2, suggested_energy_mode: 'RECOVERY' }
    ]
  }
};

const DEFAULT_TEMPLATES = [
  { template_id: 'T001', title: '去菜鸟驿站取待取快递', category: 'ERRAND', poi_category: 'EXPRESS', default_duration_min: 4, is_splittable: false, cognitive_load: 'LOW', is_recurring: false, description: '顺路取出快递，避开午晚高峰排队' },
  { template_id: 'T002', title: '自助打印实验报告或课件', category: 'ERRAND', poi_category: 'PRINT_SHOP', default_duration_min: 4, is_splittable: false, cognitive_load: 'LOW', is_recurring: false, description: '教学楼内自助打印不绕路' },
  { template_id: 'T004', title: '去学生事务中心盖章或交表', category: 'ERRAND', poi_category: 'ADMIN', default_duration_min: 6, is_splittable: false, cognitive_load: 'LOW', is_recurring: false, description: '课间顺路办完行政盖章' },
  { template_id: 'T016', title: '背诵 15 个四六级核心单词', category: 'STUDY', poi_category: null, default_duration_min: 8, is_splittable: true, cognitive_load: 'MEDIUM', is_recurring: true, description: '经典碎片微学习，随时可中断' },
  { template_id: 'T018', title: '整理上节课板书拍照与重点笔记', category: 'STUDY', poi_category: null, default_duration_min: 8, is_splittable: true, cognitive_load: 'MEDIUM', is_recurring: true, description: '趁记忆最清晰快速梳理' },
  { template_id: 'T020', title: '刷 1 道 LeetCode 每日一题思路', category: 'STUDY', poi_category: null, default_duration_min: 15, is_splittable: true, cognitive_load: 'HIGH', is_recurring: true, description: '适合满电状态的较长空档' },
  { template_id: 'T031', title: '去自动售货机买水或补给饮料', category: 'LIFE', poi_category: 'VENDING', default_duration_min: 2, is_splittable: false, cognitive_load: 'LOW', is_recurring: true, description: '同楼层/一层秒买，绝不耽误上课' },
  { template_id: 'T032', title: '去咖啡自提点取一杯提神咖啡', category: 'LIFE', poi_category: 'COFFEE', default_duration_min: 3, is_splittable: false, cognitive_load: 'LOW', is_recurring: true, description: '手机提前下单，顺路到店自提' },
  { template_id: 'T043', title: '绕中心绿地散步 8 分钟去下个教室', category: 'RECOVERY', poi_category: 'OUTDOOR', default_duration_min: 8, is_splittable: true, cognitive_load: 'LOW', is_recurring: true, description: '呼吸新鲜空气，积极切换大脑状态' },
  { template_id: 'T044', title: '去接满一杯温水并活动颈椎肩颈', category: 'RECOVERY', poi_category: null, default_duration_min: 4, is_splittable: false, cognitive_load: 'LOW', is_recurring: true, description: '久坐听课后最有效的物理放松' }
];

function getLocalTasks() {
  let tasks = wx.getStorageSync('youwang_local_tasks');
  if (!tasks || !tasks.length) {
    tasks = DEFAULT_TEMPLATES.map((t, idx) => ({
      task_id: `lt_${idx + 1}`,
      template_id: t.template_id,
      title: t.title,
      category: t.category,
      poi_category: t.poi_category,
      est_duration_min: t.default_duration_min,
      remaining_min: t.default_duration_min,
      is_splittable: t.is_splittable,
      cognitive_load: t.cognitive_load,
      is_recurring: t.is_recurring,
      status: 'ACTIVE'
    }));
    wx.setStorageSync('youwang_local_tasks', tasks);
  }
  return tasks;
}

function saveLocalTasks(tasks) {
  wx.setStorageSync('youwang_local_tasks', tasks);
}

function planeWalk(campus, idA, idB) {
  if (idA === idB) return 0;
  const na = campus.nodes.find(n => n.id === idA);
  const nb = campus.nodes.find(n => n.id === idB);
  const pa = na ? na.parent : idA;
  const pb = nb ? nb.parent : idB;
  if (pa === pb) return 0.3;
  if (campus.walk[pa] && campus.walk[pa][pb] !== undefined) return campus.walk[pa][pb];
  if (campus.walk[pb] && campus.walk[pb][pa] !== undefined) return campus.walk[pb][pa];
  return 4.5;
}

function verticalTime(floorFrom, floorTo) {
  const diff = Math.abs((floorFrom || 1) - (floorTo || 1));
  return Number(Math.min(0.42 * diff, 2.0 + 0.12 * diff).toFixed(1));
}

function getCrowdOverrides() {
  return wx.getStorageSync('youwang_local_crowd') || {};
}

function formatNowPlus(mins) {
  const d = new Date(Date.now() + mins * 60000);
  const hh = String(d.getHours()).padStart(2, '0');
  const mm = String(d.getMinutes()).padStart(2, '0');
  return `${hh}:${mm}`;
}

function localRecommend(req) {
  const campus = CAMPUS_DATA[req.campus_code] || CAMPUS_DATA.SHAHE;
  const excluded = new Set(req.exclude_task_ids || []);
  const speed = Math.max(0.7, Math.min(1.35, Number(req.walk_speed_factor || 1.0)));
  const tasks = getLocalTasks().filter(t => (t.status === 'ACTIVE' || t.status === 'SUSPENDED') && !excluded.has(t.task_id));
  const overrides = getCrowdOverrides();
  const startNode = campus.nodes.find(n => n.id === req.start_node_id) || campus.nodes[0];
  const endNode = campus.nodes.find(n => n.id === req.end_node_id) || campus.nodes[1];

  const directMin = Number((
    verticalTime(req.start_floor, 1) +
    planeWalk(campus, startNode.id, endNode.id) / speed +
    verticalTime(1, req.end_floor)
  ).toFixed(1));

  const abGroup = req.override_ab_group || 'TREATMENT';
  const contextSummary = `${startNode.short_name}(${req.start_floor}F) → ${endNode.short_name}(${req.end_floor}F) · 空档 ${req.gap_minutes} 分钟`;

  if (abGroup === 'CONTROL') {
    const cards = tasks.slice(0, 6).map((t, i) => ({
      card_id: `ctrl_${i}_${t.task_id}`,
      is_bundle: false,
      task_ids: [t.task_id],
      title: t.title,
      category: t.category,
      poi_id: null,
      poi_name: '普通待办清单（对照组）',
      cognitive_load: t.cognitive_load,
      score: 0.5,
      detour_badge: '对照组 · 未启用顺路与排队计算',
      time_summary: `预估耗时 ${t.est_duration_min} 分钟`,
      crowd_badge: '对照组 · 未接入时效地图',
      crowd_level: 'FREE',
      reason_tags: ['对照组展示'],
      breakdown: {
        direct_travel_min: directMin,
        total_travel_min: directMin,
        detour_min: 0,
        wait_min: 0,
        task_work_min: t.est_duration_min,
        buffer_min: 2,
        arrive_early_min: Math.max(0, Number((req.gap_minutes - directMin - t.est_duration_min).toFixed(1))),
        must_leave_in_min: Math.max(1, Number((req.gap_minutes - directMin - 2).toFixed(1))),
        must_leave_at: formatNowPlus(Math.max(1, req.gap_minutes - directMin - 2))
      }
    }));
    return { ab_group: 'CONTROL', campus_code: campus.campus_code, context_summary: contextSummary, cards, filtered_out_count: 0, compute_ms: 1.2, _offline: true };
  }

  const scored = [];
  let filteredOut = 0;

  tasks.forEach(t => {
    let poi = null;
    if (t.poi_category) {
      poi = campus.nodes.find(n => (n.categories || []).includes(t.poi_category)) || null;
    }
    const sameBuilding = !!(poi && poi.parent === startNode.parent);
    const totalTravel = poi
      ? Number((verticalTime(req.start_floor, 1) + (planeWalk(campus, startNode.id, poi.id) + planeWalk(campus, poi.id, endNode.id)) / speed + verticalTime(1, req.end_floor)).toFixed(1))
      : directMin;
    const detour = Number(Math.max(0, totalTravel - directMin).toFixed(1));
    const ov = poi ? overrides[poi.id] : null;
    const waitMin = poi ? (ov ? ov.wait_min : (poi.wait || 1.5)) : 0;
    const buffer = (!poi || sameBuilding) ? 1.5 : 2.5;
    const avail = req.gap_minutes - totalTravel - waitMin - buffer - 1.0;

    if (avail < (t.is_splittable ? Math.min(5, t.est_duration_min) : t.est_duration_min)) {
      filteredOut += 1;
      return;
    }
    const workMin = t.is_splittable ? Math.min(t.est_duration_min, Math.floor(avail)) : t.est_duration_min;
    const sDetour = Math.exp(-0.22 * (detour + waitMin));
    let sEnergy = 0.5;
    if (req.energy_mode === 'STUDY') sEnergy = t.category === 'STUDY' ? 1.0 : 0.45;
    if (req.energy_mode === 'ERRAND') sEnergy = (t.category === 'ERRAND' || t.category === 'LIFE') ? 1.0 : 0.5;
    if (req.energy_mode === 'RECOVERY') sEnergy = t.category === 'RECOVERY' ? 1.0 : (t.category === 'LIFE' ? 0.75 : 0.25);

    const score = Number((0.4 * sDetour + 0.35 * sEnergy + 0.25 * (sameBuilding ? 0.95 : 0.6)).toFixed(3));
    const legToEnd = poi ? Number((planeWalk(campus, poi.id, endNode.id) / speed + verticalTime(1, req.end_floor)).toFixed(1)) : directMin;
    const mustLeaveIn = Math.max(1, Number((req.gap_minutes - legToEnd - 2).toFixed(1)));
    const arriveEarly = Math.max(1, Number((req.gap_minutes - totalTravel - waitMin - workMin).toFixed(1)));
    const crowdLevel = waitMin <= 2.2 ? 'FREE' : (waitMin <= 5.5 ? 'MODERATE' : 'CROWDED');

    scored.push({
      card_id: `loc_${t.task_id}`,
      is_bundle: false,
      task_ids: [t.task_id],
      title: t.title,
      category: t.category,
      poi_id: poi ? poi.id : null,
      poi_name: poi ? poi.short_name : '当前座位/线上',
      pickup_code: t.pickup_code || null,
      cognitive_load: t.cognitive_load,
      score,
      detour_badge: !poi ? '原地可做 · 零绕路' : (sameBuilding ? '同楼顺路 · 不出教学楼' : `顺路 · 仅多走 ${detour} 分钟`),
      time_summary: `总耗时约 ${Math.round(totalTravel + waitMin + workMin)} 分钟（交通${totalTravel}m + 排队${waitMin}m + 办事${workMin}m）`,
      crowd_badge: !poi ? '座位/线上即可完成 · 无需排队' : (ov ? `🟢 刚刚有同学反馈：${ov.label}` : (crowdLevel === 'FREE' ? '🟢 该时段通常空闲 · 预计不排队' : '🟡 该时段小幅排队')),
      crowd_level: crowdLevel,
      reason_tags: [!poi ? '零移动' : (sameBuilding ? '同楼不出门' : '顺路可达'), `提前${Math.round(arriveEarly)}m到教室`],
      breakdown: {
        direct_travel_min: directMin,
        total_travel_min: totalTravel,
        detour_min: detour,
        wait_min: waitMin,
        task_work_min: workMin,
        buffer_min: buffer,
        arrive_early_min: arriveEarly,
        must_leave_in_min: mustLeaveIn,
        must_leave_at: formatNowPlus(mustLeaveIn)
      }
    });
  });

  scored.sort((a, b) => b.score - a.score);
  // 异质多样性挑选前 3 张
  const picked = [];
  const usedCat = {};
  scored.forEach(c => {
    if (picked.length < 3 && (!usedCat[c.category] || picked.length === 0)) {
      picked.push(c);
      usedCat[c.category] = true;
    }
  });
  scored.forEach(c => {
    if (picked.length < 3 && !picked.find(p => p.card_id === c.card_id)) {
      picked.push(c);
    }
  });

  return {
    ab_group: 'TREATMENT',
    campus_code: campus.campus_code,
    context_summary: contextSummary,
    cards: picked,
    filtered_out_count: filteredOut,
    compute_ms: 1.5,
    _offline: true
  };
}

module.exports = {
  CAMPUS_DATA,
  DEFAULT_TEMPLATES,
  getLocalTasks,
  saveLocalTasks,
  localRecommend,
  reportLocalCrowd(poiId, waitLevel) {
    const map = { FREE: { wait_min: 0.5, label: '无需排队' }, MODERATE: { wait_min: 3.5, label: '小排一会儿' }, CROWDED: { wait_min: 8.0, label: '排队较长' } };
    const ov = getCrowdOverrides();
    ov[poiId] = map[waitLevel] || map.FREE;
    wx.setStorageSync('youwang_local_crowd', ov);
  },
  getLocalTimeMap(campusCode) {
    const campus = CAMPUS_DATA[campusCode] || CAMPUS_DATA.SHAHE;
    const ov = getCrowdOverrides();
    return {
      campus_code: campus.campus_code,
      campus_name: campus.campus_name,
      pois: campus.nodes.filter(n => n.type === 'POI').map(p => {
        const cur = ov[p.id];
        const w = cur ? cur.wait_min : (p.wait || 1.5);
        const lvl = w <= 2.2 ? 'FREE' : (w <= 5.5 ? 'MODERATE' : 'CROWDED');
        return {
          poi_id: p.id,
          name: p.name,
          short_name: p.short_name,
          is_open: true,
          wait_min: w,
          crowd_level: lvl,
          badge_text: cur ? `刚刚有同学反馈：${cur.label}` : '历史潮汐基线估计'
        };
      }),
      _offline: true
    };
  }
};
