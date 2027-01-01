for (const photo of Array.from(document.images)) {
  photo.addEventListener('error', () => photo.remove(), {once:true});
  if (photo.complete && !photo.naturalWidth) photo.remove();
}
const turns = document.querySelectorAll('button.turn');
function selectTurn(button) {
  const open = button.getAttribute('aria-expanded') !== 'true';
  for (const turn of turns) {
    const selected = turn === button && open;
    turn.setAttribute('aria-expanded', String(selected));
    turn.closest('tr').classList.toggle('opened', selected);
    document.getElementById(turn.getAttribute('aria-controls')).hidden = !selected;
  }
}
turns.forEach(button => button.addEventListener('click', () => selectTurn(button)));
// Editor previews may intercept all links. Native selectors are independent
// of the host URL. Standalone pages keep shareable fragments and history.
const choices = Array.from(document.querySelectorAll('.view-choice'));
function showView(name) {
  const active = choices.find(choice => choice.value === name) || choices[0];
  active.checked = true;
  for (const choice of choices) {
    document.getElementById(choice.value).hidden = choice !== active;
  }
  for (const link of document.querySelectorAll('nav [data-view]')) {
    const on = link.dataset.view === active.value;
    if (on) link.setAttribute('aria-current','location');
    else link.removeAttribute('aria-current');
  }
}
function readFragment() {
  showView(location.hash.slice(1));
  if (choices.some(choice => '#' + choice.value === location.hash)) window.scrollTo(0,0);
}
for (const choice of choices) {
  choice.addEventListener('change', () => {
    showView(choice.value);
    window.scrollTo(0,0);
  });
}
for (const link of document.querySelectorAll('a[data-view]')) {
  link.addEventListener('click', event => {
    if (event.button || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
    showView(link.dataset.view);
    window.scrollTo(0,0);
  });
}
window.addEventListener('hashchange', readFragment);
readFragment();
document.documentElement.classList.add('interactive');
if (window.self === window.top) document.documentElement.classList.add('standalone');

const axis = document.getElementById('axis');
const switcher = axis.querySelector('.axis-mode');
if (switcher) {
  switcher.hidden = false;
  for (const button of switcher.querySelectorAll('button')) {
    button.addEventListener('click', () => {
      const order = button.dataset.order;
      if (button.getAttribute('aria-pressed') === 'true') return;
      const key = order === 'seat' ? 'seat' : 'member';
      for (const row of axis.querySelectorAll('tr.action')) {
        const cells = Array.from(row.querySelectorAll('td'));
        cells.sort((a, b) => Number(a.dataset[key]) - Number(b.dataset[key]));
        row.append(...cells);
      }
      axis.classList.toggle('seat-mode', order === 'seat');
      axis.classList.toggle('character-mode', order === 'character');
      for (const choice of switcher.querySelectorAll('button')) {
        choice.setAttribute('aria-pressed', String(choice === button));
      }
    });
  }
}

// Use the same six sets of values for the comparison and the character view.
const kit = document.querySelector('#roster .kit');
const selectors = Array.from(kit.querySelectorAll('.pick'));
const kitMode = document.querySelector('.kit-mode');
const smallKit = matchMedia('(max-width: 1080px)');
let picked = 0;
let focusKit = false;
function showLoadout() {
  const one = focusKit || smallKit.matches;
  kitMode.hidden = smallKit.matches;
  kit.classList.toggle('single', one);
  for (const button of kitMode.querySelectorAll('button')) {
    button.setAttribute('aria-pressed', String(one === (button.dataset.kit === 'one')));
  }
  selectors.forEach((button, index) => {
    const on = one && picked === index;
    button.setAttribute('aria-pressed', String(on));
    button.closest('.combatant').classList.toggle('selected', on);
  });
}
function setLayout(one, index) {
  const top = kit.getBoundingClientRect().top;
  focusKit = one;
  picked = index;
  showLoadout();
  if (top < 0) document.querySelector('.kit-toolbar').scrollIntoView({block:'start'});
}
selectors.forEach((button, index) => {
  button.addEventListener('click', () => setLayout(true, index));
  button.addEventListener('keydown', event => {
    if (!['ArrowLeft','ArrowRight','Home','End'].includes(event.key)) return;
    event.preventDefault();
    const n = selectors.length;
    const next = event.key === 'Home' ? 0 : event.key === 'End' ? n - 1 :
      (index + (event.key === 'ArrowLeft' ? -1 : 1) + n) % n;
    setLayout(true, next);
    selectors[next].focus({preventScroll:true});
  });
});
for (const button of kitMode.querySelectorAll('button')) {
  button.addEventListener('click', () => setLayout(button.dataset.kit === 'one', picked));
}
smallKit.addEventListener('change', showLoadout);
showLoadout();
