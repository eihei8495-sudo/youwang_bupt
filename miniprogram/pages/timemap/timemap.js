const api = require('../../utils/api');
const theme = require('../../utils/theme');

Page({
  data: {
    themeClass: 'theme-bupt',
    seasonKey: 'winter',
    seasonDecoEnabled: true,
    campusCode: 'SHAHE',
    campusName: '北京邮电大学（沙河校区）',
    pois: []
  },

  async onShow() {
    theme.syncPageTheme(this);
    await this.loadTimeMap();
  },

  async loadTimeMap() {
    const app = getApp();
    await app.ensureLogin();
    const campusCode = app.globalData.campusCode || 'SHAHE';
    const res = await api.getTimeMap(campusCode);
    this.setData({
      campusCode,
      campusName: res.campus_name || campusCode,
      pois: res.pois || []
    });
  },

  async onReport(e) {
    const poiId = e.currentTarget.dataset.id;
    const level = e.currentTarget.dataset.level;
    await api.reportCrowd(this.data.campusCode, poiId, level);
    wx.showToast({ title: '已匿名上报，时效已更新', icon: 'success' });
    await this.loadTimeMap();
  }
});
