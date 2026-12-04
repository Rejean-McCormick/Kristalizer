import gzip
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from kristalizer.encyk_topic_readers import locate, native_readers, ReaderLayoutError, NativeReader


class ReadersTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=Path(t.name)
    def layout(self, root, src=False):
        f=root/'ecosystem/Kristal_UNESCO_Factory';p=root/('src' if src else '')
        for x in (f/'wikidata_full.py',p/'encyk_v32/sources.py'):
            x.parent.mkdir(parents=True,exist_ok=True);x.write_text('# test')
        return f.resolve(),p.resolve()
    def test_native_layout_and_parent(self):
        wanted=self.layout(self.root/'checkout',src=True)
        self.assertEqual(locate(self.root),wanted)
        self.assertEqual(locate(self.root/'checkout'),wanted)
    def test_direct_preferred_and_archive_ignored(self):
        direct=self.layout(self.root);self.layout(self.root/'archive'/'old');self.layout(self.root/'other')
        self.assertEqual(locate(self.root),direct)
    def test_ambiguous_no_recovery(self):
        self.layout(self.root/'a');self.layout(self.root/'b')
        with self.assertRaisesRegex(ReaderLayoutError,'Plusieurs'):native_readers(self.root,self.root/'a')
    def test_missing_layout(self):
        self.assertIsNone(locate(self.root))
        with self.assertRaisesRegex(ReaderLayoutError,'introuvables'):native_readers(self.root)
    def test_recovery_only_when_missing(self):
        f,p=self.layout(self.root/'recovery')
        class Reader:
            __file__=str(f/'wikidata_full.py')
            def determine_source(self,*args):pass
            def iter_entities(self,*args):pass
        class Graph:
            def page(self,*args):pass
        class Sources:
            __file__=str(p/'encyk_v32/sources.py');WikidataGraph=Graph
        old=list(__import__('sys').path);self.addCleanup(lambda:__import__('sys').path.__setitem__(slice(None),old))
        with patch('kristalizer.encyk_topic_readers.importlib.import_module',side_effect=[Reader(),Sources]):
            reader, graph=native_readers(self.root/'absent',self.root/'recovery')
        self.assertEqual(reader.provenance['mode'],'snapshot-recovery');self.assertIs(graph,Graph)
    def worker_test(self,bad=False):
        f,p=self.layout(self.root/'native');(f/'wikidata_reader_worker.py').write_text('# test')
        source=self.root/'dump.json.bz2';source.touch();index=self.root/'compact.sqlite';index.touch()
        class Reader:
            def determine_source(self,*args):pass
        reader=NativeReader(Reader(),f,p,'installed')
        def run(cmd,**kw):
            out=Path(cmd[cmd.index('--out')+1]);self.assertEqual(kw['cwd'],f)
            with gzip.open(out,'wt',encoding='utf-8') as z:z.write('{"id":"Q1"}\n')
            meta={'format':'kristal.wikidata-indexed-reader/1.0','scan_entire_dump':bad,'source_modified':False,'backend':{'random_access':True},'source_dump':str(source),'requested':2,'sha256':hashlib.sha256(out.read_bytes()).hexdigest(),'unlocated_qids':['Q2'],'rejected':[],'found':1,'located':1}
            out.with_suffix(out.suffix+'.reader.json').write_text(json.dumps(meta))
        with patch('kristalizer.encyk_topic_readers.subprocess.run',side_effect=run):
            return list(reader.iter_entities(source,index,{'Q1','Q2'},lambda:False)),reader.provenance
    def test_worker_contract(self):
        rows,proof=self.worker_test();self.assertEqual(rows,[{'id':'Q1'}]);self.assertEqual(proof['worker_report']['found'],1)
    def test_worker_refuses_sequential_report(self):
        with self.assertRaisesRegex(ValueError,'Rapport'):self.worker_test(True)
