"""Locate and use the native EncyK readers, without writing to their checkout."""
from pathlib import Path
import importlib
import sys
import hashlib
import gzip
import json
import subprocess
import tempfile


class ReaderLayoutError(ValueError):
    pass


def _layouts(root):
    """Only supported checkout layouts, not a recursive search of archives."""
    root = Path(root).resolve()
    factories = [root/'ecosystem/Kristal_UNESCO_Factory',
                 root/'src/ecosystem/Kristal_UNESCO_Factory',
                 root/'Kristal_UNESCO_Factory']
    packages = [root, root/'src']
    return {(f.resolve(), p.resolve()) for f in factories for p in packages
            if (f/'wikidata_full.py').is_file() and (p/'encyk_v32/sources.py').is_file()}


def locate(root):
    root = Path(root).resolve()
    # Prefer the explicitly chosen checkout. Otherwise accept one unique
    # checkout beneath its parent (including an additional wrapper directory).
    frontier = [root]
    for level in range(3):
        matches = set().union(*(_layouts(p) for p in frontier))
        if len(matches) == 1:
            return matches.pop()
        if matches:
            raise ReaderLayoutError('Plusieurs lecteurs EncyK possibles : '+
                                    '; '.join(str(f)+' | '+str(p) for f,p in sorted(matches))+
                                    '. Indiquer le checkout exact avec --encyk.')
        if level == 2:break
        frontier = [c for p in frontier if p.is_dir() for c in p.iterdir()
                    if c.is_dir() and not c.is_symlink() and not getattr(c, "is_junction", lambda:False)() and not c.name.startswith(('.', '_'))
                    and c.name.lower() not in {'archive','archives','backup','backups','vendor','tests','node_modules','venv','build','dist'}]
    return None


def native_readers(root, recovery=None):
    found = locate(root)
    mode = 'installed'
    if found is None and recovery is not None:
        # Explicitly supplied, separate native snapshot. Never combine files
        # from different revisions or repair an external checkout implicitly.
        found = locate(recovery)
        mode = 'snapshot-recovery'
    if found is None:
        raise ReaderLayoutError(f'Lecteurs EncyK introuvables sous {root}. Attendus : '
                                'ecosystem/Kristal_UNESCO_Factory/wikidata_full.py et '
                                'encyk_v32/sources.py (ou sous src). '
                                'Indiquer le checkout exact ou --encyk-recovery.')
    factory, package = found
    sys.path[:0] = [str(factory), str(package)]
    reader = importlib.import_module('wikidata_full')
    sources = importlib.import_module('encyk_v32.sources')
    for module, path in ((reader,factory/'wikidata_full.py'),(sources,package/'encyk_v32/sources.py')):
        if Path(module.__file__).resolve() != path.resolve():
            raise ReaderLayoutError(f'Module EncyK inattendu : {module.__file__}; attendu {path}')
    if not all(callable(getattr(reader,k,None)) for k in ('determine_source','iter_entities')) or not callable(getattr(getattr(sources,'WikidataGraph',None),'page',None)):
        raise ReaderLayoutError('Interfaces des lecteurs EncyK incompatibles')
    print(f'Lecteurs EncyK ({mode}) : {factory} | {package}',flush=True)
    return NativeReader(reader, factory, package, mode), sources.WikidataGraph


def _sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()


class NativeReader:
    def __init__(self, reader, factory, package, mode):
        self.reader=reader
        self.factory=factory
        self.determine_source=reader.determine_source
        self.provenance={'mode':mode,'factory':str(factory),'package_root':str(package),
                         'files':{str(p):_sha(p) for p in [factory/'wikidata_full.py',package/'encyk_v32/sources.py']}}

    def iter_entities(self, source, index, wanted, cancel):
        source=Path(source)
        if not source.is_file() or not source.name.lower().endswith(('.json.bz2','.json.gz')):
            yield from self.reader.iter_entities(source,index,wanted,cancel)
            return
        # The existing worker refuses an unreadable compression index rather
        # than seeking through the giant dump with an uninitialised index.
        worker=self.factory/'wikidata_reader_worker.py'
        if not worker.is_file():
            raise ReaderLayoutError(f'Lecteur indexé natif absent : {worker}. Aucun scan du dump.')
        if not index or not Path(index).is_file():
            raise ValueError('Index compact absent ; aucun scan du dump.')
        self.provenance['files'][str(worker)]=_sha(worker)
        for name in ('fastio.py','scope_common.py','__init__.py'):
            p=self.factory/'vendor/wikidata_skope'/name
            if p.is_file():self.provenance['files'][str(p)]=_sha(p)
        with tempfile.TemporaryDirectory(prefix='kristalizer-encyk-') as folder:
            req=Path(folder)/'request.json'; out=Path(folder)/'entities.jsonl.gz'
            req.write_text(json.dumps({'qids':sorted(wanted)}),encoding='utf-8')
            if cancel():raise InterruptedError('Extraction interrompue')
            subprocess.run([sys.executable,'-B',str(worker),'--dump',str(source.resolve()),
                            '--index',str(Path(index).resolve()),'--request',str(req),'--out',str(out)],
                           cwd=self.factory,check=True)
            meta=json.loads(out.with_suffix(out.suffix+'.reader.json').read_text(encoding='utf-8-sig'))
            if (meta.get('format')!='kristal.wikidata-indexed-reader/1.0' or
                meta.get('scan_entire_dump') is not False or meta.get('source_modified') is not False or
                meta.get('backend',{}).get('random_access') is not True or
                Path(meta['source_dump']).resolve()!=source.resolve() or
                meta.get('requested')!=len(wanted) or meta.get('sha256')!=_sha(out)):
                raise ValueError('Rapport du lecteur natif incompatible ou incomplet')
            seen=set()
            with gzip.open(out,'rt',encoding='utf-8') as f:
                for line in f:
                    if cancel():raise InterruptedError('Extraction interrompue')
                    row=json.loads(line); q=row.get('id')
                    if q not in wanted or q in seen:raise ValueError('QID inattendu ou dupliqué : '+str(q))
                    seen.add(q);yield row
            missing=meta['unlocated_qids']; rejected=[r['qid'] for r in meta['rejected']]
            if (len(set(missing))!=len(missing) or len(set(rejected))!=len(rejected) or
                set(missing)&set(rejected) or seen&(set(missing)|set(rejected)) or
                seen|set(missing)|set(rejected)!=set(wanted) or meta['found']!=len(seen) or
                meta['located']!=len(seen)+len(rejected)):
                raise ValueError('Comptabilité des QID du lecteur natif incohérente')
            self.provenance['worker_report']=meta
