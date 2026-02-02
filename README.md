# DaCirco : Service cloud de transcodage à la demande

## Introduction
DaCirco est un service de transcodage à la demande basé sur le cloud qui exploite **OpenStack** et **Kubernetes** pour gérer les tâches de transcodage vidéo.  
Le système est conçu pour optimiser l'utilisation des ressources et l'efficacité du traitement grâce à des **algorithmes d'ordonnancement avancés**.  
Il intègre des requêtes **RESTful**, des machines virtuelles OpenStack et une répartition des tâches basée sur **gRPC** pour un fonctionnement fluide et évolutif.

---

## Objectifs du projet
- Mettre en œuvre et tester des **algorithmes d'ordonnancement personnalisés** afin d'optimiser l'utilisation des ressources et les temps de traitement.  
- Analyser et visualiser les **indicateurs de performance** pour comparer les algorithmes.  
- Fournir une plateforme robuste pour le transcodage à la demande utilisant une **infrastructure cloud**.

---

## Aperçu de l'architecture
L'architecture de DaCirco se compose de plusieurs éléments clés :  

- **Contrôleur** : Gère la planification et la répartition des tâches. Comprend :
  - `main.py` : point d’entrée principal
  - `scheduler.py` : logique de planification
  - Gestion des processus
- **Travailleurs** : Machines virtuelles gérées via OpenStack qui effectuent les tâches de transcodage.
- **Gestionnaire de pods** : Gère les pods Kubernetes pour une mise à l'échelle dynamique.
- **Classes de données** : Entités comme `TCRequest`, `TCWorker`, et `TCTask` pour le suivi des tâches et la gestion des travailleurs.
- **Planificateurs** : Algorithmes personnalisés tels que `MinimizeWorkers`, `GracePeriod`, etc., pour optimiser l'allocation des tâches.

---
# Algorithmes d'ordonnancement de DaCirco
## Priority-Based Dynamic Scheduler (Planificateur dynamique basé sur les priorités)
Priorise les tâches selon un **score calculé** pour ajuster l’allocation des ressources.  

**Fonctionnement :**
- **Calcul de priorité :** chaque requête reçoit un score basé sur son **bitrate (70%)** et son **temps d’attente (30%)**.
- **Traitement prioritaire :** les requêtes avec le score le plus élevé sont traitées en premier.
- **Création à la demande :** le premier worker est créé uniquement lorsqu’une requête arrive dans un système vide.
- **Autoscaling :** un nouveau worker est créé si une requête attend plus de 40 secondes et qu’aucun worker n’est disponible.
- **Optimisation des ressources :** les workers inutilisés sont supprimés pour économiser des ressources.

---

## Essai
Chaque algorithme est testé de manière approfondie avec des **scripts personnalisés** afin d’évaluer ses performances dans différents scénarios.  
Les indicateurs tels que l'utilisation des ressources, le temps d'exécution des tâches et l'évolutivité du système sont analysés pour garantir des performances optimales.

---

## Caractéristiques principales
- **Cloud-Native** : Construit avec OpenStack pour la gestion des VM et Kubernetes pour l'orchestration des conteneurs.  
- **Évolutif** : Alloue dynamiquement les ressources selon la charge de travail.  
- **Planification personnalisée** : Flexibilité dans les stratégies d’attribution des tâches.  
- **Analyse des performances** : Outils pour mesurer et comparer l’efficacité des planificateurs.

---

## Indicateurs de performance
Les indicateurs de performance tels que l'utilisation des ressources et les temps d'exécution des tâches sont suivis et visualisés via **fichiers CSV et graphiques** pour une analyse détaillée.

---

## Technologies utilisées
- Python  
- OpenStack  
- Kubernetes  
- Prometheus (pour monitoring et performance)  
