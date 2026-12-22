const form = document.querySelector('#workspace-onboarding');
if (form) {
  const steps = Array.from(form.children).filter(el => el.tagName === 'FIELDSET');
  let index = 0;
  const meter = document.querySelector('#setup-meter');
  meter.hidden = false;
  const progress = meter.querySelector('progress');
  progress.max = steps.length;
  function show(step, moveFocus = true) {
    index = step;
    if (step === 2 || step === 3) {
      const icon = form.querySelector('#brand-icon');
      form.querySelector('#brand-name').textContent = form.elements.namedItem('name').value;
      let domain = '';
      try { domain = new URL(form.elements.namedItem('website').value).hostname; } catch {}
      if (domain && domain !== icon.dataset.domain) {
        icon.hidden = true;
        icon.onload = () => { icon.hidden = false; };
        icon.onerror = () => { icon.hidden = true; };
        icon.src = 'https://www.google.com/s2/favicons?sz=128&domain=' + encodeURIComponent(domain);
      }
      if (!domain) { icon.removeAttribute('src'); icon.hidden = true; }
      icon.dataset.domain = domain;
    }
    steps.forEach((el, i) => { el.hidden = i !== step; });
    progress.value = step + 1;
    meter.querySelector('#setup-step').textContent = `Step ${step + 1} of ${steps.length}`;
    if (moveFocus) steps[step].querySelector('h2').focus();
  }
  function advance() {
    for (const field of steps[index].querySelectorAll('input')) {
      if (!field.reportValidity()) return;
    }
    show(index + 1);
  }
  form.querySelectorAll('[data-action]').forEach(button => {
    button.hidden = false;
    button.addEventListener('click', () => {
      if (button.dataset.action === 'back') return show(index - 1);
      if (button.dataset.action === 'skip') {
        steps[index].querySelectorAll('input, select').forEach(input => {
          if (['checkbox', 'radio'].includes(input.type)) input.checked = false;
          else input.value = '';
        });
        if (index === steps.length - 1) return form.requestSubmit();
      }
      advance();
    });
  });
  form.addEventListener('submit', event => {
    if (index < steps.length - 1) { event.preventDefault(); advance(); return; }
    form.querySelector('#setup-progress').hidden = false;
    form.setAttribute('aria-busy', 'true');
    form.querySelector('[type=submit]').disabled = true;
  });
  show(0, false);
}
