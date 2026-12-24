(()=>{
const el=q=>document.querySelector(q),msg=t=>el('#notice').textContent=t;
let nonce;
const form=el('form'),input=el('#activation'),submit=el('form button');
function copyButton(id,source){
 const btn=el(id),label=btn.textContent;
 btn.onclick=async()=>{
  const field=el(source);
  try{await navigator.clipboard.writeText(field.textContent);btn.textContent='已複製 ✓'}
  catch{
   const range=document.createRange();range.selectNodeContents(field);
   const sel=window.getSelection();sel.removeAllRanges();sel.addRange(range);
   btn.textContent='已選取，請手動複製'
  }
  setTimeout(()=>{btn.textContent=label},2000);
 };
}
copyButton('#copyPair','#pair');
copyButton('#copyRepo','#repository');
async function load(){
 const s=await (await fetch('status',{cache:'no-store'})).json();
 el('#pair').textContent=s.device?s.device.match(/.{4}/g).join(' '):'無法識別';
 nonce=s.nonce;
 el('#copyPair').disabled=!s.device;
 el('#account').hidden=!s.paired;
 el('#guide').hidden=!s.repository;
 el('#repository').textContent=s.repository||'';
 const badge=el('#badge');
 badge.classList.toggle('good',!!s.repository);
 badge.textContent=!s.device?'無法辨識':!s.paired?'待授權':s.license.status==='revoked'?'已停用':!s.license.usable?'待驗證':s.repository?'已啟用':'暫停更新';
 if(s.paired){
  const v=s.license,dt=t=>new Date(t*1000).toLocaleString('zh-TW',{timeZone:'Asia/Taipei'});
  const name={permanent:'永久使用',annual:'一年期',trial:'試用'}[v.plan];
  const permanent=v.plan==='permanent',term=permanent?'維護':'使用';
  const status=v.expires?term+(v.expires<=Date.now()/1000?'已到期':'至 '+dt(v.expires)):'不限維護期限';
  const check=!v.checked?'舊版票據，請重新配對':v.overdue?'離線滿 30 天，請重新連線驗證':(permanent?'每 15 天':'每日')+'驗證 · '+(v.due*1000<=Date.now()?'已到驗證時間':'下次 '+dt(v.due))+' · 最晚可用至 '+dt(v.cutoff);
  el('#current').textContent=v.status==='revoked'?'此機授權已失效，AI 功能已停用。請聯絡智新重新配對。':[name,status,v.status==='paused'?'已暫停更新':'',v.usable?'本機可使用':'請確認期限或重新連線',v.checked?'上次確認 '+dt(v.checked):'',check,v.error].filter(Boolean).join(' · ')
 }
 form.hidden=!s.device;
 submit.disabled=input.disabled=!s.configured||!s.device;
 msg(!s.device?'無法辨識這台主機，請聯絡智新科技。':
     !s.configured?'連接器設定不完整，請聯絡智新科技。':
     s.license?.status==='revoked'?'本機授權已移轉或撤銷，請向智新索取新碼。既有 HA 自動化不受影響。':
     s.paired?'已完成配對。只有換機或重發時才需要輸入新碼。':
     '把上方 20 碼配對碼交給智新科技，再將收到的授權碼貼在下方。')
}
form.onsubmit=async ev=>{
 ev.preventDefault();
 if(submit.disabled)return;
 const code=input.value.replace(/[\s-]/g,'').toUpperCase();
 if(!/^[A-Z2-7]{24}$/.test(code)){
  msg(code.length===20?'這是配對碼，請改貼智新提供的 24 碼授權碼。':'請確認授權碼為 24 碼，可直接貼上含連字號的完整授權碼。');
  input.select();return
 }
 submit.disabled=input.disabled=true;msg('正在驗證授權…');
 try{
  const r=await fetch('activate',{method:'POST',headers:{'Content-Type':'application/json','X-ZX-Nonce':nonce},body:JSON.stringify({code})});
  const data=await r.json().catch(()=>({}));
  if(r.ok&&data.ok){
   input.value='';
   try{await load()}catch{msg('已啟用。請重新開啟連接器查看授權狀態。')}
   return
  }
  if(data.error==='code_rejected'||r.status===400){
   input.value='';msg('授權碼未通過。請確認是這台主機的最新授權碼，且未使用、未逾 15 分鐘。')
  }else if(r.status===403)msg('請從 HA 重新開啟連接器後再試。');
  else if(r.status===429)msg('驗證次數過多，請稍後再試。');
  else msg('目前無法向智新確認授權，請稍後再試或聯絡智新科技。')
 }catch{msg('連線中斷，請重新開啟連接器確認授權狀態。')}
 finally{submit.disabled=input.disabled=false}
};
el('#check').onclick=async()=>{
 el('#check').disabled=true;
 try{
 const r=await fetch('refresh',{method:'POST',headers:{'Content-Type':'application/json','X-ZX-Nonce':nonce},body:'{}'});
 await load();msg(r.status===429?'請稍候 30 秒再試。':r.ok&&(await r.json()).ok?'已取得中心回覆，請查看上方授權狀態。':'請核對上次確認時間與授權狀態。')
 }catch{msg('連線失敗，請稍後再試。')}finally{el('#check').disabled=false}
};
load().catch(()=>msg('請從 HA 管理員介面重新開啟。'))
})();
