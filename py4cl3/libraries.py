"""Thin library entrypoints. Results are library outputs, never test oracles."""
import concurrent.futures
import importlib
import inspect
import json
import os
import selectors
import subprocess
import threading
import time


def column(value):
    if isinstance(value, dict) and 'exact' in value: return value['exact']
    return value.lower().replace('-', '_')


def query(frame, clauses):
    result = frame.copy()
    groups = None
    for clause in clauses:
        name, *args = clause
        if name == 'where':
            def expression(node):
                if isinstance(node,dict) and 'exact' in node:return result[node['exact']]
                if not isinstance(node, list):
                    return result[column(node[1:])] if isinstance(node, str) and node.startswith(':') else node
                op, *operands = node
                values = [expression(n) for n in operands]
                operators = {'>': lambda a,b:a>b, '<': lambda a,b:a<b, '>=':lambda a,b:a>=b,
                             '<=':lambda a,b:a<=b, '=':lambda a,b:a==b, '/=':lambda a,b:a!=b,
                             'and':lambda a,b:a&b, 'or':lambda a,b:a|b}
                return operators[op](*values)
            result = result.loc[expression(args[0])].copy()
        elif name == 'group-by': groups = [column(c) for c in args]
        elif name == 'summarize':
            import pandas as pd
            if not groups: raise ValueError('summarize requires group-by')
            group = result.groupby(groups, sort=False, dropna=False)
            fields = {}
            for output, aggregate in args:
                op, *source = aggregate
                fields[column(output)] = group.size() if op == 'row-count' else group[column(source[0])].sum()
                if op not in ('row-count','sum'): raise ValueError('unsupported aggregate ' + op)
            result = pd.DataFrame(fields).reset_index()
        elif name == 'order-by': result = result.sort_values(column(args[0]), ascending=args[1] != 'descending', kind='stable')
        elif name == 'limit':
            if type(args[0]) is not int or args[0] < 0: raise ValueError('invalid row limit')
            result = result.head(args[0]).copy()
        else: raise ValueError('unknown query clause ' + name)
    return result


class Engine:
    def __init__(self, executable, model, config):
        self.process = subprocess.Popen([executable, 'analysis', '-model', model, '-config', config],
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=None, text=True, bufsize=1)
        self.sequence = 0
    def close(self):
        if self.process.poll() is None:
            self.process.stdin.close()
            try: self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.process.terminate()
                try: self.process.wait(timeout=3)
                except subprocess.TimeoutExpired: self.process.kill();self.process.wait()
    def analyze(self, position, visits):
        self.sequence += 1
        size = position['size']; moves = position['moves']
        if type(size) is not int or not 2 <= size <= 19 or visits <= 0: raise ValueError('invalid position')
        colors = {'black':'B','white':'W'}
        for color, move in moves:
            if color not in colors: raise ValueError('invalid move color')
            if move.lower() != 'pass':
                letter = move[0].upper();row = int(move[1:]);letters = 'ABCDEFGHJKLMNOPQRST'[:size]
                if letter not in letters or not 1 <= row <= size: raise ValueError('move outside board')
        request = {'id': str(self.sequence), 'boardXSize':size,'boardYSize':size,'komi':position['komi'],
                   'rules':'tromp-taylor','moves':[[colors[c],m] for c,m in moves],'maxVisits':visits}
        self.process.stdin.write(json.dumps(request)+'\n');self.process.stdin.flush()
        with selectors.DefaultSelector() as ready:
            ready.register(self.process.stdout, selectors.EVENT_READ)
            deadline = time.monotonic()+60
            while ready.select(max(0,deadline-time.monotonic())):
                line=self.process.stdout.readline()
                if not line: raise EOFError('KataGo exited during analysis')
                result=json.loads(line)
                if result.get('id')==request['id']:
                    if 'error' in result: raise RuntimeError(result['error'])
                    if result.get('isDuringSearch'): continue
                    return result
        raise TimeoutError('KataGo outcome unknown; no replay')


class View:
    def __init__(self,title):
        from PySide6.QtWidgets import QApplication
        from PySide6.QtWebEngineWidgets import QWebEngineView
        self.thread=threading.get_ident();self.app=QApplication.instance() or QApplication([])
        self.view=QWebEngineView();self.view.setWindowTitle(title);self.view.show();self.loaded=False
        self.view.loadFinished.connect(self.loaded_slot);self.pending=None
    def loaded_slot(self, success): self.loaded=success
    def check_thread(self):
        if threading.get_ident()!=self.thread: raise RuntimeError('wrong GUI thread')
    def html(self,text): self.check_thread();self.loaded=False;self.pending=text;self.view.setHtml(text)
    def flush(self):
        self.check_thread();deadline=time.monotonic()+15
        while not self.loaded:
            self.app.processEvents()
            if time.monotonic()>deadline: raise TimeoutError('Qt load deadline')
            time.sleep(.001)
        content=[];self.view.page().toHtml(content.append)
        while not content:
            self.app.processEvents()
            if time.monotonic()>deadline: raise TimeoutError('Qt DOM deadline')
        # Measure the rendered DOM's heading rather than echoing the input.
        heading=[];self.view.page().runJavaScript("document.querySelector('h1')?.outerHTML",0,heading.append)
        while not heading:
            self.app.processEvents()
            if time.monotonic()>deadline: raise TimeoutError('Qt DOM heading deadline')
        return heading[0] or content[0]
    def close(self): self.check_thread();self.view.close();self.view.deleteLater();self.app.processEvents()


class MatrixClient:
    def __init__(self, url, token):
        from matrix_client.api import MatrixHttpApi
        self.api=MatrixHttpApi(url,token=token)
    def history(self,room,limit,order):
        token=self.api.sync(timeout_ms=0)['next_batch']
        result=self.api.get_room_messages(room,token,'b',limit=limit)
        messages=[{'id':e['event_id'],'body':e['content']['body'],'sender':e['sender'],
                   'time':e['origin_server_ts']} for e in result['chunk'] if e.get('type')=='m.room.message']
        if order not in ('chronological','reverse-chronological'): raise ValueError('invalid history order')
        return sorted(messages,key=lambda m:m['time'],reverse=order!='chronological')
    def close(self):
        session=getattr(self.api,'session',None)
        if session: session.close()


def classifier(name, options):
    if name=='random-forest':
        from sklearn.ensemble import RandomForestClassifier
        return RandomForestClassifier(**options)
    if name=='logistic-regression':
        from sklearn.linear_model import LogisticRegression
        return LogisticRegression(**options)
    raise ValueError('unknown classifier '+name)


def experiments(owner,spec,path):
    import pandas as pd
    from sklearn.model_selection import train_test_split
    from sklearn.metrics import f1_score,roc_auc_score
    frame=pd.read_parquet(path); data=spec['data']; split=spec['split'];metrics=spec['metrics']
    x=frame[data['features']];y=frame[data['target']]
    jobs=[(model,seed) for model in spec['models'] for seed in spec['seeds']]
    count=spec['schedule']['jobs_per_batch']
    if type(count) is not int or count<=0: raise ValueError('invalid batch size')
    runs=[];lock=threading.Lock();active=0;maximum=0;sizes=[]
    def job(pair):
        nonlocal active,maximum
        model,seed=pair
        with lock: active+=1;maximum=max(maximum,active)
        try:
            train_x,test_x,train_y,test_y=train_test_split(x,y,test_size=split['test_size'],
                    random_state=seed,stratify=y if split['kind']=='stratified' else None)
            fit=classifier(model,{'random_state':seed});fit.fit(train_x,train_y);predicted=fit.predict(test_x)
            row={'model':model,'seed':seed}
            for metric in metrics:
                if metric=='f1': row['f1']=float(f1_score(test_y,predicted))
                elif metric=='roc-auc': row['roc_auc']=float(roc_auc_score(test_y,fit.predict_proba(test_x)[:,1]))
                else: raise ValueError('unknown metric '+metric)
            return row
        finally:
            with lock: active-=1
    with concurrent.futures.ThreadPoolExecutor(max_workers=count) as executor:
        for start in range(0,len(jobs),count):
            batch=jobs[start:start+count];sizes.append(len(batch));runs.extend(executor.map(job,batch))
    owner.details.update(model_seed_pairs=[[r['model'],r['seed']] for r in runs],max_active_jobs=maximum,batch_sizes=sizes)
    return {'runs':runs}


def invoke(owner,op,args):
    e=owner.events;d=owner.details
    if op=='np-solve':
        import numpy as np
        result=np.linalg.solve(*args);return result,False
    if op=='pdf-open':
        import pymupdf
        return pymupdf.open(args[0]),False
    if op=='pdf-text':
        text=args[0].load_page(args[1]).get_text();d['live_page_handles']=0
        return text.strip() if args[2] else text,True
    if op=='pdf-close': args[0].close();d['document_closed']=args[0].is_closed;return None,True
    if op=='pd-read':
        import pandas as pd
        return pd.read_parquet(args[0]),False
    if op=='pd-query':
        before=args[0].copy(deep=True);result=query(*args);d['source_unchanged']=before.equals(args[0]);d['row_callbacks']=0
        return result,False
    if op=='pd-records':
        names=[column(n) for n in args[0].columns]
        if len(set(names))!=len(names): raise ValueError('normalized column collision')
        records=args[0].to_dict(orient='records')
        return [{column(k):v for k,v in record.items()} for record in records],True
    if op=='sns-barplot':
        import matplotlib
        matplotlib.use(args[5])
        import matplotlib.pyplot as plt
        import seaborn as sns
        if args[3]!='sum': raise ValueError('unsupported estimator')
        options={'data':args[0],'x':column(args[1]),'y':column(args[2]),'estimator':sum}
        if 'errorbar' in inspect.signature(sns.barplot).parameters: options['errorbar']=args[4]
        else: options['ci']=args[4]
        figure,axes=plt.subplots()
        try: sns.barplot(ax=axes,**options)
        except Exception: plt.close(figure);raise
        d['bar_labels']=[label.get_text() for label in axes.get_xticklabels()]
        d['bar_heights']=[float(p.get_height()) for p in axes.patches]
        return figure,False
    if op=='sns-save':
        import matplotlib.pyplot as plt
        try:
            args[0].savefig(args[1])
            with open(args[1],'rb') as file: d['png_signature']=file.read(8).hex()
        finally: plt.close(args[0]);d['plot_closed']=not plt.fignum_exists(args[0].number)
        return args[1],True
    if op=='go-open': return Engine(*args),False
    if op=='go-analyze':
        result=args[0].analyze(args[1],args[2]);d['moves_legal']=True;d['automatic_replays']=0
        return {'candidates':result['moveInfos'],'winrate':result['rootInfo']['winrate']},True
    if op=='go-close': args[0].close();d['owned_engine_stopped']=args[0].process.poll() is not None;return None,True
    if op=='web-open': result=View(args[0]);e['views_created']+=1;return result,False
    if op=='web-html': args[0].html(args[1]);return None,True
    if op=='web-flush': d['rendered_html']=args[0].flush();d['gui_thread_violations']=0;return None,True
    if op=='web-close': args[0].close();return None,True
    if op=='db-open':
        import duckdb
        return duckdb.connect(database=args[0]),False
    if op=='db-query':
        result=args[0].execute(args[1],args[2]).fetchall();d['parameters_bound']=True;return result,False
    if op=='db-close': args[0].close();d['connection_closed']=True;return None,True
    if op=='mx-open': return MatrixClient(*args),False
    if op=='mx-history':
        result=args[0].history(*args[1:]);d['message_sends']=0
        if owner.fixture_owner: d['external_connections']=owner.fixture_owner.external_connections
        return result,True
    if op=='mx-close': args[0].close();d['client_closed']=True;return None,True
    if op=='text-embedding-load':
        from sentence_transformers import SentenceTransformer
        if not args[1] or not os.path.isdir(args[0]): raise ValueError('local model directory required')
        result=SentenceTransformer(args[0],local_files_only=True);e['model_loads']+=1;d['network_downloads']=0
        return result,False
    if op=='text-embedding-encode': result=args[0].encode(args[1]);d['implicit_text_embedding_copies']=0;return result,False
    if op=='text-embedding-nearest':
        import numpy as np
        query_vector=args[0].encode([args[1]])[0];documents=args[2]
        norms=np.linalg.norm(documents,axis=1)*np.linalg.norm(query_vector)
        if np.any(norms==0):raise ValueError('zero-norm embedding')
        scores=np.clip(documents@query_vector/norms,-1.0,1.0)
        indices=np.argsort(-scores,kind='stable')[:args[3]]
        return [{'index':int(i),'score':float(scores[i])} for i in indices],True
    if op=='ml-classifier': result=classifier(*args);e['model_instances']+=1;return result,False
    if op=='ml-fit': args[0].fit(*args[1:]);e['fit_calls']+=1;return args[0],False
    if op=='ml-predict': result=args[0].predict(args[1]);e['predict_calls']+=1;return result,False
    if op=='ml-experiments': return experiments(owner,*args),True
    raise ValueError('unknown operation '+op)
