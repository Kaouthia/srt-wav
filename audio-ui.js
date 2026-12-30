(function(){
'use strict';
const NS='http://www.w3.org/2000/svg';
function icon(type){
 const svg=document.createElementNS(NS,'svg');svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('fill','none');svg.setAttribute('stroke','currentColor');svg.setAttribute('stroke-width','2');svg.setAttribute('stroke-linecap','round');svg.setAttribute('stroke-linejoin','round');svg.setAttribute('aria-hidden','true');svg.classList.add('ui-icon');
 const paths={download:['M12 3v12','m6 9 6 6 6-6','M4 16v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4'],play:['M8 5l12 7-12 7z'],pause:['M9 5v14','M15 5v14'],close:['m6 6 12 12','M18 6 6 18'],check:['m5 12 4 4L19 6']};
 for(const d of paths[type]||[]){const p=document.createElementNS(NS,'path');p.setAttribute('d',d);if(type==='play')p.setAttribute('fill','currentColor');svg.append(p)}
 return svg;
}
function download(label,url,description){
 const a=document.createElement('a');a.className='button secondary download-link';a.href=url;a.append(icon('download'),document.createTextNode(label));if(description)a.setAttribute('aria-label',description);return a;
}
function addDownloadIcon(element){element.classList.add('download-link');element.prepend(icon('download'))}
function fmt(t){if(!Number.isFinite(t))return '—:—';t=Math.max(0,Math.floor(t));const h=Math.floor(t/3600),m=Math.floor(t%3600/60),s=String(t%60).padStart(2,'0');return (h?h+':'+String(m).padStart(2,'0'):m)+':'+s}
let playing=null;
const cache=new Map(),requests=[];
let inFlight=0;
function runRequests(){
 while(inFlight<3&&requests.length){const item=requests.shift();inFlight++;fetch(item.url).then(r=>{if(!r.ok)throw Error('Waveform unavailable');return r.json()}).then(item.resolve,item.reject).finally(()=>{inFlight--;runRequests()})}
}
function fetchWaveform(url){
 if(!cache.has(url)){
   const p=new Promise((resolve,reject)=>{requests.push({url,resolve,reject});runRequests()});
   cache.set(url,p);p.catch(()=>cache.delete(url));
 }
 return cache.get(url);
}
function player({src,waveUrl,data,label='Audio',autoPlay=false}){
 let disposed=false,audio=null,peaks=[],duration=NaN,position=0,loaded=false,seekTarget=null;
 const container=document.createElement('div');container.className='track-player';
 const play=document.createElement('button');play.type='button';play.className='track-play';play.setAttribute('aria-label','Play '+label);play.setAttribute('aria-pressed','false');play.append(icon('play'));
 const wave=document.createElement('div');wave.className='track-wave';
 const canvas=document.createElement('canvas');canvas.setAttribute('aria-hidden','true');
 const note=document.createElement('span');note.className='track-wave-note';note.textContent='Loading waveform…';
 const seek=document.createElement('input');seek.type='range';seek.min='0';seek.max='1000';seek.step='1';seek.value='0';seek.disabled=true;seek.setAttribute('aria-label','Seek '+label);
 wave.append(canvas,note,seek);
 const times=document.createElement('span');times.className='track-time';times.textContent='0:00 / —:—';
 container.append(play,wave,times);
 function draw(){
   const w=canvas.clientWidth,h=canvas.clientHeight;if(!w||!h)return;
   const dpr=window.devicePixelRatio||1, cw=Math.round(w*dpr),ch=Math.round(h*dpr);
   if(canvas.width!==cw||canvas.height!==ch){canvas.width=cw;canvas.height=ch}
   const ctx=canvas.getContext('2d');ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,w,h);
   if(!peaks.length)return;
   const n=Math.min(peaks.length,Math.max(1,Math.floor(w/2.6))),ratio=duration>0?position/duration:0;
   const peakMax=Math.max(.05,...peaks);
   const step=w/n;
   for(let i=0;i<n;i++){
     const first=Math.floor(i*peaks.length/n),end=Math.max(first+1,Math.floor((i+1)*peaks.length/n));
     const value=Math.max(...peaks.slice(first,end))/peakMax;
     const height=Math.max(1.5,Math.min(h-4,value*(h-4)));
     ctx.fillStyle=(i+.5)/n<=ratio?'#a8c9ed':'#718195';
     ctx.fillRect(i*step+.4,(h-height)/2,Math.max(1,step-1),height);
   }
 }
 function update(preservePosition=false){
   if(audio&&Number.isFinite(audio.duration)&&audio.duration>0)duration=audio.duration;
   if(preservePosition!==true&&audio&&seekTarget===null&&Number.isFinite(audio.currentTime))position=audio.currentTime;
   if(duration>0){seek.disabled=false;seek.value=Math.round(Math.max(0,Math.min(1,position/duration))*1000);seek.setAttribute('aria-valuetext',fmt(position)+' of '+fmt(duration))}
   times.textContent=fmt(position)+' / '+fmt(duration);draw();
 }
 function setPlaying(on){play.replaceChildren(icon(on?'pause':'play'));play.setAttribute('aria-pressed',String(on));play.setAttribute('aria-label',(on?'Pause ':'Play ')+label)}
 function ensureAudio(){
   if(audio)return audio;
   audio=new Audio();audio.preload='metadata';audio.src=src;
   audio.addEventListener('loadedmetadata',()=>{if(seekTarget!==null){try{audio.currentTime=seekTarget}catch(_){}seekTarget=null}update()});
   audio.addEventListener('timeupdate',update);
   audio.addEventListener('play',()=>{if(playing&&playing!==audio)playing.pause();playing=audio;setPlaying(true);if(peaks.length)note.hidden=true});
   audio.addEventListener('pause',()=>{if(playing===audio)playing=null;setPlaying(false);update()});
   audio.addEventListener('ended',()=>{if(playing===audio)playing=null;setPlaying(false);update()});
   audio.addEventListener('error',()=>{setPlaying(false);note.hidden=false;note.textContent='Audio unavailable'});
   return audio;
 }
 function start(){const a=ensureAudio();if(playing&&playing!==a)playing.pause();a.play().catch(()=>{setPlaying(false);note.hidden=false;note.textContent='Press play to retry'})}
 play.onclick=()=>{const a=ensureAudio();if(a.paused)start();else a.pause()};
 seek.oninput=()=>{if(!Number.isFinite(duration))return;position=Number(seek.value)/1000*duration;const a=ensureAudio();if(a.readyState>=1){try{a.currentTime=position;seekTarget=null}catch(_){seekTarget=position}}else seekTarget=position;update(true)};
 function applyData(d){if(disposed)return;peaks=Array.isArray(d.peaks)?d.peaks:[];duration=Number(d.duration);note.hidden=!!peaks.length;update()}
 function load(){
   if(loaded||disposed)return;loaded=true;
   if(data){applyData(data);return}
   if(waveUrl)fetchWaveform(waveUrl).then(applyData).catch(()=>{if(!disposed)note.textContent='Waveform unavailable'});
   else note.textContent='Waveform unavailable';
 }
 const resize=typeof ResizeObserver!=='undefined'?new ResizeObserver(draw):null;if(resize)resize.observe(wave);
 const observer=typeof IntersectionObserver!=='undefined'?new IntersectionObserver(es=>{if(es.some(e=>e.isIntersecting)){observer.disconnect();load()}},{rootMargin:'200px'}):null;
 if(observer)observer.observe(container);else setTimeout(load,0);
 container.disposeAudio=()=>{disposed=true;observer?.disconnect();resize?.disconnect();if(audio){audio.pause();audio.removeAttribute('src');audio.load();if(playing===audio)playing=null}};
 if(autoPlay)setTimeout(()=>{if(!disposed){load();start()}},0);
 return container;
}
function dispose(root){for(const p of root.querySelectorAll('.track-player'))p.disposeAudio?.()}
window.AudioUI={icon,download,addDownloadIcon,player,dispose,fmt};
})();
