// Scroll behavior for the page.
// 1. Smooth scrolling with Lenis (skipped when the visitor prefers reduced motion).
// 2. A custom overlay scrollbar (just the bar, no track) that follows the scroll.
// 3. Tracks which section is in the middle of the screen and sets
//    <html data-active="..."> so the nav and scrollbar take that section's color.
// 4. Expandable project cards.
// 5. Reveals [data-reveal] elements as they scroll into view.
// 6. Locks Kinetic Text line breaks so hovering can't make a heading re-wrap.
import Lenis from 'lenis';

const root = document.documentElement;
const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

let lenis: Lenis | null = null;
if (!reduceMotion) {
  lenis = new Lenis({
    lerp: 0.08, // lower = smoother / floatier
    wheelMultiplier: 1,
    anchors: { offset: 0 }, // in-page links (#software, etc.) scroll smoothly too
    autoRaf: true,
  });
  // "Back to top" link: scroll back to the very top.
  document.querySelectorAll<HTMLAnchorElement>('a[href="#"]').forEach((a) =>
    a.addEventListener('click', (e) => {
      e.preventDefault();
      lenis?.scrollTo(0);
    }),
  );
}

function scrollToY(y: number, immediate = false) {
  if (lenis) lenis.scrollTo(y, { immediate });
  else window.scrollTo({ top: y, behavior: immediate ? 'instant' : 'smooth' });
}

// ── Custom scrollbar ────────────────────────────────────────────────
const bar = document.querySelector<HTMLElement>('.scrollbar');
const thumb = bar?.querySelector<HTMLElement>('.scrollbar__thumb');
if (bar && thumb) {
  const PAD = 4; // gap above and below the thumb's travel
  let thumbH = 0;
  let travel = 0;

  const maxScroll = () => root.scrollHeight - window.innerHeight;

  const layout = () => {
    const vh = window.innerHeight;
    thumbH = Math.max(48, (vh / root.scrollHeight) * vh);
    travel = vh - thumbH - PAD * 2;
    thumb.style.height = `${thumbH}px`;
    bar.style.display = maxScroll() > 0 ? '' : 'none';
    position();
  };
  const position = () => {
    const progress = maxScroll() > 0 ? window.scrollY / maxScroll() : 0;
    thumb.style.transform = `translateY(${PAD + progress * travel}px)`;
  };

  window.addEventListener('scroll', position, { passive: true });
  window.addEventListener('resize', layout);
  // Page height changes when cards expand or fonts/images load.
  new ResizeObserver(layout).observe(document.body);
  layout();

  // Drag the thumb.
  thumb.addEventListener('pointerdown', (e) => {
    e.preventDefault();
    const startY = e.clientY;
    const startScroll = window.scrollY;
    thumb.setPointerCapture(e.pointerId);
    bar.classList.add('is-dragging');
    const move = (ev: PointerEvent) => {
      const delta = ((ev.clientY - startY) / travel) * maxScroll();
      scrollToY(Math.min(maxScroll(), Math.max(0, startScroll + delta)), true);
    };
    const up = () => {
      bar.classList.remove('is-dragging');
      thumb.removeEventListener('pointermove', move);
      thumb.removeEventListener('pointerup', up);
      thumb.removeEventListener('pointercancel', up);
    };
    thumb.addEventListener('pointermove', move);
    thumb.addEventListener('pointerup', up);
    thumb.addEventListener('pointercancel', up);
  });

  // Click the empty strip to jump there.
  bar.addEventListener('pointerdown', (e) => {
    if (e.target !== bar) return;
    const progress = (e.clientY - PAD - thumbH / 2) / travel;
    scrollToY(Math.min(1, Math.max(0, progress)) * maxScroll());
  });
}

const navLinks = document.querySelectorAll<HTMLAnchorElement>('.world-nav a');

function setActive(world: string) {
  if (root.dataset.active === world) return;
  root.dataset.active = world;
  navLinks.forEach((link) => {
    link.setAttribute('aria-current', String(link.hash === `#${world}`));
  });
}

// A thin line across the middle of the viewport: whichever section crosses it is active.
const worldObserver = new IntersectionObserver(
  (entries) => {
    for (const entry of entries) {
      if (entry.isIntersecting) setActive((entry.target as HTMLElement).dataset.world!);
    }
  },
  { rootMargin: '-50% 0px -50% 0px' },
);
document.querySelectorAll<HTMLElement>('[data-world]').forEach((s) => worldObserver.observe(s));

// Expandable project cards: click anywhere on a card (or its toggle) to open it.
document.querySelectorAll<HTMLElement>('[data-card]').forEach((card) => {
  const toggle = card.querySelector<HTMLButtonElement>('.card__toggle');
  const more = card.querySelector<HTMLElement>('.card__more');
  const label = card.querySelector<HTMLElement>('.card__toggle-label');
  if (!toggle || !more || !label) return;

  const setOpen = (open: boolean) => {
    card.classList.toggle('is-open', open);
    toggle.setAttribute('aria-expanded', String(open));
    more.inert = !open; // keep hidden details out of the tab order
    label.textContent = open ? 'Less' : 'More details';
  };
  setOpen(false);

  toggle.addEventListener('click', (e) => {
    e.stopPropagation();
    setOpen(!card.classList.contains('is-open'));
  });
  card.addEventListener('click', (e) => {
    // Links and buttons inside the card keep doing their own thing,
    // and selecting text shouldn't toggle the card.
    if ((e.target as HTMLElement).closest('a, button')) return;
    if (window.getSelection()?.toString()) return;
    setOpen(!card.classList.contains('is-open'));
  });
});

const revealObserver = new IntersectionObserver(
  (entries, observer) => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      entry.target.classList.add('is-visible');
      observer.unobserve(entry.target);
    }
  },
  { threshold: 0.15, rootMargin: '0px 0px -5% 0px' },
);
document.querySelectorAll('[data-reveal]').forEach((el) => revealObserver.observe(el));

// ── Kinetic Text: lock line breaks ──────────────────────────────────
// Hovered letters get bolder and wider. If a heading only just fits, that extra
// width makes it wrap onto a new line, which pulls the letters out from under the
// cursor, so they shrink, it unwraps, and it flickers. Fix: measure where the
// lines break at rest, then freeze them. Single-line headings can't wrap at all;
// multi-line headings keep each line together. Re-measured on resize.
function lockKineticLines(heading: HTMLElement) {
  // Undo a previous lock.
  heading.querySelectorAll(':scope > .kinetic__line').forEach((line) => line.replaceWith(...line.childNodes));
  heading.style.flexWrap = '';

  const words = [...heading.querySelectorAll<HTMLElement>(':scope > .kinetic__word')];
  if (words.length === 0) return;

  const lines: HTMLElement[][] = [];
  let lastTop = -Infinity;
  for (const word of words) {
    if (word.offsetTop > lastTop + 2) lines.push([]);
    lines[lines.length - 1].push(word);
    lastTop = word.offsetTop;
  }

  if (lines.length === 1) {
    heading.style.flexWrap = 'nowrap';
    return;
  }
  for (const lineWords of lines) {
    const line = document.createElement('span');
    line.className = 'kinetic__line';
    lineWords[0].before(line);
    line.append(...lineWords);
  }
}

const lockAllKinetic = () => document.querySelectorAll<HTMLElement>('.kinetic').forEach(lockKineticLines);
// Wait for the web fonts, since they change where lines break.
document.fonts.ready.then(lockAllKinetic);
let resizeTimer = 0;
window.addEventListener('resize', () => {
  window.clearTimeout(resizeTimer);
  resizeTimer = window.setTimeout(lockAllKinetic, 150);
});
