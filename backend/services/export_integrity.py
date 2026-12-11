"""Bounded-memory, provider-free validation before publishing/restoring exports."""
import hashlib
import io
import re
import zipfile
from pathlib import Path,PurePosixPath
from urllib.parse import unquote,urlsplit
from xml.etree import ElementTree as ET

CHUNK=65536
CACHE={}
BODY=re.compile(r'[^"\\\x00-\x1f]+')
NUMBER=re.compile(r'-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?\Z')

class InvalidExport(ValueError):pass

class JsonProbe:
    """Strict incremental JSON grammar; never retain base64/image string values."""
    def __init__(self,stream,names=None):self.stream=stream;self.buf='';self.pos=0;self.slides=None;self.names=names
    def peek(self):
        if self.pos==len(self.buf):self.buf=self.stream.read(CHUNK);self.pos=0
        return self.buf[self.pos:self.pos+1]
    def take(self):
        char=self.peek()
        if not char:raise InvalidExport('Dados JSON interrompidos antes do fim.')
        self.pos+=1;return char
    def ws(self):
        while self.peek() and self.peek() in ' \t\r\n':self.pos+=1
    def string(self,capture=False):
        if self.take()!='"':raise InvalidExport('String JSON inválida.')
        parts=[];size=0;too_long=False
        while True:
            char=self.peek()
            if not char:raise InvalidExport('String de mídia ou texto JSON interrompida.')
            if char=='"':self.pos+=1;break
            if char=='\\':
                self.pos+=1;escaped=self.take();part='\\'+escaped
                if escaped=='u':
                    digits=''.join(self.take() for _ in range(4))
                    if not re.fullmatch('[0-9a-fA-F]{4}',digits):raise InvalidExport('Escape Unicode JSON inválido.')
                    part+=digits
                elif escaped not in '"\\/bfnrt':raise InvalidExport('Escape JSON inválido.')
            else:
                match=BODY.match(self.buf,self.pos)
                if not match:raise InvalidExport('Caractere de controle inválido no JSON.')
                part=match[0];self.pos=match.end()
            if capture:
                size+=len(part)
                if size<=2048:parts.append(part)
                else:too_long=True;parts=[]
        if capture and not too_long:
            import json
            return json.loads('"'+''.join(parts)+'"')
        return None
    def value(self,path=(),depth=0):
        if depth>128:raise InvalidExport('Dados do curso com profundidade excessiva.')
        self.ws();char=self.peek()
        if char=='{':
            self.pos+=1;self.ws()
            if self.peek()=='}':self.pos+=1;return
            while True:
                self.ws();key=self.string(True);self.ws()
                if self.take()!=':':raise InvalidExport('Separador de objeto JSON inválido.')
                self.value(path+(key,),depth+1);self.ws();end=self.take()
                if end=='}':return
                if end!=',':raise InvalidExport('Objeto JSON incompleto ou inválido.')
        elif char=='[':
            self.pos+=1;self.ws();count=0
            if self.peek()==']':self.pos+=1
            else:
                while True:
                    self.ws()
                    if path==('slides',) and self.peek()!='{':raise InvalidExport('Slide inválido no JSON.')
                    self.value(path+('*',),depth+1);count+=1;self.ws();end=self.take()
                    if end==']':break
                    if end!=',':raise InvalidExport('Lista JSON incompleta ou inválida.')
            if path==('slides',):self.slides=count
        elif char=='"':
            value=self.string(self.names is not None and path[-1:] in [('src',),('image',),('poster',),('thumbnail',),('backgroundImage',)])
            if value and value.startswith('assets/'):
                name=unquote(urlsplit(value).path)
                if name not in self.names:raise InvalidExport('Mídia referenciada está ausente do pacote: '+name[:180])
        elif char in ('t','f','n'):
            literal={'t':'true','f':'false','n':'null'}[char]
            if ''.join(self.take() for _ in literal)!=literal:raise InvalidExport('Valor JSON inválido.')
        else:
            number=''
            while self.peek() and self.peek() not in ' \t\r\n,]}':
                number+=self.take()
                if len(number)>128:raise InvalidExport('Número JSON inválido.')
            if not NUMBER.fullmatch(number):raise InvalidExport('Valor JSON inválido ou dados interrompidos.')
    def course(self,embedded=False):
        self.ws()
        if self.peek()!='{':raise InvalidExport('O arquivo não contém um curso JSON válido.')
        self.value();self.ws()
        if embedded:
            if self.peek()!=';':raise InvalidExport('Dados incorporados do curso estão incompletos.')
        elif self.peek():raise InvalidExport('Há dados inválidos após o JSON do curso.')
        if self.slides is None or self.slides<1:raise InvalidExport('Nenhum slide íntegro encontrado no curso.')
        return self.slides

def html_check(stream,expected_slides=None,allow_external=False):
    stream.seek(0,2);length=stream.tell();stream.seek(max(0,length-4096));tail=stream.read().decode('utf-8',errors='replace')
    if not re.search(r'</body>\s*</html>\s*\Z',tail,re.I):raise InvalidExport('HTML incompleto: o documento termina antes do fechamento. Reexporte usando as mídias salvas.')
    stream.seek(0);head=stream.read(4096)
    if b'<html' not in head.lower():raise InvalidExport('HTML sem estrutura de curso.')
    stream.seek(0);carry=b'';offset=0;found=None;single=False;external=False;script=False
    while block:=stream.read(CHUNK):
        scan=carry+block;single=single or b'data-testid="sp-main"' in scan;external=external or b'course.json' in scan or b'scripts/player.js' in scan;script=script or b'<script' in scan.lower()
        marker=re.search(rb'\bvar\s+courseData\s*=\s*',scan)
        if marker:found=offset-len(carry)+marker.end();break
        carry=scan[-256:];offset+=len(block)
    if not script:raise InvalidExport('HTML sem inicialização de curso.')
    slides=None
    if found is not None:
        stream.seek(found);reader=io.TextIOWrapper(stream,encoding='utf-8',newline='')
        try:slides=JsonProbe(reader).course(embedded=True)
        finally:reader.detach()
    elif not single and not (allow_external and external):
        raise InvalidExport('Dados ou ponto de entrada do curso não encontrados no HTML.')
    if expected_slides is not None and slides is not None and slides!=expected_slides:raise InvalidExport('Quantidade de slides exportados diverge do curso salvo.')
    return slides

def validate_export(path,expected_slides=None,kind=None):
    path=Path(path);before=path.stat();ext=kind or path.suffix.lower()
    key=(str(path.resolve()),before.st_ino,before.st_size,before.st_mtime_ns,ext,expected_slides)
    if key in CACHE:return dict(CACHE[key])
    if before.st_size==0:raise InvalidExport('Arquivo de exportação vazio.')
    slides=None
    try:
        if ext=='.html':
            with path.open('rb') as stream:slides=html_check(stream,expected_slides)
        elif ext=='.zip':
            with zipfile.ZipFile(path) as package:
                names=package.namelist()
                if len(set(names))!=len(names) or any(n.startswith(('/','\\')) or '..' in PurePosixPath(n).parts for n in names):raise InvalidExport('Pacote com caminhos inválidos ou duplicados.')
                if not {'index.html','imsmanifest.xml'}<=set(names):raise InvalidExport('SCORM incompleto: faltam entrada ou manifesto.')
                if package.testzip():raise InvalidExport('SCORM corrompido: verificação CRC falhou.')
                info=package.getinfo('imsmanifest.xml')
                if info.file_size>2*1024*1024:raise InvalidExport('Manifesto SCORM excede o limite seguro.')
                manifest=package.read(info)
                if b'<!DOCTYPE' in manifest.upper():raise InvalidExport('Manifesto SCORM inválido.')
                root=ET.fromstring(manifest)
                for element in root.iter():
                    href=element.get('href')
                    if href and not urlsplit(href).scheme and unquote(urlsplit(href).path) not in names:raise InvalidExport('Arquivo do manifesto ausente: '+href[:180])
                with package.open('index.html') as stream:html_check(stream,allow_external=True)
                if 'course.json' in names:
                    with package.open('course.json') as stream,io.TextIOWrapper(stream,encoding='utf-8') as text:slides=JsonProbe(text,set(names)).course()
                elif 'scripts/player.js' in names:raise InvalidExport('SCORM sem course.json: o player não conseguirá iniciar.')
                if expected_slides is not None and slides is not None and slides!=expected_slides:raise InvalidExport('Quantidade de slides do SCORM diverge do curso salvo.')
        digest=hashlib.sha256()
        with path.open('rb') as stream:
            while block:=stream.read(CHUNK):digest.update(block)
        after=path.stat()
        if (before.st_ino,before.st_size,before.st_mtime_ns)!=(after.st_ino,after.st_size,after.st_mtime_ns):raise InvalidExport('O arquivo mudou durante a validação. Tente recuperar o download novamente.')
        result={'version':1,'bytes':after.st_size,'sha256':digest.hexdigest(),'slides':slides}
        if len(CACHE)>=128:CACHE.clear()
        CACHE[key]=result;return dict(result)
    except (zipfile.BadZipFile,ET.ParseError,UnicodeError,EOFError) as exc:raise InvalidExport('Arquivo de exportação corrompido ou interrompido.') from exc
