const board = document.querySelector('#desk-room-board');
const filter = document.querySelector('#desk-filter');
const button = document.querySelector('#refresh-desk-rooms');
const message = document.querySelector('#desk-refresh-message');
const rows = board.querySelectorAll('tr[data-room]');
const counts = board.querySelectorAll('[data-count]');

function filterRooms() {
  for (const row of rows) {
    row.hidden = filter.value !== '' && row.dataset.status !== filter.value;
  }
}

filter.addEventListener('change', filterRooms);
button.addEventListener('click', async function () {
  button.disabled = true;
  message.textContent = 'Refreshing…';
  try {
    const response = await fetch(board.dataset.url, {cache: 'no-store'});
    if (response.redirected || !response.ok) {
      message.textContent = 'Could not refresh. Check that you are still signed in.';
      return;
    }
    const data = await response.json();
    for (const room of data.rooms) {
      const row = board.querySelector('tr[data-room="' + room.id + '"]');
      if (row) {
        row.dataset.status = room.status;
        row.querySelector('.desk-state').textContent = room.label;
      }
    }
    for (const count of counts) {
      count.textContent = data.counts[count.dataset.count];
    }
    document.querySelector('#desk-date').textContent = data.today;
    filterRooms();
    message.textContent = 'Room status updated.';
  } catch (error) {
    message.textContent = 'Could not refresh. The previous room status is still shown.';
  } finally {
    button.disabled = false;
  }
});

document.querySelector('#desk-filter-group').hidden = false;
button.hidden = false;
