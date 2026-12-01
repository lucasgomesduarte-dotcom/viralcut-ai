import streamlit as st
import subprocess as sp, tempfile, pathlib, json, requests, re
from faster_whisper import WhisperModel
from urllib.parse import urlparse
import yt_dlp
st.set_page_config(page_title='ViralCut AI',page_icon='✂️',layout='wide')
st.title('✂️ ViralCut AI'); st.caption('Transforme vídeos longos em cortes verticais • processamento online')
url=st.text_input('Cole o link do YouTube')
parsed=urlparse(url.strip())
valid=parsed.scheme=='https' and parsed.hostname in {'youtube.com','www.youtube.com','m.youtube.com','youtu.be'}
if url and not valid: st.warning('Insira um link HTTPS válido do YouTube.')
with st.expander('Alternativa: enviar arquivo original'):
 upload=st.file_uploader('Vídeo',type=['mp4','mov','mkv','webm'])
authorized=st.checkbox('Tenho autorização para obter e editar este vídeo.')
st.caption('Vídeos com restrições podem exigir o arquivo original. A nota é editorial, não uma previsão de visualizações.')
count=st.slider('Quantidade de cortes',1,5,3); duration=st.slider('Duração máxima (segundos)',15,90,60)
@st.cache_resource
def whisper(): return WhisperModel('base',device='cpu',compute_type='int8')
if st.button('Gerar cortes',type='primary',disabled=not authorized or (not valid and upload is None)):
 try:
  for key in ('clips','segments','src','folder'): st.session_state.pop(key,None)
  folder=pathlib.Path(tempfile.mkdtemp())
  if upload is not None:
   src=folder/('original'+pathlib.Path(upload.name).suffix); src.write_bytes(upload.getvalue())
  else:
   with st.spinner('Obtendo vídeo autorizado do YouTube…'):
    opts={'format':'bv*[height<=720]+ba/b[height<=720]/b','outtmpl':str(folder/'original.%(ext)s'),'merge_output_format':'mp4','noplaylist':True,'quiet':True,'max_downloads':1,'match_filter':yt_dlp.utils.match_filter_func('duration <= 900'),'max_filesize':200*1024*1024}
    try:
     with yt_dlp.YoutubeDL(opts) as ydl: ydl.download([url.strip()])
    except yt_dlp.utils.DownloadError as e:
     raise ValueError(f'Não foi possível obter o vídeo. Use um arquivo original autorizado. Detalhe: {e}') from e
    files=[p for p in folder.glob('original.*') if p.suffix in {'.mp4','.mkv','.webm','.mov'}]
    if len(files)!=1: raise ValueError('Não foi possível localizar um vídeo único.')
    src=files[0]
  probe=sp.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','default=noprint_wrappers=1:nokey=1',str(src)],text=True)
  if float(probe)>900: raise ValueError('Limite de 15 minutos por vídeo.')
  with st.spinner('Transcrevendo áudio…'):
   segs,_=whisper().transcribe(str(src),vad_filter=True); segments=[dict(start=round(s.start,2),end=round(s.end,2),text=s.text.strip()) for s in segs]
  if not segments: raise ValueError('Nenhuma fala detectada.')
  candidates=[]
  with st.spinner('Identificando momentos com potencial de engajamento…'):
   hooks=r'\b(como|por que|porque|segredo|verdade|nunca|sempre|imagina|problema|melhor|pior|ninguém|importante|descobri|erro|surpresa)\b'
   for i, first in enumerate(segments):
    group=[]
    for seg in segments[i:]:
     if seg['end']-first['start']>duration: break
     group.append(seg)
    if not group or group[-1]['end']-first['start']<10: continue
    phrase=' '.join(x['text'] for x in group); words=phrase.split()
    if len(words)<12: continue
    hook=len(re.findall(hooks,first['text'],re.I)); cues=len(re.findall(hooks,phrase,re.I)); complete=phrase.endswith(('.', '!', '?'))
    score=min(95,round(35+min(20,hook*10)+min(15,cues*3)+min(15,len(words)/5)+10*complete))
    candidates.append(dict(start=first['start'],end=group[-1]['end'],score=score,title=' '.join(first['text'].split()[:10]),reason='Estimativa heurística: gancho inicial, palavras de interesse, densidade de fala e fechamento.'))
   clips=[]
   for c in sorted(candidates,key=lambda c:c['score'],reverse=True):
    if not any(min(c['end'],x['end'])-max(c['start'],x['start'])>0 for x in clips): clips.append(c)
   st.session_state.update(clips=clips[:count],segments=segments,src=str(src),folder=str(folder))
 except Exception as e: st.error(f'Falha na análise: {e}. Tente um vídeo menor ou envie o arquivo original.')
def stamp(t):
 ms=round(max(0,t)*1000); return f'{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}'
for i,c in enumerate(st.session_state.get('clips',[])):
 with st.container(border=True):
  st.subheader(f"{i+1:02} · {c['title']}"); st.metric('Potencial editorial estimado',f"{c['score']}/100"); st.write(c['reason']); st.caption(f"{c['start']:.1f}s – {c['end']:.1f}s")
  if not (pathlib.Path(st.session_state.folder)/f'clip{i}.mp4').exists() or st.button('Gerar novamente',key=f'gen{i}'):
   try:
    folder=pathlib.Path(st.session_state.folder); out=folder/f'clip{i}.mp4'; sub=folder/f'clip{i}.srt'; lines=[]
    for s in st.session_state.segments:
     a=max(s['start'],c['start']); b=min(s['end'],c['end']);
     if b>a: lines.append(f"{len(lines)+1}\n{stamp(a-c['start'])} --> {stamp(b-c['start'])}\n{s['text']}\n")
    sub.write_text('\n'.join(lines)); vf=f"scale=720:1280:force_original_aspect_ratio=decrease,pad=720:1280:(ow-iw)/2:(oh-ih)/2,setsar=1,subtitles=clip{i}.srt:force_style='FontSize=18,Alignment=2,MarginV=100,Outline=2'"
    with st.spinner('Renderizando corte…'):
     sp.run(['ffmpeg','-y','-ss',str(c['start']),'-i',st.session_state.src,'-t',str(c['end']-c['start']),'-vf',vf,'-c:v','libx264','-preset','veryfast','-threads','2','-crf','22','-c:a','aac','-movflags','+faststart',str(out)],cwd=folder,check=True,capture_output=True)
   except Exception as e:
    if out.exists(): out.unlink()
    st.error(str(e))
  out=pathlib.Path(st.session_state.folder)/f'clip{i}.mp4'
  if out.exists() and out.stat().st_size: st.video(str(out)); st.download_button('Baixar MP4',out.read_bytes(),file_name=out.name,key=f'dl{i}')
