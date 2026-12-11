(() => {
  'use strict';
  const audio = document.getElementById('episode-audio');
  const data = JSON.parse(document.getElementById('episode-data').textContent);
  const $ = id => document.getElementById(id);
  const cueElements = [...document.querySelectorAll('.cue')];
  const chapterElements = [...document.querySelectorAll('.chapter-link')];
  const transcript = $('transcript-scroll');
  const follow = $('follow-audio');
  const search = $('transcript-search');
  const progress = $('seek');
  const play = $('play');
  let activeCue = -1, activeChapter = -1, activeWord = null, raf = 0, searching = false, seekPending = null, scrubbing = false;
  const duration = () => Number.isFinite(audio.duration) ? audio.duration : data.duration;
  const clock = seconds => { const n = Math.max(0,Math.floor(seconds || 0)); return `${Math.floor(n/60)}:${String(n%60).padStart(2,'0')}`; };
  const findAt = (items, time) => {let lo=0,hi=items.length-1,out=-1;while(lo<=hi){const mid=(lo+hi)>>1;if(items[mid].start<=time){out=mid;lo=mid+1;}else hi=mid-1;}return out;};
  const message = text => { $('player-message').textContent = text; };
  const safePlay = () => audio.play().catch(() => { message('Press Play to start the recording.'); });
  const setTime = (value, startPlayback=true) => {
    const time = Math.max(0,Math.min(Number(value)||0,duration()));
    if(audio.readyState===0){seekPending={time,startPlayback};audio.load();}
    else {audio.currentTime=time;if(startPlayback)safePlay();update(true);}
  };
  const centerCue = i => {
    if(i<0 || !follow.checked || searching || cueElements[i].hidden)return;
    const el=cueElements[i];
    const rect=el.getBoundingClientRect(), box=transcript.getBoundingClientRect();
    if(rect.top<box.top+45 || rect.bottom>box.bottom-45){
      transcript.scrollTo({top:Math.max(0,transcript.scrollTop+rect.top-box.top-box.height*.3),behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'});
    }
  };
  function update(force=false){
    const time=audio.currentTime;
    progress.max=duration();
    if(!scrubbing)progress.value=time;
    progress.setAttribute('aria-valuetext',`${clock(time)} of ${clock(duration())}`);
    $('time-display').textContent=`${clock(time)} / ${clock(duration())}`;
    let i=findAt(data.cues,time);
    if(i>=0 && time>=data.cues[i].end)i=-1;
    if(i!==activeCue || force){
      cueElements[activeCue]?.classList.remove('active');
      cueElements[activeCue]?.removeAttribute('aria-current');
      activeCue=i;
      if(i>=0){
        cueElements[i].classList.add('active');cueElements[i].setAttribute('aria-current','true');
        $('caption-speaker').textContent=data.cues[i].speaker;
        $('caption-text').textContent=data.cues[i].text;
        centerCue(i);
      } else {$('caption-speaker').textContent='';$('caption-text').textContent=time>=duration()-.15?'Thank you for listening.':'…';}
    }
    let word=null;
    if(i>=0 && !searching){
      const words=cueElements[i].querySelectorAll('[data-word-start]');
      for(const el of words){if(time>=Number(el.dataset.wordStart)&&time<Number(el.dataset.wordEnd)){word=el;break;}}
    }
    if(word!==activeWord){activeWord?.classList.remove('spoken');word?.classList.add('spoken');activeWord=word;}
    const c=findAt(data.chapters,time);
    if(c!==activeChapter || force){
      chapterElements[activeChapter]?.removeAttribute('aria-current');activeChapter=c;
      chapterElements[c]?.setAttribute('aria-current','true');
      $('current-topic').textContent=c>=0?data.chapters[c].title:'Lives of Inquiry · Episode 1';
    }
  }
  function tick(){update();if(!audio.paused)raf=requestAnimationFrame(tick);}
  audio.addEventListener('play',()=>{play.setAttribute('aria-label','Pause episode');$('play-icon').toggleAttribute('hidden',true);$('pause-icon').toggleAttribute('hidden',false);message('');cancelAnimationFrame(raf);tick();});
  audio.addEventListener('pause',()=>{play.setAttribute('aria-label','Play episode');$('play-icon').toggleAttribute('hidden',false);$('pause-icon').toggleAttribute('hidden',true);cancelAnimationFrame(raf);update();});
  audio.addEventListener('ended',()=>{cancelAnimationFrame(raf);message('Episode finished. Thank you for listening.');update(true);});
  audio.addEventListener('timeupdate',()=>update());
  audio.addEventListener('seeked',()=>update(true));
  audio.addEventListener('loadedmetadata',()=>{if(seekPending){const p=seekPending;seekPending=null;setTime(p.time,p.startPlayback);}update(true);$('audio-error').hidden=true;});
  audio.addEventListener('error',()=>{$('audio-error').hidden=false;});
  play.addEventListener('click',()=>audio.paused?safePlay():audio.pause());
  $('back-15').addEventListener('click',()=>setTime(audio.currentTime-15,!audio.paused));
  $('forward-15').addEventListener('click',()=>setTime(audio.currentTime+15,!audio.paused));
  progress.addEventListener('pointerdown',()=>{scrubbing=true;});
  progress.addEventListener('input',()=>{setTime(Number(progress.value),false);});
  progress.addEventListener('change',()=>{scrubbing=false;setTime(Number(progress.value),false);});
  progress.addEventListener('pointerup',()=>{scrubbing=false;update(true);});
  progress.addEventListener('pointercancel',()=>{scrubbing=false;update(true);});
  $('speed').addEventListener('change',e=>{audio.playbackRate=Number(e.target.value);});
  const jump = event => {const el=event.target.closest('[data-seek]');if(!el)return;if(window.getSelection()?.toString())return;event.preventDefault();setTime(el.dataset.seek);};
  document.querySelector('.chapters').addEventListener('click',jump);
  transcript.addEventListener('click',jump);
  document.querySelectorAll('[data-play-from]').forEach(el=>el.addEventListener('click',()=>setTime(el.dataset.playFrom)));
  $('captions-toggle').addEventListener('click',()=>{const open=$('captions-toggle').getAttribute('aria-pressed')!=='true';$('captions-toggle').setAttribute('aria-pressed',String(open));$('captions').hidden=!open;update(true);});
  follow.addEventListener('change',()=>{if(follow.checked){search.value='';filterTranscript();update(true);}else $('transcript-state').textContent='Automatic scrolling is paused. You can read at your own pace.';});
  const pauseFollow=()=>{if(follow.checked){follow.checked=false;$('transcript-state').textContent='Automatic scrolling paused. Turn on “Follow audio” to resume.';}};
  transcript.addEventListener('wheel',pauseFollow,{passive:true});
  transcript.addEventListener('touchstart',pauseFollow,{passive:true});
  transcript.addEventListener('keydown',e=>{if(['PageDown','PageUp','ArrowDown','ArrowUp','Home','End'].includes(e.key))pauseFollow();});
  function filterTranscript(){
    const query=search.value.trim().toLocaleLowerCase();searching=Boolean(query);if(searching)follow.checked=false;
    let count=0;
    cueElements.forEach((el,i)=>{el.hidden=query&&!data.cues[i].text.toLocaleLowerCase().includes(query)&&!data.cues[i].speaker.toLocaleLowerCase().includes(query);if(!el.hidden)count++;});
    $('transcript-state').textContent=query?`${count} matching passage${count===1?'':'s'}. Select a passage to listen.`:(follow.checked?'Following the recording. Scroll to pause following.':'Select any passage to listen from that point.');
    $('clear-search').hidden=!query;
    if(searching)transcript.scrollTop=0;
    update();
  }
  search.addEventListener('input',filterTranscript);
  $('clear-search').addEventListener('click',()=>{search.value='';filterTranscript();search.focus();});
  $('share-time').addEventListener('click',async()=>{
    const url=new URL(location.href);url.hash=`t=${Math.floor(audio.currentTime)}`;
    try{await navigator.clipboard.writeText(url.href);message(`Link copied at ${clock(audio.currentTime)}.`);}
    catch{history.replaceState(null,'',url);message('The address bar now links to this moment. Copy it to share.');}
  });
  const readHash=()=>{const match=location.hash.match(/^#t=(\d+(?:\.\d+)?)$/);if(match)setTime(Number(match[1]),false);};
  window.addEventListener('hashchange',readHash);
  const menu=$('menu'),nav=$('mainnav');
  menu.addEventListener('click',()=>{const open=nav.classList.toggle('open');menu.setAttribute('aria-expanded',String(open));});
  nav.querySelectorAll('a').forEach(a=>a.addEventListener('click',()=>{nav.classList.remove('open');menu.setAttribute('aria-expanded','false');}));
  if('mediaSession' in navigator){
    try{navigator.mediaSession.metadata=new MediaMetadata({title:'Gloria Pérez-Rivera',artist:'Katherine Huitema · Lives of Inquiry',album:'ERPL · Episode 1',artwork:[{src:new URL('assets/podcast/gloria-perez-rivera.webp',location.href).href,type:'image/webp'}]});
      navigator.mediaSession.setActionHandler('seekbackward',()=>setTime(audio.currentTime-15,!audio.paused));
      navigator.mediaSession.setActionHandler('seekforward',()=>setTime(audio.currentTime+15,!audio.paused));
    }catch{/* Optional operating-system media controls. */}
  }
  document.body.classList.add('enhanced');filterTranscript();readHash();update(true);
})();
