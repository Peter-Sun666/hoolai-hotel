const form = document.querySelector('#room-search');
const button = document.querySelector('#search-button');
const message = document.querySelector('#search-message');
const results = document.querySelector('#search-results');
const stay = document.querySelector('#stay-length');
const link = document.querySelector('#search-link');
const cards = document.querySelectorAll('.room-card');
const reserveForms = document.querySelectorAll('.reserve-form');

function hideReserveForms() {
  for (const reserveForm of reserveForms) {
    reserveForm.hidden = true;
  }
}

form.addEventListener('input', hideReserveForms);

function reserveButton(reserveForm) {
  return reserveForm.querySelector('button[type="submit"]');
}

function showSubmitting() {
  if (document.querySelector('.submitting-overlay')) return;
  const overlay = document.createElement('div');
  overlay.className = 'submitting-overlay';
  overlay.setAttribute('role', 'status');
  overlay.innerHTML = '<p><strong>Submitting your booking…</strong><br>Please wait and do not click again.</p>';
  document.body.appendChild(overlay);
}

for (const reserveForm of reserveForms) {
  reserveForm.addEventListener('submit', function () {
    const button = reserveButton(reserveForm);
    button.disabled = true;
    button.textContent = 'Reserving…';
    showSubmitting();
  });
}

// Coming back with the Back button must give a usable button again.
window.addEventListener('pageshow', function () {
  for (const reserveForm of reserveForms) {
    const button = reserveButton(reserveForm);
    button.disabled = false;
    button.textContent = 'Reserve this room';
  }
  const overlay = document.querySelector('.submitting-overlay');
  if (overlay) overlay.remove();
});

form.addEventListener('submit', async function (event) {
  event.preventDefault();
  hideReserveForms();
  const guests = form.guests.value;
  const checkIn = form.check_in.value;
  const checkOut = form.check_out.value;
  const query = 'guests=' + guests + '&check_in=' + checkIn + '&check_out=' + checkOut;
  button.disabled = true;
  message.textContent = 'Searching…';
  try {
    const response = await fetch(form.dataset.api + '?' + query);
    const data = await response.json();
    if (!response.ok) {
      message.textContent = data.error;
      return;
    }
    const sameSearch = checkIn === form.check_in.value && checkOut === form.check_out.value && guests === form.guests.value;
    for (const card of cards) {
      card.hidden = !data.room_ids.includes(card.dataset.room);
      card.querySelector('[data-room-left]').textContent = data.left[card.dataset.room];
      card.querySelector('[data-dates-label]').hidden = data.nights === null;
      const reserveForm = card.querySelector('.reserve-form');
      if (reserveForm && !card.hidden && data.nights !== null && sameSearch) {
        reserveForm.check_in.value = checkIn;
        reserveForm.check_out.value = checkOut;
        reserveForm.guests.value = guests;
        reserveForm.hidden = false;
      }
    }
    results.textContent = data.room_ids.length === 0 && data.nights !== null
      ? 'No room is available for the whole stay. Try other dates or room types.'
      : data.room_ids.length + ' matching room type(s).';
    stay.textContent = data.nights === null ? '' : data.nights + (data.nights === 1 ? ' night' : ' nights');
    link.href = form.action + '?' + query;
    link.hidden = false;
    message.textContent = '';
  } catch (error) {
    message.textContent = 'Could not load rooms. Your last results are still here. Try again.';
  } finally {
    button.disabled = false;
  }
});
