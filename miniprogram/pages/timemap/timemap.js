const api = require('../../utils/api');
const local = require('../../utils/local_engine');
const theme = require('../../utils/theme');

// 将楼内子 POI 归属到主楼宇点位，避免地图标注堆叠
const SUB_POI_PARENT = {
  SHAHE_PRINT_LIB: 'SHAHE_LIBRARY',
  SHAHE_COFFEE_ZH: 'SHAHE_ZHIHUI',
  SHAHE_MART_DICHAO: 'SHAHE_DORM_YANBEI',
  SHAHE_MART_HAOLINJU: 'SHAHE_DORM_YANXI',
  BENBU_PRINT_J3_1F: 'BENBU_JIAO3',
  BENBU_VENDING_J3: 'BENBU_JIAO3',
  BENBU_PRINT_XUEYUAN: 'BENBU_MART',
  BENBU_COFFEE: 'BENBU_ACT_CENTER'
};

Page({
  data: {
    themeClass: 'theme-bupt',
    seasonKey: 'winter',
    seasonDecoEnabled: true,
    campusCode: 'SHAHE',
    campusShortName: '北邮沙河校区',
    viewMode: 'MAP',

    mapImage: '/assets/maps/shahe.jpg',
    mapPins: [],
    customPlaces: [],
    pois: [],

    selectedPin: null,
    addingMode: false,
    draftName: '',
    draftDesc: '',
    draftBindMode: 'BUILDING',
    draftBuildingIdx: 0,
    buildingNames: [],
    draftCoord: null
  },

  reporting: false,

  async onShow() {
    theme.syncPageTheme(this);
    await this.loadTimeMap();
  },

  async loadTimeMap() {
    const app = getApp();
    await app.ensureLogin();
    const campusCode = app.globalData.campusCode || 'SHAHE';
    const res = await api.getTimeMap(campusCode);
    const pois = res.pois || [];
    const layout = local.MAP_PIN_LAYOUT[campusCode] || local.MAP_PIN_LAYOUT.SHAHE;
    const customPlaces = local.getCustomPlaces(campusCode);

    const poiById = {};
    pois.forEach(p => { poiById[p.poi_id] = p; });

    const subByParent = {};
    pois.forEach(p => {
      const parentId = SUB_POI_PARENT[p.poi_id];
      if (parentId) {
        if (!subByParent[parentId]) subByParent[parentId] = [];
        subByParent[parentId].push(p);
      }
    });

    const toneRank = { FREE: 1, MODERATE: 2, CROWDED: 3 };
    const mapPins = layout.pins.map(pin => {
      const selfPoi = poiById[pin.id] || null;
      const subPois = subByParent[pin.id] || [];
      let dotTone = 'default';
      let maxLvl = null;
      const checkList = selfPoi ? [selfPoi].concat(subPois) : subPois;
      checkList.forEach(item => {
        if (!maxLvl || (toneRank[item.crowd_level] || 0) > (toneRank[maxLvl] || 0)) {
          maxLvl = item.crowd_level;
        }
      });
      if (maxLvl === 'FREE') dotTone = 'free';
      else if (maxLvl === 'MODERATE') dotTone = 'moderate';
      else if (maxLvl === 'CROWDED') dotTone = 'crowded';

      return {
        ...pin,
        isCustom: false,
        dotTone,
        selfPoi,
        subPois
      };
    });

    // 若当前已选中某点位，刷新其最新实时数据
    let nextSelected = this.data.selectedPin;
    if (nextSelected) {
      if (nextSelected.isCustom) {
        nextSelected = customPlaces.find(c => c.id === nextSelected.id) || null;
      } else {
        nextSelected = mapPins.find(p => p.id === nextSelected.id) || null;
      }
    }

    this.setData({
      campusCode,
      campusShortName: campusCode === 'BENBU' ? '西土城本部地图' : '沙河校区地图',
      mapImage: layout.image,
      mapPins,
      customPlaces,
      buildingNames: layout.pins.map(p => p.short_name),
      pois,
      selectedPin: nextSelected
    });
  },

  onSwitchMode(e) {
    this.setData({ viewMode: e.currentTarget.dataset.mode, addingMode: false });
  },

  onTapPin(e) {
    if (this.data.addingMode) return;
    const id = e.currentTarget.dataset.id;
    const pin = this.data.mapPins.find(p => p.id === id) || null;
    this.setData({ selectedPin: pin });
  },

  onTapCustomPin(e) {
    if (this.data.addingMode) return;
    const id = e.currentTarget.dataset.id;
    const pin = this.data.customPlaces.find(p => p.id === id) || null;
    this.setData({ selectedPin: pin });
  },

  onCloseDetail() {
    this.setData({ selectedPin: null });
  },

  onToggleAddMode() {
    const next = !this.data.addingMode;
    this.setData({
      addingMode: next,
      selectedPin: null,
      draftName: '',
      draftDesc: '',
      draftCoord: null
    });
  },

  onTapMapCanvas(e) {
    if (!this.data.addingMode) return;
    const touch = (e.changedTouches && e.changedTouches[0]) || (e.touches && e.touches[0]);
    const query = wx.createSelectorQuery();
    query.select('#campusMapBox').boundingClientRect();
    query.selectViewport().scrollOffset();
    query.exec(res => {
      const rect = res && res[0];
      const vp = res && res[1];
      if (!rect || !rect.width || !rect.height) return;
      const clientX = (touch && touch.clientX !== undefined)
        ? touch.clientX
        : (e.detail.x - (vp ? vp.scrollLeft : 0));
      const clientY = (touch && touch.clientY !== undefined)
        ? touch.clientY
        : (e.detail.y - (vp ? vp.scrollTop : 0));
      const pctX = Math.max(5, Math.min(95, Math.round(((clientX - rect.left) / rect.width) * 100)));
      const pctY = Math.max(5, Math.min(95, Math.round(((clientY - rect.top) / rect.height) * 100)));
      this.setData({
        draftCoord: { x: pctX, y: pctY },
        draftBindMode: 'COORD'
      });
    });
  },

  onDraftNameInput(e) {
    this.setData({ draftName: e.detail.value });
  },

  onDraftDescInput(e) {
    this.setData({ draftDesc: e.detail.value });
  },

  onSwitchBindMode(e) {
    this.setData({ draftBindMode: e.currentTarget.dataset.m });
  },

  onDraftBuildingChange(e) {
    this.setData({ draftBuildingIdx: Number(e.detail.value) });
  },

  onSaveCustomPlace() {
    const name = (this.data.draftName || '').trim();
    if (!name) {
      wx.showToast({ title: '请输入地点名称', icon: 'none' });
      return;
    }
    const campusCode = this.data.campusCode;
    const layout = local.MAP_PIN_LAYOUT[campusCode] || local.MAP_PIN_LAYOUT.SHAHE;
    let x = 50;
    let y = 50;
    let autoDistText = '';

    if (this.data.draftBindMode === 'BUILDING') {
      const parentPin = layout.pins[this.data.draftBuildingIdx] || layout.pins[0];
      x = Math.min(94, parentPin.x + 3);
      y = Math.max(6, parentPin.y - 3);
      autoDistText = `已绑定「${parentPin.short_name}」，直接继承该楼宇步行矩阵`;
    } else {
      if (!this.data.draftCoord) {
        wx.showToast({ title: '请先在地图上点击选择位置', icon: 'none' });
        return;
      }
      x = this.data.draftCoord.x;
      y = this.data.draftCoord.y;
      const refId = campusCode === 'BENBU' ? 'BENBU_JIAO3' : 'SHAHE_JIAOZONG_S';
      const refName = campusCode === 'BENBU' ? '教三楼' : '教综S楼';
      const estMin = local.estimateWalkByCoord(campusCode, x, y, refId);
      autoDistText = `按比例尺自动推算：距${refName}约 ${estMin} 分钟步行`;
    }

    const list = local.getCustomPlaces(campusCode);
    const newPlace = {
      id: `custom_${Date.now()}`,
      short_name: name.slice(0, 6),
      name,
      desc: (this.data.draftDesc || '').trim() || '我的自定义校园地点',
      open: '自定义开放',
      x,
      y,
      isCustom: true,
      autoDistText
    };
    list.push(newPlace);
    local.saveCustomPlaces(campusCode, list);

    this.setData({
      customPlaces: list,
      addingMode: false,
      selectedPin: newPlace,
      draftName: '',
      draftDesc: '',
      draftCoord: null
    });
    wx.showToast({ title: '已添加到地图', icon: 'success' });
  },

  onDeleteCustomPlace() {
    const sel = this.data.selectedPin;
    if (!sel || !sel.isCustom) return;
    const that = this;
    wx.showModal({
      title: '删除自定义地点',
      content: `确定删除「${sel.name}」吗？`,
      success(res) {
        if (!res.confirm) return;
        const list = local.getCustomPlaces(that.data.campusCode).filter(c => c.id !== sel.id);
        local.saveCustomPlaces(that.data.campusCode, list);
        that.setData({ customPlaces: list, selectedPin: null });
        wx.showToast({ title: '已删除', icon: 'success' });
      }
    });
  },

  async onReport(e) {
    if (this.reporting) return;
    this.reporting = true;
    try {
      const poiId = e.currentTarget.dataset.id;
      const level = e.currentTarget.dataset.level;
      await api.reportCrowd(this.data.campusCode, poiId, level);
      wx.showToast({ title: '已匿名上报，时效已更新', icon: 'success' });
      await this.loadTimeMap();
    } finally {
      this.reporting = false;
    }
  }
});
