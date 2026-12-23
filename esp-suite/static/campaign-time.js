'use strict';

const browserZone = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
const localFormat = new Intl.DateTimeFormat('en-GB', {
  timeZone: browserZone, day: 'numeric', month: 'short', year: 'numeric',
  hour: '2-digit', minute: '2-digit', timeZoneName: 'short'
});

for (const time of document.querySelectorAll('.campaign-time time')) {
  if (browserZone === 'UTC') continue;
  const utc = document.createElement('small');
  utc.textContent = time.textContent;
  time.textContent = localFormat.format(new Date(time.dateTime));
  time.after(utc);
}

// Populate the full list only for opened dialogs on long campaign pages.
const zones = JSON.parse(document.querySelector('#campaign-zones')?.content.textContent || '[]');
let localZone = browserZone;
if (browserZone !== 'UTC' && !zones.includes(browserZone)) {
  // Browser and server time zone databases may use different names for the same city.
  localZone = zones.find(zone => {
    try {
      return new Intl.DateTimeFormat('en', {timeZone: zone}).resolvedOptions().timeZone === browserZone;
    } catch {
      return false;
    }
  }) || 'UTC';
}
if (browserZone === 'Asia/Calcutta' && zones.includes('Asia/Kolkata')) localZone = 'Asia/Kolkata';
for (const select of document.querySelectorAll('.campaign-delivery select[name="time_zone"]')) {
  if (localZone !== 'UTC') {
    select.prepend(new Option(localZone.replaceAll('_', ' ') + ' (local)', localZone, true, true));
  }
  const details = select.closest('details');
  details.addEventListener('toggle', () => {
    const options = document.createDocumentFragment();
    for (const zone of zones) {
      if (zone !== localZone && zone !== 'UTC') {
        options.append(new Option(zone.replaceAll('_', ' '), zone));
      }
    }
    select.append(options);
  }, {once: true});
}
