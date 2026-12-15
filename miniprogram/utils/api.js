/**
 * 统一请求封装：优先连接本地/云端 FastAPI 后端；后端未启动时自动无感降级到本地兜底引擎
 */
const { API_BASE, REQUEST_TIMEOUT_MS } = require('./config');
const local = require('./local_engine');

function getLocalDateStr() {
  const d = new Date();
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
}

function parseIcsOffline(icsText, campusCode) {
  const campus = local.CAMPUS_DATA[campusCode] || local.CAMPUS_DATA.SHAHE;
  const unfolded = icsText.replace(/\r?\n[ \t]/g, '');
  const blocks = unfolded.match(/BEGIN:VEVENT[\s\S]*?END:VEVENT/g) || [];
  const slots = [];
  const nowDateStr = getLocalDateStr().replace(/-/g, '');

  const matchNode = (loc) => {
    const t = (loc || '').toUpperCase();
    const mFl = t.match(/[A-Z\- ](\d)\d{2}\b|\b(\d)\d{2}\b/);
    const floor = mFl ? Number(mFl[1] || mFl[2]) : 1;
    if (t.includes('工程实验') || /\bS3\b/.test(t)) return { id: 'SHAHE_GONGCHENG', name: '工程实验楼(S3)', floor };
    if (t.includes('雁西')) return { id: 'SHAHE_DORM_YANXI', name: '雁西宿舍', floor };
    if (t.includes('智慧')) return { id: 'SHAHE_ZHIHUI', name: '智慧教学楼', floor };
    if (t.includes('N') && (t.includes('综合') || t.includes('教综') || /-N\d/.test(t))) return { id: 'SHAHE_JIAOZONG_N', name: '教综N楼', floor };
    return { id: campus.nodes[0].id, name: campus.nodes[0].short_name, floor };
  };

  blocks.forEach(b => {
    const clean = b.replace(/BEGIN:VALARM[\s\S]*?END:VALARM/g, '');
    const mSum = clean.match(/^SUMMARY(?:;[^:]*)?:(.*)$/m);
    const mStart = clean.match(/^DTSTART(?:;[^:]*)?:(\d{8})T(\d{4})\d{2}/m);
    const mEnd = clean.match(/^DTEND(?:;[^:]*)?:(\d{8})T(\d{4})\d{2}/m);
    const mLoc = clean.match(/^LOCATION(?:;[^:]*)?:(.*)$/m);
    const mUntil = clean.match(/UNTIL=(\d{8})/);
    if (!mSum || !mStart || !mEnd) return;
    if (mUntil && mUntil[1] < nowDateStr) return;

    const y = Number(mStart[1].slice(0, 4));
    const mo = Number(mStart[1].slice(4, 6)) - 1;
    const d = Number(mStart[1].slice(6, 8));
    const jsDay = new Date(y, mo, d).getDay();
    const weekday = jsDay === 0 ? 7 : jsDay;
    const locInfo = matchNode(mLoc ? mLoc[1] : '');

    slots.push({
      weekday,
      course_name: mSum[1].trim(),
      start_time: `${mStart[2].slice(0, 2)}:${mStart[2].slice(2)}`,
      end_time: `${mEnd[2].slice(0, 2)}:${mEnd[2].slice(2)}`,
      start_min: Number(mStart[2].slice(0, 2)) * 60 + Number(mStart[2].slice(2)),
      end_min: Number(mEnd[2].slice(0, 2)) * 60 + Number(mEnd[2].slice(2)),
      ...locInfo
    });
  });

  // 按星期合并重叠忙碌区间，并检测冲突课程簇
  const gaps = [];
  const conflicts = [];
  const dayNames = ['', '周一', '周二', '周三', '周四', '周五', '周六', '周日'];

  for (let wd = 1; wd <= 7; wd++) {
    const daySlots = slots.filter(s => s.weekday === wd).sort((a, b) => a.start_min - b.start_min || a.end_min - b.end_min);
    if (!daySlots.length) continue;

    // 1. 冲突簇检测
    let cluster = [];
    let clusterEnd = -1;
    daySlots.forEach((s, idx) => {
      s.slot_id = wd * 100 + idx;
      if (!cluster.length) {
        cluster = [s];
        clusterEnd = s.end_min;
      } else if (s.start_min < clusterEnd) {
        cluster.push(s);
        clusterEnd = Math.max(clusterEnd, s.end_min);
      } else {
        if (cluster.length > 1) {
          conflicts.push({
            conflict_id: `conf_${wd}_${cluster[0].start_min}`,
            weekday: wd,
            day_label: dayNames[wd],
            time_range: `${cluster[0].start_time}-${cluster[cluster.length - 1].end_time}`,
            courses: cluster.map(c => ({ slot_id: c.slot_id, course_name: c.course_name, start_time: c.start_time, end_time: c.end_time, building_name: c.name, floor: c.floor }))
          });
        }
        cluster = [s];
        clusterEnd = s.end_min;
      }
    });
    if (cluster.length > 1) {
      conflicts.push({
        conflict_id: `conf_${wd}_${cluster[0].start_min}`,
        weekday: wd,
        day_label: dayNames[wd],
        time_range: `${cluster[0].start_time}-${cluster[cluster.length - 1].end_time}`,
        courses: cluster.map(c => ({ slot_id: c.slot_id, course_name: c.course_name, start_time: c.start_time, end_time: c.end_time, building_name: c.name, floor: c.floor }))
      });
    }

    // 2. 忙碌区间合并，防止嵌套重叠算出虚假空档
    const merged = [{ ...daySlots[0] }];
    for (let i = 1; i < daySlots.length; i++) {
      const cur = daySlots[i];
      const prev = merged[merged.length - 1];
      if (cur.start_min <= prev.end_min) {
        if (cur.end_min > prev.end_min) {
          prev.end_min = cur.end_min;
          prev.end_time = cur.end_time;
          prev.id = cur.id;
          prev.name = cur.name;
          prev.floor = cur.floor;
          prev.course_name = cur.course_name;
        }
      } else {
        merged.push({ ...cur });
      }
    }

    for (let i = 0; i < merged.length - 1; i++) {
      const cur = merged[i];
      const nxt = merged[i + 1];
      const diff = nxt.start_min - cur.end_min;
      if (diff >= 10 && diff <= 75) {
        gaps.push({
          gap_id: `ics_${wd}_${i}`,
          label: `${dayNames[wd]} ${cur.course_name} → ${nxt.course_name}`,
          start_time: cur.end_time,
          end_time: nxt.start_time,
          gap_minutes: diff,
          start_node_id: cur.id,
          start_node_name: cur.name,
          start_floor: cur.floor,
          end_node_id: nxt.id,
          end_node_name: nxt.name,
          end_floor: nxt.floor,
          suggested_energy_mode: 'ERRAND'
        });
      }
    }
  }
  return { slots, gaps, conflicts };
}

let _offlineUntil = 0;

function request(method, path, data) {
  if (Date.now() < _offlineUntil) {
    return Promise.reject(new Error('OFFLINE_CIRCUIT_OPEN'));
  }
  return new Promise((resolve, reject) => {
    wx.request({
      url: `${API_BASE}${path}`,
      method,
      data,
      timeout: REQUEST_TIMEOUT_MS,
      header: { 'Content-Type': 'application/json' },
      success(res) {
        if (res.statusCode >= 200 && res.statusCode < 300) {
          _offlineUntil = 0;
          resolve(res.data);
        } else {
          reject(new Error(`HTTP ${res.statusCode}`));
        }
      },
      fail(err) {
        // 后端未启动或断网时，静默熔断 60 秒直接走本地离线引擎，避免控制台持续刷红字
        _offlineUntil = Date.now() + 60000;
        reject(err);
      }
    });
  });
}

module.exports = {
  async wxLogin(code, campusCode) {
    try {
      return await request('POST', '/api/v1/auth/wx-login', { code, campus_code: campusCode, nickname: '北邮同学' });
    } catch (e) {
      return {
        user_id: 'u_offline_demo',
        nickname: '北邮同学（离线预览）',
        campus_code: campusCode || 'SHAHE',
        default_dorm_node: campusCode === 'BENBU' ? 'BENBU_DORM' : 'SHAHE_DORM_YANBEI',
        ab_group: wx.getStorageSync('youwang_ab') || 'TREATMENT',
        calendar_token: 'demo_token',
        ics_subscribe_url: `${API_BASE}/api/v1/calendar/demo_token.ics`,
        _offline: true
      };
    }
  },

  async updateUser(userId, payload) {
    if (payload.campus_code) wx.setStorageSync('youwang_campus', payload.campus_code);
    if (payload.ab_group) wx.setStorageSync('youwang_ab', payload.ab_group);
    if (payload.walk_speed_factor) wx.setStorageSync('youwang_speed', payload.walk_speed_factor);
    try {
      return await request('PATCH', `/api/v1/users/${userId}`, payload);
    } catch (e) {
      return { ...payload, _offline: true };
    }
  },

  async getUserStats(userId) {
    try {
      const data = await request('GET', `/api/v1/users/${userId}/stats`);
      wx.setStorageSync('youwang_cached_stats', data);
      return data;
    } catch (e) {
      const cached = wx.getStorageSync('youwang_cached_stats');
      if (cached) return { ...cached, _offline: true };
      const done = local.getLocalTasks().filter(t => t.status === 'DONE');
      return {
        completed_count: done.length,
        reclaimed_minutes: done.reduce((s, t) => s + (t.est_duration_min || 6), 0),
        saved_detour_meters: done.length * 185,
        _offline: true
      };
    }
  },

  async importScheduleText(userId, campusCode, rawText) {
    try {
      const data = await request('POST', '/api/v1/schedule/import-text', {
        user_id: userId,
        campus_code: campusCode,
        raw_text: rawText
      });
      if (data.daily_gaps) wx.setStorageSync(`youwang_cached_gaps_${campusCode}`, data.daily_gaps);
      return data;
    } catch (e) {
      // 离线模式本地直接解析 WakeUp .ics 日历文件并生成碎片空档！
      if (rawText.includes('BEGIN:VEVENT')) {
        const parsed = parseIcsOffline(rawText, campusCode);
        if (parsed.slots.length > 0) {
          wx.setStorageSync(`youwang_cached_gaps_${campusCode}`, parsed.gaps);
          wx.setStorageSync(`youwang_cached_conflicts_${campusCode}`, parsed.conflicts);
          return { imported_count: parsed.slots.length, daily_gaps: parsed.gaps, conflicts: parsed.conflicts, _offline: true };
        }
      }
      return { error: '未识别到有效课表，请上传 WakeUp 导出的 .ics 文件或启动本地后端', _offline: true };
    }
  },

  async resolveScheduleConflict(userId, campusCode, keepSlotId, dropSlotIds, conflictId) {
    try {
      return await request('POST', '/api/v1/schedule/resolve-conflict', {
        user_id: userId,
        keep_slot_id: keepSlotId,
        drop_slot_ids: dropSlotIds
      });
    } catch (e) {
      const list = (wx.getStorageSync(`youwang_cached_conflicts_${campusCode}`) || []).filter(c => c.conflict_id !== conflictId);
      wx.setStorageSync(`youwang_cached_conflicts_${campusCode}`, list);
      return { status: 'resolved', _offline: true };
    }
  },

  async dismissTask(userId, taskId, category) {
    try {
      return await request('POST', '/api/v1/tasks/dismiss', { user_id: userId, task_id: taskId, category });
    } catch (e) {
      return { status: 'dismissed', _offline: true };
    }
  },

  async flushPendingCrowdReports() {
    const queue = wx.getStorageSync('youwang_pending_crowd') || [];
    if (!queue.length) return;
    const remain = [];
    for (const item of queue) {
      try {
        await request('POST', '/api/v1/timemap/report', item);
      } catch (e) {
        remain.push(item);
      }
    }
    wx.setStorageSync('youwang_pending_crowd', remain);
  },

  async getCampusNodes(campusCode) {
    try {
      return await request('GET', `/api/v1/campuses/${campusCode}/nodes`);
    } catch (e) {
      const c = local.CAMPUS_DATA[campusCode] || local.CAMPUS_DATA.SHAHE;
      return { campus_code: c.campus_code, campus_name: c.campus_name, nodes: c.nodes, _offline: true };
    }
  },

  async getScheduleGaps(userId, campusCode) {
    try {
      return await request('GET', `/api/v1/schedule/gaps?user_id=${userId}`);
    } catch (e) {
      const cached = wx.getStorageSync(`youwang_cached_gaps_${campusCode}`);
      const cachedConflicts = wx.getStorageSync(`youwang_cached_conflicts_${campusCode}`) || [];
      const c = local.CAMPUS_DATA[campusCode] || local.CAMPUS_DATA.SHAHE;
      return { campus_code: c.campus_code, gaps: (cached && cached.length) ? cached : c.demoGaps, conflicts: cachedConflicts, slots: [], _offline: true };
    }
  },

  async importDemoSchedule(userId, campusCode) {
    try {
      return await request('POST', '/api/v1/schedule/import', { user_id: userId, campus_code: campusCode, use_demo_preset: true });
    } catch (e) {
      const c = local.CAMPUS_DATA[campusCode] || local.CAMPUS_DATA.SHAHE;
      return { imported_count: 5, daily_gaps: c.demoGaps, _offline: true };
    }
  },

  async recommendCards(payload) {
    try {
      return await request('POST', '/api/v1/recommend/cards', payload);
    } catch (e) {
      return local.localRecommend(payload);
    }
  },

  async getTemplates(category) {
    const q = category ? `?category=${category}` : '';
    try {
      const res = await request('GET', `/api/v1/tasks/templates${q}`);
      if (!category && res.templates && res.templates.length) {
        wx.setStorageSync('youwang_cached_templates', res.templates);
      }
      return res;
    } catch (e) {
      const cached = wx.getStorageSync('youwang_cached_templates') || local.DEFAULT_TEMPLATES;
      const list = category ? cached.filter(t => t.category === category) : cached;
      return { count: list.length, templates: list, _offline: true };
    }
  },

  async getMyTasks(userId) {
    try {
      // 联网时先静默补传离线期间用户自建的待办，防止被云端列表覆盖丢失
      const pending = wx.getStorageSync('youwang_pending_tasks') || [];
      if (pending.length) {
        const remain = [];
        for (const item of pending) {
          try {
            await request('POST', '/api/v1/tasks/custom', {
              user_id: userId,
              raw_text: item.raw_text,
              campus_code: item.campus_code
            });
          } catch (err) {
            remain.push(item);
          }
        }
        wx.setStorageSync('youwang_pending_tasks', remain);
      }
      const res = await request('GET', `/api/v1/tasks/my?user_id=${userId}`);
      if (res.tasks) local.saveLocalTasks(res.tasks);
      return res;
    } catch (e) {
      return { tasks: local.getLocalTasks(), _offline: true };
    }
  },

  async activateTemplate(userId, templateId) {
    try {
      return await request('POST', '/api/v1/tasks/activate', { user_id: userId, template_id: templateId });
    } catch (e) {
      const tasks = local.getLocalTasks();
      const tpl = local.DEFAULT_TEMPLATES.find(t => t.template_id === templateId);
      if (tpl && !tasks.find(t => t.template_id === templateId && t.status === 'ACTIVE')) {
        tasks.unshift({
          task_id: `lt_${Date.now()}`,
          template_id: tpl.template_id,
          title: tpl.title,
          category: tpl.category,
          poi_category: tpl.poi_category,
          est_duration_min: tpl.default_duration_min,
          remaining_min: tpl.default_duration_min,
          is_splittable: tpl.is_splittable,
          cognitive_load: tpl.cognitive_load,
          is_recurring: tpl.is_recurring,
          status: 'ACTIVE'
        });
        local.saveLocalTasks(tasks);
      }
      return { status: 'activated', _offline: true };
    }
  },

  async createCustomTask(userId, rawText, campusCode, options) {
    const opts = options || {};
    const reqBody = {
      user_id: userId,
      raw_text: rawText,
      campus_code: campusCode,
      target_poi_id: opts.target_poi_id || null,
      category: opts.category || null,
      est_duration_min: opts.est_duration_min || null
    };
    try {
      return await request('POST', '/api/v1/tasks/custom', reqBody);
    } catch (e) {
      const tasks = local.getLocalTasks();
      const mCode = rawText.match(/(?:取件码|提货码|提取码|凭)[：:\s]*([A-Za-z0-9]{1,4}(?:-[A-Za-z0-9]{1,5}){1,3})|\b(\d{1,2}-\d{1,2}-\d{3,5})\b/i);
      const pickupCode = mCode ? (mCode[1] || mCode[2]).toUpperCase() : null;
      const isPrint = rawText.includes('打印');
      const isExpress = !!pickupCode || rawText.includes('快递') || rawText.includes('驿站');
      const isStudy = rawText.includes('单词') || rawText.includes('复习') || rawText.includes('听力');
      const estDur = opts.est_duration_min || (isStudy ? 10 : 5);
      const newTask = {
        task_id: `lt_${Date.now()}`,
        title: pickupCode ? `驿站取快递 (${pickupCode})` : rawText.slice(0, 24),
        category: opts.category || (isStudy ? 'STUDY' : 'ERRAND'),
        poi_category: opts.target_poi_id ? null : (isPrint ? 'PRINT_SHOP' : (isExpress ? 'EXPRESS' : null)),
        target_poi_id: opts.target_poi_id || null,
        target_poi_name: opts.target_poi_name || null,
        pickup_code: pickupCode,
        est_duration_min: estDur,
        remaining_min: estDur,
        is_splittable: isStudy,
        cognitive_load: isStudy ? 'MEDIUM' : 'LOW',
        is_recurring: false,
        status: 'ACTIVE'
      };
      tasks.unshift(newTask);
      local.saveLocalTasks(tasks);
      const pending = wx.getStorageSync('youwang_pending_tasks') || [];
      pending.push({ raw_text: rawText, campus_code: campusCode, ...opts });
      wx.setStorageSync('youwang_pending_tasks', pending.slice(-30));
      return { task_id: newTask.task_id, parsed: newTask, _offline: true };
    }
  },

  async deleteTask(userId, taskId) {
    try {
      return await request('DELETE', `/api/v1/tasks/${taskId}?user_id=${userId}`);
    } catch (e) {
      const tasks = local.getLocalTasks().filter(t => t.task_id !== taskId);
      local.saveLocalTasks(tasks);
      return { deleted: true, _offline: true };
    }
  },

  async finishExecution(payload) {
    try {
      return await request('POST', '/api/v1/execution/finish', payload);
    } catch (e) {
      if (payload.poi_id && payload.wait_level) {
        local.reportLocalCrowd(payload.poi_id, payload.wait_level);
      }
      if (payload.outcome === 'COMPLETED') {
        const todayStr = getLocalDateStr();
        const tasks = local.getLocalTasks().map(t => {
          if (payload.task_ids.includes(t.task_id)) {
            if (t.is_recurring) {
              return { ...t, cooldown_date: todayStr };
            }
            return { ...t, status: 'DONE' };
          }
          return t;
        });
        local.saveLocalTasks(tasks);
      }
      return { status: 'ok', _offline: true };
    }
  },

  async getTimeMap(campusCode) {
    try {
      return await request('GET', `/api/v1/timemap/status?campus_code=${campusCode}`);
    } catch (e) {
      return local.getLocalTimeMap(campusCode);
    }
  },

  async reportCrowd(campusCode, poiId, waitLevel) {
    const payload = { campus_code: campusCode, poi_id: poiId, wait_level: waitLevel };
    try {
      return await request('POST', '/api/v1/timemap/report', payload);
    } catch (e) {
      local.reportLocalCrowd(poiId, waitLevel);
      const q = wx.getStorageSync('youwang_pending_crowd') || [];
      q.push(payload);
      wx.setStorageSync('youwang_pending_crowd', q.slice(-20));
      return { status: 'recorded_offline_queued', _offline: true };
    }
  },

  async trackEvent(userId, abGroup, sessionId, eventType, payload) {
    try {
      await request('POST', '/api/v1/telemetry/batch', {
        user_id: userId,
        ab_group: abGroup,
        events: [{ session_id: sessionId, event_type: eventType, payload: payload || {} }]
      });
    } catch (e) {
      // 离线模式静默忽略埋点上报
    }
  }
};
