// Ticket 085: an app that was installed when its start address was still "/" goes on to the app. A file of its own,
// because the page's security policy allows no script inside the page.
if (navigator.standalone === true || matchMedia("(display-mode: standalone)").matches) {
  document.documentElement.style.display = "none";
  location.replace("/groups");
}
