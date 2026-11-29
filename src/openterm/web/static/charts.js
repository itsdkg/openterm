/* openterm canvas charts: line series, optional volume pane, hover readout. No dependencies. */
"use strict";

const OTChart = (() => {
  const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

  function niceStep(span, count) {
    const raw = span / Math.max(1, count);
    const mag = Math.pow(10, Math.floor(Math.log10(raw)));
    const norm = raw / mag;
    return (norm < 1.5 ? 1 : norm < 3 ? 2 : norm < 7 ? 5 : 10) * mag;
  }

  function draw(box, spec) {
    let canvas = box.querySelector("canvas");
    if (!canvas) {
      canvas = document.createElement("canvas");
      box.appendChild(canvas);
      const tip = document.createElement("div");
      tip.className = "tip";
      box.appendChild(tip);
    }
    const tip = box.querySelector(".tip");
    const dpr = window.devicePixelRatio || 1;
    const W = box.clientWidth, H = box.clientHeight;
    canvas.width = W * dpr; canvas.height = H * dpr;
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const fmt = spec.yFmt || ((v) => v.toLocaleString(undefined, { maximumFractionDigits: 2 }));
    const labels = spec.labels || [];
    const n = Math.max(...spec.series.map((s) => s.values.length));
    const pad = { l: 12, r: 70, t: 14, b: 26 };
    const volH = spec.volume ? Math.round((H - pad.t - pad.b) * 0.18) : 0;
    const plotH = H - pad.t - pad.b - volH - (volH ? 8 : 0);
    const plotW = W - pad.l - pad.r;

    const all = spec.series.flatMap((s) => s.values.filter((v) => v !== null && v !== undefined));
    let lo = Math.min(...all), hi = Math.max(...all);
    if (lo === hi) { lo -= 1; hi += 1; }
    const span = hi - lo; lo -= span * 0.05; hi += span * 0.05;
    const X = (i) => pad.l + (n <= 1 ? plotW / 2 : (i * plotW) / (n - 1));
    const Y = (v) => pad.t + ((hi - v) * plotH) / (hi - lo);

    function paint(hover) {
      ctx.clearRect(0, 0, W, H);
      ctx.font = `11px ${css("--mono")}`;
      // grid + y ticks
      const step = niceStep(hi - lo, Math.max(3, Math.floor(plotH / 60)));
      ctx.strokeStyle = css("--border"); ctx.fillStyle = css("--muted"); ctx.lineWidth = 1;
      for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) {
        const y = Math.round(Y(v)) + 0.5;
        ctx.beginPath(); ctx.moveTo(pad.l, y); ctx.lineTo(pad.l + plotW, y); ctx.stroke();
        ctx.fillText(fmt(v), pad.l + plotW + 8, y + 4);
      }
      // x labels
      const count = Math.max(2, Math.min(7, Math.floor(plotW / 110)));
      for (let k = 0; k < count && labels.length; k++) {
        const i = Math.round((k * (n - 1)) / (count - 1));
        const text = labels[i] || "";
        const w = ctx.measureText(text).width;
        const x = Math.min(Math.max(X(i) - w / 2, pad.l), pad.l + plotW - w);
        ctx.fillText(text, x, H - 8);
      }
      // baseline (e.g. 100 for growth charts)
      if (spec.baseline !== undefined && spec.baseline > lo && spec.baseline < hi) {
        ctx.setLineDash([4, 4]); ctx.strokeStyle = css("--muted");
        ctx.beginPath(); ctx.moveTo(pad.l, Y(spec.baseline)); ctx.lineTo(pad.l + plotW, Y(spec.baseline)); ctx.stroke();
        ctx.setLineDash([]);
      }
      // volume
      if (spec.volume) {
        const vmax = Math.max(...spec.volume.map((v) => v || 0)) || 1;
        const top = pad.t + plotH + 8, bw = Math.max(1, plotW / n - 1);
        ctx.fillStyle = css("--border");
        spec.volume.forEach((v, i) => {
          const h = ((v || 0) / vmax) * volH;
          ctx.fillRect(X(i) - bw / 2, top + volH - h, bw, h);
        });
      }
      // series
      spec.series.forEach((s, idx) => {
        ctx.strokeStyle = s.color; ctx.lineWidth = s.width || 1.6;
        ctx.beginPath();
        let started = false;
        s.values.forEach((v, i) => {
          if (v === null || v === undefined) { started = false; return; }
          if (!started) { ctx.moveTo(X(i), Y(v)); started = true; } else ctx.lineTo(X(i), Y(v));
        });
        ctx.stroke();
        if (idx === 0 && spec.area) {
          const g = ctx.createLinearGradient(0, pad.t, 0, pad.t + plotH);
          g.addColorStop(0, s.color + "33"); g.addColorStop(1, s.color + "00");
          ctx.lineTo(X(s.values.length - 1), pad.t + plotH); ctx.lineTo(X(0), pad.t + plotH); ctx.closePath();
          ctx.fillStyle = g; ctx.fill();
        }
        if (spec.markers) {
          ctx.fillStyle = s.color;
          s.values.forEach((v, i) => { if (v !== null) { ctx.beginPath(); ctx.arc(X(i), Y(v), 3, 0, 6.3); ctx.fill(); } });
        }
      });
      // hover readout
      if (hover !== null) {
        const x = X(hover);
        ctx.strokeStyle = css("--muted"); ctx.setLineDash([2, 3]);
        ctx.beginPath(); ctx.moveTo(x, pad.t); ctx.lineTo(x, pad.t + plotH); ctx.stroke(); ctx.setLineDash([]);
        const rows = spec.series.map((s) => {
          const v = s.values[hover];
          return `<span style="color:${s.color}">${s.name}</span> ${v === null || v === undefined ? "-" : fmt(v)}`;
        });
        tip.innerHTML = `<div class="muted">${labels[hover] || ""}</div>` + rows.join("<br>");
        tip.style.display = "block";
        const left = x + 12 + tip.offsetWidth > W ? x - tip.offsetWidth - 12 : x + 12;
        tip.style.left = `${left}px`; tip.style.top = `${pad.t + 4}px`;
      } else {
        tip.style.display = "none";
      }
    }

    paint(null);
    canvas.onmousemove = (e) => {
      const r = canvas.getBoundingClientRect();
      const i = Math.round(((e.clientX - r.left - pad.l) / plotW) * (n - 1));
      paint(Math.max(0, Math.min(n - 1, i)));
    };
    canvas.onmouseleave = () => paint(null);
  }

  function mount(box, spec) {
    draw(box, spec);
    if (box._observer) box._observer.disconnect();
    box._observer = new ResizeObserver(() => draw(box, spec));
    box._observer.observe(box);
  }

  return { mount };
})();
