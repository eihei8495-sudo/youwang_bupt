Component({
  data: {
    selected: 0,
    themeClass: 'theme-bupt',
    list: [
      { pagePath: '/pages/index/index', text: '今日空档', icon: '⏱️' },
      { pagePath: '/pages/tasks/tasks', text: '任务库', icon: '📋' },
      { pagePath: '/pages/timemap/timemap', text: '时效图', icon: '🗺️' },
      { pagePath: '/pages/settings/settings', text: '设置', icon: '⚙️' }
    ]
  },

  methods: {
    switchTab(e) {
      const data = e.currentTarget.dataset;
      wx.switchTab({ url: data.path });
    }
  }
});
