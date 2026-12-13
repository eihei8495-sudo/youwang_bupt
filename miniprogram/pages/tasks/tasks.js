const api = require('../../utils/api');
const theme = require('../../utils/theme');

Page({
  data: {
    themeClass: 'theme-bupt',
    seasonKey: 'winter',
    seasonDecoEnabled: true,
    activeTab: 'MY',
    rawText: '',
    myTasks: [],
    templates: [],
    filteredTemplates: [],
    selectedCat: 'ALL',
    categories: [
      { key: 'ALL', label: '全部' },
      { key: 'ERRAND', label: '跑腿行政' },
      { key: 'STUDY', label: '碎片学习' },
      { key: 'LIFE', label: '生活补给' },
      { key: 'RECOVERY', label: '身心回血' }
    ]
  },

  async onShow() {
    theme.syncPageTheme(this);
    await this.loadData();
  },

  async loadData() {
    const app = getApp();
    const user = await app.ensureLogin();
    const [myRes, tplRes] = await Promise.all([
      api.getMyTasks(user.user_id),
      api.getTemplates()
    ]);
    const templates = tplRes.templates || [];
    this.setData({
      myTasks: myRes.tasks || [],
      templates,
      filteredTemplates: this.filterByCat(templates, this.data.selectedCat)
    });
  },

  filterByCat(list, cat) {
    if (cat === 'ALL') return list;
    return list.filter(i => i.category === cat);
  },

  switchTab(e) {
    this.setData({ activeTab: e.currentTarget.dataset.tab });
  },

  onFilterCat(e) {
    const cat = e.currentTarget.dataset.cat;
    this.setData({
      selectedCat: cat,
      filteredTemplates: this.filterByCat(this.data.templates, cat)
    });
  },

  onInputChange(e) {
    this.setData({ rawText: e.detail.value });
  },

  async onAddCustomTask() {
    const text = (this.data.rawText || '').trim();
    if (!text) {
      wx.showToast({ title: '请输入待办内容', icon: 'none' });
      return;
    }
    const app = getApp();
    const user = await app.ensureLogin();
    const res = await api.createCustomTask(user.user_id, text, app.globalData.campusCode);
    this.setData({ rawText: '', activeTab: 'MY' });
    wx.showToast({
      title: `已解析：约${res.parsed ? res.parsed.est_duration_min : 8}分钟`,
      icon: 'success'
    });
    await this.loadData();
  },

  async onActivateTemplate(e) {
    const tplId = e.currentTarget.dataset.id;
    const app = getApp();
    const user = await app.ensureLogin();
    await api.activateTemplate(user.user_id, tplId);
    wx.showToast({ title: '已加入待办池', icon: 'success' });
    await this.loadData();
  },

  async onDeleteTask(e) {
    const taskId = e.currentTarget.dataset.id;
    const app = getApp();
    const user = await app.ensureLogin();
    await api.deleteTask(user.user_id, taskId);
    await this.loadData();
  }
});
