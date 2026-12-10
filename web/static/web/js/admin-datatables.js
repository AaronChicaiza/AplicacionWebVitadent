document.addEventListener('DOMContentLoaded', function () {
  const mobilePanel = window.matchMedia('(max-width: 850px)');
  const collapseMobileMenu = () => {
    if (!mobilePanel.matches) return;
    document.querySelector('.page-container')?.classList.add('sbar_collapsed');
    document.querySelector('.nav-btn')?.setAttribute('aria-expanded', 'false');
    document.querySelector('.sidebar-menu')?.setAttribute('aria-hidden', 'true');
  };
  collapseMobileMenu();
  mobilePanel.addEventListener('change', collapseMobileMenu);
  const horariosSugeridos = document.getElementById('horarios-sugeridos');
  if (horariosSugeridos) {
    for (let minutoDelDia = 8 * 60; minutoDelDia <= 20 * 60; minutoDelDia += 15) {
      const option = document.createElement('option');
      option.value = String(Math.floor(minutoDelDia / 60)).padStart(2, '0') + ':' + String(minutoDelDia % 60).padStart(2, '0');
      horariosSugeridos.appendChild(option);
    }
  }
  document.querySelectorAll('.admin-time-input').forEach(function (field) {
    field.addEventListener('input', function () {
      const compacta = field.value.replace(/\D/g, '');
      if (/^\d{4}$/.test(compacta)) field.value = compacta.slice(0, 2) + ':' + compacta.slice(2);
      field.setCustomValidity('');
    });
    field.addEventListener('blur', function () {
      const valida = /^(?:[01]\d|2[0-3]):[0-5]\d$/.test(field.value);
      field.setCustomValidity(field.value && !valida ? 'Escribe la hora en formato de 24 horas, por ejemplo 09:15.' : '');
    });
  });

  if (window.jQuery && window.Swal) {
    window.jQuery(function ($) {
      const notices = $('.admin-notification');
      if (!notices.length) return;
      const toast = window.Swal.mixin({
        toast: true,
        position: 'top-end',
        showConfirmButton: false,
        timer: 4200,
        timerProgressBar: true,
        didOpen: function (element) {
          element.addEventListener('mouseenter', window.Swal.stopTimer);
          element.addEventListener('mouseleave', window.Swal.resumeTimer);
        }
      });
      notices.each(function () {
        const notice = $(this);
        const type = (notice.data('message-type') || 'info').split(' ')[0];
        const message = $.trim(notice.text());
        const lowerMessage = message.toLocaleLowerCase('es');
        let title = 'Información';
        let icon = 'info';
        let iconColor;
        if (type === 'success') {
          icon = 'success';
          iconColor = '#218838';
          if (/actualiz|guardaron/.test(lowerMessage)) title = 'Actualizado exitosamente';
          else if (/eliminó/.test(lowerMessage)) title = 'Eliminado exitosamente';
          else if (/registr|cread|creó|guardó/.test(lowerMessage)) title = 'Registrado exitosamente';
          else title = 'Operación realizada exitosamente';
        } else if (type === 'error') {
          title = 'No se pudo completar';
          icon = 'error';
          iconColor = '#c83e45';
        } else if (type === 'warning') {
          title = 'Revisa esta acción';
          icon = 'warning';
          iconColor = '#d08a18';
        }
        toast.fire({ icon: icon, iconColor: iconColor, title: title, text: message });
        notice.attr('hidden', 'hidden');
      });
    });
  }

  const language = {
    emptyTable: 'No hay registros para mostrar',
    info: 'Mostrando _START_ a _END_ de _TOTAL_ registros',
    infoEmpty: 'Mostrando 0 registros',
    infoFiltered: '(filtrado de _MAX_ registros)',
    lengthMenu: 'Mostrar _MENU_ registros',
    loadingRecords: 'Cargando…',
    processing: 'Procesando…',
    search: 'Buscar:',
    zeroRecords: 'No se encontraron coincidencias',
    paginate: { first: 'Primera', last: 'Última', next: 'Siguiente', previous: 'Anterior' },
    aria: { sortAscending: ': ordenar ascendente', sortDescending: ': ordenar descendente' },
    buttons: { copyTitle: 'Copiado', copySuccess: { 1: 'Se copió una fila', _: 'Se copiaron %d filas' } }
  };

  document.querySelectorAll('table[data-datatable]').forEach(function (table) {
    if (!window.DataTable) return;
    // DataTables crea su propio colgroup: no conservar otro con columnas vacías.
    table.querySelectorAll(':scope > colgroup').forEach(group => group.remove());
    const emptyRow = table.querySelector('tbody tr:only-child td[colspan]');
    if (emptyRow) emptyRow.closest('tr').remove();
    const actionColumn = Number(table.dataset.actionColumn || -1);
    const labels = [...table.querySelectorAll('thead th')].map(cell => cell.textContent.trim());
    const labelRows = () => table.querySelectorAll('tbody tr').forEach(row => {
      [...row.cells].forEach((cell, index) => {
        if (!cell.hasAttribute('colspan')) cell.dataset.label = labels[index] || '';
      });
    });
    const exportOptions = { columns: function (index) { return index !== actionColumn; } };
    const buttons = table.dataset.export === 'none' ? [] : [
      { extend: 'copyHtml5', text: 'Copiar', exportOptions: exportOptions },
      { extend: 'csvHtml5', text: 'CSV', exportOptions: exportOptions },
      { extend: 'excelHtml5', text: 'Excel', exportOptions: exportOptions },
      { extend: 'pdfHtml5', text: 'PDF', orientation: 'landscape', pageSize: 'A4', exportOptions: exportOptions }
    ];
    new DataTable(table, {
      pageLength: 10,
      lengthMenu: [10, 25, 50, 100],
      order: [],
      autoWidth: false,
      scrollX: false,
      drawCallback: labelRows,
      columnDefs: actionColumn >= 0 ? [{ targets: actionColumn, orderable: false, searchable: false }] : [],
      language: language,
      layout: {
        topStart: {
          buttons: buttons
        },
        topEnd: 'search',
        bottomStart: 'info',
        bottomEnd: 'paging'
      }
    });
    // Un solo scroll contiene la tabla completa, sin clonar y desalinear cabeceras.
    const scroller = document.createElement('div');
    scroller.className = 'datatable-scroll';
    scroller.tabIndex = 0;
    scroller.setAttribute('role', 'region');
    scroller.setAttribute('aria-label', 'Tabla de registros; desplazamiento horizontal');
    table.parentNode.insertBefore(scroller, table);
    scroller.appendChild(table);
  });

  document.querySelectorAll('[data-open-crud]').forEach(function (button) {
    button.addEventListener('click', function () {
      const modalElement = document.getElementById(button.dataset.openCrud);
      if (!modalElement || !window.bootstrap) return;
      const form = modalElement.querySelector('form');
      if (form) {
        form.reset();
        const action = form.querySelector('[name="accion"]');
        const id = form.querySelector('[name="registro_id"]');
        if (action) action.value = 'crear';
        if (id) id.value = '';
      }
      const title = modalElement.querySelector('[data-modal-title]');
      if (title) title.textContent = button.dataset.createTitle || 'Agregar registro';
      window.bootstrap.Modal.getOrCreateInstance(modalElement).show();
    });
  });

  document.addEventListener('click', function (event) {
      const button = event.target.closest('[data-edit-record]');
      if (!button) return;
      const modalElement = document.getElementById(button.dataset.editRecord);
      if (!modalElement || !window.bootstrap) return;
      const form = modalElement.querySelector('form');
      if (!form) return;
      form.reset();
      const action = form.querySelector('[name="accion"]');
      const id = form.querySelector('[name="registro_id"]');
      if (action) action.value = 'editar';
      if (id) id.value = button.dataset.recordId || '';
      Object.keys(button.dataset).forEach(function (key) {
        if (!key.startsWith('record')) return;
        const fieldName = key.slice(6).replace(/^[A-Z]/, function (letter) { return letter.toLowerCase(); });
        const field = form.elements.namedItem(fieldName);
        if (!field) return;
        if (field.type === 'checkbox') field.checked = button.dataset[key] === 'true';
        else field.value = button.dataset[key];
      });
      const title = modalElement.querySelector('[data-modal-title]');
      if (title) title.textContent = button.dataset.editTitle || 'Editar registro';
      window.bootstrap.Modal.getOrCreateInstance(modalElement).show();
  });

  document.addEventListener('submit', function (event) {
      const form = event.target.closest('form[data-delete-confirm]');
      if (!form) return;
      if (form.dataset.confirmed === 'true') return;
      event.preventDefault();
      const submitter = event.submitter;
      const message = form.dataset.deleteConfirm || 'Se eliminará este registro si no tiene información asociada.';
      const confirmed = window.Swal
        ? window.Swal.fire({
            title: '¿Confirmas esta acción?',
            text: message,
            icon: 'warning',
            showCancelButton: true,
            confirmButtonText: 'Continuar',
            cancelButtonText: 'Volver',
            confirmButtonColor: '#a43f36',
            cancelButtonColor: '#536662'
          }).then(function (result) { return result.isConfirmed; })
        : Promise.resolve(window.confirm(message));
      confirmed.then(function (ok) {
        if (!ok) return;
        form.dataset.confirmed = 'true';
        if (submitter) form.requestSubmit(submitter);
        else form.requestSubmit();
      });
  });

  document.querySelectorAll('.admin-crud-form').forEach(function (form) {
    form.querySelectorAll('input:not([type="hidden"]):not([type="checkbox"]), select, textarea').forEach(function (field) {
      field.classList.add(field.tagName === 'SELECT' ? 'form-select' : 'form-control');
    });
  });
});
