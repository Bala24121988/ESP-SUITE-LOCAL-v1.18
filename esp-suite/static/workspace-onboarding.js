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
  const detailsError = form.querySelector('#setup-check-error');
  let checking = false;
  function checkField(field) {
    let message = '';
    if (field.name === 'phone') {
      const digits = field.value.replace(/[^0-9]/g, '').length;
      if (!/^[+0-9][0-9 ().-]{5,30}$/.test(field.value.trim()) || digits < 7 || digits > 15)
        message = 'Enter a phone number with 7 to 15 digits.';
    }
    if (field.name === 'confirm' && field.value !== form.elements.password.value)
      message = 'The passwords must match.';
    field.setCustomValidity(message);
    return field.reportValidity();
  }
  function details() {
    const data = new URLSearchParams();
    for (const field of steps[0].querySelectorAll('input[name]')) {
      if (field.type === 'password' || (field.type === 'checkbox' && !field.checked)) continue;
      data.append(field.name, field.value);
    }
    return data;
  }
  async function advance() {
    if (checking) return;
    for (const field of steps[index].querySelectorAll('input, select, textarea')) {
      if (!checkField(field)) return;
    }
    if (index === 0) {
      const data = details();
      const next = steps[0].querySelector('[data-action=next]');
      checking = true;
      next.disabled = true;
      detailsError.hidden = true;
      try {
        const response = await fetch('/signup/check', {method: 'POST', body: data, credentials: 'same-origin'});
        if (response.status !== 204) {
          detailsError.textContent = response.status === 400 ? await response.text() : 'Could not check your details. Please try again.';
          detailsError.hidden = false;
          return;
        }
        if (details().toString() !== data.toString() || !Array.from(steps[0].querySelectorAll('input')).every(checkField)) return;
      } catch {
        detailsError.textContent = 'Could not check your details. Please try again.';
        detailsError.hidden = false;
        return;
      } finally {
        checking = false;
        next.disabled = false;
      }
    }
    show(index + 1);
  }
  form.addEventListener('input', event => {
    event.target.setCustomValidity?.('');
    if (event.target.name === 'password') form.elements.confirm.setCustomValidity('');
    detailsError.hidden = true;
  });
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
    if (!Array.from(steps[index].querySelectorAll('input')).every(checkField)) {
      event.preventDefault();
      return;
    }
    form.querySelector('#setup-progress').hidden = false;
    form.setAttribute('aria-busy', 'true');
    form.querySelector('[type=submit]').disabled = true;
  });
  show(0, false);
}
