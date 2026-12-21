/* Charts draw computed evidence, never illustrative result points. */
window.GenesisCharts = (() => {
  const ns = 'http://www.w3.org/2000/svg';
  const t = window.GenesisUI.t;
  function node(name, attrs = {}, text) {
    const el = document.createElementNS(ns, name);
    for (const [key, value] of Object.entries(attrs)) el.setAttribute(key, value);
    if (text !== undefined) el.textContent = text;
    return el;
  }
  function volcano(container, rows, locked, selected, onSelect) {
    const svg = node('svg', {viewBox: '0 0 620 340', class: 'chart', role: 'img', 'aria-label': t('volcanoLabel')});
    svg.append(node('title', {}, t('volcanoTitle')));
    const maxX = Math.max(1.8, ...rows.map(r => Math.abs(r.effect))) * 1.12;
    const maxY = Math.max(4, ...rows.map(r => -Math.log10(Math.max(r.q_value, 1e-300)))) * 1.1;
    const x = v => 55 + (v + maxX) / (maxX * 2) * 540;
    const y = v => 290 - v / maxY * 264;
    const line = (x1, y1, x2, y2, cls) => svg.append(node('line', {x1, y1, x2, y2, class: cls}));
    line(55, 290, 595, 290, 'axis'); line(55, 26, 55, 290, 'axis');
    for (const value of [-1.5, -1, -0.5, 0, 0.5, 1, 1.5]) {
      line(x(value), 290, x(value), 295, 'axis');
      svg.append(node('text', {x: x(value), y: 310, 'text-anchor': 'middle'}, value.toFixed(1)));
    }
    for (let i = 0; i <= 4; i++) {
      const value = maxY * i / 4;
      line(51, y(value), 55, y(value), 'axis');
      svg.append(node('text', {x: 45, y: y(value) + 3, 'text-anchor': 'end'}, value.toFixed(0)));
    }
    line(x(-0.5), 26, x(-0.5), 290, 'threshold');
    line(x(0.5), 26, x(0.5), 290, 'threshold');
    line(55, y(-Math.log10(0.05)), 595, y(-Math.log10(0.05)), 'threshold');
    svg.append(node('text', {x: 325, y: 333, 'text-anchor': 'middle'}, t('xAxis')));
    svg.append(node('text', {transform: 'translate(14 158) rotate(-90)', 'text-anchor': 'middle'}, t('yAxis')));
    const candidates = new Set(locked.map(c => c.gene));
    const ordered = [...rows].sort((a, b) => Number(candidates.has(a.gene)) - Number(candidates.has(b.gene)));
    for (const row of ordered) {
      const isLocked = candidates.has(row.gene);
      const dot = node('circle', {cx: x(row.effect), cy: y(-Math.log10(Math.max(row.q_value, 1e-300))), r: isLocked ? 4 : 2.5,
        fill: isLocked ? '#367b56' : row.eligible ? '#89ab8e' : '#bac9be',
        class: 'point' + (selected === row.gene ? ' selected' : ''),
        tabindex: isLocked ? '0' : '-1', role: 'button',
        'aria-label': `${row.gene}, ${t('effect')} ${row.effect.toFixed(3)}, q ${row.q_value.toExponential(2)}${isLocked ? ', ' + t('lockedCandidate') : ''}`});
      dot.append(node('title', {}, `${row.gene} · ${t('effect')} ${row.effect.toFixed(3)} · q ${row.q_value.toExponential(2)}`));
      dot.addEventListener('click', () => onSelect(row.gene));
      dot.addEventListener('keydown', e => {if (e.key === 'Enter' || e.key === ' ') {e.preventDefault(); onSelect(row.gene);}});
      svg.append(dot);
      if (row.gene === selected) svg.append(node('text', {x: x(row.effect) + 9, y: y(-Math.log10(Math.max(row.q_value, 1e-300))) - 7, fill: '#143e36'}, row.gene));
    }
    container.replaceChildren(svg);
  }
  return {volcano};
})();
