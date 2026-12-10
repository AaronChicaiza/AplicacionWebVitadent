document.addEventListener('DOMContentLoaded', () => {
  const input = document.getElementById('id_foto');
  const preview = document.getElementById('foto-vista-previa');
  const placeholder = document.getElementById('foto-sin-imagen');
  if (!input || !preview) return;
  let objectUrl;
  input.addEventListener('change', () => {
    if (objectUrl) URL.revokeObjectURL(objectUrl);
    const file = input.files[0];
    if (!file) return;
    if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type) || file.size > 2 * 1024 * 1024) {
      input.value = '';
      if (window.Swal) window.Swal.fire({icon: 'error', title: 'Imagen no válida', text: 'Elige una foto JPG, PNG o WebP de hasta 2 MB.'});
      return;
    }
    objectUrl = URL.createObjectURL(file);
    preview.src = objectUrl;
    preview.hidden = false;
    if (placeholder) placeholder.hidden = true;
  });
});
