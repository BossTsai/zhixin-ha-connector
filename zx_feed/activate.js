(()=>{
const el=q=>document.querySelector(q),msg=t=>el('#notice').textContent=t;
let nonce;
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
 el('form').hidden=!s.device||!s.configured;
 msg(!s.device?'讀不到有效的主機識別碼，請聯繫智新確認機型。':!s.configured?'已產生本機配對碼。尚未設定更新站，請由智新安裝人員協助設定站台與公開驗證碼。':s.license?.status==='revoked'?'本機已停止提供 AI 功能。既有 HA 自動化不受影響。':s.paired?'請核對下方授權狀態。只有換機或重發時才需輸入新碼。':'等待授權。請交由智新安裝人員操作。')
}
el('form').onsubmit=async ev=>{
 ev.preventDefault();el('form button').disabled=true;
 try{
  const body=JSON.stringify({code:el('input').value});el('input').value='';msg('驗證中…');
  const r=await fetch('activate',{method:'POST',headers:{'Content-Type':'application/json','X-ZX-Nonce':nonce},body});
  if(r.ok&&(await r.json()).ok)await load();
  else msg([400,403].includes(r.status)?'請核對配對碼、時間及授權碼是否失效或已使用。':'無法驗證，請核對服務狀態與站台設定。')
 }catch{msg('連線失敗，請確認中心是否已完成啟用。')}
 finally{el('form button').disabled=false}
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
