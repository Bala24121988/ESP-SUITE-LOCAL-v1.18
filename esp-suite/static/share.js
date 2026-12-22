'use strict';
// Copy buttons in the Share and Google Sheets dialogs. Without scripts the fields stay selectable.
(() => {
  document.addEventListener('click', async (event) => {
    const button = event.target.closest('[data-copy]');
    if (!button) return;
    const field = document.getElementById(button.dataset.copy);
    if (!field) return;
    let copied = false;
    try {
      await navigator.clipboard.writeText(field.value);
      copied = true;
    } catch (error) {
      field.select();
      copied = document.execCommand && document.execCommand('copy');
    }
    const label = button.textContent;
    button.textContent = copied ? 'Copied' : 'Press Ctrl+C';
    setTimeout(() => { button.textContent = label; }, 1600);
  });
  document.addEventListener('focusin', (event) => {
    if (event.target.matches('.copy-row input, .copy-row textarea')) event.target.select();
  });
  // Close an open export menu when clicking elsewhere.
  document.addEventListener('click', (event) => {
    document.querySelectorAll('details.export-menu[open]').forEach((menu) => {
      if (!menu.contains(event.target)) menu.open = false;
    });
  });
})();
