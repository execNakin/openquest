window.addEventListener('DOMContentLoaded', () => {
  const ui = window.ResearchUI;
  const mode = document.querySelector('#research-mode');
  const choices = document.querySelector('.mode-switch');
  const topic = document.querySelector('#topic');
  const example = document.querySelector('#use-example');
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const wave = document.querySelector('#quest-wave');
  const toggle = document.querySelector('#wave-toggle');
  const ctx = wave.getContext('2d');
  let paused = false;
  let visible = false;
  let frame = 0;
  let phase = 0;
  let last = 0;
  let tilt = 0;
  let pointer = null;
  const motes = Array.from({length: 46}, (_, index) => ({
    x: (index * .61803398875) % 1,
    y: (index * .41421356237) % 1,
    speed: .1 + index % 5 * .035
  }));

  function updateTopic() {
    document.querySelector('#topic-count').textContent = topic.value.length + ' / ' + topic.maxLength;
    example.hidden = topic.value.length > 0;
  }
  function refresh() {
    const medical = mode.value === 'medical';
    for (const button of choices.children) {
      button.setAttribute('aria-pressed', String(button.dataset.research === mode.value));
    }
    topic.placeholder = ui.t(medical ? 'medicalPrompt' : 'generalPrompt');
    document.querySelector('#goal').placeholder = ui.t(medical ? 'goalExample' : 'generalGoal');
    updateTopic();
    restart();
  }
  choices.hidden = false;
  mode.hidden = true;
  const label = document.querySelector('label[for="research-mode"]');
  label.id = 'research-mode-label';
  choices.setAttribute('role', 'group');
  choices.setAttribute('aria-labelledby', label.id);
  choices.addEventListener('click', event => {
    const button = event.target.closest('button');
    if (!button || mode.value === button.dataset.research) return;
    mode.value = button.dataset.research;
    mode.dispatchEvent(new Event('change', {bubbles:true}));
    if (!reduced.matches && !paused) {
      button.animate([{transform:'scale(.95)'},{transform:'scale(1)'}], {duration:250});
      wave.animate([{opacity:.25},{opacity:1}], {duration:450});
    }
  });
  mode.addEventListener('change', refresh);
  window.addEventListener('research:preferences', refresh);
  window.addEventListener('appearancechange', restart);
  topic.addEventListener('input', updateTopic);
  example.addEventListener('click', () => {
    if (topic.value) return;
    topic.value = topic.placeholder;
    topic.dispatchEvent(new Event('input', {bubbles:true}));
    topic.focus();
    topic.select();
  });

  // Draw the two strands in depth order so the nearer beads cross in front.
  function draw() {
    const width = wave.clientWidth;
    const height = wave.clientHeight;
    if (!ctx || !width || !height) return;
    const scale = Math.min(devicePixelRatio, 2);
    if (wave.width !== Math.round(width * scale) || wave.height !== Math.round(height * scale)) {
      wave.width = Math.round(width * scale);
      wave.height = Math.round(height * scale);
    }
    ctx.setTransform(scale, 0, 0, scale, 0, 0);
    ctx.clearRect(0, 0, width, height);
    const medical = mode.value === 'medical';
    const dark = document.documentElement.dataset.theme === 'dark';
    const dots = [];
    const count = Math.ceil(width / 4);
    for (let i = 0; i <= count; i++) {
      const fraction = i / count;
      const x = fraction * width;
      const middle = height * (.65 - .3 * fraction + tilt);
      const angle = fraction * 10 + phase;
      const radius = height * .29;
      const offset = Math.sin(angle) * radius;
      if (medical && i % 3 === 0) {
        ctx.fillStyle = '#788cff55';
        ctx.fillRect(x, middle - offset, 1, offset * 2);
      }
      const strands = medical ? 2 : 12;
      for (let j = 0; j < strands; j++) {
        const direction = j ? -1 : 1;
        const y = medical ? middle + direction * offset :
          middle + Math.sin(angle + j * .17) * radius * .76 + (j - 6) * height * .022;
        const depth = medical ? direction * Math.cos(angle) : Math.cos(angle + j * .17);
        dots.push({x, y, depth, mint:j < strands / 2});
      }
    }
    if (medical) dots.sort((a,b) => a.depth - b.depth);
    for (const dot of dots) {
      ctx.globalAlpha = .68 + dot.depth * .28;
      ctx.fillStyle = dot.mint ? (dark ? '#afbcff' : '#334fd6') : (dark ? '#728bff' : '#7993ed');
      ctx.beginPath();
      ctx.arc(dot.x, dot.y, medical ? 2.6 + dot.depth * 1.1 : 1.1, 0, Math.PI * 2);
      ctx.fill();
    }
    for (const mote of motes) {
      const x = ((mote.x + phase * mote.speed) % 1) * width;
      const y = mote.y * height + Math.sin(phase * .8 + mote.x * 20) * 8;
      const distance = pointer ? Math.hypot(x - pointer.x, y - pointer.y) : 120;
      const proximity = Math.max(0, 1 - distance / 90);
      if (proximity > .25) {
        ctx.globalAlpha = proximity * .38;
        ctx.strokeStyle = '#778aff';
        ctx.beginPath();
        ctx.moveTo(x, y);
        ctx.lineTo(pointer.x, pointer.y);
        ctx.stroke();
      }
      ctx.globalAlpha = .18 + .62 * proximity;
      ctx.fillStyle = '#8c97ed';
      ctx.beginPath();
      ctx.arc(x, y, .9 + proximity * 1.8, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.globalAlpha = 1;
  }
  function tick(time) {
    if (time - last >= 33) {
      phase += Math.min(time - last, 60) * .00062;
      last = time;
      draw();
    }
    frame = requestAnimationFrame(tick);
  }
  function restart() {
    cancelAnimationFrame(frame);
    toggle.hidden = reduced.matches || !ctx;
    toggle.textContent = paused ? '▶' : 'Ⅱ';
    toggle.title = ui.t(paused ? 'playWave' : 'pauseWave');
    toggle.setAttribute('aria-label', toggle.title);
    draw();
    if (ctx && visible && !document.hidden && !paused && !reduced.matches) {
      frame = requestAnimationFrame(tick);
    }
  }
  toggle.addEventListener('click', () => { paused = !paused; restart(); });
  wave.addEventListener('pointermove', event => {
    if (event.pointerType !== 'mouse' || paused || reduced.matches) return;
    pointer = {x: event.offsetX, y: event.offsetY};
    tilt = (pointer.y / wave.clientHeight - .5) * .12;
  });
  wave.addEventListener('pointerleave', () => { pointer = null; tilt = 0; });
  new ResizeObserver(draw).observe(wave);
  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    restart();
  }).observe(wave);
  reduced.addEventListener('change', restart);
  document.addEventListener('visibilitychange', restart);
  refresh();
});
