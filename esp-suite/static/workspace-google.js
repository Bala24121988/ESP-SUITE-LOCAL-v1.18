const target = document.querySelector('#google-auth');
if (target) {
  const script = document.createElement('script');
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
    google.accounts.id.renderButton(target, {theme: 'outline', size: 'large'});
  };
  document.head.append(script);
}
