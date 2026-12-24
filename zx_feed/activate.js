(()=>{
const el=q=>document.querySelector(q), msg=t=>el('#notice').textContent=t;
const form=el('form'), input=el('#activation'), submit=el('form button'), copy=el('#copyPair');
let nonce,busy=false,timer,redirect;
const phases={
 checking:['正在核對版本','已通過授權，正在確認本機核心。'],
 downloading:['正在下載 AI 管家','正在下載正式版並驗證內容，請保持網路連線。'],
 starting:['正在啟動 AI 管家','即將開啟對話畫面。'],
 ready:['AI 管家已啟動','可使用自己的 ChatGPT 帳號登入。'],
 failed:['安裝尚未完成','授權已保留。請確認網路及可用空間後重試，無須再次輸入授權碼。'],
 ineligible:['無法取得核心','請聯絡智新科技核對下載資格。'],
 waiting:['正在準備','管家即將開始安裝。']
};
copy.onclick=async()=>{
 const label=copy.textContent;
 try{await navigator.clipboard.writeText(el('#pair').textContent);copy.textContent='已複製 ✓'}
 catch{
  const range=document.createRange();range.selectNodeContents(el('#pair'));
  const sel=window.getSelection();sel.removeAllRanges();sel.addRange(range);copy.textContent='已選取，請手動複製'
 }
 setTimeout(()=>{copy.textContent=label},1800)
};
function later(delay){clearTimeout(timer);timer=setTimeout(load,delay)}
async function load(){
 clearTimeout(timer);
 try{
  const r=await fetch('status',{cache:'no-store'});
  if(!r.ok)throw Error();
  const s=await r.json(), v=s.license, live=!!v.usable;
  nonce=s.nonce;
  el('#pair').textContent=s.device?s.device.match(/.{4}/g).join(' '):'無法識別';
  copy.disabled=!s.device;
  form.hidden=!s.device||live;
  el('#account').hidden=!s.paired;
  el('#guide').hidden=!live;
  el('#badge').classList.toggle('good',live);
  el('#badge').textContent=!s.device?'無法辨識':!s.paired?'待授權':v.status==='revoked'?'已停用':!live?'待驗證':s.ready?'已啟用':'已授權';
  submit.disabled=input.disabled=!s.configured||!s.device||live;
  if(s.paired){
   const dt=t=>new Date(t*1000).toLocaleString('zh-TW',{timeZone:'Asia/Taipei'});
   const name={trial:'7 天試用',permanent:'永久使用',annual:'一年期'}[v.plan];
   el('#current').textContent=[name,v.expires?(v.plan==='permanent'?'維護至 ':'使用至 ')+dt(v.expires):'',
    v.status==='paused'?'更新已暫停':'',v.checked?'上次確認 '+dt(v.checked):'',
    v.due?'下次確認 '+dt(v.due):'',v.cutoff?'最晚可用至 '+dt(v.cutoff):'',v.error].filter(Boolean).join(' · ')
  }
  msg(!s.device?'請聯絡智新確認主機識別。':!s.configured?'請聯絡智新核對站台設定。':
   v.status==='revoked'?'本機授權已移轉或撤銷。請聯絡智新科技。':live?'已完成本機配對。':
   s.paired?'請先確認授權狀態。換機或重發時才需新碼。':'請將這 20 碼交給智新科技，再貼上收到的一次性授權碼。');
  if(live){
   const phase=s.ready?'ready':s.phase==='ready'?'starting':s.phase;
   const [title,desc]=phases[phase]||phases.waiting;
   el('#step').textContent=title;
   el('#progress').textContent='正式版 '+s.release+' · '+desc;
   el('#retry').hidden=phase!=='failed';
   el('#open').hidden=!s.ready;
   if(s.ready&&!location.pathname.endsWith('/manage')&&!redirect)redirect=setTimeout(()=>location.replace('./'),900);
   if(!s.ready)later(phase==='failed'||phase==='ineligible'?15000:1500)
  }
 }catch{msg('狀態暫時無法讀取，正在重新連線。');later(5000)}
}
async function post(path,body={}){
 if(busy)return;
 busy=true; clearTimeout(timer);
 submit.disabled=el('#check').disabled=el('#retry').disabled=true;
 msg(path==='activate'?'正在驗證授權…':'正在核對…');
 try{
  const r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json','X-ZX-Nonce':nonce},body:JSON.stringify(body)});
  if(path==='activate')input.value='';
  await load();
  if(!r.ok)msg(r.status===429?'請稍候 30 秒再試。':path==='activate'&&[400,403].includes(r.status)?
    '請核對這台主機的最新授權碼，須在 15 分鐘內使用一次。':'驗證未完成，請先核對目前狀態及網路。')
 }catch{msg('連線中斷，正在重新核對。');later(3000)}
 finally{busy=false;el('#check').disabled=el('#retry').disabled=false;if(!form.hidden)submit.disabled=false}
}
form.onsubmit=ev=>{
 ev.preventDefault();
 const code=input.value.replace(/[\s-]/g,'').toUpperCase();
 if(!/^[A-Z2-7]{24}$/.test(code)){
  msg(code.length===20?'這是配對碼，請貼上智新提供的 24 碼授權碼。':'請確認授權碼為 24 碼，可含連字號。');input.select();return
 }
 post('activate',{code})
};
el('#check').onclick=()=>post('refresh');
el('#retry').onclick=()=>post('retry');
load()
})();
