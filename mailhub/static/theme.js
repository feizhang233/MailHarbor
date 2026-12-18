"use strict";

// Load before the body so the login page and workspace share the first paint.
const colorTheme = (() => {
  const root = document.documentElement;
  const preference = "mailharbor.theme";
  const initial = getComputedStyle(root).getPropertyValue("--color-accent").trim().toUpperCase();
  let current = initial;

  function normalize(value) {
    const hex = (value ?? "").trim().replace(/^#/, "").toUpperCase();
    if (/^[0-9A-F]{6}$/.test(hex)) return "#" + hex;
    if (/^[0-9A-F]{3}$/.test(hex)) return "#" + hex.replace(/./g, "$&$&");
    return "";
  }

  function luminance(rgb) {
    const [r, g, b] = rgb.map(channel => {
      const c = channel / 255;
      return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  }

  function apply(value) {
    const color = normalize(value) || initial;
    if (color === current) return;
    current = color;
    const style = root.style;
    if (color === initial) {
      for (const name of ["accent", "on-accent", "accent-hover", "primary"]) style.removeProperty("--color-" + name);
      return;
    }
    const rgb = color.slice(1).match(/../g).map(pair => parseInt(pair, 16));
    const light = luminance(rgb);
    style.setProperty("--color-accent", color);
    // Use the exact chosen fill. On medium colors pick black or white for 4.5:1 contrast.
    style.setProperty("--color-on-accent", light > 0.4 ? "var(--color-rail-ink)" : light >= 0.179 ? "black" : "white");
    const hover = light >= 0.179 && light <= 0.4 ? "white 12%" : "black 7%";
    style.setProperty("--color-accent-hover", "color-mix(in srgb, var(--color-accent), " + hover + ")");

    // Preserve the hue for links and tints, limiting saturation near gray and brightness on light surfaces.
    const min = Math.min(...rgb);
    const range = Math.max(60, Math.max(...rgb) - min);
    let tone = rgb.map(c => Math.round(65 + 115 * (c - min) / range));
    while (luminance(tone) > 0.115) tone = tone.map(c => Math.floor(c * 0.95));
    style.setProperty("--color-primary", "rgb(" + tone.join(", ") + ")");
  }

  function save() {
    try {
      if (current === initial) localStorage.removeItem(preference);
      else localStorage.setItem(preference, current);
      return true;
    } catch { return false; }
  }

  try { apply(localStorage.getItem(preference)); } catch { /* Private browsing may disable storage. */ }
  return { initial, preference, get current() { return current; }, normalize, apply, save };
})();
