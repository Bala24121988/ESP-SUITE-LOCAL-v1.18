'use strict';
const button = document.querySelector('#device-action');
const statusText = document.querySelector('#device-status');
const enrolling = location.pathname === '/device/enroll';
const invitation = location.hash.slice(1);
history.replaceState(null, '', location.pathname);
async function post(path, fields) {
  const response = await fetch('/device/' + path, {method:'POST', body:new URLSearchParams(fields), credentials:'same-origin'});
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}
button.addEventListener('click', async () => {
  button.disabled = true;
  try {
    if (!window.PublicKeyCredential || !PublicKeyCredential.parseCreationOptionsFromJSON)
      throw new Error('Use a current version of Edge or Chrome with Windows Hello configured.');
    if (enrolling && !invitation) throw new Error('Open the complete invitation link supplied by your administrator.');
    const options = await post('begin', {invitation: enrolling ? invitation : ''});
    const publicKey = enrolling ? PublicKeyCredential.parseCreationOptionsFromJSON(options.publicKey)
                                : PublicKeyCredential.parseRequestOptionsFromJSON(options.publicKey);
    const credential = enrolling ? await navigator.credentials.create({publicKey}) : await navigator.credentials.get({publicKey});
    const result = await post('finish', {response: JSON.stringify(credential.toJSON())});
    if (result.registered) {
      statusText.textContent = 'Registration received. Your administrator must approve this PC and network before you sign in.';
    } else location.replace('/login');
  } catch (error) {
    statusText.textContent = error.name === 'NotAllowedError' ? 'Windows Hello was cancelled or unavailable on this device.' : error.message;
    button.disabled = false;
  }
});
