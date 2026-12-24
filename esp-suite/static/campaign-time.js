'use strict';

const browserZone = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
const logFormat = new Intl.DateTimeFormat('en-GB', {
  timeZone: browserZone, day: 'numeric', month: 'short', year: 'numeric',
  hour: '2-digit', minute: '2-digit', timeZoneName: 'short'
});
for (const time of document.querySelectorAll('.campaign-log time')) {
  time.textContent = logFormat.format(new Date(time.dateTime));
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
const displayedZones = new Map();
const storageKey = key => 'esp.campaign.zone.' + key;

for (const time of document.querySelectorAll('.campaign-time time')) {
  const key = time.parentElement.dataset.zoneKey;
  const instant = new Date(time.dateTime);
  let zone = browserZone;
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey(key)));
    if (saved && (saved.zone === 'UTC' || zones.includes(saved.zone))) {
      // Ignore failed submissions and schedules changed on another device.
      const parts = new Intl.DateTimeFormat('en-GB', {
        timeZone: saved.zone, year: 'numeric', month: '2-digit', day: '2-digit',
        hour: '2-digit', minute: '2-digit', hourCycle: 'h23'
      }).formatToParts(instant);
      const p = Object.fromEntries(parts.map(part => [part.type, part.value]));
      if ([p.year, p.month, p.day].join('-') + 'T' + p.hour + ':' + p.minute === saved.wall) {
        zone = saved.zone;
        displayedZones.set(key, zone);
      }
    }
  } catch { /* Browser storage or the selected zone may be unavailable. */ }
  const india = zone === 'Asia/Kolkata' || zone === 'Asia/Calcutta';
  const format = new Intl.DateTimeFormat('en-GB', {
    timeZone: zone, day: 'numeric', month: 'short', year: 'numeric',
    hour: '2-digit', minute: '2-digit', timeZoneName: india ? undefined : 'short'
  });
  time.textContent = format.format(instant) + (india ? ' IST' : '');
}

for (const select of document.querySelectorAll('.campaign-delivery select[name="time_zone"]')) {
  const key = select.dataset.zoneKey;
  const chosen = displayedZones.get(key) || localZone;
  if (localZone !== 'UTC') {
    select.prepend(new Option(localZone.replaceAll('_', ' ') + ' (local)', localZone));
  }
  if (chosen !== localZone && chosen !== 'UTC') {
    select.prepend(new Option(chosen.replaceAll('_', ' '), chosen));
  }
  select.value = chosen;
  select.form.addEventListener('submit', () => {
    const wall = select.form.elements.scheduled_at.value;
    try {
      localStorage.setItem(storageKey(key), JSON.stringify({zone: select.value, wall}));
    } catch { /* Scheduling works even when storage is disabled. */ }
  });
  const details = select.closest('details');
  details.addEventListener('toggle', () => {
    const options = document.createDocumentFragment();
    for (const zone of zones) {
      if (zone !== localZone && zone !== chosen && zone !== 'UTC') {
        options.append(new Option(zone.replaceAll('_', ' '), zone));
      }
    }
    select.append(options);
  }, {once: true});
}
