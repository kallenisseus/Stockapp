// Global app bootstrap.
// Keep this file syntax-safe across all pages; page-specific scripts live in templates.

document.addEventListener("DOMContentLoaded", () => {
  const currencyDocks = document.querySelectorAll("[data-currency-dock]");

  if (!currencyDocks.length) {
    return;
  }

  document.addEventListener("click", (event) => {
    currencyDocks.forEach((dock) => {
      if (dock.open && !dock.contains(event.target)) {
        dock.open = false;
      }
    });
  });

  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") {
      return;
    }

    currencyDocks.forEach((dock) => {
      dock.open = false;
    });
  });
});
