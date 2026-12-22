'use strict';
// Reads a chosen CSV file into the paste box so it is imported through the same reviewed form.
(() => {
  const picker = document.getElementById('import-file');
  const box = document.getElementById('import-csv');
  const status = document.getElementById('import-file-status');
  if (!picker || !box || !status || !window.FileReader) return;
  picker.closest('.file-pick').hidden = false;
  const limit = Number(box.getAttribute('maxlength')) || 12000;
  picker.addEventListener('change', () => {
    const file = picker.files && picker.files[0];
    if (!file) return;
    if (file.size > limit * 4) {
      status.textContent = 'This file is too large. Import up to 200 contacts at a time.';
      picker.value = '';
      return;
    }
    const reader = new FileReader();
    reader.addEventListener('load', () => {
      const text = String(reader.result || '').replace(/^\uFEFF/, '').replace(/\r\n?/g, '\n').trim();
      if (text.length > limit) {
        status.textContent = 'This file is too large. Import up to 200 contacts at a time.';
      } else {
        box.value = text;
        const rows = text ? text.split('\n').filter((line) => line.trim()).length : 0;
        status.textContent = `${file.name} loaded · ${rows} ${rows === 1 ? 'row' : 'rows'}. Review, then import.`;
        box.focus();
      }
      picker.value = '';
    });
    reader.addEventListener('error', () => { status.textContent = 'The file could not be read.'; });
    reader.readAsText(file);
  });
})();
