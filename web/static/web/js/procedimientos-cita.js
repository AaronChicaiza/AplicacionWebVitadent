(() => {
  document.querySelectorAll('.doctor-alert').forEach(notice => {
    if (!window.Swal) return;
    const type = notice.dataset.type.split(' ')[0];
    window.Swal.fire({toast: true, position: 'top-end', icon: type === 'success' ? 'success' : type === 'error' ? 'error' : 'info', title: notice.textContent.trim(), showConfirmButton: false, timer: 4500, timerProgressBar: true});
    notice.hidden = true;
  });
  document.querySelectorAll('form[data-confirm-action]').forEach(actionForm => {
    actionForm.addEventListener('submit', async event => {
      if (!window.Swal || actionForm.dataset.confirmed === 'true' || !actionForm.checkValidity()) return;
      event.preventDefault();
      const result = await window.Swal.fire({title: actionForm.dataset.confirmAction, icon: 'question', showCancelButton: true, confirmButtonText: 'Sí, guardar', cancelButtonText: 'Volver', confirmButtonColor: '#087e85'});
      if (result.isConfirmed) {actionForm.dataset.confirmed = 'true'; actionForm.requestSubmit();}
    });
  });
  const form = document.getElementById('form-procedimientos');
  const search = document.getElementById('buscar-tratamiento');
  if (search) {
    const cards = [...document.querySelectorAll('.procedures-card')];
    const clear = document.getElementById('limpiar-busqueda');
    const count = document.getElementById('resultado-busqueda');
    const empty = document.getElementById('sin-resultados-tratamiento');
    const filter = () => {
      const query = search.value.trim().toLocaleLowerCase('es');
      let visible = 0;
      cards.forEach(card => {
        const matches = card.querySelector('h3').textContent.toLocaleLowerCase('es').includes(query);
        card.hidden = !matches;
        if (matches) visible += 1;
      });
      clear.hidden = !query;
      count.textContent = query ? `${visible} ${visible === 1 ? 'tratamiento encontrado' : 'tratamientos encontrados'}` : `${cards.length} tratamientos disponibles`;
      empty.hidden = visible !== 0;
    };
    search.addEventListener('input', filter);
    clear.addEventListener('click', () => { search.value = ''; search.focus(); filter(); });
    filter();
  }
  if (!form) return;
  const money = value => '$' + value.toFixed(2);
  const update = () => {
    let total = 0;
    form.querySelectorAll('.quantity-control').forEach(control => {
      const input = control.querySelector('input');
      const quantity = Math.max(0, Math.min(99, Number.parseInt(input.value, 10) || 0));
      const subtotal = quantity * Number(control.dataset.price);
      control.closest('.procedures-option').querySelector('.procedures-subtotal').textContent = money(subtotal);
      total += subtotal;
    });
    document.getElementById('total-procedimientos').textContent = money(total);
  };
  form.addEventListener('click', event => {
    const button = event.target.closest('button[data-step]');
    if (!button) return;
    const input = button.parentElement.querySelector('input');
    input.value = Math.max(0, Math.min(99, (Number.parseInt(input.value, 10) || 0) + Number(button.dataset.step)));
    update();
  });
  form.addEventListener('input', update);
  form.addEventListener('change', event => {
    if (event.target.matches('.quantity-control input')) {
      event.target.value = Math.max(0, Math.min(99, Number.parseInt(event.target.value, 10) || 0));
      update();
    }
  });
  update();
})();
