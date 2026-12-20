(() => {
  "use strict";
  const {curves, forecasts} = window.searchCurves;
  const ns = "http://www.w3.org/2000/svg";
  const fmt = n => n.toLocaleString("en-US", {minimumFractionDigits: 2, maximumFractionDigits: 2});
  const rust = "#b64823", teal = "#006b67";
  const last = a => a[a.length - 1];

  function stats(box, cells) {
    const out = box.querySelector(".stats");
    out.replaceChildren();
    for (const [label, num] of cells) {
      const cell = document.createElement("div");
      const title = document.createElement("span");
      const value = document.createElement("b");
      title.textContent = label;
      value.textContent = num;
      cell.append(title, value);
      out.append(cell);
    }
  }

  function plot(box, opts) {
    const svg = box.querySelector("svg");
    svg.replaceChildren();
    const {width, height} = svg.getBoundingClientRect();
    const compact = width < 480;
    const left = compact ? 37 : 46, right = width - 12, top = 31, bottom = height - 29;
    const {data, minX, maxX, ticks, maxY, step, tokens, forecast} = opts;
    const x = val => left + (right-left) * Math.log(val/minX) / Math.log(maxX/minX);
    const y = val => bottom - (bottom-top) * (val-1000) / (maxY-1000);
    function mark(tag, attrs, content) {
      const m = document.createElementNS(ns, tag);
      Object.entries(attrs).forEach(([key, val]) => m.setAttribute(key, val));
      if (content !== undefined) m.textContent = content;
      svg.append(m);
      return m;
    }
    const text = (xx, yy, s, anchor = "start", cls = "") =>
      mark("text", {x: xx, y: yy, "text-anchor": anchor, class: cls}, s);
    text(0, 13, "执行周期 ↓");
    text(right, 13, tokens ? "累计生成量（万 token）" : "轮数", "end");

    if (forecast && minX < 630000) {
      mark("rect", {x:left, y:top, width:x(630000)-left, height:bottom-top, fill:"#f5f2e9"});
    }
    for (let val=1000; val<=maxY; val+=step) {
      mark("line", {x1:left, x2:right, y1:y(val), y2:y(val), stroke:"#dce5e5",
                   "stroke-dasharray":val===1000 ? "none" : "3 3"});
      text(left-7, y(val)+4, val, "end");
    }
    for (const tick of ticks) {
      const at = tokens ? tick * 10000 : tick;
      if (at < minX || at > maxX) continue;
      text(x(at), bottom+19, tick, x(at) > right-9 ? "end" : "middle");
    }
    if (!forecast) {
      const at = x(opts.anchor);
      mark("line", {x1:at, x2:at, y1:top, y2:bottom, stroke:"#667b80", "stroke-dasharray":"4 4"});
      text(at + (tokens ? 6 : -6), top+16, tokens ? "74.92 万" : "第 120 轮", tokens ? "start" : "end", "tag");
    }
    data.forEach((curve, i) => {
      const color = i ? teal : rust;
      const points = curve.filter(p => p[0] >= minX && p[0] <= maxX);
      mark("polyline", {points:points.map(([u,v]) => x(u)+","+y(v)).join(" "), fill:"none",
          stroke:color, "stroke-linejoin":"round", "stroke-linecap":"round",
          "stroke-width":compact ? 2.15 : 2.65, "stroke-dasharray": i && forecast ? "6 5" : "none"});
      if (!forecast) {
        mark("circle", {cx:x(opts.anchor),cy:y(opts.values[i]),r:4.4,fill:color,stroke:"white","stroke-width":1.5});
      } else if (!i) {
        for (const [u,v] of points) {
          mark("circle", {cx:x(u),cy:y(v),r:compact ? 2 : 2.5,fill:color});
        }
      }
    });
    if (opts.outlier) {
      mark("circle",{cx:left,cy:y(3494.5),r:4.3,fill:rust});
      text(left+10,y(3494.5)+5,"首点 3,494.5","start","tag");
    }
  }

  function alignment(box, mode) {
    const tokens = mode === 1;
    const data = curves.map(c => c.slice(3).map(row => [row[mode], row[2]]));
    const [anchor, solo] = last(data[0]);
    const j = data[1].findIndex(([u]) => u >= anchor);
    const [u0,v0] = data[1][j-1], [u1,v1] = data[1][j];
    const refresh = v0 + (v1-v0)*(anchor-u0)/(u1-u0);
    plot(box,{data, tokens, minX:tokens ? 220000 : 4, maxX:last(data[1])[0],
      ticks:tokens ? [25,50,100,200,500] : [4,10,20,50,120,220],
      maxY:1600, step:100, anchor, values:[solo, refresh]});
    stats(box, [["单会话",fmt(solo)], ["停滞刷新",fmt(refresh)], ["相差周期",fmt(solo-refresh)]]);
  }

  function transfer(box, mode) {
    const extra = box.querySelector("input").checked;
    const rows = forecasts[mode].filter(([w]) => !extra || w > 630000);
    const outlier = mode === 1 && !extra;
    const data = [1,2].map(col => rows.map(r => [r[0], r[col]]));
    plot(box, {data, forecast:true, tokens:true, minX:extra ? 630000 : 250000,
      maxX:last(rows)[0], ticks:[25,50,100,200,500,1000],
      maxY:outlier ? 3600 : extra ? 1300 : 1700, step:outlier ? 500 : extra ? 50 : 100, outlier});
    const rmse = Math.sqrt(rows.reduce((s,[,obs,pred]) => s + (pred-obs)**2, 0)/rows.length);
    const diff = last(rows)[2]-last(rows)[1];
    stats(box, [["预算点",rows.length], ["终点误差",(diff>0?"+":"")+fmt(diff)], ["RMSE",fmt(rmse)]]);
  }

  function setup(id, draw) {
    const box = document.getElementById(id);
    const buttons = [...box.querySelectorAll("button")];
    let mode = 0;
    buttons.forEach((button, i) => button.addEventListener("click", () => {
      mode = i;
      buttons.forEach((b,j) => b.setAttribute("aria-pressed", j===mode));
      draw(box,mode);
    }));
    box.addEventListener("change", () => draw(box,mode));
    new ResizeObserver(() => draw(box,mode)).observe(box.querySelector("svg"));
    draw(box,mode);
  }
  setup("alignment",alignment);
  setup("transfer",transfer);

  const links = [...document.querySelectorAll(".contents a")];
  const sections = links.map(a => document.querySelector(a.hash));
  const bar = document.querySelector(".progress");
  function update() {
    const total = document.documentElement.scrollHeight - innerHeight;
    bar.style.transform = "scaleX(" + Math.min(1,scrollY/Math.max(total,1)) + ")";
    const active = sections.filter(s => s.getBoundingClientRect().top < innerHeight*.32).length-1;
    links.forEach((a,i) => {
      if (i===Math.max(0,active)) a.setAttribute("aria-current","location");
      else a.removeAttribute("aria-current");
    });
  }
  window.addEventListener("scroll", update, {passive:true});
  window.addEventListener("resize", update);
  update();
})();
