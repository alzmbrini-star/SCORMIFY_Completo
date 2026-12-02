import base64
import hashlib
import json
from pathlib import Path
import subprocess
import tracemalloc

from services.slidekiln_audio import SCRIPT, ID, install, compatible_file


def test_audio_runtime_is_idempotent_and_keeps_media_timeline_and_sandbox():
    from services.slidekiln import runtime_document, module_html
    original='<html><head></head><body><audio src="data:application/octet-stream;base64,AAAA"></audio><script>window.__DECK__={timeline:[1,2,3]}</script></body></html>'
    result=runtime_document(original)
    assert result.count('id="'+ID+'"')==1
    assert runtime_document(result)==result
    assert 'src="data:application/octet-stream;base64,AAAA"' in result
    assert 'timeline:[1,2,3]' in result
    assert install('<html><head></head><body>Texto</body></html>')=='<html><head></head><body>Texto</body></html>'
    assert 'allow-same-origin' not in module_html('id','a.sk.html')


def test_large_audio_compatibility_uses_disk_and_preserves_original(tmp_path):
    original=tmp_path/'a.sk.html'
    with original.open('wb') as target:
        target.write(b'<html><head><!--scormify-sk-stream-v5--></head><body><audio src="data:application/octet-stream;base64,')
        for _ in range(600):target.write(b'A'*65536)
        target.write(b'"></audio></body></html>')
    def digest(path):
        state=hashlib.sha256()
        with path.open('rb') as source:
            while block:=source.read(65536):state.update(block)
        return state.digest()
    before=digest(original)
    tracemalloc.start();derivative=compatible_file(original)
    _,peak=tracemalloc.get_traced_memory();tracemalloc.stop()
    assert peak<4*1024*1024 and derivative!=original
    assert derivative.stat().st_size==original.stat().st_size+len(SCRIPT.encode())
    assert digest(original)==before
    assert compatible_file(original)==derivative and compatible_file(derivative)==derivative


def test_real_media_header_and_user_gesture_playback_do_not_advance_slide():
    script=SCRIPT.split('>',1)[1].rsplit('</script>',1)[0]
    setup=r'''
const vm=require('node:vm'),assert=require('node:assert/strict');
function element(){return {style:{},attrs:{},children:[],listeners:{},append(...v){this.children.push(...v)},setAttribute(k,v){this.attrs[k]=v},addEventListener(k,v){this.listeners[k]=v}}}
const source=Buffer.concat([Buffer.from([0,0,0,24]),Buffer.from('ftypmp42'),Buffer.alloc(30)]).toString('base64');
const a={...element(),src:'data:application/octet-stream;base64,'+source,paused:true,error:null,plays:0,
getAttribute(k){return this[k]},setAttribute(k,v){this[k]=v},play(){this.paused=false;this.plays++;this.listeners.play?.();return Promise.resolve()},pause(){this.paused=true;this.listeners.pause?.()}};
let active=a,ui,onChange;
const document={readyState:'complete',documentElement:{},querySelector(s){return s==='audio'?a:s==='.slide.active'?{querySelector(){return active}}:null},querySelectorAll(){return[a]},createElement:element,body:{appendChild(e){ui=e}}};
const context={document,window:{SlideKiln:{on(_event,fn){onChange=fn}}},MutationObserver:class{observe(){}disconnect(){}},atob:s=>Buffer.from(s,'base64').toString('binary'),setTimeout(){throw Error('unexpected polling')}};
'''
    checks=r'''
assert.equal(a.src,'data:audio/mp4;base64,'+source);
const button=ui.children[0];
assert.equal(a.plays,0); // no new autoplay or artificial timing
button.onclick();assert.equal(a.plays,1);assert.equal(a.paused,false);
assert.equal(button.textContent,'Pausar áudio do slide');
button.onclick();assert.equal(a.paused,true);
assert.equal(button.textContent,'Reproduzir áudio do slide');
active=null;onChange();assert.equal(ui.hidden,true);
assert.equal(a.src.split(',')[1],source); // exact payload, not transcoded
let stopped=false;ui.listeners.keydown({stopPropagation(){stopped=true}});assert(stopped);
console.log('gesture playback and exact AAC container passed');
'''
    result=subprocess.run(['node','-e',setup+'vm.runInNewContext('+json.dumps(script)+',context);'+checks],capture_output=True,text=True)
    assert result.returncode==0,result.stderr
