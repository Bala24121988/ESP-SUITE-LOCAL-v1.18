// Shared axe and computed-contrast audit for isolated browser verifiers.
export async function auditPage(page, axeSource) {
  await page.evaluate(() => document.fonts.ready);
  await page.evaluate(axeSource);
  return await page.evaluate(async () => {
    const axe = await window.axe.run(document, {runOnly: {type: 'tag',
      values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']}});
    const clean = rules => rules.map(rule => ({id: rule.id, impact: rule.impact,
      description: rule.description, tags: rule.tags,
      nodes: rule.nodes.map(node => ({target: node.target, failureSummary: node.failureSummary}))}));
    // axe cannot infer contrast for text clipped by a horizontally scrollable table.
    // Resolve only flat, fully opaque foreground/background pairs; retain every other case.
    const contrastReview = [];
    for (const rule of axe.incomplete) for (const node of rule.nodes) {
      if (rule.id !== 'color-contrast') continue;
      const selector = node.target.length === 1 && typeof node.target[0] === 'string' ? node.target[0] : null;
      const el = selector && document.querySelector(selector);
      const row = {selector, resolved: false};
      contrastReview.push(row);
      if (!el) continue;
      if (el.closest('[aria-hidden="true"]')) { row.resolved = true; row.basis = 'decorative, hidden from accessibility tree'; continue; }
      const rgba = value => value.match(/[\d.]+/g)?.map(Number);
      let background;
      let simple = true;
      for (let current = el; current; current = current.parentElement) {
        const style = getComputedStyle(current);
        if (style.backgroundImage !== 'none' || Number(style.opacity) !== 1 || style.filter !== 'none') simple = false;
        const color = rgba(style.backgroundColor);
        if (!background && color?.length === 3) background = color;
        else if (!background && color?.[3] === 1) background = color.slice(0, 3);
        else if (!background && color?.[3] > 0) simple = false;
      }
      const style = getComputedStyle(el);
      const foreground = rgba(style.color);
      if (!simple || !background || !foreground || foreground.length === 4 && foreground[3] !== 1) continue;
      const luminance = rgb => rgb.slice(0, 3).map(c => c / 255).map(c => c <= .04045 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4)
        .reduce((sum, value, i) => sum + value * [.2126, .7152, .0722][i], 0);
      const a = luminance(foreground), b = luminance(background);
      row.ratio = (Math.max(a, b) + .05) / (Math.min(a, b) + .05);
      row.required = parseFloat(style.fontSize) >= 24 || parseFloat(style.fontSize) >= 18.6667 && Number(style.fontWeight) >= 700 ? 3 : 4.5;
      row.foreground = foreground;
      row.background = background;
      row.resolved = row.ratio >= row.required;
      row.basis = 'computed flat colors; clipped table cells are checked separately by keyboard scrolling';
    }
    return {axeVersion: axe.testEngine.version, violations: clean(axe.violations), contrastReview,
      incomplete: clean(axe.incomplete), passedRules: axe.passes.length,
      overflow: document.documentElement.scrollWidth - innerWidth,
      fontsLoaded: [...document.fonts].some(font => font.family.replaceAll('"', '') === 'Inter' && font.status === 'loaded')};
  });
}
