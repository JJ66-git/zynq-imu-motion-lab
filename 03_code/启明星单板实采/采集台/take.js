"use strict";
(async()=>{
  const id=new URLSearchParams(location.search).get("trial");
  if(!id||!/^[0-9_]+(pan|still|digit)$/.test(id))return;
  try{
    const response=await fetch("/api/trial/"+id+"/csv");
    if(!response.ok)throw Error("无法打开所选记录");
    const target=id.endsWith("_digit")?"toDigits":"toCamera";
    document.getElementById(target).click();
    const file=new File([await response.blob()],id+".csv",{type:"text/csv"});
    const data=new DataTransfer();data.items.add(file);
    const input=document.getElementById("file");input.files=data.files;
    input.dispatchEvent(new Event("change",{bubbles:true}));
  }catch(error){document.getElementById("status").textContent=error.message;}
})();
