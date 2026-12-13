/**
 * 全局 4 套视觉主题管理 + 当前季节氛围装饰（可一键关闭）
 */

const THEMES = [
  {
    id: 'bupt',
    name: '邮韵学院',
    tag: '清爽答辩',
    desc: '北邮科技蓝 · 登机牌式理性留白',
    className: 'theme-bupt',
    swatch: '#2563EB',
    swatchBg: '#EFF6FF',
    navBg: '#1D4ED8',
    navFront: '#ffffff',
    tabBg: '#FFFFFF',
    tabColor: '#64748B',
    tabSelected: '#1D4ED8',
    tabBorder: 'black'
  },
  {
    id: 'journal',
    name: '奶油手账',
    tag: '治愈减压',
    desc: '暖米纸张 · 森林绿低压力陪伴',
    className: 'theme-journal',
    swatch: '#2F6F5E',
    swatchBg: '#FAF7F2',
    navBg: '#2F6F5E',
    navFront: '#ffffff',
    tabBg: '#FFFDF9',
    tabColor: '#78716C',
    tabSelected: '#2F6F5E',
    tabBorder: 'black'
  },
  {
    id: 'dark',
    name: '暗黑仪表舱',
    tag: '极客护眼',
    desc: '深空石板黑 · 阶梯教室暗光不刺眼',
    className: 'theme-dark',
    swatch: '#38BDF8',
    swatchBg: '#0B1120',
    navBg: '#0F172A',
    navFront: '#ffffff',
    tabBg: '#0F172A',
    tabColor: '#94A3B8',
    tabSelected: '#38BDF8',
    tabBorder: 'white'
  },
  {
    id: 'pop',
    name: '元气多巴胺',
    tag: '潮玩撞色',
    desc: '轻新粗野描边 · 立体硬阴影触感',
    className: 'theme-pop',
    swatch: '#6D28D9',
    swatchBg: '#F6F4FF',
    navBg: '#6D28D9',
    navFront: '#ffffff',
    tabBg: '#FFFFFF',
    tabColor: '#4C1D95',
    tabSelected: '#6D28D9',
    tabBorder: 'black'
  }
];

const SEASONS = {
  spring: { key: 'spring', name: '春日樱花', icon: '🌸', greeting: '春风十里，顺路把小事办完去赏花', glyphs: ['🌸', '✿', '❀', '🌸', '✿', '🌸', '❀', '🌸'] },
  summer: { key: 'summer', name: '盛夏清风', icon: '🌿', greeting: '夏日炎炎，选最顺路的阴凉动线', glyphs: ['🍃', '✦', '🌿', '🍃', '✦', '🍃', '🌿', '✦'] },
  autumn: { key: 'autumn', name: '北邮银杏', icon: '🍂', greeting: '金秋银杏正美，少绕路多看风景', glyphs: ['🍂', '🍁', '🍂', '✦', '🍁', '🍂', '🍁', '🍂'] },
  winter: { key: 'winter', name: '冬日初雪', icon: '❄️', greeting: '天冷风大，尽量顺路少走回头路', glyphs: ['❄️', '❅', '✦', '❄️', '❅', '❄️', '✦', '❅'] }
};

function detectCurrentSeasonKey() {
  const m = new Date().getMonth() + 1;
  if (m >= 3 && m <= 5) return 'spring';
  if (m >= 6 && m <= 8) return 'summer';
  if (m >= 9 && m <= 11) return 'autumn';
  return 'winter';
}

function getThemeId() {
  return wx.getStorageSync('youwang_theme_id') || 'bupt';
}

function getThemeConfig(id) {
  const tid = id || getThemeId();
  return THEMES.find(t => t.id === tid) || THEMES[0];
}

function setThemeId(id) {
  const cfg = getThemeConfig(id);
  wx.setStorageSync('youwang_theme_id', cfg.id);
  applyNativeBars(cfg);
  return cfg;
}

function isSeasonDecoEnabled() {
  const saved = wx.getStorageSync('youwang_season_deco');
  return saved === '' ? true : !!saved;
}

function setSeasonDecoEnabled(enabled) {
  wx.setStorageSync('youwang_season_deco', !!enabled);
  return !!enabled;
}

function getSeasonInfo() {
  const key = detectCurrentSeasonKey();
  return SEASONS[key] || SEASONS.winter;
}

function applyNativeBars(cfg) {
  try {
    wx.setNavigationBarColor({
      frontColor: cfg.navFront,
      backgroundColor: cfg.navBg,
      animation: { duration: 180, timingFunc: 'easeInOut' }
    });
  } catch (e) {}

  try {
    wx.setTabBarStyle({
      color: cfg.tabColor,
      selectedColor: cfg.tabSelected,
      backgroundColor: cfg.tabBg,
      borderStyle: cfg.tabBorder
    });
  } catch (e) {}
}

const TAB_ROUTE_INDEX = {
  'pages/index/index': 0,
  'pages/tasks/tasks': 1,
  'pages/timemap/timemap': 2,
  'pages/settings/settings': 3
};

function syncPageTheme(page) {
  const cfg = getThemeConfig();
  const season = getSeasonInfo();
  const decoOn = isSeasonDecoEnabled();
  applyNativeBars(cfg);
  if (page && page.setData) {
    page.setData({
      themeId: cfg.id,
      themeClass: cfg.className,
      seasonKey: season.key,
      seasonInfo: season,
      seasonDecoEnabled: decoOn
    });
  }
  if (page && typeof page.getTabBar === 'function') {
    const tabBar = page.getTabBar();
    const tabIdx = TAB_ROUTE_INDEX[page.route];
    if (tabBar && tabBar.setData) {
      const update = { themeClass: cfg.className };
      if (tabIdx !== undefined) update.selected = tabIdx;
      tabBar.setData(update);
    }
  }
  return { theme: cfg, season, seasonDecoEnabled: decoOn };
}

module.exports = {
  THEMES,
  SEASONS,
  getThemeId,
  getThemeConfig,
  setThemeId,
  isSeasonDecoEnabled,
  setSeasonDecoEnabled,
  getSeasonInfo,
  syncPageTheme
};
