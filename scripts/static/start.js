// Remove credentials before loading modules or making subsequent requests.
{
  const url=new URL(location.href);
  const param=url.searchParams.get("lang");
  const requested=param==="zh"?"zh-CN":param;
  const supported=lang=>lang==="zh-CN"||lang==="en";
  let language,theme;
  try{language=JSON.parse(localStorage.getItem("texview.2.language"))}catch{}
  if(supported(requested)){
    language=requested;
    try{localStorage.setItem("texview.2.language",JSON.stringify(language))}catch{}
  }
  if(["token","ticket","lang"].some(key=>url.searchParams.has(key))){
    for(const key of ["token","ticket","lang"])url.searchParams.delete(key);
    history.replaceState(history.state,"",url);
  }
  const preferred=(navigator.languages||[navigator.language]).find(name=>/^(zh|en)(-|$)/i.test(name));
  document.documentElement.lang=supported(language)?language:/^zh/i.test(preferred)?"zh-CN":"en";
  try{theme=JSON.parse(localStorage.getItem("texview.2.theme"))}catch{}
  document.documentElement.dataset.theme=theme||(matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light");
}
