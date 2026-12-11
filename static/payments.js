const counters = document.querySelectorAll('[data-remaining]');

if (counters.length > 0) {
  const ends = new Map();
  for (const counter of counters) {
    ends.set(counter, Date.now() + Number(counter.dataset.remaining) * 1000);
  }

  function show(seconds) {
    const minutes = Math.floor(seconds / 60);
    return minutes + ':' + String(seconds % 60).padStart(2, '0');
  }

  function tick() {
    let running = false;
    for (const [counter, end] of ends) {
      const left = Math.max(0, Math.round((end - Date.now()) / 1000));
      counter.textContent = show(left);
      if (left > 0) {
        running = true;
      }
    }
    // At zero the counter simply stops. The page is left alone: the order is
    // already expired on the server, and the next load will show that state.
    if (running) {
      window.setTimeout(tick, 500);
    }
  }

  tick();
}
