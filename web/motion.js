/* Presentation only: no requests, storage, timers, or changes to research/feedback state. */
(() => {
  'use strict';
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const mobile = matchMedia('(max-width: 600px)');
  const easing = 'cubic-bezier(.16, 1, .3, 1)';
  const animations = new Set(), playing = new WeakMap(), loops = new Set();
  let workspace = null, intendedDetails = null, navFrame = 0;

  function visible(element) {
    if (!element?.isConnected || !element.getClientRects().length) return false;
    const rect = element.getBoundingClientRect();
    return rect.bottom > 0 && rect.right > 0 && rect.top < innerHeight && rect.left < innerWidth;
  }
  function animate(element, frames, options = {}) {
    if (reduced.matches || document.hidden || !visible(element) || !element.animate) return;
    playing.get(element)?.cancel();
    const animation = element.animate(frames, {duration:220, easing, ...options});
    playing.set(element, animation);animations.add(animation);
    const finish = () => {
      animations.delete(animation);
      if (playing.get(element) === animation) playing.delete(element);
    };
    animation.onfinish = finish;animation.oncancel = finish;
  }
  function arrive(element, distance = 5, options = {}) {
    animate(element, [{opacity:.65, transform:`translateY(${distance}px)`}, {opacity:1, transform:'translateY(0)'}], options);
  }
  function cancelAnimations() { for (const animation of animations) animation.cancel(); }

  const intersection = typeof IntersectionObserver === 'function' ? new IntersectionObserver(entries => {
    for (const entry of entries) entry.target.classList.toggle('motion-offscreen', !entry.isIntersecting);
  }) : null;
  function watchLoops() {
    if (!intersection) return;
    for (const element of loops) if (!element.isConnected) {intersection.unobserve(element);loops.delete(element);}
    for (const element of document.querySelectorAll('.working-dot, .flow-node.running .flow-marker, .running-indicator, .feedback-status[data-status="pending"] strong')) {
      if (!loops.has(element)) {loops.add(element);intersection.observe(element);}
    }
  }

  const nav = document.querySelector('.sidebar nav');
  const tracker = document.createElement('span');
  tracker.className = 'nav-tracker';tracker.setAttribute('aria-hidden', 'true');tracker.hidden = true;
  nav?.append(tracker);
  function syncNav(moving = true) {
    navFrame = 0;
    const current = nav?.querySelector('.nav-link[aria-current="page"], .nav-link.active');
    if (!current || !visible(nav)) {tracker.hidden = true;return;}
    const prior = tracker.hidden ? null : tracker.getBoundingClientRect();
    const box = nav.getBoundingClientRect(), link = current.getBoundingClientRect();
    const next = mobile.matches ? {x:link.left-box.left+8, y:link.bottom-box.top-2, w:link.width-16, h:2}
      : {x:0, y:link.top-box.top+9, w:2, h:link.height-18};
    const transform = `translate(${next.x}px, ${next.y}px)`;
    playing.get(tracker)?.cancel();
    Object.assign(tracker.style, {width:`${next.w}px`, height:`${next.h}px`, transform});
    tracker.hidden = false;
    const changed = prior && (Math.abs(prior.left-box.left-next.x) > .5 || Math.abs(prior.top-box.top-next.y) > .5 || Math.abs(prior.width-next.w) > .5 || Math.abs(prior.height-next.h) > .5);
    if (moving && changed) animate(tracker, [
      {transform:`translate(${prior.left-box.left}px, ${prior.top-box.top}px) scale(${prior.width/next.w}, ${prior.height/next.h})`},
      {transform}
    ], {duration:300});
  }
  if (nav) {
    new MutationObserver(() => {if (!navFrame) navFrame = requestAnimationFrame(() => syncNav());})
      .observe(nav, {subtree:true, attributes:true, attributeFilter:['class', 'aria-current']});
    if (typeof ResizeObserver === 'function') new ResizeObserver(() => syncNav(false)).observe(nav);
    window.addEventListener('resize', () => syncNav(false), {passive:true});
    window.addEventListener('research:preferences', () => requestAnimationFrame(() => syncNav(false)));
    syncNav(false);
  }

  for (const view of document.querySelectorAll('.view')) {
    let wasHidden = view.hidden;
    new MutationObserver(() => {
      if (wasHidden && !view.hidden) arrive(view);
      wasHidden = view.hidden;
    }).observe(view, {attributes:true, attributeFilter:['hidden']});
  }
  for (const element of document.querySelectorAll('#notice, #feedback-status, #feedback-extra, #helper-error, #helper-answer, #helper-human')) {
    let state = element.hidden ? '' : element.dataset.status || 'visible';
    new MutationObserver(() => {
      const next = element.hidden ? '' : element.dataset.status || 'visible';
      if (next && next !== state) arrive(element, 3, {duration:180});
      state = next;watchLoops();
    }).observe(element, {attributes:true, attributeFilter:['hidden', 'data-status']});
  }
  document.addEventListener('research:rendered', event => {
    const root = event.target;
    if (root.closest('[hidden]')) return;
    const next = event.detail;
    const same = workspace?.id === next.id;
    if (same && workspace.tab !== next.tab) {
      arrive(root.querySelector('.research-panel'), 4, {duration:180});
    } else if (same && next.tab === 'conversation' && next.revision > workspace.revision) {
      const feed = root.querySelector('#conversation-feed'), bounds = feed?.getBoundingClientRect();
      const added = [...root.querySelectorAll('.transcript-item[data-revision]')]
        .filter(element => Number(element.dataset.revision) > workspace.revision);
      for (const element of added.slice(-3)) {
        const rect = element.getBoundingClientRect();
        if (bounds && rect.bottom > bounds.top && rect.top < bounds.bottom) arrive(element, 3, {duration:180});
      }
    }
    workspace = next;watchLoops();
  });
  document.addEventListener('research:history-ready', event => {
    [...event.target.querySelectorAll('.history-row')].slice(0, 4)
      .forEach((row, index) => arrive(row, 3, {duration:180, delay:index*20}));
  });
  document.addEventListener('change', event => {
    const input = event.target;
    if (input.matches('.feedback-options input:checked') && !input.matches(':disabled')) {
      animate(input.closest('label'), [{transform:'scale(.985)'}, {transform:'scale(1)'}], {duration:180});
    }
  });
  document.addEventListener('click', event => {
    intendedDetails = event.target.closest('summary')?.parentElement || null;
  });
  document.addEventListener('toggle', event => {
    if (event.target === intendedDetails && event.target.open) {
      const content = [...event.target.children].find(element => element.tagName !== 'SUMMARY');
      arrive(content, -3, {duration:180});intendedDetails = null;
    }
  }, true);
  reduced.addEventListener('change', () => {cancelAnimations();syncNav(false);});
  function syncVisibility() {
    document.documentElement.toggleAttribute('data-motion-hidden', document.hidden);
    if (document.hidden) cancelAnimations();else syncNav(false);
  }
  document.addEventListener('visibilitychange', syncVisibility);
  syncVisibility();
  watchLoops();
})();
