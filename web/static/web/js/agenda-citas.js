const grid = document.querySelector('.agenda-grid');
if (grid) {
  const doctors = Math.max(1, grid.querySelectorAll('.agenda-doctor').length);
  grid.style.setProperty('--agenda-doctors', String(doctors));
  const hours = Math.max(1, Number(grid.dataset.hours));
  // Una hora compacta mantiene legibles los bloques de 15 minutos.
  const hourSize = 64;
  grid.style.setProperty('--agenda-hour-size', `${hourSize}px`);
  grid.style.setProperty('--agenda-hours', String(hours));
  document.querySelectorAll('.agenda-appointment').forEach((item) => {
    const top = Number(item.dataset.top);
    const duration = Number(item.dataset.duration);
    if (Number.isFinite(top) && Number.isFinite(duration)) {
      item.classList.toggle('agenda-appointment--short', duration <= 15);
      item.style.top = `${Math.max(0, top) * hourSize / 60}px`;
      item.style.height = `${Math.max(1, duration * hourSize / 60 - 2)}px`;
    }
  });
  // Las solicitudes antiguas que coinciden en un profesional comparten el ancho,
  // pero nunca se dibujan una encima de otra.
  document.querySelectorAll('.agenda-lane').forEach((lane) => {
    const citas = [...lane.querySelectorAll('.agenda-appointment')]
      .map((elemento) => ({ elemento, inicio: Number(elemento.dataset.top), fin: Number(elemento.dataset.top) + Number(elemento.dataset.duration) }))
      .filter((cita) => Number.isFinite(cita.inicio) && Number.isFinite(cita.fin))
      .sort((a, b) => a.inicio - b.inicio || a.fin - b.fin);
    let grupo = [];
    let finGrupo = -1;
    const distribuir = () => {
      if (grupo.length < 2) return;
      const columnas = [];
      grupo.forEach((cita) => {
        let columna = columnas.findIndex((fin) => fin <= cita.inicio);
        if (columna < 0) columna = columnas.length;
        columnas[columna] = cita.fin;
        cita.columna = columna;
      });
      grupo.forEach((cita) => {
        const ancho = 100 / columnas.length;
        cita.elemento.style.left = `calc(${cita.columna * ancho}% + 2px)`;
        cita.elemento.style.width = `calc(${ancho}% - 4px)`;
        cita.elemento.style.right = 'auto';
      });
    };
    citas.forEach((cita) => {
      if (cita.inicio >= finGrupo) { distribuir(); grupo = []; finGrupo = -1; }
      grupo.push(cita);
      finGrupo = Math.max(finGrupo, cita.fin);
    });
    distribuir();
  });
}
