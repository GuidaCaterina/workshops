"use strict";
const workshopTabs = [...document.querySelectorAll('.workshop-tab')];
function selectWorkshop(number, focus = false) {
  for (const tab of workshopTabs) {
    const active = tab.id === `tab-${number}`;
    tab.setAttribute('aria-selected', String(active));
    tab.tabIndex = active ? 0 : -1;
    document.getElementById(tab.getAttribute('aria-controls')).hidden = !active;
    if (active && focus) tab.focus();
  }
  document.getElementById('header-caption').textContent = number === 5 ? 'Document Preparation' : 'Chat Assistant';
  document.dispatchEvent(new CustomEvent('workshopchange', {detail: number}));
}
workshopTabs.forEach(tab => tab.addEventListener('click', () => {
  const number = Number(tab.id.slice(-1));
  location.hash = `workshop-${number}`;
  selectWorkshop(number);
}));
document.querySelector('.workshop-tabs').addEventListener('keydown', event => {
  if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
  event.preventDefault();
  const number = event.key === 'Home' || event.key === 'ArrowLeft' ? 4 : 5;
  location.hash = `workshop-${number}`;
  selectWorkshop(number, true);
});
window.addEventListener('hashchange', () => selectWorkshop(location.hash === '#workshop-5' ? 5 : 4));
selectWorkshop(location.hash === '#workshop-5' ? 5 : 4);
