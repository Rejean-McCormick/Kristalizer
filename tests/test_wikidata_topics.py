import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from kristalizer.wikidata_topics import (discover, object_value, Deferred, project,
    read_plan, campaign, sha, file_sha, native_readers)


def snak(prop, qid):
    return {'property':prop,'snaktype':'value','datatype':'wikibase-item',
            'datavalue':{'type':'wikibase-entityid','value':{'entity-type':'item','id':qid,'numeric-id':int(qid[1:])}}}


def statement(qid, ordinal=1):
    return {'id':qid+'$synthetic-'+str(ordinal),'type':'statement','rank':'normal',
        'mainsnak':snak('P31','Q2'),'qualifiers':{'P642':[snak('P642','Q3')]},
        'references':[{'hash':'synthetic','snaks':{'P248':[snak('P248','Q4')]}}]}


class TopicsTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)
        self.ark=self.root/'ark';self.ark.mkdir()
        self.entry={'id':'ARK-01','file':'definition.json'}
        (self.ark/'catalogue.json').write_text(json.dumps({'archetypes':[self.entry]}))
        (self.ark/'definition.json').write_text(json.dumps({'id':'ARK-01','kit_profile':'open'}))
        self.topic={'slug':'synthetic-topic','title':'Synthetic topic','archetype_id':'ARK-01','source_strategy':'wikidata','seeds':['Q1'],'max_entities':4}
        self.record={'id':'Q1','type':'item','lastrevid':1,'claims':{'P31':[statement('Q1')]},'labels':{'en':{'value':'Synthetic','language':'en'}}}
    def project(self):
        out=self.root/'out';rep=project(self.topic,{'Q1':self.record},'synthetic-snapshot',out,['fr','en'],self.ark,self.entry);return out,rep
    def test_preserve_qualified_statement_and_source(self):
        out,r=self.project();graph=json.loads((out/'graph.json').read_text());self.assertEqual(r['assertions'],1)
        a=graph['assertions'][0];self.assertEqual(a['qualifiers'],[{'predicate':'KP642','object':{'kind':'entity','id':'KQ3'}}]);self.assertEqual(a['subject'],'KQ1')
        proof=json.loads((out/'statement-proofs.json').read_text())[0];self.assertEqual(proof['KS'],a['sources'][0]);self.assertEqual(proof['entity_sha256'],sha(self.record));self.assertEqual(proof['references'],self.record['claims']['P31'][0]['references'])
        self.assertEqual(json.loads((out/'source-entities.jsonl').read_text()),self.record)
        self.assertEqual(r['files']['source-entities.jsonl'],file_sha(out/'source-entities.jsonl'))
    def test_candidate_not_accepted_and_no_invented_lexicon(self):
        out,r=self.project();cw=json.loads((out/'crosswalk.json').read_text());self.assertTrue(all(x['status']=='candidate' and 'review' not in x for x in cw['mappings']))
        self.assertEqual(r['accepted_crosswalks'],0);self.assertFalse(r['publication_authorized']);self.assertEqual(r['catalog_layers'],0)
        self.assertEqual(json.loads((out/'wikidata-requests.json').read_text())['namespace_id'],'wikidata')
    def test_unsupported_qualifier_defers_whole_statement(self):
        self.record['claims']['P31'][0]['qualifiers']['P580']=[{'property':'P580','datatype':'time','snaktype':'value','datavalue':{'type':'time','value':{'precision':9}}}]
        out,r=self.project();self.assertEqual((r['assertions'],r['deferred']),(0,1));self.assertEqual(json.loads((out/'source-entities.jsonl').read_text()),self.record)
    def test_deprecated_and_unknown_values_deferred(self):
        self.record['claims']['P31'][0]['rank']='deprecated';s=statement('Q1',2);s['mainsnak']={'property':'P31','snaktype':'somevalue'};self.record['claims']['P31'].append(s)
        _,r=self.project();self.assertEqual(r['deferred'],2);self.assertEqual(r['assertions'],0)
    def test_no_wrong_numeric_id(self):
        s=snak('P31','Q2');s['datavalue']['value']['numeric-id']=3
        with self.assertRaises(Deferred):object_value(s)
    def test_monolingualtext(self):
        v=object_value({'snaktype':'value','datatype':'monolingualtext','datavalue':{'type':'monolingualtext','value':{'text':'test','language':'fr'}}})
        self.assertEqual(v,{'kind':'literal','datatype':'string','value':'test','language':'fr'})
    def test_selection_limits(self):
        class G:
            def page(self,a,p,d,c,l):return [{'neighbor':i} for i in range(c+1,c+l+1)]
        self.topic['routes']=[{'property':'P279','direction':'in','depth':2,'per_anchor':10}]
        ids,ev,limits=discover(self.topic,G());self.assertEqual(len(ids),4);self.assertTrue(limits)
    def test_routes_require_index(self):
        self.topic['routes']=[{'property':'P279','direction':'in'}]
        with self.assertRaisesRegex(ValueError,'index'):discover(self.topic,None)
    def test_reject_wrong_arketype_and_unsafe_slug(self):
        p=self.root/'plan.json'
        for change in [{'archetype_id':'ARK-99'},{'slug':'../outside'},{'source_strategy':'repair'},{'seeds':['KQ1']}]:
            p.write_text(json.dumps({'format':'kristalizer.wikidata-topics/1.0','topics':[{**self.topic,**change}]}))
            with self.assertRaises(ValueError):read_plan(p,self.ark)
    def test_dont_write_inside_original_workspace(self):
        p=self.root/'plan.json';p.write_text(json.dumps({'format':'kristalizer.wikidata-topics/1.0','topics':[self.topic]}));original=self.root/'original';original.mkdir();(original/'kristal.workspace.json').write_text('{}');source=self.root/'source.jsonl';source.write_text('{}')
        encyk=self.root/'encyk';encyk.mkdir()
        with self.assertRaisesRegex(ValueError,'inside a Kristal'):campaign(p,original/'new',encyk,self.ark,source)
        self.assertFalse((original/'new').exists())
    def test_shared_acquisition_and_missing_explicit(self):
        p=self.root/'plan.json';p.write_text(json.dumps({'format':'kristalizer.wikidata-topics/1.0','topics':[self.topic,{**self.topic,'slug':'second','seeds':['Q1','Q9']}]}));source=self.root/'source.jsonl';source.write_text(json.dumps(self.record)+'\n');encyk=self.root/'encyk';encyk.mkdir()
        calls=[]
        class Reader:
            def determine_source(self,s,i):return Path(s)
            def iter_entities(self,s,i,qs,cancel):calls.append(qs);yield self.record
        reader=Reader();reader.record=self.record
        with patch('kristalizer.wikidata_topics.native_readers',return_value=(reader,None)):
            result=campaign(p,self.root/'campaign',encyk,self.ark,source)
        self.assertEqual(calls,[{'Q1','Q9'}]);self.assertEqual(result['missing_qids'],['Q9']);self.assertEqual(result['retrieved_unique_qids'],1)
        self.assertEqual(len(result['topics']),2)


if __name__=='__main__':unittest.main()
