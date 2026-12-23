// Hero: each switched-on item lifts "Your site" one place.
const rows = [...document.querySelectorAll('.row:not(.you)')];
const you = document.querySelector('.you');
const toggles = [...document.querySelectorAll('.tog button')];
function rank() {
  const place = 4 - toggles.filter(b => b.getAttribute('aria-pressed') === 'true').length;
  you.style.setProperty('--i', place);
  rows.forEach((row, n) => row.style.setProperty('--i', n < place ? n : n + 1));
  document.getElementById('rank').textContent = `Your site: place ${place + 1} of 5`;
}
toggles.forEach(b => b.addEventListener('click', () => {
  b.setAttribute('aria-pressed', b.getAttribute('aria-pressed') !== 'true');
  rank();
}));
rank();

// Self-check: more ticks, bigger spotlight.
const boxes = [...document.querySelectorAll('.check input')];
function check() {
  const n = boxes.filter(b => b.checked).length;
  document.getElementById('lens').setAttribute('r', 22 + n * 11);
  const word = n < 3 ? 'Hard to find' : n < 6 ? 'Getting there' : 'Easy to find';
  document.getElementById('res').textContent = `${word} (${n} of 6)`;
}
boxes.forEach(b => b.addEventListener('change', check));
check();
