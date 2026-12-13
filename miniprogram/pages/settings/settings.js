const api = require('../../utils/api');
const theme = require('../../utils/theme');

Page({
  data: {
    themeId: 'bupt',
    themeClass: 'theme-bupt',
    themeList: theme.THEMES,
    seasonKey: 'winter',
    seasonInfo: null,
    seasonDecoEnabled: true,
    campusCode: 'SHAHE',
    abGroup: 'TREATMENT',
    walkSpeedFactor: 1,
    scheduleRawText: '',
    icsUrl: '',
    gaps: []
  },

  async onShow() {
    theme.syncPageTheme(this);
    await this.loadSettings();
  },

  onSelectTheme(e) {
    const id = e.currentTarget.dataset.id;
    const cfg = theme.setThemeId(id);
    this.setData({ themeId: cfg.id, themeClass: cfg.className });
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
    const gapsRes = await api.getScheduleGaps(user.user_id, campusCode);
    this.setData({
      campusCode,
      abGroup: app.globalData.abGroup || user.ab_group || 'TREATMENT',
      walkSpeedFactor: Number(app.globalData.walkSpeedFactor || user.walk_speed_factor || 1),
      icsUrl: user.ics_subscribe_url || 'http://127.0.0.1:8000/api/v1/calendar/demo.ics',
      gaps: gapsRes.gaps || []
    });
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
