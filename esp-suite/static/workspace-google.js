const target = document.querySelector('#google-auth');
if (target) {
  const script = document.createElement('script');
  const status = document.querySelector('#google-load-status');
  status.hidden = false;
  status.textContent = 'Loading Google accounts…';
  script.onerror = () => {
    status.textContent = 'Google could not load. Refresh this page or use email below.';
  };
  script.src = 'https://accounts.google.com/gsi/client';
  script.onload = () => {
    google.accounts.id.initialize({
      client_id: target.dataset.client, nonce: target.dataset.nonce,
      callback: response => {
        const form = document.querySelector('#google-response');
        form.elements.credential.value = response.credential;
        form.submit();
      }
    });
    google.accounts.id.renderButton(target, {
      theme: 'outline', size: 'large', width: Math.min(400, target.clientWidth)
    });
    status.hidden = true;
  };
  document.head.append(script);
}
