const api = require('../../utils/api');
const theme = require('../../utils/theme');

const HOME_OPTIONS_BY_CAMPUS = {
  SHAHE: [
    { id: 'SHAHE_DORM_YANBEI', label: '🏠 雁北宿舍' },
    { id: 'SHAHE_DORM_YANNAN', label: '🏠 雁南宿舍' },
    { id: 'SHAHE_DORM_YANXI', label: '🏠 雁西宿舍' },
    { id: 'SHAHE_LIBRARY', label: '📚 沙河图书馆' }
  ],
  BENBU: [
    { id: 'BENBU_DORM', label: '🏠 学生公寓' },
    { id: 'BENBU_LIBRARY', label: '📚 本部图书馆' }
  ]
};

Page({
  data: {
    themeId: 'bupt',
    themeClass: 'theme-bupt',
    themeList: theme.THEMES,
    seasonKey: 'winter',
    seasonInfo: null,
    seasonDecoEnabled: true,
    campusCode: 'SHAHE',
    homeOptions: HOME_OPTIONS_BY_CAMPUS.SHAHE,
    defaultHomeNode: 'SHAHE_DORM_YANBEI',
    abGroup: 'TREATMENT',
    showDevPanel: false,
    versionTapCount: 0,
    walkSpeedFactor: 1,
    scheduleRawText: '',
    icsUrl: '',
    gaps: [],
    conflicts: []
  },

  async onShow() {
    theme.syncPageTheme(this);
    await this.loadSettings();
  },

  onSelectTheme(e) {
    const id = e.currentTarget.dataset.id;
    const cfg = theme.setThemeId(id);
    theme.syncPageTheme(this);
    wx.showToast({ title: `已切换至「${cfg.name}」`, icon: 'none' });
  },

  onToggleSeasonDeco(e) {
    const enabled = !!e.detail.value;
    theme.setSeasonDecoEnabled(enabled);
    this.setData({ seasonDecoEnabled: enabled });
    wx.showToast({ title: enabled ? '已开启当前季节装饰' : '已关闭季节装饰', icon: 'none' });
  },

  async loadSettings() {
    const app = getApp();
    const user = await app.ensureLogin();
    const campusCode = app.globalData.campusCode || user.campus_code || 'SHAHE';
    const homeOpts = HOME_OPTIONS_BY_CAMPUS[campusCode] || HOME_OPTIONS_BY_CAMPUS.SHAHE;
    const savedHome = wx.getStorageSync(`youwang_default_home_${campusCode}`) || user.default_dorm_node || homeOpts[0].id;
    const gapsRes = await api.getScheduleGaps(user.user_id, campusCode);
    this.setData({
      campusCode,
      homeOptions: homeOpts,
      defaultHomeNode: savedHome,
      abGroup: app.globalData.abGroup || user.ab_group || 'TREATMENT',
      walkSpeedFactor: Number(app.globalData.walkSpeedFactor || user.walk_speed_factor || 1),
      icsUrl: user.ics_subscribe_url || 'http://127.0.0.1:8000/api/v1/calendar/demo.ics',
      gaps: gapsRes.gaps || [],
      conflicts: gapsRes.conflicts || []
    });
  },

  async onSwitchHomeNode(e) {
    const nodeId = e.currentTarget.dataset.id;
    const app = getApp();
    const user = await app.ensureLogin();
    wx.setStorageSync(`youwang_default_home_${this.data.campusCode}`, nodeId);
    // 切换常驻位置时清除旧的临时手动选点，让首页立即生效
    wx.removeStorageSync(`youwang_last_manual_${this.data.campusCode}`);
    user.default_dorm_node = nodeId;
    await api.updateUser(user.user_id, { default_dorm_node: nodeId });
    this.setData({ defaultHomeNode: nodeId });
    wx.showToast({ title: '默认常驻位置已更新', icon: 'success' });
  },

  async onResolveConflict(e) {
    const confId = e.currentTarget.dataset.confid;
    const keepId = Number(e.currentTarget.dataset.keepid);
    const conf = (this.data.conflicts || []).find(c => c.conflict_id === confId);
    if (!conf) return;
    const dropIds = conf.courses.map(c => Number(c.slot_id)).filter(id => id !== keepId);
    const app = getApp();
    const user = await app.ensureLogin();
    await api.resolveScheduleConflict(user.user_id, this.data.campusCode, keepId, dropIds, confId);
    wx.showToast({ title: '已保留该课程并重新计算空档', icon: 'success' });
    await this.loadSettings();
  },

  async onSwitchSpeed(e) {
    const speed = Number(e.currentTarget.dataset.speed);
    const app = getApp();
    const user = await app.ensureLogin();
    await api.updateUser(user.user_id, { walk_speed_factor: speed });
    app.globalData.walkSpeedFactor = speed;
    this.setData({ walkSpeedFactor: speed });
    wx.showToast({ title: `步速已设为 ${speed}x`, icon: 'success' });
  },

  onScheduleTextInput(e) {
    this.setData({ scheduleRawText: e.detail.value });
  },

  onFillSampleSchedule() {
    const sample = this.data.campusCode === 'BENBU'
      ? '周一 08:00-09:45 数据结构 教三-712\n周一 10:10-11:50 大学物理 教四-302\n周一 13:30-15:10 概率论 教三-405\n周一 15:35-17:15 英语读写 教二-201'
      : '周一 08:00-09:45 高等数学 教综S-402\n周一 10:10-11:50 程序设计 智慧楼305\n周一 13:30-15:10 线性代数 教综N-301\n周一 15:35-17:15 大学英语 教综S-208';
    this.setData({ scheduleRawText: sample });
  },

  onChooseIcsFile() {
    const that = this;
    wx.chooseMessageFile({
      count: 1,
      type: 'file',
      extension: ['ics'],
      success(res) {
        const file = res.tempFiles && res.tempFiles[0];
        if (!file) return;
        const fs = wx.getFileSystemManager();
        fs.readFile({
          filePath: file.path,
          encoding: 'utf8',
          async success(readRes) {
            const app = getApp();
            const user = await app.ensureLogin();
            const imp = await api.importScheduleText(user.user_id, that.data.campusCode, readRes.data || '');
            if (imp.error) {
              wx.showToast({ title: imp.error, icon: 'none', duration: 2200 });
              return;
            }
            wx.setStorageSync('youwang_custom_schedule', true);
            wx.showToast({ title: `成功导入 ${imp.imported_count} 门在读课程！`, icon: 'success' });
            await that.loadSettings();
          },
          fail() {
            wx.showToast({ title: '读取 .ics 文件失败', icon: 'none' });
          }
        });
      }
    });
  },

  async onImportTextSchedule() {
    const raw = (this.data.scheduleRawText || '').trim();
    if (!raw) {
      wx.showToast({ title: '请先粘贴课表内容', icon: 'none' });
      return;
    }
    const app = getApp();
    const user = await app.ensureLogin();
    const res = await api.importScheduleText(user.user_id, this.data.campusCode, raw);
    if (res.error) {
      wx.showToast({ title: res.error, icon: 'none', duration: 2200 });
      return;
    }
    wx.setStorageSync('youwang_custom_schedule', true);
    wx.showToast({ title: `成功导入 ${res.imported_count} 节课！`, icon: 'success' });
    this.setData({ scheduleRawText: '' });
    await this.loadSettings();
  },

  async onSwitchCampus(e) {
    const code = e.currentTarget.dataset.code;
    if (code === this.data.campusCode) return;
    const app = getApp();
    const user = await app.ensureLogin();
    await api.updateUser(user.user_id, { campus_code: code });
    app.globalData.campusCode = code;
    this.setData({ campusCode: code });
    wx.showToast({ title: code === 'SHAHE' ? '已切至沙河校区' : '已切至西土城本部', icon: 'success' });
    await this.loadSettings();
  },

  async onResetDemoSchedule() {
    const app = getApp();
    const user = await app.ensureLogin();
    await api.importDemoSchedule(user.user_id, this.data.campusCode);
    wx.showToast({ title: '已重新导入演示课表', icon: 'success' });
    await this.loadSettings();
  },

  onTapVersion() {
    const next = (this.data.versionTapCount || 0) + 1;
    if (next >= 3) {
      const show = !this.data.showDevPanel;
      this.setData({ showDevPanel: show, versionTapCount: 0 });
      wx.showToast({ title: show ? '已展开答辩演示面板' : '已隐藏答辩演示面板', icon: 'none' });
    } else {
      this.setData({ versionTapCount: next });
    }
  },

  onToggleABGroup() {
    const app = getApp();
    const next = this.data.abGroup === 'TREATMENT' ? 'CONTROL' : 'TREATMENT';
    app.globalData.abGroup = next;
    wx.setStorageSync('youwang_ab', next);
    this.setData({ abGroup: next });
    wx.showToast({
      title: next === 'TREATMENT' ? '已切至实验组(智能三元)' : '已切至对照组(普通清单)',
      icon: 'none'
    });
  },

  onCopyIcs() {
    wx.setClipboardData({
      data: this.data.icsUrl,
      success() {
        wx.showModal({
          title: '链接已复制',
          content: '打开 iPhone【日历 → 添加日历 → 添加订阅日历】粘贴链接，即可在下课前 2 分钟收到原生锁屏提醒！',
          showCancel: false
        });
      }
    });
  }
});
