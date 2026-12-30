(() => {
 const form=$('rule-form'), written=$('rule-written'), spoken=$('rule-spoken');
 const matchCase=$('rule-case'), phonemes=$('rule-phonemes'), list=$('rule-list');
 let editing=null;

 function draft(){
   return {written:written.value.trim(),spoken:spoken.value.trim(),
           case_sensitive:matchCase.checked,phonemes:phonemes.checked};
 }
 function mode(){
   $('rule-spoken-label').textContent=phonemes.checked?'Kokoro phonemes':'Pronounce as';
   spoken.placeholder=phonemes.checked?'e.g. kˈudə':'e.g. Cooda';
   $('rule-hint').hidden=!phonemes.checked;
 }
 function clearPreview(){
   const player=previewResult('rule');
   AudioUI.dispose(player);player.replaceChildren();player.hidden=true;
   $('rule-preview-status').textContent='';
 }
 function message(text,error=false){
   $('rule-status').textContent=text;
   $('rule-status').classList.toggle('status-error',error);
 }
 function edit(rule=null){
   editing=rule?.id||null;
   written.value=rule?.written||'';spoken.value=rule?.spoken||'';
   matchCase.checked=!!rule?.case_sensitive;phonemes.checked=!!rule?.phonemes;
   $('rule-save').textContent=rule?'Save changes':'Add rule';
   $('rule-reset').hidden=!rule;
   mode();clearPreview();message('');
   if(rule)written.focus();
 }
 function render(rules){
   list.replaceChildren();
   $('rule-count').textContent=rules.length+' '+(rules.length===1?'rule':'rules');
   $('rule-zip').hidden=!rules.length;
   $('rule-json').hidden=!rules.length;
   if(!rules.length){
     const empty=document.createElement('small');empty.textContent='No pronunciations saved.';list.append(empty);
   }
   for(const rule of rules){
     const row=document.createElement('div');row.className='row rule-row';
     const label=document.createElement('div');label.className='grow';
     const word=document.createElement('strong');word.textContent=rule.written;
     label.append(word,' → ',rule.spoken);
     const flags=[rule.case_sensitive&&'Case sensitive',rule.phonemes&&'Phonemes'].filter(Boolean);
     if(flags.length){const meta=document.createElement('small');meta.textContent=flags.join(' · ');label.append(meta)}
     row.append(label);
     for(const [text,action] of [['Edit',()=>edit(rule)],['Delete',()=>remove(rule)]]){
       const button=document.createElement('button');button.className='secondary';button.type='button';
       button.textContent=text;button.setAttribute('aria-label',text+' pronunciation for '+rule.written);
       button.onclick=action;row.append(button);
     }
     list.append(row);
   }
 }
 async function change(path,options,after){
   $('rule-controls').setAttribute('aria-busy','true');buttons();
   try{
     const data=await api('/pronunciations'+path,options);
     render(data.rules||data);
     if(after)after(data);
   }catch(e){message(e.message,true)}
   finally{$('rule-controls').removeAttribute('aria-busy');buttons()}
 }
 function remove(rule){
   if(!confirm('Delete the pronunciation for “'+rule.written+'”?'))return;
   change('/'+rule.id,{method:'DELETE'},()=>{
     if(editing===rule.id)edit();
     message('Pronunciation deleted.');
   });
 }
 form.oninput=()=>{clearPreview();message('')};
 phonemes.onchange=mode;
 $('rule-reset').onclick=()=>edit();
 form.onsubmit=e=>{
   e.preventDefault();
   const rule=draft();
   change(editing?'/'+editing:'',jsonOptions(editing?'PUT':'POST',rule),()=>{
     edit();message('Saved pronunciation for '+rule.written+'.');
   });
 };
 $('rule-preview').onclick=()=>{
   if(!form.reportValidity())return;
   message('');
   start('rule','/preview',jsonOptions('POST',{...get('play'),pronunciation:draft()}));
 };
 for(const id of ['rule-json','rule-zip'])AudioUI.addDownloadIcon($(id));
 $('rule-import').onclick=()=>$('rule-file').click();
 $('rule-file').onchange=async e=>{
   const input=e.target;
   if(!input.files.length)return;
   const data=new FormData();
   for(const file of input.files)data.append('files',file);
   input.value='';
   await change('/import',{method:'POST',body:data},result=>{
     message('Imported '+result.added+' rule(s). Skipped '+result.skipped+' duplicate(s).');
   });
 };
 change('');
})();
