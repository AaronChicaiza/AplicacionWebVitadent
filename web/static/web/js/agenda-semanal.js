document.querySelectorAll('.week-agenda-grid').forEach((grid) => {
  // La escala se comparte con las líneas de la cuadrícula y la columna de horas.
  const hourHeight = parseFloat(getComputedStyle(grid).getPropertyValue('--week-hour-height')) || 104;
  grid.style.setProperty('--week-hours', grid.dataset.hours || '12');
  grid.querySelectorAll('.week-appointment').forEach((item) => {
    const top = Number(item.dataset.top);
    const duration = Number(item.dataset.duration);
    if (!Number.isFinite(top) || !Number.isFinite(duration)) return;
    item.classList.toggle('week-appointment--short', duration <= 15);
    item.style.top = `${top * hourHeight / 60}px`;
    item.style.height = `${Math.max(1, duration * hourHeight / 60 - 2)}px`;
  });
});
