const root = document.documentElement;
const $$ = (q, el = document) => [...el.querySelectorAll(q)];
const clamp = n => Math.min(1, Math.max(0, n));

// ---- Beginner / Advanced switch ----
function setLevel(level) {
  root.dataset.level = level;
  $$('.level button').forEach(b => b.setAttribute('aria-pressed', b.value === level));
}
function saveLevel(level, hash) {
  const url = new URL(location);
  url.searchParams.set('level', level);
  url.hash = hash;
  history.replaceState(null, '', url);
}
// The topic being read: the last visible one whose top has passed the header.
function current() {
  const list = $$('section[data-topic]').filter(s => s.offsetParent);
  return list.filter(s => s.getBoundingClientRect().top < 220).pop() || list[0];
}
$$('.level button').forEach(b => b.addEventListener('click', () => {
  const atTop = scrollY < 80, topic = current().dataset.topic;
  setLevel(b.value);
  const same = $$(`section[data-topic="${topic}"]`).find(s => s.offsetParent);
  if (!atTop) same.scrollIntoView({ behavior: 'instant' });
  saveLevel(b.value, atTop ? '' : same.id);
  update();
  settle();
}));
// A link straight to a section opens the level that section belongs to.
function followHash() {
  const target = location.hash && document.getElementById(location.hash.slice(1));
  const box = target && target.closest('.beg,.adv');
  if (!box) return;
  setLevel(box.classList.contains('adv') ? 'advanced' : 'beginner');
  target.scrollIntoView({ behavior: 'instant' });
}
addEventListener('hashchange', followHash);

// ---- Decision tree ----
// CSS builds the tree. This only fills in --p for browsers without scroll timelines.
const cssCanScroll = CSS.supports('animation-timeline: view()');
function drawFallback(step) {
  const r = step.getBoundingClientRect();
  const cover = (innerHeight - r.top) / (innerHeight + r.height);
  step.style.setProperty('--p', clamp((cover - .08) / .37));
}
const focus = () => innerHeight * .6;
function updateTree(tree) {
  const steps = $$('.step', tree), r = tree.getBoundingClientRect();
  if (!cssCanScroll) steps.forEach(drawFallback);
  const bar = tree.querySelector('input');
  if (document.activeElement !== bar || !bar.dataset.drag) bar.value = 1000 * clamp((focus() - r.top) / r.height);
  const real = steps.filter(s => !s.classList.contains('done'));
  const n = real.filter(s => parseFloat(getComputedStyle(s).getPropertyValue('--p')) > .6).length;
  tree.querySelector('output').textContent = `${n} / ${real.length}`;
}
$$('.tree').forEach(tree => {
  const bar = tree.querySelector('input');
  bar.addEventListener('pointerdown', () => { bar.dataset.drag = 1; });
  addEventListener('pointerup', () => { delete bar.dataset.drag; });
  bar.addEventListener('input', () => {
    const top = tree.getBoundingClientRect().top + scrollY;
    scrollTo({ top: top + tree.offsetHeight * bar.value / 1000 - focus(), behavior: 'instant' });
  });
});

// ---- Keep the menu and tree in step with the page ----
let shown = '';
function update() {
  $$('.tree').filter(t => t.offsetParent).forEach(updateTree);
  const id = current().id;
  if (id === shown) return;
  shown = id;
  $$('.side a').forEach(a => {
    const on = a.hash === '#' + id;
    on ? a.setAttribute('aria-current', 'true') : a.removeAttribute('aria-current');
    if (on && a.parentElement.scrollWidth > a.parentElement.clientWidth) a.parentElement.scrollLeft = a.offsetLeft - 60;
  });
}
let queued = false;
function queue() {
  if (queued) return;
  queued = true;
  requestAnimationFrame(() => { queued = false; update(); });
}
addEventListener('scroll', queue, { passive: true });
addEventListener('resize', queue);
// Scroll timelines update a frame late, so read them once more when scrolling settles.
const settle = () => setTimeout(update, 120);
addEventListener('scrollend', settle);
setLevel(root.dataset.level);
followHash();
update();
settle();
