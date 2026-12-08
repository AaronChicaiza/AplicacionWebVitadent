(() => {
  const form = document.getElementById('form-procedimientos');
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
