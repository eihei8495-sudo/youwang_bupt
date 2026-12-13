const api = require('./utils/api');

App({
  globalData: {
    user: null,
    campusCode: 'SHAHE',
    abGroup: 'TREATMENT',
    walkSpeedFactor: 1.0,
    backendOnline: false,
    activeExecution: null
  },

  onLaunch() {
    this.ensureLogin();
  },

  async ensureLogin() {
    if (this.globalData.user) {
      return this.globalData.user;
    }
    const savedCampus = wx.getStorageSync('youwang_campus') || 'SHAHE';
    const profile = await api.wxLogin('demo_student_bupt', savedCampus);
    this.globalData.user = profile;
    this.globalData.campusCode = profile.campus_code || savedCampus;
    this.globalData.abGroup = profile.ab_group || 'TREATMENT';
    this.globalData.walkSpeedFactor = profile.walk_speed_factor || wx.getStorageSync('youwang_speed') || 1.0;
    this.globalData.backendOnline = !profile._offline;
    if (!profile._offline) {
      api.flushPendingCrowdReports();
    }
    return profile;
  }
});
