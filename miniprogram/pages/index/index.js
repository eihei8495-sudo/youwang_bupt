const api = require('../../utils/api');
const theme = require('../../utils/theme');

Page({
  data: {
    themeClass: 'theme-bupt',
    seasonKey: 'winter',
    seasonInfo: null,
    seasonDecoEnabled: true,
    campusCode: 'SHAHE',
    abGroup: 'TREATMENT',
    isOffline: false,
    loading: true,
    showContextEditor: false,

    buildings: [],
    buildingNames: [],
    floors: ['1楼', '2楼', '3楼', '4楼', '5楼', '6楼', '7楼', '8楼'],
    dailyGaps: [],

    startIdx: 0,
    endIdx: 2,
    startNodeId: 'SHAHE_JIAOZONG_S',
    startNodeName: '教综S楼',
    startFloor: 4,
    endNodeId: 'SHAHE_ZHIHUI',
    endNodeName: '智慧教学楼',
    endFloor: 3,
    gapMinutes: 25,
    energyMode: 'ERRAND',
    walkSpeedFactor: 1.0,
    liveHeadline: '当前碎片空档上下文',
    weeklyStats: null,
    excludedTaskIds: [],

    cards: [],
    filteredOutCount: 0,
    computeMs: 0,
    sessionId: '',
    pageOpenTs: 0
  },

  async onLoad() {
    this.setData({
      sessionId: `sess_${Date.now()}`,
      pageOpenTs: Date.now()
    });
    await this.bootstrapPage();
  },

  async onShow() {
    theme.syncPageTheme(this);
    const app = getApp();
    if (app.globalData.user) {
      const campusChanged = app.globalData.campusCode !== this.data.campusCode;
      const abChanged = app.globalData.abGroup !== this.data.abGroup;
      if (campusChanged) {
        await this.bootstrapPage();
      } else if (abChanged) {
        this.setData({ abGroup: app.globalData.abGroup });
        await this.fetchRecommendations();
      } else if (this.data.buildings.length > 0) {
        // 每次回到首页自动刷新卡片（反映最新完成或新增的任务）
        await this.fetchRecommendations();
      }
    }
  },

  async bootstrapPage() {
    const app = getApp();
    const user = await app.ensureLogin();
    const campusCode = app.globalData.campusCode || user.campus_code || 'SHAHE';
    const abGroup = app.globalData.abGroup || user.ab_group || 'TREATMENT';

    const [nodesRes, gapsRes, statsRes] = await Promise.all([
      api.getCampusNodes(campusCode),
      api.getScheduleGaps(user.user_id, campusCode),
      api.getUserStats(user.user_id)
    ]);

    const buildings = (nodesRes.nodes || []).filter(n => n.type === 'BUILDING' || (n.categories || []).includes('CANTEEN'));
    const buildingNames = buildings.map(b => b.short_name);
    const gaps = gapsRes.gaps || [];
    const liveStatus = gapsRes.live_status || null;
    const walkSpeedFactor = app.globalData.walkSpeedFactor || user.walk_speed_factor || 1.0;

    let startNodeId = buildings[0] ? buildings[0].id : 'SHAHE_JIAOZONG_S';
    let startNodeName = buildings[0] ? buildings[0].short_name : '教综S楼';
    let startFloor = 4;
    let endNodeId = buildings[2] ? buildings[2].id : (buildings[1] ? buildings[1].id : startNodeId);
    let endNodeName = buildings[2] ? buildings[2].short_name : (buildings[1] ? buildings[1].short_name : startNodeName);
    let endFloor = 3;
    let gapMinutes = 25;
    let energyMode = 'ERRAND';
    let liveHeadline = liveStatus ? liveStatus.headline : '当前碎片空档上下文';

    const preferredGap = (liveStatus && liveStatus.active_gap) ? liveStatus.active_gap : (gaps[0] || null);
    if (preferredGap) {
      startNodeId = preferredGap.start_node_id;
      startNodeName = preferredGap.start_node_name;
      startFloor = preferredGap.start_floor || 3;
      endNodeId = preferredGap.end_node_id;
      endNodeName = preferredGap.end_node_name;
      endFloor = preferredGap.end_floor || 2;
      gapMinutes = preferredGap.gap_minutes || 25;
      energyMode = preferredGap.suggested_energy_mode || 'ERRAND';
    }

    const startIdx = Math.max(0, buildings.findIndex(b => b.id === startNodeId));
    const endIdx = Math.max(0, buildings.findIndex(b => b.id === endNodeId));

    this.setData({
      campusCode,
      abGroup,
      walkSpeedFactor,
      liveHeadline,
      weeklyStats: statsRes,
      excludedTaskIds: [],
      isOffline: !!nodesRes._offline,
      buildings,
      buildingNames,
      dailyGaps: gaps,
      startIdx,
      endIdx,
      startNodeId,
      startNodeName,
      startFloor,
      endNodeId,
      endNodeName,
      endFloor,
      gapMinutes,
      energyMode
    });

    await this.fetchRecommendations();
    api.trackEvent(user.user_id, abGroup, this.data.sessionId, 'GAP_OPEN', {
      campus: campusCode,
      gap_minutes: gapMinutes
    });
  },

  async fetchRecommendations() {
    const app = getApp();
    const user = await app.ensureLogin();
    this.setData({ loading: true });

    const speed = app.globalData.walkSpeedFactor || this.data.walkSpeedFactor || 1.0;
    const res = await api.recommendCards({
      user_id: user.user_id,
      campus_code: this.data.campusCode,
      start_node_id: this.data.startNodeId,
      start_floor: this.data.startFloor,
      end_node_id: this.data.endNodeId,
      end_floor: this.data.endFloor,
      gap_minutes: this.data.gapMinutes,
      energy_mode: this.data.energyMode,
      walk_speed_factor: speed,
      exclude_task_ids: this.data.excludedTaskIds,
      override_ab_group: this.data.abGroup
    });

    const statsRes = await api.getUserStats(user.user_id);

    const formatted = (res.cards || []).map(c => ({
      ...c,
      scorePercent: Math.min(99, Math.round((c.score || 0.5) * 100))
    }));

    this.setData({
      loading: false,
      walkSpeedFactor: speed,
      weeklyStats: statsRes,
      cards: formatted,
      filteredOutCount: res.filtered_out_count || 0,
      computeMs: res.compute_ms || 0,
      isOffline: !!res._offline
    });
  },

  onTeacherOvertime() {
    const nextMin = Math.max(8, this.data.gapMinutes - 5);
    this.setData({ gapMinutes: nextMin, excludedTaskIds: [] });
    wx.showToast({ title: `已扣减 5 分钟，当前剩 ${nextMin} 分钟`, icon: 'none' });
    this.fetchRecommendations();
  },

  onAddFiveMin() {
    const nextMin = Math.min(90, this.data.gapMinutes + 5);
    this.setData({ gapMinutes: nextMin, excludedTaskIds: [] });
    this.fetchRecommendations();
  },

  async onDismissCard(e) {
    const idx = e.currentTarget.dataset.idx;
    const card = this.data.cards[idx];
    if (!card) return;
    const app = getApp();
    const user = await app.ensureLogin();
    const nextExcl = [...this.data.excludedTaskIds, ...card.task_ids];
    this.setData({ excludedTaskIds: nextExcl });
    await api.dismissTask(user.user_id, card.task_ids[0], card.category);
    wx.showToast({ title: '已为你换一个选项', icon: 'none' });
    await this.fetchRecommendations();
  },

  onSniffClipboard() {
    const that = this;
    wx.getClipboardData({
      success(res) {
        const text = (res.data || '').trim();
        if (!text) {
          wx.showToast({ title: '剪贴板为空，可先复制取件码短信', icon: 'none' });
          return;
        }
        wx.showModal({
          title: '识别到剪贴板内容',
          content: `是否一键解析并加入顺路待办？\n\n"${text.slice(0, 60)}"`,
          confirmText: '一键加入',
          async success(mRes) {
            if (mRes.confirm) {
              const app = getApp();
              const user = await app.ensureLogin();
              const created = await api.createCustomTask(user.user_id, text, that.data.campusCode);
              const codeTip = created.parsed && created.parsed.pickup_code
                ? `已提取取件码 ${created.parsed.pickup_code}`
                : '已智能拆解并加入待办';
              wx.showToast({ title: codeTip, icon: 'success' });
              that.setData({ excludedTaskIds: [] });
              await that.fetchRecommendations();
            }
          }
        });
      },
      fail() {
        wx.showToast({ title: '请允许访问剪贴板以识别取件码', icon: 'none' });
      }
    });
  },

  toggleContextEditor() {
    const next = !this.data.showContextEditor;
    this.setData({ showContextEditor: next });
    if (!next) {
      this.fetchRecommendations();
    }
  },

  applyGapPreset(e) {
    const idx = e.currentTarget.dataset.idx;
    const g = this.data.dailyGaps[idx];
    if (!g) return;
    const startIdx = Math.max(0, this.data.buildings.findIndex(b => b.id === g.start_node_id));
    const endIdx = Math.max(0, this.data.buildings.findIndex(b => b.id === g.end_node_id));
    this.setData({
      startIdx,
      endIdx,
      startNodeId: g.start_node_id,
      startNodeName: g.start_node_name,
      startFloor: g.start_floor || 2,
      endNodeId: g.end_node_id,
      endNodeName: g.end_node_name,
      endFloor: g.end_floor || 2,
      gapMinutes: g.gap_minutes,
      energyMode: g.suggested_energy_mode || 'ERRAND',
      showContextEditor: false
    });
    this.fetchRecommendations();
  },

  onStartNodeChange(e) {
    const idx = Number(e.detail.value);
    const b = this.data.buildings[idx];
    if (!b) return;
    this.setData({ startIdx: idx, startNodeId: b.id, startNodeName: b.short_name });
  },

  onStartFloorChange(e) {
    this.setData({ startFloor: Number(e.detail.value) + 1 });
  },

  onEndNodeChange(e) {
    const idx = Number(e.detail.value);
    const b = this.data.buildings[idx];
    if (!b) return;
    this.setData({ endIdx: idx, endNodeId: b.id, endNodeName: b.short_name });
  },

  onGapMinTap(e) {
    this.setData({ gapMinutes: Number(e.currentTarget.dataset.min) });
  },

  onEnergyChange(e) {
    const mode = e.currentTarget.dataset.mode;
    if (mode === this.data.energyMode) return;
    this.setData({ energyMode: mode });
    this.fetchRecommendations();
  },

  toggleABDemo() {
    const app = getApp();
    const next = this.data.abGroup === 'TREATMENT' ? 'CONTROL' : 'TREATMENT';
    app.globalData.abGroup = next;
    this.setData({ abGroup: next });
    wx.showToast({
      title: next === 'TREATMENT' ? '已切至实验组(智能三元)' : '已切至对照组(普通清单)',
      icon: 'none'
    });
    this.fetchRecommendations();
  },

  onStartTask(e) {
    const idx = e.currentTarget.dataset.idx;
    const card = this.data.cards[idx];
    if (!card) return;
    const app = getApp();
    const decisionMs = Date.now() - this.data.pageOpenTs;

    app.globalData.activeExecution = {
      card,
      campusCode: this.data.campusCode,
      endNodeName: this.data.endNodeName,
      endFloor: this.data.endFloor,
      gapMinutes: this.data.gapMinutes
    };

    if (app.globalData.user) {
      api.trackEvent(app.globalData.user.user_id, this.data.abGroup, this.data.sessionId, 'TASK_ACCEPT', {
        card_id: card.card_id,
        decision_ms: decisionMs,
        detour_min: card.breakdown.detour_min
      });
    }

    wx.navigateTo({ url: '/pages/countdown/countdown' });
  },

  onCloseSeasonDeco() {
    theme.setSeasonDecoEnabled(false);
    this.setData({ seasonDecoEnabled: false });
    wx.showToast({ title: '已关闭季节装饰，可在设置页重新开启', icon: 'none' });
  },

  onRestClick() {
    const app = getApp();
    if (app.globalData.user) {
      api.trackEvent(app.globalData.user.user_id, this.data.abGroup, this.data.sessionId, 'REST_CLICK', {
        gap_minutes: this.data.gapMinutes
      });
    }
    wx.showModal({
      title: '允许自己安心休息 🌿',
      content: '高密度课表下，不强迫自己做硬任务同样是对精力的最好投资。喝口温水，准备迎接下一节课吧！',
      showCancel: false,
      confirmText: '好的'
    });
  }
});
