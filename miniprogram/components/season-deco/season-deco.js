const { SEASONS } = require('../../utils/theme');

Component({
  properties: {
    enabled: {
      type: Boolean,
      value: true
    },
    season: {
      type: String,
      value: 'winter',
      observer() {
        this.buildParticles();
      }
    }
  },

  data: {
    particles: []
  },

  lifetimes: {
    attached() {
      this.buildParticles();
    }
  },

  methods: {
    buildParticles() {
      const cfg = SEASONS[this.data.season] || SEASONS.winter;
      const presets = [
        { left: 8, dur: 9.5, delay: 0.0, size: 28, opacity: 0.55 },
        { left: 22, dur: 11.2, delay: 2.1, size: 22, opacity: 0.45 },
        { left: 37, dur: 8.8, delay: 4.5, size: 26, opacity: 0.50 },
        { left: 53, dur: 12.0, delay: 1.2, size: 20, opacity: 0.40 },
        { left: 68, dur: 10.4, delay: 3.6, size: 30, opacity: 0.52 },
        { left: 81, dur: 9.0, delay: 5.8, size: 24, opacity: 0.48 },
        { left: 91, dur: 11.6, delay: 2.8, size: 22, opacity: 0.42 }
      ];
      const particles = presets.map((p, idx) => ({
        ...p,
        idx,
        glyph: cfg.glyphs[idx % cfg.glyphs.length]
      }));
      this.setData({ particles });
    }
  }
});
