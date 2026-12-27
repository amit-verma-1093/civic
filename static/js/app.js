/**
 * CivicSignal AI - Global UI helpers (mobile sidebar toggle, photo preview, CSRF helper)
 */
document.addEventListener("DOMContentLoaded", () => {
  // Mobile sidebar drawer
  const sidebar = document.getElementById("csSidebar");
  const toggleBtn = document.getElementById("csSidebarToggle");
  const backdrop = document.getElementById("csBackdrop");

  if (toggleBtn && sidebar && backdrop) {
    const closeSidebar = () => {
      sidebar.classList.remove("show");
      backdrop.classList.remove("show");
    };
    toggleBtn.addEventListener("click", () => {
      sidebar.classList.toggle("show");
      backdrop.classList.toggle("show");
    });
    backdrop.addEventListener("click", closeSidebar);
  }

  // Live image preview on Report a Problem form
  const photoInput = document.getElementById("photo");
  const previewWrap = document.getElementById("photoPreviewWrap");
  const previewImg = document.getElementById("photoPreviewImg");
  if (photoInput && previewWrap && previewImg) {
    photoInput.addEventListener("change", () => {
      const file = photoInput.files && photoInput.files[0];
      if (!file) {
        previewWrap.classList.add("d-none");
        previewImg.removeAttribute("src");
        return;
      }
      if (file.size > 5 * 1024 * 1024) {
        alert("Please select an image smaller than 5 MB.");
        photoInput.value = "";
        previewWrap.classList.add("d-none");
        return;
      }
      const reader = new FileReader();
      reader.onload = (e) => {
        previewImg.src = e.target.result;
        previewWrap.classList.remove("d-none");
      };
      reader.readAsDataURL(file);
    });
  }
});

/**
 * Retrieve Flask-WTF CSRF token from <meta name="csrf-token"> for fetch requests.
 */
window.getCsrfToken = function () {
  const meta = document.querySelector('meta[name="csrf-token"]');
  return meta ? meta.getAttribute("content") : "";
};
