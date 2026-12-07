"""Transform cited, explicitly typed documentary proposals into an isolated
v11 candidate. Not a fact checker; no label-derived identities or admission.
The producer supplies exact source text and attested external identifiers.
"""
from pathlib import Path
import re, shutil, math
from datetime import date
from .wikidata_topics import Q,P,SLUG,sha,file_sha,minted,dump,load,goodpath,build_private,resolve_kit

# Only lossless representations supported by the installed v11 graph contract.
# Reduced precision and ambiguous temporal semantics stay in reserve.
def _day(value):
    if not isinstance(value,str) or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}',value):
        raise ValueError('Date requires exact day precision; not expanded')
    return date.fromisoformat(value).isoformat()


def _object(o,scope,language):
    if not isinstance(o,dict) or set(o)!={'type','value'}:
        raise ValueError('Complex value requires explicit projection; not discarded')
    v=o['value'];kind=o['type']
    if kind=='entity' and isinstance(v,str) and v in scope and Q.fullmatch(v):return {'kind':'entity','id':'K'+v}
    if kind=='text' and isinstance(v,str) and v.strip():return {'kind':'literal','datatype':'string','value':v,'language':language}
    if kind=='boolean' and type(v) is bool:return {'kind':'literal','datatype':'boolean','value':v}
    if kind=='date':return {'kind':'literal','datatype':'date','value':_day(v)}
    if kind in ('number','integer') and type(v) is int:return {'kind':'literal','datatype':'integer','value':v}
    if kind=='number' and type(v) is float and math.isfinite(v):return {'kind':'literal','datatype':'number','value':v}
    raise ValueError('Unrepresentable or unscoped documentary value')


def _qualifiers(context,scope,allowed_properties,language,predicate):
    if not isinstance(context,dict):raise ValueError('Invalid context')
    if not context:return []
    rows=[]
    if set(context)=={'time'}:
        # Only membership and held-position periods were established by the
        # audit; other temporal semantics need explicit typed qualifiers.
        if predicate not in {'P39','P463'}:raise ValueError('Temporal relation requires explicit qualifiers')
        t=context['time']
        if (not isinstance(t,dict) or set(t)!={'calendar','end','original','precision','start','uncertainty'}
            or t['calendar']!='gregorian' or t['precision']!='day' or t['uncertainty']!='exact'
            or not isinstance(t['original'],str) or not t['original'].strip() or not t['end']):
            raise ValueError('Temporal qualification not losslessly representable; kept')
        start,end=_day(t['start']),_day(t['end'])
        if start>=end:raise ValueError('Ambiguous or reversed interval; kept')
        rows=[{'predicate':'P580','object':{'type':'date','value':start}},{'predicate':'P582','object':{'type':'date','value':end}}]
    elif set(context)=={'qualifiers'} and isinstance(context['qualifiers'],list) and context['qualifiers']:
        rows=context['qualifiers']
    else:raise ValueError('Context requires explicit projection; not discarded')
    result=[]
    for row in rows:
        if not isinstance(row,dict) or set(row)!={'predicate','object'}:raise ValueError('Invalid explicit qualifier')
        pid=row['predicate']
        if not isinstance(pid,str) or not P.fullmatch(pid) or pid not in allowed_properties:raise ValueError('Qualifier property outside attested scope')
        result.append({'predicate':'K'+pid,'object':_object(row['object'],scope,language)})
    return result


def project(out,slug,title,documents,facts,allowed_properties,arketype,kit,framework,locales=('fr','en')):
    out=Path(out).resolve();ark=Path(arketype).resolve()
    if not SLUG.fullmatch(slug):raise ValueError('Unsafe topic slug')
    if any(out==p or out.is_relative_to(p) or p.is_relative_to(out) for p in (ark,Path(kit).resolve(),Path(framework).resolve())) or any((p/'kristal.workspace.json').is_file() for p in (out,*out.parents)):raise ValueError('Unsafe documentary output')
    meta=resolve_kit(kit,framework=framework);cat=load(ark/'catalogue.json');entry=next(x for x in cat['archetypes'] if x['id']=='ARK-01');definition=load(goodpath(ark,entry['file']))
    ns='kristal:documentary-candidate:'+slug
    base={'schema_version':'11.0','namespace_id':ns};identities={};entities=set();props=set();sources=set();assertions={};proofs=[];deferred=[]
    def identity(sid,kind):identities[sid]={'id':sid,'kind':kind,'status':'provisional'}
    # Every doc is pinned by exact bytes and scope. No knowledge claims from URLs alone.
    for sid,d in documents.items():
        if not re.fullmatch(r'[a-f0-9]{64}',d['sha256']) or file_sha(d['path'])!=d['sha256']:raise ValueError('Document changed '+sid)
        if not all(Q.fullmatch(q) for q in d['qids']):raise ValueError('Invalid scope '+sid)
    for i,f in enumerate(facts):
        try:
            d=documents[f['source_id']];q=f['subject_id'];pid=f['predicate'];o=f['object'];quote=f['quote'];offset=f['start_offset']
            if q not in d['qids'] or not Q.fullmatch(q) or not P.fullmatch(pid) or pid not in allowed_properties:raise ValueError('Identity/property outside attested scope')
            if not isinstance(f.get('statement'),str) or not f['statement'].strip():raise ValueError('Missing proposition text')
            body=Path(d['path']).read_bytes().decode('utf8')
            if not isinstance(quote,str) or not 5<=len(quote)<=500 or type(offset) is not int or offset<0 or body[offset:offset+len(quote)]!=quote:raise ValueError('Exact quote/offset mismatch')
            obj=_object(o,d['qids'],d['language'])
            quals=_qualifiers(f.get('context',{}),d['qids'],allowed_properties,d['language'],pid)
        except (KeyError,TypeError,ValueError) as e:
            deferred.append({'ordinal':i,'reason':str(e),'proposal':f});continue
        # Distinct candidate assertions by semantic content AND full proposition text.
        ka=minted('KA',[ns,q,pid,obj,f['statement']]+([quals] if quals else []));ks=minted('KS',[ns,d['sha256'],f['source_id'],offset,quote]);identity(ka,'assertion');identity(ks,'source');sources.add(ks)
        entities.add('K'+q);props.add('K'+pid);identity('K'+q,'entity');identity('K'+pid,'property')
        if obj['kind']=='entity':entities.add(obj['id']);identity(obj['id'],'entity')
        for qual in quals:
            qp=qual['predicate'];props.add(qp);identity(qp,'property')
            qo=qual['object']
            if qo['kind']=='entity':entities.add(qo['id']);identity(qo['id'],'entity')
        a=assertions.setdefault(ka,{'id':ka,'subject':'K'+q,'predicate':'K'+pid,'object':obj,'sources':[]})
        if quals:a['qualifiers']=quals
        if ks not in a['sources']:a['sources'].append(ks)
        proofs.append({'KA':ka,'KS':ks,'source_id':f['source_id'],'document_sha256':d['sha256'],'source_url':d['url'],'file':'documents/'+d['sha256']+'.txt','offset':offset,'quote':quote,'proposal':f,'entailment':'NOT_INDEPENDENTLY_QUALIFIED'})
    if not assertions:raise ValueError('No representable documentary candidate; preserve return for review')
    out.mkdir(parents=True,exist_ok=False);(out/'documents').mkdir()
    for sid,d in documents.items():
        dest=out/'documents'/(d['sha256']+'.txt')
        if not dest.exists():shutil.copyfile(d['path'],dest)
    dump(out/'documentary-proofs.json',proofs);dump(out/'deferred-proposals.json',deferred)
    snapshot='documentary-source-sha256:'+sha({k:v['sha256'] for k,v in documents.items()})
    gid=slug+'-'+sha([snapshot,list(assertions.values())])[:20]
    graph={**base,'artifact_type':'kristal_semantic_graph','graph_id':gid,'entities':sorted(entities),'properties':sorted(props),'sources':sorted(sources),'assertions':list(assertions.values())}
    registry={**base,'artifact_type':'kristal_identity_registry','registry_id':gid+'-registry','identities':sorted(identities.values(),key=lambda x:x['id'])}
    cross={'schema_version':'11.0','artifact_type':'kristal_external_crosswalk','crosswalk_id':gid+'-crosswalk','source_snapshot':snapshot,'mappings':[{'mapping_id':'native-'+k[1:],'local_ref':{'namespace_id':ns,'id':k},'external_ref':{'system':'wikidata','id':k[1:]},'relation':'exactMatch','status':'candidate'} for k in sorted(entities|props)]}
    catalog={**base,'artifact_type':'kristal_dictionary_catalog','catalog_id':gid+'-catalog','languages':[{'tag':l,'fallbacks':[],'layers':[]} for l in locales]}
    for k,v in [('graph',graph),('registry',registry),('crosswalk',cross),('catalog',catalog)]:dump(out/(k+'.json'),v)
    dump(out/'source-catalog.json',{'format':'kristal.source-catalog/2.0.0','sources':[{'id':k,'title':'Documentary quotation '+p['source_id'],'kind':'documentary-quotation-candidate','locator':'sources/documentary/documentary-proofs.json','document_sha256':p['document_sha256'],'source_url':p['source_url'],'source_snapshot':snapshot} for k,p in sorted({p['KS']:p for p in proofs}.items())]})
    dump(out/'documentary-requests.json',{'namespace_id':'wikidata','requests':[{'external_id':k[1:],'semantic_id':k,'locale':l} for k in sorted(entities|props) for l in locales]})
    dump(out/'arketype.json',{'catalogue_sha256':file_sha(ark/'catalogue.json'),'definition_sha256':file_sha(goodpath(ark,entry['file'])),'definition':definition,'usage':'candidate design metadata'})
    build_private(out,meta,definition,title,'documentary',('documents','documentary-proofs.json','deferred-proposals.json','documentary-requests.json','arketype.json'),workspace_slug=slug)
    report={'status':'BUILT_PRIVATE','assertions':len(assertions),'deferred':len(deferred),'proofs':len(proofs),'publication_authorized':False,'independent_qualification':'NOT_ESTABLISHED'};dump(out/'report.json',report);return report
