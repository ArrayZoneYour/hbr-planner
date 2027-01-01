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
function showView() {
  const hash = location.hash.slice(1);
  const active = ['roster','score'].includes(hash) ? hash : 'axis';
  for (const id of ['axis','roster','score']) document.getElementById(id).hidden = id !== active;
  for (const link of document.querySelectorAll('nav [data-view]')) {
    const on = link.dataset.view === active;
    link.classList.toggle('subactive',on);
    if (on) link.setAttribute('aria-current','location');
    else link.removeAttribute('aria-current');
  }
  if (active !== 'axis') window.scrollTo(0,0);
}
window.addEventListener('hashchange', showView);
showView();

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
