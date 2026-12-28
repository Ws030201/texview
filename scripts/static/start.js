// Remove credentials before loading modules or making subsequent requests.
{
  const url = new URL(location.href);
  if (url.searchParams.has("token") || url.searchParams.has("ticket")) {
    url.searchParams.delete("token");
    url.searchParams.delete("ticket");
    history.replaceState(null, "", url);
  }
  let theme;
  try { theme=JSON.parse(localStorage.getItem("texview.2.theme")); }catch{}
  document.documentElement.dataset.theme = theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
}
