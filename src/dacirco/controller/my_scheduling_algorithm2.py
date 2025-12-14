"""
Algorithme de scheduling prioritaire avec autoscaling .

Stratégie:
- Priorité : 70% bitrate + 30% waiting time
- Création du premier worker à la demande
- Autoscaling déclenché après 40 secondes d'attente
- Suppression automatique des workers inutilisés
"""

import logging
from datetime import datetime
from uuid import UUID

from dacirco.dataclasses import (
    PodParameters,
    SchedulerParameters,
    TCRequest,
    TCWorker,
    VMParameters,
)

_logger = logging.getLogger("dacirco.my_algorithm")


class MySchedulingAlgorithm2:
    """
    Scheduler avec priorité dynamique et autoscaling réactif.
    
    Objectifs:
    1. Maximiser le débit en priorisant les requêtes à haut bitrate
    2. Éviter la starvation via composante temporelle
    3. Optimiser l'utilisation des ressources (scaling à la demande)
    """

    def __init__(
        self,
        sched_params: SchedulerParameters,
        pod_params: dict[str, PodParameters],
        vm_params: dict[str, VMParameters],
    ) -> None:
        """
        Initialisation des paramètres du scheduler.
        
        Args:
            sched_params: Configuration générale (max_workers, intervals)
            pod_params: Paramètres des conteneurs workers
            vm_params: Paramètres des machines virtuelles
        """
        self._sched_params = sched_params
        self._pod_params = pod_params
        self._vm_params = vm_params

        # Seuil de temps d'attente pour déclencher l'autoscaling
        self.waiting_threshold = 40

        # Pondérations de la fonction de priorité
        self.w1 = 0.7  # Poids du bitrate (performance)
        self.w2 = 0.3  # Poids du waiting time (équité)

    # ==================================================================
    # FONCTIONS UTILITAIRES
    # ==================================================================

    def _waiting_time(self, req: TCRequest) -> float:
        """
        Calcule le temps d'attente effectif d'une requête.
        
        Args:
            req: Requête à évaluer
            
        Returns:
            Temps en secondes depuis la réception
        """
        wait_time = (datetime.now() - req.t_received.replace(tzinfo=None)).total_seconds()
        return max(0, wait_time)

    def _priority(self, req: TCRequest) -> float:
        """
        Calcule le score de priorité d'une requête.
        
        Formule: P = bitrate * 0.7 + waiting_time * 0.3
        
        Justification:
        - Le bitrate reflète la complexité et l'importance du job
        - Le waiting_time assure l'équité et évite la starvation
        
        Args:
            req: Requête à évaluer
            
        Returns:
            Score de priorité (plus élevé = plus prioritaire)
        """
        return req.bitrate * self.w1 + self._waiting_time(req) * self.w2

    def _free_workers(self, workers: list[TCWorker]) -> list[TCWorker]:
        """
        Filtre les workers disponibles pour assignation.
        
        Args:
            workers: Liste de tous les workers actifs
            
        Returns:
            Liste des workers en état 'idle'
        """
        return [w for w in workers if w.status.lower() == "idle"]

    # ==================================================================
    # GESTION DES NOUVELLES REQUÊTES
    # ==================================================================

    def new_request(
        self,
        new_request_id: UUID,
        waiting_requests: list[TCRequest],
        active_requests: list[TCRequest],
        running_workers: list[TCWorker],
    ) -> tuple[list[str], list[tuple[UUID, UUID]]]:
        """
        Traite l'arrivée d'une nouvelle requête.
        
        Etapes :
        1. Trie les requêtes par priorité décroissante
        2. Assigne les workers libres aux requêtes prioritaires
        3. Crée le premier worker si aucun n'existe
        
        Note: Ne crée jamais plus d'un worker ici (gestion conservative).
              Les workers supplémentaires sont créés par periodic_update().
        
        Args:
            new_request_id: ID de la requête entrante
            waiting_requests: Requêtes en attente d'assignation
            active_requests: Requêtes en cours de traitement
            running_workers: Workers actuellement actifs
            
        Returns:
            (workers_à_créer, paires_request_worker)
        """
        _logger.info("Handling NEW request")

        new_workers: list[str] = []
        request_worker_pairs: list[tuple[UUID, UUID]] = []

        if not waiting_requests:
            return new_workers, request_worker_pairs

        # Tri par priorité décroissante
        sorted_requests = sorted(
            waiting_requests,
            key=lambda r: self._priority(r),
            reverse=True
        )

        free_workers = self._free_workers(running_workers)

        # Assignation immédiate des workers disponibles
        for req in sorted_requests:
            if not free_workers:
                break
            worker = free_workers.pop(0)
            request_worker_pairs.append((worker.worker_id, req.request_id))

        # Création du worker initial si système vide
        if len(running_workers) == 0:
            _logger.info("Scaling up (new_request): creating FIRST worker")
            new_workers.append("default")

        return new_workers, request_worker_pairs

    # ==================================================================
    # GESTION DE LA DISPONIBILITÉ DES WORKERS
    # ==================================================================

    def worker_available(
        self,
        worker_id: UUID,
        waiting_requests: list[TCRequest],
        active_requests: list[TCRequest],
        running_workers: list[TCWorker],
    ) -> tuple[list[UUID], list[tuple[UUID, UUID]]]:
        """
        Traite la libération d'un worker.
        
        Stratégie :
        - Si requêtes en attente: assigne la plus prioritaire
        - Sinon: marque le worker pour suppression (optimisation ressources)
        
        Args:
            worker_id: ID du worker qui se libère
            waiting_requests: Requêtes en attente
            active_requests: Requêtes actives
            running_workers: Workers en cours d'exécution
            
        Returns:
            (workers_à_supprimer, paires_request_worker)
        """
        workers_to_delete = []
        request_worker_pairs = []

        if not waiting_requests:
            workers_to_delete.append(worker_id)
            return workers_to_delete, request_worker_pairs

        # Sélection de la requête la plus prioritaire
        best_req = max(waiting_requests, key=lambda r: self._priority(r))
        request_worker_pairs.append((worker_id, best_req.request_id))

        return workers_to_delete, request_worker_pairs

    # ==================================================================
    # MISE À JOUR PÉRIODIQUE
    # ==================================================================

    def periodic_update(
        self,
        waiting_requests: list[TCRequest],
        active_requests: list[TCRequest],
        running_workers: list[TCWorker],
    ) -> tuple[list[str], list[UUID], list[tuple[UUID, UUID]]]:
        """
        Évaluation périodique de l'état du système.
        
        Etapes :
        1. Monitoring: Logging détaillé de l'état du système
        2. Nettoyage: Suppression des workers inutilisés
        3. Assignation: Dispatch des requêtes vers workers libres
        4. Autoscaling: Création de workers si nécessaire
        
        Condition d'autoscaling:
        - Au moins une requête attend > 40 secondes
        - ET aucun worker n'est disponible
        - ET limite max_workers non atteinte
        
        Args:
            waiting_requests: Requêtes en attente
            active_requests: Requêtes en traitement
            running_workers: Workers actifs
            
        Returns:
            (workers_à_créer, workers_à_supprimer, paires_request_worker)
        """
        new_workers = []
        workers_to_delete = []
        request_worker_pairs = []

        # Monitoring: État des requêtes en attente
        _logger.warning("=== DEBUG WAITING REQUESTS ===")
        for r in waiting_requests:
            _logger.warning(
                "REQ id=%s bitrate=%d waiting=%.2f sec",
                r.request_id,
                r.bitrate,
                self._waiting_time(r)
            )
        _logger.warning("Total WAITING_REQUESTS = %d", len(waiting_requests))
        _logger.warning("Total RUNNING_WORKERS = %d", len(running_workers))
        
        # Monitoring: État des workers
        _logger.warning("=== DEBUG WORKERS STATUS ===")
        for w in running_workers:
            _logger.warning("WORKER id=%s status=%s", w.worker_id, w.status)
        _logger.warning("==============================")

        # Phase 1: Nettoyage des ressources inutilisées
        if not waiting_requests:
            for w in running_workers:
                if w.status.lower() in ["idle", "stopped"]:
                    workers_to_delete.append(w.worker_id)
            return new_workers, workers_to_delete, request_worker_pairs

        # Tri des requêtes par priorité
        sorted_requests = sorted(
            waiting_requests,
            key=lambda r: self._priority(r),
            reverse=True
        )

        # Phase 2: Assignation optimale des workers libres
        free_workers = self._free_workers(running_workers)
        
        for req in sorted_requests:
            if not free_workers:
                break
            worker = free_workers.pop(0)
            request_worker_pairs.append((worker.worker_id, req.request_id))

        # Phase 3: Décision d'autoscaling 
        # Vérification: absence totale de workers disponibles
        free_workers_check = self._free_workers(running_workers)
        
        if not free_workers_check and waiting_requests:
            # Calcul du temps d'attente maximum
            oldest_wait = max(self._waiting_time(r) for r in waiting_requests)
            
            # Déclenchement du scaling si seuil atteint
            if oldest_wait >= self.waiting_threshold:
                if len(running_workers) < self._sched_params.max_workers:
                    _logger.warning(
                        "Scaling up (periodic): LONG WAIT %.2f sec + NO FREE WORKERS → creating worker",
                        oldest_wait
                    )
                    new_workers.append("default")

        return new_workers, workers_to_delete, request_worker_pairs
