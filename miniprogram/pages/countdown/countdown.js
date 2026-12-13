const api = require('../../utils/api');
const theme = require('../../utils/theme');

Page({
  data: {
    themeClass: 'theme-bupt',
    seasonKey: 'winter',
    seasonDecoEnabled: true,
    card: null,
    campusCode: 'SHAHE',
    endNodeName: '',
    endFloor: 1,
    totalSec: 600,
    remainSec: 600,
    deadlineTs: 0,
    remainText: '10:00',
    progressPercent: 100,
    statusTone: 'tone-green',
    showFeedback: false,
    submitting: false,
    startedAt: 0
  },

  timer: null,

  onLoad() {
    theme.syncPageTheme(this);
    const app = getApp();
    const exec = app.globalData.activeExecution;
    if (!exec || !exec.card) {
      wx.navigateBack();
      return;
    }
    const mustLeaveMin = Math.max(1, Number(exec.card.breakdown.must_leave_in_min || 8));
    const totalSec = Math.round(mustLeaveMin * 60);
    const nowTs = Date.now();

    this.setData({
      card: exec.card,
      campusCode: exec.campusCode || 'SHAHE',
      endNodeName: exec.endNodeName || '下一间教室',
      endFloor: exec.endFloor || 1,
      totalSec,
      remainSec: totalSec,
      deadlineTs: nowTs + totalSec * 1000,
      remainText: this.formatSec(totalSec),
      startedAt: nowTs
    });

    this.startTimer();
  },

  onShow() {
    if (this.data.deadlineTs > 0 && !this.data.showFeedback) {
      this.syncRemainingFromClock();
    }
  },

  onUnload() {
    if (this.timer) clearInterval(this.timer);
  },

  formatSec(sec) {
    const s = Math.max(0, sec);
    const mm = String(Math.floor(s / 60)).padStart(2, '0');
    const ss = String(s % 60).padStart(2, '0');
    return `${mm}:${ss}`;
  },

  syncRemainingFromClock() {
    const next = Math.max(0, Math.round((this.data.deadlineTs - Date.now()) / 1000));
    const pct = Math.round((next / Math.max(1, this.data.totalSec)) * 100);
    let tone = 'tone-green';
    if (next <= 60) {
      tone = 'tone-red';
    } else if (next <= 180) {
      tone = 'tone-yellow';
    }
    this.setData({
      remainSec: next,
      remainText: this.formatSec(next),
      progressPercent: pct,
      statusTone: tone
    });
    if (next === 60) {
      wx.vibrateLong({});
    }
    if (next === 0 && this.timer) {
      clearInterval(this.timer);
    }
  },

  startTimer() {
    this.timer = setInterval(() => {
      this.syncRemainingFromClock();
    }, 1000);
  },

  onTapComplete() {
    if (this.timer) clearInterval(this.timer);
    this.setData({ showFeedback: true });
  },

  onCopyPickupCode() {
    if (!this.data.card || !this.data.card.pickup_code) return;
    wx.setClipboardData({
      data: this.data.card.pickup_code,
      success() {
        wx.showToast({ title: '取件码已复制', icon: 'success' });
      }
    });
  },

  async submitFeedback(e) {
    if (this.data.submitting) return;
    this.setData({ submitting: true });
    const waitLevel = e.currentTarget.dataset.level || 'FREE';
    const app = getApp();
    const user = await app.ensureLogin();
    const card = this.data.card;

    await api.finishExecution({
      user_id: user.user_id,
      task_ids: card.task_ids,
      campus_code: this.data.campusCode,
      poi_id: card.poi_id,
      outcome: 'COMPLETED',
      wait_level: waitLevel
    });

    api.trackEvent(user.user_id, app.globalData.abGroup, `exec_${this.data.startedAt}`, 'TASK_COMPLETE', {
      card_id: card.card_id,
      wait_level: waitLevel,
      on_time: this.data.remainSec > 0
    });

    wx.showToast({ title: '已完成，感谢众包反馈！', icon: 'success' });
    setTimeout(() => wx.navigateBack(), 900);
  },

  async onTapCrowdedSuspend() {
    if (this.data.submitting) return;
    this.setData({ submitting: true });
    if (this.timer) clearInterval(this.timer);
    const app = getApp();
    const user = await app.ensureLogin();
    const card = this.data.card;

    await api.finishExecution({
      user_id: user.user_id,
      task_ids: card.task_ids,
      campus_code: this.data.campusCode,
      poi_id: card.poi_id,
      outcome: 'SUSPENDED_CROWDED',
      wait_level: 'CROWDED'
    });

    wx.showToast({ title: '已挂起并上报拥堵，快去上课！', icon: 'none', duration: 1500 });
    setTimeout(() => wx.navigateBack(), 1200);
  },

  async onTapPause() {
    if (this.data.submitting) return;
    this.setData({ submitting: true });
    if (this.timer) clearInterval(this.timer);
    const app = getApp();
    const user = await app.ensureLogin();
    const worked = Math.max(1, Math.round((Date.now() - this.data.startedAt) / 60000));

    await api.finishExecution({
      user_id: user.user_id,
      task_ids: this.data.card.task_ids,
      campus_code: this.data.campusCode,
      poi_id: this.data.card.poi_id,
      outcome: 'PAUSED',
      worked_minutes: worked
    });

    wx.showToast({ title: '进度已保存', icon: 'success' });
    setTimeout(() => wx.navigateBack(), 800);
  }
});
