"""Explicit test resource provisioning, separate from application implementations."""
import json
import os
import pathlib
import tempfile
import threading
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer


class FixtureOwner:
    def __init__(self,plans):
        self.plans=plans;self.directory=tempfile.TemporaryDirectory(prefix='py4cl3-fixture-')
        self.server=None;self.thread=None;self.external_connections=0;self.get_requests=0
    def prepare(self):
        values={};root=pathlib.Path(self.directory.name)
        for name,plan in self.plans.items():
            if name.endswith('.parquet'):
                import pandas as pd
                frame=pd.DataFrame(plan['rows'],columns=list(plan['columns']))
                frame=frame.astype(plan['columns']);path=root/name;frame.to_parquet(path,index=False);values[name]=str(path)
            elif name=='two-pages.pdf':
                import pymupdf
                path=root/name
                with pymupdf.open() as document:
                    for text in plan['page_text']:document.new_page().insert_text((72,72),text)
                    document.save(path)
                values[name]=str(path)
            elif name=='chart.png':values[name]=str(root/name)
            elif name=='matrix-local-server':
                owner=self
                class Handler(BaseHTTPRequestHandler):
                    def do_GET(self):
                        owner.get_requests+=1
                        if self.headers.get('Authorization')!='Bearer '+plan['values']['matrix-token']:
                            self.send_error(401);return
                        if '/sync' in self.path:body=plan['sync_response']
                        elif '/messages' in self.path:body=plan['messages_response']
                        else:self.send_error(404);return
                        data=json.dumps(body).encode();self.send_response(200);self.send_header('Content-Type','application/json')
                        self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
                    def log_message(self,*args):pass
                self.server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
                self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
                values.update(plan['values']);values['matrix-url']='http://127.0.0.1:'+str(self.server.server_port)
            else:
                variable='PY4CL3_ASSET_'+name.upper().replace('-','_').replace('.','_')
                path=os.environ.get(variable)
                if not path or not pathlib.Path(path).exists():raise FileNotFoundError('pre-provisioned authorized asset missing: '+name)
                values[name]=path
        return values
    def close(self):
        if self.server:self.server.shutdown();self.server.server_close();self.thread.join(timeout=3)
        self.directory.cleanup()
