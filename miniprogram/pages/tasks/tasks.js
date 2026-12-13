const api = require('../../utils/api');
const theme = require('../../utils/theme');

const CAT_LABELS = { ERRAND: '跑腿行政', STUDY: '碎片学习', LIFE: '生活补给', RECOVERY: '身心回血' };
const POI_LABELS = {
  EXPRESS: '菜鸟驿站', PRINT_SHOP: '打印点', ADMIN: '办事大厅', LIBRARY: '图书馆',
  CANTEEN: '食堂', VENDING: '售货机', COFFEE: '咖啡点', MART: '校园超市',
  CLINIC: '校医院', OUTDOOR: '户外步道', DORM: '宿舍区'
};
const LOAD_LABELS = { LOW: '轻松无压', MEDIUM: '适度专注', HIGH: '深度脑力' };

function decorateItem(item) {
  return {
    ...item,
    categoryLabel: CAT_LABELS[item.category] || '校园小事',
    poiLabel: item.poi_category ? (POI_LABELS[item.poi_category] || '') : '',
    loadLabel: LOAD_LABELS[item.cognitive_load] || '轻松无压'
  };
}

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
    const results = await Promise.all([
      api.getMyTasks(user.user_id),
      api.getTemplates()
    ]);
    const myRes = results[0];
    const tplRes = results[1];
    const templates = (tplRes.templates || []).map(decorateItem);
    const myTasks = (myRes.tasks || []).map(decorateItem);
    this.setData({
      myTasks,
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
