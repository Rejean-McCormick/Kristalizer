# Kristalizer — audit d'un quartet v11 enregistré (R3, 22 décembre 2026)

`v11_assets(project, *, registered_paths=None)` accepte facultativement
un dictionnaire de quatre chemins relatifs (graph, registry,
crosswalk, catalog) vers des fichiers distincts, inscrits chacun
sous leur contrat logique v11 dans canon/state.index.json. Les
types, la version et les namespaces doivent être cohérents.
L'appel historique sans sélection explicite conserve la découverte
du profil et de ses emplacements conventionnels.

`audit_project(project, db, max_lookups=8, *, registered_paths=None,
include_topics=True, semantic_ids=None)` utilise ce même quartet.
Le filtre optionnel d'identités vise uniquement des KQ/KP enregistrés.
Les correspondances d'un namespace différent ne sont pas des
candidats pour le namespace courant. Le lecteur Light exclut la
recherche des intitulés documentaires. Les observations des runs
Skope déjà commités et l'index compact EncyK en lecture seule sont
traités par le code propriétaire; ni égalité de nom ni présence
d'un candidat ne prouvent un exactMatch. Pas de traduction, de
fabrication de KQ, d'import de décisions, de stage, ni de build.

Le profil actif ne peut pas résulter de l'argument registered_paths :
un vrai fichier de profil doit exister et identifier les mêmes
quatre chemins. Le correctif est installé dans le vrai core.py
seulement après les tests et la vérification du candidat, avec
sauvegarde et vérification de l'ancienne empreinte. L'outil préparateur
refuse une version source inconnue sur les fonctions touchées;
les autres fonctions du checkout sont conservées. La correction
est idempotente. Aucun dépôt canonique n'est modifié ni publié.
