"""Private, source-first thematic acquisition using the external EncyK readers.

No legacy identity matching, no automatic accepted crosswalk, no publication.
The v11 projection is deliberately conservative: an unrepresentable statement
is retained in the source package, not weakened into a different fact.
"""
from __future__ import annotations
import hashlib
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import importlib
import json
import re
import sys
import shutil
from collections import Counter, defaultdict
from pathlib import Path
from .core import dump, goodpath, load, kit_command
from .kit_reference import resolve_kit

Q = re.compile(r'Q[1-9][0-9]*\Z')
P = re.compile(r'P[1-9][0-9]*\Z')
SLUG = re.compile(r'[a-z][a-z0-9-]{0,62}\Z')
LANG = re.compile(r'[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*\Z')


def encoded(x):
    return json.dumps(x, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8')


def sha(x):
    return hashlib.sha256(encoded(x)).hexdigest()


def file_sha(p):
    h = hashlib.sha256()
    with Path(p).open('rb') as f:
        for block in iter(lambda: f.read(1024*1024), b''):
            h.update(block)
    return h.hexdigest()


def minted(prefix, value):
    return prefix + str(int(sha(value), 16))


from .encyk_topic_readers import native_readers


def read_plan(plan_path, arketype):
    plan = load(plan_path)
    if plan.get('format') != 'kristalizer.wikidata-topics/1.0':
        raise ValueError('Unknown topic plan format')
    ark = Path(arketype).resolve()
    cat = load(ark/'catalogue.json')
    arks = {x['id']: x for x in cat['archetypes']}
    topics = plan.get('topics')
    if not isinstance(topics, list) or not topics:
        raise ValueError('No topics')
    seen = set()
    for t in topics:
        slug = t.get('slug','')
        if not SLUG.fullmatch(slug) or slug in seen:
            raise ValueError('Invalid/duplicate topic slug: '+str(slug))
        seen.add(slug)
        if not isinstance(t.get('title'),str) or not t['title'].strip():
            raise ValueError('Topic title required')
        if t.get('source_strategy') != 'wikidata' or t.get('archetype_id') not in arks:
            raise ValueError('Explicit Wikidata strategy and existing Arketype required')
        seeds=t.get('seeds')
        if not isinstance(seeds,list) or not seeds or not all(isinstance(q,str) and Q.fullmatch(q) for q in seeds) or len(set(seeds)) != len(seeds):
            raise ValueError('Explicit unique QID seeds required')
        budget=t.get('max_entities',1000)
        if type(budget)!=int or not len(seeds)<=budget<=100000:
            raise ValueError('Invalid topic entity budget')
        for route in t.get('routes',[]):
            if not P.fullmatch(route.get('property','')) or route.get('direction') not in ('in','out'):
                raise ValueError('Explicit property and direction required')
            if type(route.get('depth',1))!=int or not 1<=route.get('depth',1)<=8:
                raise ValueError('Invalid route depth')
            if type(route.get('per_anchor',100))!=int or not 1<=route.get('per_anchor',100)<=100000:
                raise ValueError('Invalid route budget')
        props=t.get('properties')
        if props is not None and (not isinstance(props,list) or not props or not all(P.fullmatch(p) for p in props)):
            raise ValueError('Invalid statement property filter')
    locales=plan.get('locales',['fr','en'])
    if not isinstance(locales,list) or not locales or len(locales)!=len(set(locales)) or not all(LANG.fullmatch(x) for x in locales):
        raise ValueError('Invalid locales')
    return plan, arks, ark


def discover(topic, graph):
    """Bounded selection via existing EncyK keyset reader. Routes are not facts."""
    seeds=topic['seeds']; selected=set(seeds); evidence=[]; limited=[]
    for route in topic.get('routes',[]):
        if graph is None:
            raise ValueError('Routes require compact Wikidata index')
        frontier=list(seeds); visited=set()
        for level in range(route.get('depth',1)):
            next_frontier=[]
            for anchor in frontier:
                if anchor in visited:continue
                visited.add(anchor)
                cap=route.get('per_anchor',100); cursor=0; count=0
                while count<cap:
                    page=graph.page(anchor,route['property'],route['direction'],cursor,min(1000,cap-count))
                    if not page:break
                    for edge in page:
                        n=int(edge['neighbor'])
                        if n<=cursor:raise ValueError('Non-monotonic EncyK keyset')
                        cursor=n;count+=1
                        if not 0<n<1_000_000_000:continue
                        q='Q'+str(n)
                        if q not in selected:
                            if len(selected)>=topic.get('max_entities',1000):
                                limited.append({'reason':'topic_budget','anchor':anchor,'route':route,'cursor':cursor})
                                return sorted(selected,key=lambda q:int(q[1:])),evidence,limited
                            selected.add(q)
                        evidence.append({'anchor':anchor,'qid':q,'depth':level+1,'route':route,'edge':edge})
                        if q not in visited:next_frontier.append(q)
                    if len(page)<min(1000,cap-count+len(page)):break
                if count>=cap:limited.append({'reason':'per_anchor_budget','anchor':anchor,'route':route,'cursor':cursor})
            frontier=list(dict.fromkeys(next_frontier))
            if not frontier:break
    return sorted(selected,key=lambda q:int(q[1:])),evidence,limited


class Deferred(ValueError):pass


def object_value(snak):
    if not isinstance(snak,dict) or snak.get('snaktype')!='value':raise Deferred('non_value_snak')
    dv=snak.get('datavalue')
    if not isinstance(dv,dict):raise Deferred('missing_datavalue')
    v=dv.get('value'); typ=snak.get('datatype'); dtyp=dv.get('type')
    if typ=='wikibase-item' and dtyp=='wikibase-entityid' and isinstance(v,dict) and v.get('entity-type')=='item' and isinstance(v.get('id'),str) and Q.fullmatch(v['id']):
        if 'numeric-id' in v and v['numeric-id']!=int(v['id'][1:]):raise Deferred('inconsistent_entity_id')
        return {'kind':'entity','id':'K'+v['id']}
    if typ=='monolingualtext' and dtyp=='monolingualtext' and isinstance(v,dict) and isinstance(v.get('text'),str) and isinstance(v.get('language'),str) and LANG.fullmatch(v['language']):
        return {'kind':'literal','datatype':'string','value':v['text'],'language':v['language']}
    if typ in ('string','external-id','url') and dtyp=='string' and isinstance(v,str):
        return {'kind':'literal','datatype':'uri' if typ=='url' else 'string','value':v}
    # Only lossless projections supported by the pinned draft.4 scalar types.
    if typ=='time' and dtyp=='time' and isinstance(v,dict):
        if (v.get('calendarmodel')=='http://www.wikidata.org/entity/Q1985727' and
            all(type(v.get(k)) is int and v[k]==0 for k in ('before','after','timezone')) and
            type(v.get('precision')) is int and v['precision'] in (11,14)):
            m=re.fullmatch(r'\+(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z)',str(v.get('time','')))
            if m:
                t=m[1]
                try:
                    if v['precision']==11 and t.endswith('T00:00:00Z'):
                        return {'kind':'literal','datatype':'date','value':date.fromisoformat(t[:10]).isoformat()}
                    if v['precision']==14:
                        datetime.fromisoformat(t[:-1]+'+00:00')
                        return {'kind':'literal','datatype':'dateTime','value':t}
                except ValueError:pass
    if typ=='quantity' and dtyp=='quantity' and isinstance(v,dict) and v.get('unit')=='1':
        # Integers only, with explicit equal bounds (no implied exactitude).
        try:
            vals=[v[k] for k in ('amount','lowerBound','upperBound')]
            if not all(isinstance(x,str) and re.fullmatch(r'[+-]?\d+(?:\.\d+)?',x) for x in vals):raise InvalidOperation
            a,lo,hi=map(Decimal,vals)
            if a.is_finite() and a==lo==hi and a==a.to_integral_value() and abs(a)<=2**53-1:
                return {'kind':'literal','datatype':'integer','value':int(a)}
        except (KeyError,TypeError,ValueError,InvalidOperation):pass
    # Time precision/calendar, quantities/units/bounds, coordinates, other
    # entity kinds, special values cannot be flattened safely in draft.4.
    raise Deferred('unsupported_datatype:'+str(typ))


def project(topic, records, snapshot, out, locales, ark, ark_entry):
    slug=topic['slug']; ns='kristal:wikidata-candidate:'+slug
    out.mkdir(parents=True,exist_ok=False)
    entities=set();props=set();sources=set();assertions=[];proofs=[];deferred=[];identities={};seen=set()
    def ref(sid,kind):
        if sid in identities and identities[sid]['kind']!=kind:raise ValueError('Identity collision')
        identities[sid]={'id':sid,'kind':kind,'status':'provisional'}
    def entity(k):entities.add(k);ref(k,'entity')
    def prop(k):props.add(k);ref(k,'property')
    filtered=0
    for qid,record in sorted(records.items()):
        entity('K'+qid)
        rh=sha(record)
        for pid,statements in sorted(record.get('claims',{}).items()):
            if topic.get('properties') is not None and pid not in topic['properties']:
                filtered+=len(statements);continue
            if not P.fullmatch(pid) or not isinstance(statements,list):raise ValueError('Invalid claims group')
            for ordinal,st in enumerate(statements):
                if not isinstance(st,dict):raise ValueError('Invalid statement')
                sid=st.get('id'); key={'qid':qid,'property':pid,'ordinal':ordinal,'statement_id':sid,'entity_sha256':rh,'statement_sha256':sha(st)}
                try:
                    if not isinstance(sid,str) or not sid.upper().startswith(qid+'$') or len(sid)<=len(qid)+1:raise Deferred('missing_or_invalid_statement_id')
                    if st.get('rank') not in ('normal','preferred'):raise Deferred('rank:'+str(st.get('rank')))
                    if st.get('type')!='statement':raise Deferred('unsupported_statement_type')
                    main=st.get('mainsnak',{})
                    if not isinstance(main,dict) or main.get('property')!=pid:raise Deferred('mainsnak_property_mismatch')
                    obj=object_value(main);quals=[]
                    qualifiers=st.get('qualifiers',{})
                    if not isinstance(qualifiers,dict):raise Deferred('malformed_qualifiers')
                    for qp,snaks in qualifiers.items():
                        if not P.fullmatch(qp) or not isinstance(snaks,list):raise Deferred('malformed_qualifier_group')
                        for snak in snaks:
                            if not isinstance(snak,dict) or snak.get('property')!=qp:raise Deferred('qualifier_property_mismatch')
                            quals.append({'predicate':'K'+qp,'object':object_value(snak)})
                except Deferred as exc:
                    deferred.append({**key,'reason':str(exc)});continue
                ka=minted('KA',[ns,sid]);ks=minted('KS',[ns,snapshot,qid,rh,sid,key['statement_sha256']])
                if ka in seen:raise ValueError('Duplicate statement ID in topic: '+sid)
                seen.add(ka);ref(ka,'assertion');ref(ks,'source');sources.add(ks);prop('K'+pid)
                for val in [obj]+[x['object'] for x in quals]:
                    if val['kind']=='entity':entity(val['id'])
                for qual in quals:prop(qual['predicate'])
                assertion={'id':ka,'subject':'K'+qid,'predicate':'K'+pid,'object':obj,'sources':[ks]}
                if quals:assertion['qualifiers']=quals
                assertions.append(assertion)
                proofs.append({'KA':ka,'KS':ks,**key,'rank':st['rank'],'references':st.get('references',[]),'has_wikidata_references':bool(st.get('references')),'source_role':'Wikidata statement observation, not independent corroboration'})
    if not identities:raise ValueError('No full entities retrieved for '+slug)
    base={'schema_version':'11.0','namespace_id':ns}
    graph={**base,'artifact_type':'kristal_semantic_graph','graph_id':slug+'-'+sha([snapshot,sorted(entities),sorted(props),assertions])[:20], 'entities':sorted(entities),'properties':sorted(props),'sources':sorted(sources),'assertions':assertions}
    reg={**base,'artifact_type':'kristal_identity_registry','registry_id':graph['graph_id']+'-registry','identities':sorted(identities.values(),key=lambda x:x['id'])}
    mappings=[{'mapping_id':'native-'+k[1:],'local_ref':{'namespace_id':ns,'id':k},'external_ref':{'system':'wikidata','id':k[1:]},'relation':'exactMatch','status':'candidate'} for k in sorted(entities|props)]
    cross={'schema_version':'11.0','artifact_type':'kristal_external_crosswalk','crosswalk_id':graph['graph_id']+'-crosswalk','source_snapshot':snapshot,'mappings':mappings}
    cat={**base,'artifact_type':'kristal_dictionary_catalog','catalog_id':graph['graph_id']+'-catalog','languages':[{'tag':l,'fallbacks':[],'layers':[]} for l in locales]}
    for name,doc in [('graph',graph),('registry',reg),('crosswalk',cross),('catalog',cat)]:dump(out/(name+'.json'),doc)
    # Standalone topic evidence, in addition to the campaign's shared cache.
    with (out/'source-entities.jsonl').open('wb') as f:
        for q,r in sorted(records.items()):f.write(encoded(r)+b'\n')
    dump(out/'statement-proofs.json',proofs);dump(out/'deferred-statements.json',deferred)
    dump(out/'source-catalog.json',{'format':'kristal.source-catalog/2.0.0','sources':[
        {'id':p['KS'],'title':'Wikidata statement '+p['statement_id'],'kind':'wikidata-statement-observation',
         'locator':'sources/wikidata/statement-proofs.json','entity_sha256':p['entity_sha256'],
         'statement_sha256':p['statement_sha256'],'statement_id':p['statement_id'],'source_snapshot':snapshot}
         for p in proofs]})
    dump(out/'wikidata-requests.json',{'namespace_id':'wikidata','requests':[{'external_id':k[1:],'semantic_id':k,'locale':l} for k in sorted(entities|props) for l in locales]})
    # Keep all source language material (not promoted to a qualified layer).
    dump(out/'lexical-observations.json',{q:{x:r.get(x,{}) for x in ('labels','aliases','descriptions')} for q,r in records.items()})
    af=goodpath(ark,ark_entry['file']);ad=load(af)
    if ad.get('id')!=topic['archetype_id']:raise ValueError('Arketype file mismatch')
    dump(out/'arketype.json',{'catalogue_sha256':file_sha(ark/'catalogue.json'),'definition_sha256':file_sha(af),'definition':ad,'usage':'design metadata; no authority transfer'})
    report={'format':'kristalizer.wikidata-topic-result/1.0','topic':topic,'namespace_id':ns,'wikidata_namespace':'wikidata','source_snapshot':snapshot,'publication_authorized':False,'canonical_mutation':False,'entities_retrieved':len(records),'entities_in_graph':len(entities),'properties':len(props),'assertions':len(assertions),'deferred':len(deferred),'deferred_reasons':dict(Counter(d['reason'] for d in deferred)),'filtered_statements':filtered,'accepted_crosswalks':0,'catalog_layers':0,'assertions_with_wikidata_references':sum(p['has_wikidata_references'] for p in proofs),'status':'PRIVATE_CANDIDATE','files':{p.name:file_sha(p) for p in sorted(out.iterdir()) if p.is_file()}}
    dump(out/'report.json',report)
    return report


def build_private(topicdir, kit, ark_entry, title, evidence_subdir="wikidata", evidence_names=None, workspace_slug=None):
    """Use only the native Kit on a fresh, isolated workspace; no publish/activate."""
    workspace=topicdir/'PRIVATE_BUILD'; script=kit['script']; root=Path(kit['root'])
    def run(cmd,*args):
        for name,path in [('script',Path(script)),('version',root/'VERSION'),('pin',root/'contracts/v11-framework-pin.json')]:
            if file_sha(path)!=kit['fingerprints_sha256'][name]:raise ValueError('Kit changed during build')
        return kit_command(script,workspace,cmd,*args)
    log=[]
    slug=workspace_slug or topicdir.name
    log.append(run('init','--slug',slug,'--title',title,'--profile',ark_entry['kit_profile']))
    evidence=workspace/'sources'/evidence_subdir;evidence.mkdir(parents=True)
    if evidence_names is None:evidence_names=('source-entities.jsonl','statement-proofs.json','deferred-statements.json','lexical-observations.json','wikidata-requests.json','arketype.json')
    for name in evidence_names:
        src=goodpath(topicdir,name);dst=goodpath(evidence,name)
        if src.is_dir():shutil.copytree(src,dst)
        else:dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(src,dst)
    shutil.copy2(topicdir/'source-catalog.json',workspace/'sources/source-catalog.json')
    dump(workspace/'PRIVATE_CANDIDATE.json',{'publication_authorized':False,'canonical_admission':False,'note':'Isolated technical build; not an authorized Kristal source.'})
    prefix='canon/domain/v11/'+evidence_subdir+'-candidate/'
    paths={}
    for key,contract in [('registry','identity-registry'),('graph','semantic-graph'),('crosswalk','external-crosswalk'),('catalog','dictionary-catalog')]:
        rel=prefix+key+'.json';dst=workspace/rel;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(topicdir/(key+'.json'),dst);paths[key]=rel
        log.append(run('register-artifact','--file',rel,'--artifact-id','urn:kristal:'+evidence_subdir+'-candidate:'+slug+':'+key,'--contract-id','kristal.v11.'+contract,'--contract-version','11.0'))
    log.append(run('enable-v11',*[v for k,p in paths.items() for v in ('--'+k,p)]))
    for cmd in ('check-v11','check','build-v9'):log.append(run(cmd))
    dump(topicdir/'private-build-report.json',{'status':'BUILT_PRIVATE','publication_authorized':False,'activated':False,'kit':kit,'log':log})


def campaign(plan_path, output, encyk, arketype, source, index=None, kit=None, framework=None, build=False, recovery=None, skope=None):
    plan,arks,ark=read_plan(plan_path,arketype)
    out=Path(output).resolve()
    # Only a new directory. Refuse existing source/repo roots and nested outputs.
    forbidden=[Path(arketype).resolve(),Path(source).resolve()]
    if encyk:forbidden.append(Path(encyk).resolve())
    if skope:forbidden.append(Path(skope).resolve())
    if recovery:forbidden.append(Path(recovery).resolve())
    if index:forbidden.append(Path(index).resolve().parent)
    if kit:forbidden.append(Path(kit).resolve())
    if framework:forbidden.append(Path(framework).resolve())
    # Plan may be stored next to a new run output. Only prevent writes inside
    # an actual source directory or checkout, not all siblings of the plan.
    if any(out==p or out.is_relative_to(p) or p.is_relative_to(out) for p in forbidden):raise ValueError('Output overlaps source or dependency')
    if any((p/'kristal.workspace.json').is_file() for p in [out,*out.parents]):raise ValueError('Output inside a Kristal workspace')
    if out.exists():raise ValueError('Use a new campaign output directory')
    if skope:
        sr=Path(skope).resolve(strict=True)
        sys.path.insert(0,str(sr))
        m=importlib.import_module('skope.source_access')
        if Path(m.__file__).resolve()!=sr/'skope/source_access.py':raise ValueError('Unexpected Skope source adapter')
        reader,graph_type=m.WikidataReader(),m.WikidataGraph
    else:
        if not encyk:raise ValueError('Explicit Skope or legacy EncyK reader required')
        reader,graph_type=native_readers(encyk,recovery) if recovery else native_readers(encyk)
    kit_meta=resolve_kit(kit,framework=framework) if build else None
    if build and not framework:raise ValueError('Private build requires exact external Framework path')
    out.mkdir(parents=True);dump(out/'plan.json',plan)
    chosen={};allq=set();routes={}
    from contextlib import nullcontext
    needs_routes=any(t.get('routes') for t in plan['topics'])
    if needs_routes and not index:raise ValueError('Compact index required for thematic routes')
    with (graph_type(index) if needs_routes else nullcontext(None)) as g:
        for t in plan['topics']:
            ids,ev,limits=discover(t,g);chosen[t['slug']]=ids;allq.update(ids);routes[t['slug']]={'selected_qids':ids,'routes':ev,'limits':limits}
            print(t['slug'],len(ids),'selected',flush=True)
    dump(out/'selection.json',routes)
    # Read each QID once across all topics. Persist original entity records;
    # later projections link to their content hashes, not the compact edges.
    source=reader.determine_source(source,index)
    source_inputs=[source] if source.is_file() else [source/'snapshot-manifest.json']+[goodpath(source,x['file']) for x in load(source/'snapshot-manifest.json')['parts']]
    def source_stamp():
        return [{'path':str(p),'size_bytes':p.stat().st_size,'mtime_ns':p.stat().st_mtime_ns} for p in source_inputs]
    before=source_stamp()
    found={}; raw=out/'raw-entities.jsonl'
    with raw.open('wb') as f:
        for r in reader.iter_entities(source,index,allq,lambda:False):
            q=r.get('id')
            if q not in allq or r.get('type')!='item' or not isinstance(r.get('claims'),dict):raise ValueError('Invalid source entity')
            data=encoded(r);h=hashlib.sha256(data).hexdigest()
            if q in found:
                if found[q][0]!=h:raise ValueError('Conflicting entity revisions: '+q)
                continue
            found[q]=(h,f.tell(),len(data)+1);f.write(data+b'\n')
            if len(found)%1000==0:print('Full entities',len(found), '/',len(allq),flush=True)
    if source_stamp()!=before:raise ValueError('Wikidata source changed during extraction')
    snapshot='wikidata-extract-sha256:'+file_sha(raw)
    dump(out/'source-record-index.json',{'source':str(source),'source_file_metadata':before,'source_authenticated':False,'snapshot':snapshot,'raw_file':raw.name,'sha256':file_sha(raw),'records':{q:{'sha256':v[0],'offset':v[1],'length':v[2]} for q,v in found.items()},'missing_qids':sorted(allq-set(found))})
    reports=[]
    with raw.open('rb') as f:
        for t in plan['topics']:
            slug=t['slug'];records={};td=out/'topics'/slug
            for q in chosen[slug]:
                if q in found:
                    h,offset,length=found[q];f.seek(offset);r=json.loads(f.read(length));records[q]=r
            if not records:
                reports.append({'topic':t,'status':'NO_SOURCE_ENTITIES','missing_qids':chosen[slug]});continue
            rep=project(t,records,snapshot,td,plan.get('locales',['fr','en']),ark,arks[t['archetype_id']]);rep['missing_qids']=sorted(set(chosen[slug])-set(records))
            if build:
                try:build_private(td,kit_meta,load(goodpath(ark,arks[t['archetype_id']]['file'])),t['title']);rep['build_status']='BUILT_PRIVATE'
                except Exception as exc:rep['build_status']='FAILED';rep['build_error']=str(exc)
            dump(td/'report.json',rep)
            reports.append(rep);print(slug,rep['assertions'],'assertions;',rep['deferred'],'deferred',rep.get('build_status',''),flush=True)
    result={'format':'kristalizer.wikidata-campaign/1.0','source_modified':False,'publication_authorized':False,'canonical_admission':False,'selected_unique_qids':len(allq),'retrieved_unique_qids':len(found),'missing_qids':sorted(allq-set(found)),'source_snapshot':snapshot,'native_readers':getattr(reader,'provenance',None),'topics':reports,'files':{str(p.relative_to(out).as_posix()):file_sha(p) for p in [out/'plan.json',out/'selection.json',raw,out/'source-record-index.json']}}
    dump(out/'CAMPAIGN_REPORT.json',result)
    return result
