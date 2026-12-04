/* jianjian visuals runtime: put into every built page (jianjian visuals build), before the
   template's own script. A template calls
     JJ.run(D, tl, { layout, ease })
   with D (timing from the build: dur, total, w, h, scenes, focus, text) and its GSAP timeline. It drives:
   - a language version (D.text = "en" / "zh"): only elements with that lang, or no lang, show;
   - the speaker: one video, shown "full" (the whole frame), "big" or "small" (cropped to the face
     area D.focus and moved into the template's layout rectangles); a scene's spk="..." picks one;
   - each scene's fade in and out, and its elements' data-* times (already seconds, the build
     resolved the anchors): data-at (appear), data-out (disappear), data-lit (dim until then),
     data-fill (the .a inside appears, a .bx placeholder goes), data-draw (svg stroke with
     pathLength="1"), data-grow (bars; class gx grows sideways), data-pop, data-strike;
   - the progress line (#progFill), if the template has one.
   Times on the page are seconds of the finished video. CSS animations aren't seekable: animate
   only on the timeline. */
(function () {
  const JJ = (window.JJ = {});

  /* crop c (x, y, w, h in source pixels) with the aspect of target r, around the focus */
  function crop(W, H, f, r) {
    const cx = f[0] + f[2] / 2, cy = f[1] + f[3] / 2;
    let ch = f[3], cw = (ch * r[2]) / r[3];
    if (cw < f[2]) { cw = f[2]; ch = (cw * r[3]) / r[2]; }
    if (cw > W) { cw = W; ch = (cw * r[3]) / r[2]; }
    if (ch > H) { ch = H; cw = (ch * r[2]) / r[3]; }
    const x = Math.min(Math.max(cx - cw / 2, 0), W - cw), y = Math.min(Math.max(cy - ch / 2, 0), H - ch);
    return [x, y, cw, ch];
  }

  /* GSAP values that put crop c of the W x H video into rectangle r of the page */
  function place(W, H, c, r, radius) {
    const s = r[2] / c[2];
    return {
      x: r[0] - s * c[0], y: r[1] - s * c[1], scale: s,
      clipPath: `inset(${c[1].toFixed(1)}px ${(W - c[0] - c[2]).toFixed(1)}px ${(H - c[1] - c[3]).toFixed(1)}px ${c[0].toFixed(1)}px round ${(radius / s).toFixed(1)}px)`,
    };
  }

  JJ.speakerStates = function (D, layout) {
    const W = D.w, H = D.h, f = [D.focus[0] * W, D.focus[1] * H, D.focus[2] * W, D.focus[3] * H];
    const out = { full: { x: 0, y: 0, scale: 1, clipPath: `inset(0px 0px 0px 0px round 0px)` } };
    for (const k of ["big", "small"]) {
      const r = layout[k];
      out[k] = place(W, H, crop(W, H, f, r), r, layout.radius || 0);
      out[k].rect = r;
    }
    return out;
  };

  JJ.run = function (D, tl, opts) {
    // a language version shows only its own text: elements marked lang="en" / lang="zh"
    if (D.text) {
      const st = document.createElement("style");
      st.textContent = `body [lang]:not([lang="${D.text}"]) { display: none !important; }`;
      document.head.appendChild(st);
      document.body.classList.add("text-" + D.text);
    }
    const E = (opts && opts.ease) || "power3.out", EIO = "power2.inOut";
    const S = JJ.speakerStates(D, opts.layout);
    const frame = document.getElementById("frame");
    gsap.set("#spk", { transformOrigin: "0 0", ...strip(S.full) });
    if (frame) gsap.set(frame, { opacity: 0 });
    let cur = "full";
    function strip(st) { const { rect, ...rest } = st; return rest; }
    function speaker(to, at, dur = 0.6) {
      if (to === cur) return;
      tl.to("#spk", { ...strip(S[to]), duration: dur, ease: EIO }, at);
      if (frame) {
        if (to === "full") tl.to(frame, { opacity: 0, duration: 0.15 }, at);
        else {
          const r = S[to].rect;
          if (cur === "full") tl.set(frame, { left: r[0], top: r[1], width: r[2], height: r[3] }, at);
          tl.to(frame, { left: r[0], top: r[1], width: r[2], height: r[3], opacity: 1, duration: dur, ease: EIO }, at);
        }
      }
      cur = to;
    }
    JJ.speaker = speaker;
    const blink = (sel, from, to) => { for (let t = from; t < to; t += 0.5) { tl.set(sel, { opacity: 1 }, t); tl.set(sel, { opacity: 0 }, t + 0.28); } };
    JJ.blink = blink;

    if (document.getElementById("progFill"))
      tl.fromTo("#progFill", { scaleX: 0 }, { scaleX: D.dur / D.total, duration: D.dur, ease: "none" }, 0);

    const num = (el, k) => parseFloat(el.dataset[k]);
    D.scenes.forEach((sc0, i) => {
      const sc = document.getElementById("sc-" + sc0.id);
      const next = D.scenes[i + 1];
      speaker(sc0.spk, sc0.s - 0.1);
      tl.fromTo(sc, { opacity: 0 }, { opacity: 1, duration: 0.25, ease: "power1.out" }, sc0.s);
      if (sc0.e < D.total - 1) tl.to(sc, { opacity: 0, duration: 0.2, ease: "power1.in" }, sc0.e - 0.02);
      // between scenes the speaker fills the frame again (no empty page behind a small window)
      if (!next || next.s - sc0.e > 0.6) speaker("full", sc0.e - 0.05);
      sc.querySelectorAll("[data-at]").forEach((el) => {
        const to = el.hasAttribute("data-lit") ? 0.36 : 1;
        tl.fromTo(el, { opacity: 0, y: 22 }, { opacity: to, y: 0, duration: 0.4, ease: E }, num(el, "at"));
      });
      sc.querySelectorAll("[data-lit]").forEach((el) => {
        if (!el.hasAttribute("data-at")) gsap.set(el, { opacity: 0.36 });
        tl.to(el, { opacity: 1, duration: 0.22 }, num(el, "lit"));
        const l = el.querySelector(":scope > .lit");
        if (l) { gsap.set(l, { opacity: 0 }); tl.to(l, { opacity: 1, duration: 0.22 }, num(el, "lit")); }
      });
      sc.querySelectorAll("[data-out]").forEach((el) => tl.to(el, { opacity: 0, duration: 0.2, ease: "power1.in" }, num(el, "out")));
      sc.querySelectorAll("[data-fill]").forEach((el) => {
        const t = num(el, "fill"), a = el.querySelector(".a"), bx = el.querySelector(".bx");
        if (a) { gsap.set(a, { opacity: 0 }); tl.fromTo(a, { opacity: 0, scale: 0.86 }, { opacity: 1, scale: 1, duration: 0.35, ease: "back.out(1.8)" }, t); }
        if (bx && !el.hasAttribute("data-keep")) tl.to(bx, { opacity: 0, duration: 0.3 }, t + 0.02);
      });
      sc.querySelectorAll("[data-draw]").forEach((el) => {
        gsap.set(el, { strokeDasharray: 1, strokeDashoffset: 1 });
        tl.to(el, { strokeDashoffset: 0, duration: parseFloat(el.dataset.dur || 0.8), ease: EIO }, num(el, "draw"));
      });
      sc.querySelectorAll("[data-grow]").forEach((el) => {
        const sideways = el.classList.contains("gx");
        tl.fromTo(el, sideways ? { scaleX: 0 } : { scaleY: 0 }, { ...(sideways ? { scaleX: 1 } : { scaleY: 1 }), duration: parseFloat(el.dataset.dur || 0.5), ease: E }, num(el, "grow"));
      });
      sc.querySelectorAll("[data-pop]").forEach((el) => tl.fromTo(el, { scale: 1 }, { scale: 1.12, duration: 0.2, yoyo: true, repeat: 1, ease: "sine.inOut" }, num(el, "pop")));
      sc.querySelectorAll("[data-strike]").forEach((el) => {
        const l = el.querySelector(":scope > .strike");
        if (l) tl.fromTo(l, { scaleX: 0 }, { scaleX: 1, duration: 0.3, ease: E }, num(el, "strike"));
        tl.to(el, { opacity: 0.45, duration: 0.3 }, num(el, "strike") + 0.2);
      });
      if (JJ.hooks[sc0.id]) JJ.hooks[sc0.id](tl, sc0, sc);
    });
  };
  JJ.hooks = {};
})();
