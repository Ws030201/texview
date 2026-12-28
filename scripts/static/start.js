// Remove credentials before loading modules or making subsequent requests.
{
  const url = new URL(location.href);
  if (url.searchParams.has("token") || url.searchParams.has("ticket")) {
    url.searchParams.delete("token");
    url.searchParams.delete("ticket");
    history.replaceState(null, "", url);
  }
  let language;
  const requested=url.searchParams.get("lang");
  try{language=JSON.parse(localStorage.getItem("texview.2.language"))}catch{}
  if(requested==="en"||requested==="zh-CN"){
    language=requested;
    try{localStorage.setItem("texview.2.language",JSON.stringify(requested))}catch{}
    url.searchParams.delete("lang");history.replaceState(null,"",url);
  }
  document.documentElement.lang=(language==="en"||(!language&&navigator.language?.startsWith("en")))?"en":"zh-CN";
  let theme;
  try { theme=JSON.parse(localStorage.getItem("texview.2.theme")); }catch{}
  document.documentElement.dataset.theme = theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
}
