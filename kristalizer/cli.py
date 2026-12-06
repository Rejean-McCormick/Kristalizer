#!/usr/bin/env python3
"""Kristalizer CLI — scan, stage, build, publish and activate on copies."""
import argparse,json,sys,os
from pathlib import Path
from kristalizer.core import scan, stage, build, load, import_legacy_decisions
from kristalizer.kit_reference import resolve_kit

HERE=Path(__file__).resolve().parents[1]

def configure_output_encoding():
    """Use real Unicode for redirected output even on legacy Windows code pages.

    Windows normally uses the active ANSI code page (e.g., cp1252) for Python
    stdout when redirected through a pipe. The GUI *always* expects UTF-8.
    For a real terminal with no UTF-8 opt-in, retain its native encoding.
    """
    for stream in (sys.stdout,sys.stderr):
        if stream is not None and hasattr(stream,'reconfigure') and (not stream.isatty() or os.environ.get('KRISTALIZER_UTF8')=='1'):
            stream.reconfigure(encoding='utf-8', errors='replace', line_buffering=True)

def main():
    configure_output_encoding()
    ap=argparse.ArgumentParser(description='Kristalizer: analyse, staging, build et activation locale non destructifs')
    sub=ap.add_subparsers(dest='action',required=True)
    p=sub.add_parser('scan',help='Lire un dossier de Kristals et proposer KQ/QID, KP/PID')
    p.add_argument('--source',required=True);p.add_argument('--output',required=True)
    p.add_argument('--index',default='');p.add_argument('--max-results',type=int,default=8)
    p=sub.add_parser('stage',help='Copier les projets et préparer les crosswalks approuvés')
    p.add_argument('--source',required=True);p.add_argument('--output',required=True)
    p=sub.add_parser('build',help='Valider et construire uniquement les copies de staging')
    p.add_argument('--staging',required=True);p.add_argument('--kit',default=None,help='External Kit directory or tools/kristal.py (default: env, config, sibling)')
    p.add_argument('--publish',action='store_true');p.add_argument('--activate',action='store_true')
    p=sub.add_parser('import-decisions',help='Importer ancien 02_DECISIONS.csv sans effacer le nouveau registre')
    p.add_argument('--file',required=True);p.add_argument('--output',required=True)
    p=sub.add_parser('kit-status',help='Validate and show the single external Authoring Kit reference');p.add_argument('--kit',default=None);p.add_argument('--framework',default=None,help='Optional exact local Framework draft.4 checkout for 13 SHA-256 source checks')
    p=sub.add_parser('wikidata-topics',help='Acquérir et construire des candidats thématiques Wikidata privés')
    p.add_argument('--plan',required=True);p.add_argument('--output',required=True)
    p.add_argument('--encyk',default=None);p.add_argument('--skope',default=None,help='Use Skope native indexed source access');p.add_argument('--arketype',required=True)
    p.add_argument('--encyk-recovery',default=None,help='Explicit read-only native EncyK snapshot, only if no installed reader pair is found')
    p.add_argument('--entities',required=True,help='Skope snapshot, JSONL(.gz) or indexed dump')
    p.add_argument('--index',default=None);p.add_argument('--kit',default=None);p.add_argument('--framework',default=None)
    p.add_argument('--build-private',action='store_true')
    p=sub.add_parser('status');p.add_argument('--output',required=True)
    args=ap.parse_args()
    try:
        if args.action=='scan':
            obj=scan(args.source,args.output,args.index,args.max_results)
            print(f"[OK] {obj['projects']} Kristals, {obj['candidates']} candidats; {obj['migration_required']} requièrent une migration v11.")
            print('Index EncyK utilisé:', obj['indexed']['connected'])
            print('Notions de domaine:',obj['domain_topics'],'; propositions Wikidata de notion:',obj['topic_wikidata_suggestions'])
            print('Anciens candidats exclus du registre actif:',obj['historical_candidates_excluded'],'; décisions archivées:',obj['decisions_archived'])
            print('Liens vers KQ/KA natifs :',obj['native_claim_links'],'; à résoudre :',obj['unresolved_claim_links'])
        elif args.action=='stage':
            obj=stage(args.source,args.output)
            print('[OK] Copies préparées dans',obj['staging'],'\n',json.dumps(obj['projects'],ensure_ascii=False))
        elif args.action=='build':
            obj=build(args.staging,args.kit,args.publish,args.activate)
            print('[OK]' if obj['failures']==0 else '[ATTENTION]',len(obj['projects']),'projets; erreurs:',obj['failures'])
            for p in obj['projects']: print('   ',p['project'],p['status'],p.get('phase',''))
            if obj['failures']: return 2
        elif args.action=='import-decisions':
            obj=import_legacy_decisions(args.file,args.output)
            print('[OK] Décisions historiques :',json.dumps(obj,ensure_ascii=False))
        elif args.action=='kit-status':
            print(json.dumps(resolve_kit(args.kit,framework=args.framework),ensure_ascii=False,indent=2))
        elif args.action=='wikidata-topics':
            from kristalizer.wikidata_topics import campaign
            obj=campaign(args.plan,args.output,args.encyk,args.arketype,args.entities,args.index,args.kit,args.framework,args.build_private,args.encyk_recovery,args.skope)
            print(json.dumps({'selected':obj['selected_unique_qids'],'retrieved':obj['retrieved_unique_qids'],'topics':len(obj['topics']),'report':str(Path(args.output)/'CAMPAIGN_REPORT.json')},ensure_ascii=False))
            if obj['missing_qids'] or any(t.get('build_status')=='FAILED' or t['status']=='NO_SOURCE_ENTITIES' for t in obj['topics']):return 2
        elif args.action=='status':
            root=Path(args.output);paths=[root/'ANALYSE/RAPPORT.json']
            paths.extend(sorted(list((root/'STAGING').glob('*/KRISTALIZER_BUILD_REPORT.json')) + list((root/'STAGING').glob('*/BRIDGE_BUILD_REPORT.json')))[-1:]) if (root/'STAGING').is_dir() else None
            for p in paths:
                if p.is_file():print(p,'\n',json.dumps(load(p),ensure_ascii=False,indent=2)[:10000])
                else:print('Pas encore produit:',p)
        return 0
    except Exception as e:
        print('[ERREUR]',type(e).__name__,str(e),file=sys.stderr)
        return 1

if __name__=='__main__':sys.exit(main())
