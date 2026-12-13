/**
 * 统一请求封装：优先连接本地/云端 FastAPI 后端；后端未启动时自动无感降级到本地兜底引擎
 */
const { API_BASE, REQUEST_TIMEOUT_MS } = require('./config');
const local = require('./local_engine');

function request(method, path, data) {
  return new Promise((resolve, reject) => {
    wx.request({
      url: `${API_BASE}${path}`,
      method,
      data,
      timeout: REQUEST_TIMEOUT_MS,
      header: { 'Content-Type': 'application/json' },
      success(res) {
        if (res.statusCode >= 200 && res.statusCode < 300) {
          resolve(res.data);
        } else {
          reject(new Error(`HTTP ${res.statusCode}`));
        }
      },
      fail(err) {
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
      return { error: '离线模式暂仅支持在线解析文本课表，请先启动本地 FastAPI 后端', _offline: true };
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
      const c = local.CAMPUS_DATA[campusCode] || local.CAMPUS_DATA.SHAHE;
      return { campus_code: c.campus_code, gaps: c.demoGaps, slots: [], _offline: true };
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

  async createCustomTask(userId, rawText, campusCode) {
    try {
      return await request('POST', '/api/v1/tasks/custom', { user_id: userId, raw_text: rawText, campus_code: campusCode });
    } catch (e) {
      const tasks = local.getLocalTasks();
      const mCode = rawText.match(/(?:取件码|提货码|提取码|凭)[：:\s]*([A-Za-z0-9]{1,4}(?:-[A-Za-z0-9]{1,5}){1,3})|\b(\d{1,2}-\d{1,2}-\d{3,5})\b/i);
      const pickupCode = mCode ? (mCode[1] || mCode[2]).toUpperCase() : null;
      const isPrint = rawText.includes('打印');
      const isExpress = !!pickupCode || rawText.includes('快递') || rawText.includes('驿站');
      const isStudy = rawText.includes('单词') || rawText.includes('复习') || rawText.includes('听力');
      const newTask = {
        task_id: `lt_${Date.now()}`,
        title: pickupCode ? `驿站取快递 (${pickupCode})` : rawText.slice(0, 24),
        category: isStudy ? 'STUDY' : 'ERRAND',
        poi_category: isPrint ? 'PRINT_SHOP' : (isExpress ? 'EXPRESS' : null),
        pickup_code: pickupCode,
        est_duration_min: isStudy ? 10 : 5,
        remaining_min: isStudy ? 10 : 5,
        is_splittable: isStudy,
        cognitive_load: isStudy ? 'MEDIUM' : 'LOW',
        is_recurring: false,
        status: 'ACTIVE'
      };
      tasks.unshift(newTask);
      local.saveLocalTasks(tasks);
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
        const tasks = local.getLocalTasks().map(t => {
          if (payload.task_ids.includes(t.task_id) && !t.is_recurring) {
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
