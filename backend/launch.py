"""Find or start this checkout's local server, then open the editor."""
import argparse,json,os,socket,subprocess,sys,time,urllib.error,urllib.request,webbrowser
from pathlib import Path
_ROOT = str(Path(__file__).resolve().parent)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from core.branding import TOOL
from core.workspace import client_data_dir, HTTP, local_url
ROOT=Path(__file__).resolve().parent
DATA_DIR=client_data_dir(ROOT)
def request(url,data=None):
    req=urllib.request.Request(url,data=json.dumps(data).encode() if data is not None else None,headers={'Content-Type':'application/json','X-NahidaGIAStudio':'1'})
    with HTTP.open(req,timeout=2) as r:return json.load(r)
def existing():
    try:
        record=json.loads((DATA_DIR/'.runtime/server.json').read_text('utf-8-sig'))
        url=local_url(record['url'])
        health=request(url+'/api/health')
        if (health.get('tool')==TOOL and Path(health['root']).resolve()==DATA_DIR
                and (not record.get('pid') or record['pid']==health.get('pid',record['pid']))):return url
    except (OSError,ValueError,TypeError,KeyError,AttributeError):pass
def main():
    parser=argparse.ArgumentParser();parser.add_argument('--no-browser',action='store_true');parser.add_argument('--stop',action='store_true');args=parser.parse_args()
    url=existing()
    if args.stop:
        if url:
            request(url+'/api/shutdown',{})
            for _ in range(30):
                time.sleep(.1)
                if not existing():break
            else:raise RuntimeError('Server is still running after the shutdown request.')
        print('NahidaGIAStudio server stopped.' if url else 'NahidaGIAStudio server is not running.');return
    if not url:
        for port in range(8770,8791):
            with socket.socket() as s:
                try:s.bind(('127.0.0.1',port));break
                except OSError:continue
        else:raise RuntimeError('No free local port in 8770..8790')
        runtime=DATA_DIR/'.runtime';runtime.mkdir(parents=True,exist_ok=True)
        with (runtime/'server.log').open('ab') as log:
            env=os.environ.copy();env['PYTHONUTF8']='1'
            subprocess.Popen([sys.executable,str(ROOT/'server.py'),'--port',str(port),'--data-dir',str(DATA_DIR)],cwd=ROOT,stdout=log,stderr=log,stdin=subprocess.DEVNULL,env=env,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0,start_new_session=os.name!='nt')
        for _ in range(80):
            time.sleep(.15);url=existing()
            if url:break
        if not url:raise RuntimeError('Server failed to start. See .runtime/server.log')
    print(url,flush=True)
    if not args.no_browser:webbrowser.open(url)
if __name__=='__main__':main()
